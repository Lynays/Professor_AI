"""Transport-independent domain service for MCP course authoring, publishing, and revision."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, UTC
import json
import os
from pathlib import Path
import re
import shutil
import threading
import time
import uuid
from typing import Any, Literal

from pydantic import ValidationError

from backend.config import settings
from backend.database.models import ChatHistory, Lecture, LectureSection, Practice, PracticeQuestion, StudentProfile
from backend.models.ai_models import LearningProfile
from backend.services.content_service import pdf_name, pdf_url, read_markdown, resolve_legacy_path
from backend.services.interactive_validator import validate_markdown_content
from backend.services.lecture_access import active_lectures, lecture_write_transaction
from backend.services.lecture_lifecycle_service import LectureLifecycleService
from backend.services.markdown_service import MarkdownService
from backend.services.profile_service import ProfileService
from backend.services.visual_blocks import ChatSections, TeachingMarkdown, chat_detail
from backend.teaching_templates.models import CoursePlan, TeachingSpec
from backend.teaching_templates.planner import fill_style
from backend.teaching_templates.registry import course_prompt, course_spec, universal_spec
from backend.teaching_templates.writer import character_count, deterministic_issues, evaluate_unit

_MAX_REVISIONS_PER_LECTURE = 5
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+")
_ALLOWED_MARKDOWN_EXTENSIONS = frozenset({".md", ".markdown", ".txt"})
_ALLOWED_PDF_EXTENSIONS = frozenset({".pdf"})
_LECTURE_THREAD_LOCKS_GUARD = threading.Lock()
_LECTURE_THREAD_LOCKS: dict[Path, threading.Lock] = {}


class CoursePublishError(ValueError):
    """Structured domain error for course authoring and publishing operations."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def lecture_web_url(lecture_id: int) -> str:
    return f"{settings.FRONTEND_BASE_URL.rstrip('/')}/lecture/{lecture_id}"


def _utc_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _draft_meta_path(lecture_id: int) -> Path:
    return settings.MARKDOWN_DIR / f"{lecture_id}.draft.json"


def _lecture_lock_path(lecture_id: int) -> Path:
    return settings.MARKDOWN_DIR / ".locks" / f"lecture_{lecture_id}.lock"


def _thread_lock_for(path: Path) -> threading.Lock:
    key = path.resolve()
    with _LECTURE_THREAD_LOCKS_GUARD:
        lock = _LECTURE_THREAD_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _LECTURE_THREAD_LOCKS[key] = lock
        return lock


@contextmanager
def _lecture_mutation_lock(lecture_id: int, timeout: float = 30.0):
    """Serialize cross-thread and cross-process read-modify-write operations per lecture."""
    lock_path = _lecture_lock_path(lecture_id)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    thread_lock = _thread_lock_for(lock_path)
    deadline = time.monotonic() + timeout
    if not thread_lock.acquire(timeout=timeout):
        raise CoursePublishError("LECTURE_BUSY", f"课程 {lecture_id} 正在写入中，请稍后重试。")

    handle = None
    acquired = False
    try:
        handle = lock_path.open("a+b")
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise CoursePublishError(
                        "LECTURE_BUSY",
                        f"课程 {lecture_id} 正在被其他进程写入，请稍后重试。",
                    )
                time.sleep(0.02)
        yield
    finally:
        if handle is not None:
            if acquired:
                try:
                    if os.name == "nt":
                        import msvcrt

                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
            handle.close()
        thread_lock.release()


def _revisions_dir() -> Path:
    return settings.MARKDOWN_DIR / "revisions"


def _configured_allowed_import_dirs() -> list[Path]:
    raw = (getattr(settings, "MCP_ALLOWED_IMPORT_DIRS", "") or "").strip()
    if not raw:
        return []
    separators = {",", os.pathsep}
    parts = [raw]
    for sep in separators:
        parts = [chunk for part in parts for chunk in part.split(sep)]
    dirs: list[Path] = []
    for item in parts:
        cleaned = item.strip()
        if cleaned:
            dirs.append(Path(cleaned).expanduser().resolve())
    return dirs


def _enforce_file_import_policy(
    path: Path,
    *,
    allow_local_file_paths: bool,
    allowed_extensions: frozenset[str],
    extra_allowed_roots: tuple[Path, ...] = (),
) -> None:
    if path.suffix.lower() not in allowed_extensions:
        allowed_desc = "、".join(sorted(allowed_extensions))
        raise CoursePublishError(
            "FILE_ACCESS_DENIED",
            f"禁止读取不允许的文件类型 '{path.suffix or '(无扩展名)'}'，仅允许：{allowed_desc}。",
        )
    if not allow_local_file_paths:
        allowed_roots = [*extra_allowed_roots, *_configured_allowed_import_dirs()]
        if not any(path.is_relative_to(root) for root in allowed_roots):
            raise CoursePublishError(
                "FILE_ACCESS_DENIED",
                "远程 HTTP MCP 模式默认禁止读取服务器本地文件路径，请直接通过 markdown 参数传正文（或由管理员在 MCP_ALLOWED_IMPORT_DIRS 配置允许目录）。",
            )


def _resolve_markdown_input(
    markdown: str | None,
    markdown_file_path: str | None,
    *,
    allow_local_file_paths: bool = True,
) -> str:
    has_text = markdown is not None
    has_path = bool(markdown_file_path and str(markdown_file_path).strip())
    if has_text and has_path:
        raise CoursePublishError("INVALID_INPUT", "markdown 与 markdown_file_path 不能同时提供，请二选一。")
    if not has_text and not has_path:
        raise CoursePublishError("INVALID_INPUT", "必须提供 markdown 或 markdown_file_path 之一。")

    max_bytes = settings.MCP_MAX_MARKDOWN_BYTES
    if has_path:
        path = Path(str(markdown_file_path)).expanduser().resolve()
        _enforce_file_import_policy(
            path,
            allow_local_file_paths=allow_local_file_paths,
            allowed_extensions=_ALLOWED_MARKDOWN_EXTENSIONS,
        )
        if not path.is_file():
            raise CoursePublishError("INVALID_INPUT", f"Markdown 文件不存在或不是常规文件：{path}")
        size = path.stat().st_size
        if size > max_bytes:
            raise CoursePublishError(
                "INVALID_INPUT",
                f"Markdown 文件大小 {size} 字节超过上限 {max_bytes} 字节。",
            )
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as exc:
            raise CoursePublishError("INVALID_INPUT", f"Markdown 文件无法按 UTF-8 解码：{exc}") from exc
    else:
        assert markdown is not None
        encoded = markdown.encode("utf-8")
        if len(encoded) > max_bytes:
            raise CoursePublishError(
                "INVALID_INPUT",
                f"Markdown 内容大小 {len(encoded)} 字节超过上限 {max_bytes} 字节。",
            )
        text = markdown.removeprefix("\ufeff")

    return text.replace("\r\n", "\n").replace("\r", "\n")


def _validate_stored_pdf(pdf_storage_path: str | None) -> str | None:
    if not pdf_storage_path or not str(pdf_storage_path).strip():
        return None
    upload_root = settings.UPLOAD_DIR.resolve()
    resolved = resolve_legacy_path(str(pdf_storage_path).strip()).resolve()
    if not resolved.is_relative_to(upload_root) or not resolved.is_file():
        raise CoursePublishError("INVALID_PDF", "pdf_storage_path 必须是已导入到 uploads 目录的有效 PDF 文件。")
    return str(resolved)


def _import_pdf_file(
    file_path: str,
    *,
    allow_local_file_paths: bool = True,
) -> tuple[Path, str]:
    if not file_path or not str(file_path).strip():
        raise CoursePublishError("INVALID_PDF", "PDF 文件路径不能为空。")
    source = Path(file_path).expanduser().resolve()
    upload_root = settings.UPLOAD_DIR.resolve()
    _enforce_file_import_policy(
        source,
        allow_local_file_paths=allow_local_file_paths,
        allowed_extensions=_ALLOWED_PDF_EXTENSIONS,
        extra_allowed_roots=(upload_root,),
    )
    if not source.is_file():
        raise CoursePublishError("INVALID_PDF", f"请提供存在的 .pdf 文件：{source}")
    with source.open("rb") as handle:
        if handle.read(5) != b"%PDF-":
            raise CoursePublishError("INVALID_PDF", "文件头校验失败，不是有效的 PDF 文件。")

    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    if source.is_relative_to(upload_root):
        stored = source
    else:
        safe_name = _SAFE_FILENAME_RE.sub("_", source.name).strip("._") or "material.pdf"
        if not safe_name.lower().endswith(".pdf"):
            safe_name += ".pdf"
        stored = settings.UPLOAD_DIR / f"{uuid.uuid4()}_{safe_name}"
        shutil.copy2(source, stored)
    friendly_name = stored.name.split("_", 1)[1] if "_" in stored.name else stored.name
    return stored.resolve(), friendly_name


def _get_accessible_or_raise(db, lecture_id: int) -> Lecture:
    lecture = db.query(Lecture).populate_existing().filter_by(id=lecture_id).first()
    if lecture is None:
        raise CoursePublishError("LECTURE_NOT_FOUND", f"课程 {lecture_id} 不存在。")
    if lecture.deleted_at is not None:
        raise CoursePublishError("LECTURE_TRASHED", f"课程 {lecture_id} 已移入回收站，写入已中止。")
    return lecture


def _load_draft_meta(lecture_id: int) -> dict[str, Any]:
    path = _draft_meta_path(lecture_id)
    if not path.is_file():
        return {
            "version": 1,
            "lecture_id": lecture_id,
            "mode": "custom",
            "source_agent": "mcp",
            "total_units": None,
            "units": {},
            "last_validation": {},
            "updated_at": _utc_iso(),
        }
    return json.loads(path.read_text(encoding="utf-8"))


def _assemble_units(units: dict[str, str]) -> str:
    ordered = [units[key].strip() for key in sorted(units.keys(), key=int) if units[key].strip()]
    return "\n\n".join(ordered)


def _draft_text(lecture: Lecture, meta: dict[str, Any]) -> str:
    if units := meta.get("units"):
        return _assemble_units(units)
    return read_markdown(lecture) if lecture.markdown_path else ""


def _review_status() -> dict[str, str]:
    # Neither template scores nor an external review_warning attest to a semantic audit.
    return dict.fromkeys(("goals", "facts", "sources"), "not_reviewed")


def _unit_coverage(units: dict[str, str], total: int | None) -> dict[str, Any]:
    indexes = sorted(int(key) for key, text in units.items() if text.strip())
    # An open-ended custom draft has no declared last unit. Still surface internal gaps.
    end = total if total is not None else max(indexes, default=0)
    # Both total_units and custom indexes are client supplied. Never expand a
    # sparse range into an unbounded response.
    gaps = []
    start = 1
    for index in indexes:
        if index > end:
            break
        if index > start:
            gaps.append([start, index - 1])
        start = index + 1
    if start <= end:
        gaps.append([start, end])
    missing_count = sum(hi - lo + 1 for lo, hi in gaps)
    missing = [i for lo, hi in gaps for i in range(lo, hi + 1)] if missing_count <= 1000 else None
    extra = [i for i in indexes if i > end]
    return {
        "unit_indexes": indexes,
        "total_units": total,
        "missing_units": missing,
        "missing_unit_ranges": gaps,
        "unexpected_units": extra,
        "indexes_complete": bool(indexes) and not gaps and not extra,
    }


def _draft_checks(text: str, spec: TeachingSpec, meta: dict[str, Any]) -> dict[str, Any]:
    """Read-only preflight and finalization use the same assembled draft and index mapping."""
    report = validate_markdown_content(text)
    units = meta.get("units", {})
    coverage = _unit_coverage(units, len(spec.units) or meta.get("total_units"))
    issues = []
    if spec.units:
        # Do not shift unit 5 into slot 4 when an earlier unit is missing.
        parts = [units.get(str(i), "").strip() for i in range(1, len(spec.units) + 1)]
        issues = deterministic_issues(parts, spec)
    # Preserve the original publication policy. Custom counts and template quality
    # are authoring advice, not additional server-side vetoes.
    missing_required = bool(units) and any(str(i) not in units for i in range(1, len(spec.units) + 1))
    return {
        **report.model_dump(),
        **coverage,
        "spec_issues": issues,
        "ready_to_finalize": report.ok and coverage["indexes_complete"] and not issues,
        "readiness_scope": "course",
        "would_block_without_force": not report.ok or missing_required,
        "semantic_review": _review_status(),
    }


def _set_source_metadata(lecture: Lecture, source_type: str, source_agent: str | None) -> None:
    if hasattr(lecture, "source_type"):
        lecture.source_type = source_type
    if hasattr(lecture, "source_agent"):
        cleaned = (source_agent or "").strip()[:64]
        lecture.source_agent = cleaned or None


def _backup_lecture_markdown(lecture_id: int, current_markdown: str) -> Path:
    rev_dir = _revisions_dir()
    rev_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    backup = rev_dir / f"{lecture_id}_{stamp}.md"
    MarkdownService.save_markdown(backup, current_markdown)
    existing = sorted(rev_dir.glob(f"{lecture_id}_*.md"))
    if len(existing) > _MAX_REVISIONS_PER_LECTURE:
        for stale in existing[:-_MAX_REVISIONS_PER_LECTURE]:
            stale.unlink(missing_ok=True)
    return backup


def _mcp_chat(chat, bindings: ChatSections, start_lines, *, feedback=False):
    # The stored ID belongs to the original conversation. Only expose a target
    # that also maps to a heading in the Markdown used by revise_lecture.
    current = bindings.resolve(chat) if chat.section_id is not None else None
    if current not in start_lines:
        current = None
    if feedback:
        item = {
            "chat_id": chat.id,
            "section": chat.section or "",
            "question": chat.question or "",
            "answer": chat.answer or "",
            "visual_context": json.loads(chat.visual_context) if chat.visual_context else None,
            "created_at": str(chat.created_at) if chat.created_at else "",
        }
    else:
        item = chat_detail(chat, bindings)
        if current is None and chat.section_id is not None:
            item["visual_blocks"] = []
    item["section_id"] = current
    item["can_revise_section"] = current is not None
    if current is None:
        item["revision_note"] = "无法唯一定位当前章节，不可据此修订。请核对当前目录，勿传空 section_id，以免替换整篇讲义。"
    return item


class CoursePublishService:
    @staticmethod
    def get_student_context(db) -> dict[str, Any]:
        profile = json.loads(ProfileService.get_context(db))
        recent = (
            active_lectures(db.query(Lecture))
            .order_by(Lecture.created_at.desc(), Lecture.id.desc())
            .limit(10)
            .all()
        )
        return {
            "student_profile": profile,
            "recent_lectures": [
                {
                    "id": item.id,
                    "title": item.title or "未命名课程",
                    "status": item.status or "completed",
                    "created_at": str(item.created_at) if item.created_at else "",
                    "url": lecture_web_url(item.id),
                }
                for item in recent
            ],
        }

    @staticmethod
    def list_lectures(
        db,
        view: Literal["active", "archived", "trash"] = "active",
        limit: int = 20,
    ) -> dict[str, Any]:
        bounded = max(1, min(int(limit), 100))
        payload = LectureLifecycleService.list(db, view=view, limit=bounded)
        for item in payload["items"]:
            item["url"] = lecture_web_url(item["id"])
        return payload

    @staticmethod
    def get_lecture(db, lecture_id: int, include_markdown: bool = True) -> dict[str, Any]:
        lecture = _get_accessible_or_raise(db, lecture_id)
        sections = (
            db.query(LectureSection)
            .filter_by(lecture_id=lecture_id)
            .order_by(LectureSection.order)
            .all()
        )
        chats = (
            db.query(ChatHistory)
            .filter_by(lecture_id=lecture_id)
            .order_by(ChatHistory.id)
            .all()
        )
        markdown = read_markdown(lecture) if lecture.markdown_path else ""
        document = TeachingMarkdown(markdown)
        section_ids = document.section_ids(sections)
        start_lines = {sec_id: line for line, sec_id in section_ids.items()}
        bindings = ChatSections(lecture, sections)

        result: dict[str, Any] = {
            "id": lecture.id,
            "title": lecture.title or "未命名课程",
            "status": lecture.status or "completed",
            "error": lecture.error,
            "review_warning": lecture.review_warning,
            "pdf_path": pdf_url(lecture),
            "pdf_storage_path": lecture.pdf_path,
            "pdf_name": pdf_name(lecture),
            "created_at": str(lecture.created_at) if lecture.created_at else "",
            "url": lecture_web_url(lecture.id),
            "sections": [
                {
                    "id": s.id,
                    "title": s.title,
                    "level": s.level,
                    "order": s.order,
                    "start_line": start_lines.get(s.id),
                }
                for s in sections
            ],
            "visual_blocks": document.manifest(lecture_id, section_ids=section_ids),
            "chats": [_mcp_chat(c, bindings, start_lines) for c in chats],
        }
        if hasattr(lecture, "source_type"):
            result["source_type"] = lecture.source_type or "web"
        if hasattr(lecture, "source_agent"):
            result["source_agent"] = lecture.source_agent
        if include_markdown:
            result["markdown"] = markdown
        if lecture.status == "draft" and _draft_meta_path(lecture_id).is_file():
            meta = _load_draft_meta(lecture_id)
            result["draft"] = {
                "mode": meta.get("mode"),
                "source_agent": meta.get("source_agent"),
                "total_units": meta.get("total_units"),
                "completed_units": sorted(int(k) for k in meta.get("units", {}).keys()),
            }
        return result

    @staticmethod
    def import_and_read_pdf(
        file_path: str,
        page_start: int = 1,
        page_end: int = 20,
        max_chars: int = 40000,
        *,
        allow_local_file_paths: bool = True,
    ) -> dict[str, Any]:
        if page_start < 1 or page_end < page_start:
            raise CoursePublishError("INVALID_INPUT", "页码范围无效：要求 1 <= page_start <= page_end。")
        if max_chars < 500:
            raise CoursePublishError("INVALID_INPUT", "max_chars 不能小于 500。")

        stored_path, friendly_name = _import_pdf_file(
            file_path,
            allow_local_file_paths=allow_local_file_paths,
        )
        import pymupdf

        try:
            with pymupdf.open(stored_path) as document:
                if document.needs_pass:
                    raise CoursePublishError("INVALID_PDF", "PDF 已加密且需要密码，无法提取内容。")
                total_pages = len(document)
                if total_pages == 0:
                    raise CoursePublishError("INVALID_PDF", "PDF 不包含任何页面。")
                if page_start > total_pages:
                    raise CoursePublishError(
                        "INVALID_INPUT",
                        f"起始页 page_start={page_start} 超出 PDF 总页数 {total_pages}。",
                    )
                actual_end = min(page_end, total_pages)
                chunks: list[str] = []
                has_content = False
                unavailable_pages = []
                for index in range(page_start - 1, actual_end):
                    page = document[index]
                    text = page.get_text(sort=True)
                    page_has_content = bool(text.strip())
                    try:
                        tables = [table.extract() for table in page.find_tables().tables]
                    except Exception:
                        tables = []
                        unavailable_pages.append(index + 1)
                        text += "\n[Table extraction unavailable; do not invent source table rows.]"
                    if tables:
                        text += "\n[Source tables, verbatim cells]\n" + json.dumps(tables, ensure_ascii=False)
                        page_has_content |= any(
                            cell and str(cell).strip()
                            for table in tables
                            for row in table
                            for cell in row
                        )
                    has_content |= page_has_content
                    if not page_has_content and index + 1 not in unavailable_pages:
                        unavailable_pages.append(index + 1)
                    chunks.append(f"[Page {index + 1}]\n{text}")
                content = "\n".join(chunks)
                if not has_content:
                    raise CoursePublishError("INVALID_PDF", "所选 PDF 页面没有可提取的文本或表格内容。")
        except CoursePublishError:
            raise
        except Exception as exc:
            raise CoursePublishError("INVALID_PDF", f"PDF 解析失败：{exc}") from exc

        truncated = len(content) > max_chars
        retry_ranges = []
        if truncated:
            content = content[:max_chars]
            if page_start < actual_end:
                middle = (page_start + actual_end) // 2
                retry_ranges = [[page_start, middle], [middle + 1, actual_end]]
            else:
                unavailable_pages = [page_start]

        return {
            "pdf_storage_path": str(stored_path),
            "pdf_name": friendly_name,
            "total_pages": total_pages,
            "page_start": page_start,
            "page_end": actual_end,
            "has_more_pages": actual_end < total_pages,
            "truncated": truncated,
            "retry_ranges": retry_ranges,
            "unverified_pages": unavailable_pages,
            "next_page_start": actual_end + 1 if not retry_ranges and actual_end < total_pages else None,
            "content": content,
        }

    @staticmethod
    def create_draft(
        db,
        title: str,
        topic_request: str,
        mode: Literal["adaptive", "custom"] = "adaptive",
        pdf_storage_path: str | None = None,
        course_plan: dict[str, Any] | None = None,
        total_units: int | None = None,
        source_agent: str = "mcp",
    ) -> dict[str, Any]:
        clean_title = (title or "").strip()[:120]
        if not clean_title:
            raise CoursePublishError("INVALID_INPUT", "课程标题 title 不能为空。")
        if total_units is not None and total_units < 1:
            raise CoursePublishError("INVALID_INPUT", "total_units 必须为正整数。")
        validated_pdf = _validate_stored_pdf(pdf_storage_path)

        unit_budgets: list[dict[str, Any]] = []
        terms: list[dict[str, Any]] = []
        resolved_total_units = total_units
        effective_title = clean_title
        expected_h1: str | None = None
        if mode == "adaptive" and course_plan is not None:
            try:
                style = universal_spec((topic_request or clean_title).strip())
                plan = CoursePlan.model_validate(course_plan)
                spec = fill_style(style, plan)
            except ValidationError as exc:
                raise CoursePublishError("INVALID_COURSE_PLAN", f"course_plan 校验失败：{exc}") from exc
            # Keep Lecture.title synchronized with spec.title so Unit 1's `# {spec.title}` check stays consistent.
            if spec.title and spec.title.strip():
                effective_title = spec.title.strip()[:120]
                expected_h1 = f"# {spec.title.strip()}"
            prompt_text = course_prompt(spec)
            resolved_total_units = len(spec.units)
            unit_budgets = [
                {
                    "unit_index": idx + 1,
                    "title": unit.title,
                    "topics": unit.topics,
                    "goal_ids": unit.goal_ids,
                    "introduce_terms": unit.introduce_terms,
                    "min_chars": unit.min_chars,
                    "max_chars": unit.max_chars,
                }
                for idx, unit in enumerate(spec.units)
            ]
            terms = [term.model_dump() for term in spec.terms]
        else:
            prompt_text = (topic_request or clean_title).strip()

        with lecture_write_transaction(db):
            lecture = Lecture(
                title=effective_title,
                prompt=prompt_text,
                status="draft",
                error=None,
                markdown_path="",
                pdf_path=validated_pdf,
            )
            _set_source_metadata(lecture, "mcp", source_agent)
            db.add(lecture)
            db.flush()
            lecture_id = lecture.id

        meta = {
            "version": 1,
            "lecture_id": lecture_id,
            "mode": mode,
            "source_agent": (source_agent or "mcp").strip() or "mcp",
            "total_units": resolved_total_units,
            "units": {},
            "last_validation": {},
            "updated_at": _utc_iso(),
        }
        _atomic_write_json(_draft_meta_path(lecture_id), meta)

        payload: dict[str, Any] = {
            "lecture_id": lecture_id,
            "title": effective_title,
            "status": "draft",
            "mode": mode,
            "total_units": resolved_total_units,
            "unit_budgets": unit_budgets,
            "terms": terms,
            "url": lecture_web_url(lecture_id),
        }
        if expected_h1:
            payload["expected_h1"] = expected_h1
        return payload

    @staticmethod
    def upsert_unit(
        db,
        lecture_id: int,
        unit_index: int,
        markdown: str | None = None,
        markdown_file_path: str | None = None,
        validate: bool = True,
        *,
        allow_local_file_paths: bool = True,
    ) -> dict[str, Any]:
        if unit_index < 1:
            raise CoursePublishError("INVALID_INPUT", "unit_index 必须是从 1 开始的正整数。")
        unit_md = _resolve_markdown_input(
            markdown,
            markdown_file_path,
            allow_local_file_paths=allow_local_file_paths,
        )

        report = validate_markdown_content(unit_md) if validate else None

        with _lecture_mutation_lock(lecture_id):
            db.rollback()
            lecture = _get_accessible_or_raise(db, lecture_id)
            if lecture.status != "draft":
                raise CoursePublishError(
                    "LECTURE_NOT_DRAFT",
                    f"课程 {lecture_id} 当前状态为 '{lecture.status}'，仅允许向 draft 草稿写入单元。",
                )
            spec = course_spec(lecture.prompt)
            lecture_title = lecture.title or "未命名课程"
            db.rollback()

            meta = _load_draft_meta(lecture_id)
            units: dict[str, str] = dict(meta.get("units", {}))
            unit_evaluation: dict[str, Any] | None = None
            if spec.units and 1 <= unit_index <= len(spec.units):
                previous = [units[str(i)] for i in range(1, unit_index) if str(i) in units]
                ev = evaluate_unit(unit_md, spec.units[unit_index - 1], unit_index - 1, previous, spec)
                unit_evaluation = {
                    "score": round(ev.score * 100, 1),
                    "ratio": ev.score,
                    "passed": ev.passed,
                    "breakdown": ev.breakdown,
                    "issues": ev.issues,
                }

            units[str(unit_index)] = unit_md
            assembled = _assemble_units(units)
            md_path = settings.MARKDOWN_DIR / f"{lecture_id}.md"

            with lecture_write_transaction(db):
                live = _get_accessible_or_raise(db, lecture_id)
                if live.status != "draft":
                    raise CoursePublishError(
                        "LECTURE_NOT_DRAFT",
                        f"课程 {lecture_id} 当前状态为 '{live.status}'，无法继续写入草稿单元。",
                    )
                MarkdownService.save_markdown(md_path, assembled)
                live.markdown_path = str(md_path)
                MarkdownService.save_sections(db, lecture_id, assembled)
                lecture_title = live.title or lecture_title

            meta["units"] = units
            meta.setdefault("last_validation", {})[str(unit_index)] = {
                "interactive_ok": report.ok if report else True,
                "score": unit_evaluation["ratio"] if unit_evaluation else None,
                "passed": unit_evaluation["passed"] if unit_evaluation else True,
                "issues": (unit_evaluation["issues"] if unit_evaluation else [])
                + ([e.message for e in report.errors] if report else []),
            }
            meta["updated_at"] = _utc_iso()
            _atomic_write_json(_draft_meta_path(lecture_id), meta)

            completed_units = len(units)
            total_units = meta.get("total_units")
        return {
            "lecture_id": lecture_id,
            "title": lecture_title,
            "unit_index": unit_index,
            "completed_units": completed_units,
            **_unit_coverage(units, total_units),
            "unit_evaluation": unit_evaluation,
            "interactive_validation": report.model_dump() if report else None,
            "ready_to_finalize": report.ok if report else False,
            "readiness_scope": "unit_static",
            "semantic_review": _review_status(),
            "char_count": character_count(assembled),
            "url": lecture_web_url(lecture_id),
        }

    @staticmethod
    def validate_markdown(
        db,
        markdown: str | None = None,
        markdown_file_path: str | None = None,
        lecture_id: int | None = None,
        *,
        allow_local_file_paths: bool = True,
    ) -> dict[str, Any]:
        spec = None
        if lecture_id is not None:
            lecture = _get_accessible_or_raise(db, lecture_id)
            spec = course_spec(lecture.prompt)
            if markdown is None and not (markdown_file_path and str(markdown_file_path).strip()):
                if lecture.status == "draft":
                    meta = _load_draft_meta(lecture_id)
                    return _draft_checks(_draft_text(lecture, meta), spec, meta)
                if lecture.markdown_path:
                    text = read_markdown(lecture)
                else:
                    text = ""
            else:
                text = _resolve_markdown_input(
                    markdown,
                    markdown_file_path,
                    allow_local_file_paths=allow_local_file_paths,
                )
        else:
            text = _resolve_markdown_input(
                markdown,
                markdown_file_path,
                allow_local_file_paths=allow_local_file_paths,
            )

        report = validate_markdown_content(text)
        result = report.model_dump()
        if spec is not None and spec.id != "custom":
            result["spec_issues"] = deterministic_issues(text, spec)
        return result

    @staticmethod
    def finalize_lecture(
        db,
        lecture_id: int,
        title: str | None = None,
        review_warning: str | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        with _lecture_mutation_lock(lecture_id):
            db.rollback()
            lecture = _get_accessible_or_raise(db, lecture_id)
            if lecture.status != "draft":
                raise CoursePublishError(
                    "LECTURE_NOT_DRAFT",
                    f"课程 {lecture_id} 当前状态为 '{lecture.status}'，仅 draft 草稿可执行定稿。",
                )
            spec = course_spec(lecture.prompt)
            meta = _load_draft_meta(lecture_id)
            assembled = _draft_text(lecture, meta)
            current_title = lecture.title or "未命名课程"
            db.rollback()

            if not assembled.strip():
                raise CoursePublishError("INVALID_INPUT", "草稿内容为空，请先通过 upsert_lecture_unit 写入至少一个单元。")

            checks = _draft_checks(assembled, spec, meta)
            # The MCP wrapper's ok describes the tool call, even on refusal.
            checks["static_ok"] = checks.pop("ok")
            checks["forced"] = bool(force and checks["would_block_without_force"])
            if checks["would_block_without_force"] and not force:
                return {
                    **checks,
                    "finalized": False,
                    "lecture_id": lecture_id,
                    "title": current_title,
                    "status": "draft",
                    "message": "未定稿，草稿已保留。请检查 errors 和 missing_units。",
                }

            md_path = settings.MARKDOWN_DIR / f"{lecture_id}.md"
            clean_title = title.strip()[:120] if isinstance(title, str) and title.strip() else None
            clean_warning = review_warning.strip() if isinstance(review_warning, str) and review_warning.strip() else None

            with lecture_write_transaction(db):
                live = _get_accessible_or_raise(db, lecture_id)
                if live.status != "draft":
                    raise CoursePublishError(
                        "LECTURE_NOT_DRAFT",
                        f"课程 {lecture_id} 当前状态为 '{live.status}'，无法完成定稿。",
                    )
                MarkdownService.save_markdown(md_path, assembled)
                live.markdown_path = str(md_path)
                MarkdownService.save_sections(db, lecture_id, assembled)
                if clean_title:
                    live.title = clean_title
                live.review_warning = clean_warning
                live.status = "completed"
                live.error = None
                final_title = live.title or current_title

            _draft_meta_path(lecture_id).unlink(missing_ok=True)
            return {
                **checks,
                "finalized": True,
                "lecture_id": lecture_id,
                "title": final_title,
                "status": "completed",
                "url": lecture_web_url(lecture_id),
            }

    @staticmethod
    def publish_lecture(
        db,
        title: str,
        markdown: str | None = None,
        markdown_file_path: str | None = None,
        topic_request: str = "",
        pdf_file_path: str | None = None,
        review_warning: str | None = None,
        force: bool = False,
        source_agent: str = "mcp",
        *,
        allow_local_file_paths: bool = True,
    ) -> dict[str, Any]:
        clean_title = (title or "").strip()[:120]
        if not clean_title:
            raise CoursePublishError("INVALID_INPUT", "课程标题 title 不能为空。")
        text = _resolve_markdown_input(
            markdown,
            markdown_file_path,
            allow_local_file_paths=allow_local_file_paths,
        )
        report = validate_markdown_content(text)
        if not report.ok and not force:
            return {
                "published": False,
                "errors": [issue.model_dump() for issue in report.errors],
                "warnings": [issue.model_dump() for issue in report.warnings],
                "stats": report.stats,
            }

        stored_pdf: str | None = None
        if pdf_file_path and str(pdf_file_path).strip():
            pdf_path_obj, _ = _import_pdf_file(
                pdf_file_path,
                allow_local_file_paths=allow_local_file_paths,
            )
            stored_pdf = str(pdf_path_obj)

        clean_warning = review_warning.strip() if isinstance(review_warning, str) and review_warning.strip() else None
        with lecture_write_transaction(db):
            lecture = Lecture(
                title=clean_title,
                prompt=(topic_request or clean_title).strip(),
                status="completed",
                error=None,
                review_warning=clean_warning,
                markdown_path="",
                pdf_path=stored_pdf,
            )
            _set_source_metadata(lecture, "mcp", source_agent)
            db.add(lecture)
            db.flush()
            lecture_id = lecture.id
            md_path = settings.MARKDOWN_DIR / f"{lecture_id}.md"
            MarkdownService.save_markdown(md_path, text)
            lecture.markdown_path = str(md_path)
            MarkdownService.save_sections(db, lecture_id, text)

        return {
            "published": True,
            "lecture_id": lecture_id,
            "title": clean_title,
            "status": "completed",
            "url": lecture_web_url(lecture_id),
            "pdf_storage_path": stored_pdf,
            "stats": report.stats,
            "warnings": [issue.model_dump() for issue in report.warnings],
        }

    @staticmethod
    def get_learning_feedback(db, lecture_id: int) -> dict[str, Any]:
        lecture = _get_accessible_or_raise(db, lecture_id)
        markdown = read_markdown(lecture) if lecture.markdown_path else ""
        sections = (
            db.query(LectureSection)
            .filter_by(lecture_id=lecture_id)
            .order_by(LectureSection.order)
            .all()
        )
        document = TeachingMarkdown(markdown)
        section_ids = document.section_ids(sections)
        start_lines = {sec_id: line for line, sec_id in section_ids.items()}
        bindings = ChatSections(lecture, sections)

        chats = (
            db.query(ChatHistory)
            .filter_by(lecture_id=lecture_id)
            .order_by(ChatHistory.id)
            .all()
        )
        practices = (
            db.query(Practice)
            .filter_by(lecture_id=lecture_id, status="submitted")
            .order_by(Practice.created_at.desc(), Practice.id.desc())
            .all()
        )
        practice_summaries: list[dict[str, Any]] = []
        weak_points: list[dict[str, Any]] = []
        for practice in practices:
            questions = (
                db.query(PracticeQuestion)
                .filter_by(practice_id=practice.id)
                .order_by(PracticeQuestion.id)
                .all()
            )
            low_questions = []
            for q in questions:
                item = {
                    "question_id": q.id,
                    "difficulty": q.difficulty,
                    "knowledge_point": q.knowledge_point or "",
                    "question": q.question,
                    "student_answer": q.student_answer or "",
                    "score": q.score,
                    "explanation": q.explanation or "",
                }
                if q.score is not None and q.score < 80:
                    low_questions.append(item)
                    weak_points.append({
                        "practice_id": practice.id,
                        **item,
                    })
            practice_summaries.append({
                "practice_id": practice.id,
                "total_score": practice.total_score,
                "passed": bool(practice.passed),
                "explanation": practice.explanation or "",
                "created_at": str(practice.created_at) if practice.created_at else "",
                "low_score_questions": low_questions,
            })

        return {
            "lecture_id": lecture_id,
            "title": lecture.title or "未命名课程",
            "status": lecture.status or "completed",
            "sections": [
                {
                    "id": s.id,
                    "title": s.title,
                    "level": s.level,
                    "order": s.order,
                    "start_line": start_lines.get(s.id),
                }
                for s in sections
            ],
            "chats": [_mcp_chat(c, bindings, start_lines, feedback=True) for c in chats],
            "practices": practice_summaries,
            "weak_points": weak_points,
        }

    @staticmethod
    def revise_lecture(
        db,
        lecture_id: int,
        markdown: str | None = None,
        markdown_file_path: str | None = None,
        section_id: int | None = None,
        title: str | None = None,
        review_warning: str | None = None,
        force: bool = False,
        *,
        allow_local_file_paths: bool = True,
    ) -> dict[str, Any]:
        replacement = _resolve_markdown_input(
            markdown,
            markdown_file_path,
            allow_local_file_paths=allow_local_file_paths,
        )

        with _lecture_mutation_lock(lecture_id):
            db.rollback()
            lecture = _get_accessible_or_raise(db, lecture_id)
            if lecture.status == "generating":
                raise CoursePublishError("LECTURE_BUSY", f"课程 {lecture_id} 正在生成中，暂不可修订。")
            if lecture.status == "draft":
                raise CoursePublishError(
                    "LECTURE_IS_DRAFT",
                    f"课程 {lecture_id} 仍为草稿，请使用 upsert_lecture_unit 修改单元，定稿后再使用修订或回滚。",
                )
            current_markdown = read_markdown(lecture) if lecture.markdown_path else ""

            if section_id is not None:
                sections = (
                    db.query(LectureSection)
                    .filter_by(lecture_id=lecture_id)
                    .order_by(LectureSection.order)
                    .all()
                )
                document = TeachingMarkdown(current_markdown)
                sec_ids = document.section_ids(sections)
                target_range: tuple[int, int] | None = None
                for index, heading in enumerate(document.headings):
                    if sec_ids.get(heading.start) == section_id:
                        end_idx = next(
                            (nxt.start - 1 for nxt in document.headings[index + 1:] if nxt.level <= heading.level),
                            len(document.lines),
                        )
                        target_range = (heading.start - 1, end_idx)
                        break
                if target_range is None:
                    raise CoursePublishError("SECTION_NOT_FOUND", f"课程 {lecture_id} 中未找到章节 {section_id}。")
                start_idx, end_idx = target_range
                updated_lines = list(document.lines)
                replacement_lines = replacement.strip("\n").split("\n")
                if (
                    end_idx < len(document.lines)
                    and (not replacement_lines or replacement_lines[-1] != "")
                ):
                    replacement_lines.append("")
                updated_lines[start_idx:end_idx] = replacement_lines
                new_markdown = "\n".join(updated_lines)
            else:
                new_markdown = replacement
            db.rollback()

            report = validate_markdown_content(new_markdown)
            if not report.ok and not force:
                return {
                    "revised": False,
                    "lecture_id": lecture_id,
                    "section_id": section_id,
                    "errors": [issue.model_dump() for issue in report.errors],
                    "warnings": [issue.model_dump() for issue in report.warnings],
                    "stats": report.stats,
                }

            backup = _backup_lecture_markdown(lecture_id, current_markdown)
            md_path = settings.MARKDOWN_DIR / f"{lecture_id}.md"
            clean_title = title.strip()[:120] if isinstance(title, str) and title.strip() else None

            with lecture_write_transaction(db):
                live = _get_accessible_or_raise(db, lecture_id)
                if live.status == "generating":
                    raise CoursePublishError("LECTURE_BUSY", f"课程 {lecture_id} 正在生成中，暂不可修订。")
                if live.status == "draft":
                    raise CoursePublishError(
                        "LECTURE_IS_DRAFT",
                        f"课程 {lecture_id} 仍为草稿，请使用 upsert_lecture_unit 修改单元，定稿后再使用修订或回滚。",
                    )
                MarkdownService.save_markdown(md_path, new_markdown)
                live.markdown_path = str(md_path)
                MarkdownService.save_sections(db, lecture_id, new_markdown)
                if clean_title:
                    live.title = clean_title
                if review_warning is not None:
                    live.review_warning = review_warning.strip() or None
                live.lifecycle_revision = (live.lifecycle_revision or 0) + 1
                final_title = live.title or "未命名课程"
                new_revision = live.lifecycle_revision

            return {
                "revised": True,
                "lecture_id": lecture_id,
                "title": final_title,
                "section_id": section_id,
                "backup_filename": backup.name,
                "lifecycle_revision": new_revision,
                "url": lecture_web_url(lecture_id),
                "stats": report.stats,
                "warnings": [issue.model_dump() for issue in report.warnings],
            }

    @staticmethod
    def rollback_lecture_revision(
        db,
        lecture_id: int,
        revision_filename: str | None = None,
    ) -> dict[str, Any]:
        with _lecture_mutation_lock(lecture_id):
            db.rollback()
            lecture = _get_accessible_or_raise(db, lecture_id)
            if lecture.status == "generating":
                raise CoursePublishError("LECTURE_BUSY", f"课程 {lecture_id} 正在生成中，暂不可回滚。")
            if lecture.status == "draft":
                raise CoursePublishError(
                    "LECTURE_IS_DRAFT",
                    f"课程 {lecture_id} 仍为草稿，请使用 upsert_lecture_unit 修改单元，定稿后再使用修订或回滚。",
                )
            db.rollback()

            rev_dir = _revisions_dir()
            if revision_filename and revision_filename.strip():
                safe_name = Path(revision_filename.strip()).name
                if safe_name != revision_filename.strip() or not safe_name.startswith(f"{lecture_id}_") or not safe_name.endswith(".md"):
                    raise CoursePublishError("INVALID_INPUT", "revision_filename 格式非法。")
                target = rev_dir / safe_name
                if not target.is_file():
                    raise CoursePublishError("REVISION_NOT_FOUND", f"未找到指定修订备份：{safe_name}")
            else:
                candidates = sorted(rev_dir.glob(f"{lecture_id}_*.md")) if rev_dir.is_dir() else []
                if not candidates:
                    raise CoursePublishError("REVISION_NOT_FOUND", f"课程 {lecture_id} 尚无修订备份可回滚。")
                target = candidates[-1]

            restored_md = target.read_text(encoding="utf-8")
            md_path = settings.MARKDOWN_DIR / f"{lecture_id}.md"

            with lecture_write_transaction(db):
                live = _get_accessible_or_raise(db, lecture_id)
                if live.status == "generating":
                    raise CoursePublishError("LECTURE_BUSY", f"课程 {lecture_id} 正在生成中，暂不可回滚。")
                if live.status == "draft":
                    raise CoursePublishError(
                        "LECTURE_IS_DRAFT",
                        f"课程 {lecture_id} 仍为草稿，请使用 upsert_lecture_unit 修改单元，定稿后再使用修订或回滚。",
                    )
                MarkdownService.save_markdown(md_path, restored_md)
                live.markdown_path = str(md_path)
                MarkdownService.save_sections(db, lecture_id, restored_md)
                live.lifecycle_revision = (live.lifecycle_revision or 0) + 1
                final_title = live.title or "未命名课程"
                new_revision = live.lifecycle_revision

            return {
                "rolled_back": True,
                "lecture_id": lecture_id,
                "title": final_title,
                "restored_from": target.name,
                "lifecycle_revision": new_revision,
                "url": lecture_web_url(lecture_id),
            }

    @staticmethod
    def update_student_profile_from_evidence(
        db,
        profile_data: dict[str, Any],
        evidence_summary: str,
    ) -> dict[str, Any]:
        summary = (evidence_summary or "").strip()
        if not summary:
            raise CoursePublishError(
                "INVALID_INPUT",
                "更新学习画像必须提供 evidence_summary（基于实际问答或练习表现的证据说明；仅生成课程不构成掌握证据）。",
            )
        try:
            validated = LearningProfile.model_validate(profile_data)
        except ValidationError as exc:
            raise CoursePublishError("INVALID_INPUT", f"学习画像字段校验失败：{exc}") from exc

        with lecture_write_transaction(db):
            profile = db.query(StudentProfile).populate_existing().first()
            if profile is None:
                profile = StudentProfile()
                db.add(profile)
            for field, value in validated.model_dump().items():
                setattr(
                    profile,
                    field,
                    json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value,
                )

        return {
            "updated": True,
            "evidence_summary": summary,
            "profile": validated.model_dump(),
        }
