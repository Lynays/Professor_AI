"""Durable lecture admission, execution, recovery and business-data delivery."""
import asyncio
import re
import threading
import uuid
from pathlib import Path

from fastapi import HTTPException

from backend.config import ModelProvider, resolve_model_provider, settings
from backend.runtime.agent_manager import AgentManager
from backend.runtime.task_store import TaskStore
from backend.core.model_manager import API_KEY_LABELS, ModelManager
from backend.core.progress_store import ProgressStore
from backend.database.db import SessionLocal
from backend.database.models import Lecture, GenerationTask, Practice
from backend.services.markdown_service import MarkdownService
from backend.services.interactive_validator import validate_markdown_content
from backend.services.content_service import pdf_url, read_markdown
from backend.services.profile_service import ProfileService
from backend.services.lecture_access import get_accessible_lecture, lecture_write_transaction
from backend.workflows.models import REVIEW_INCOMPLETE_WARNING, STEP_LABELS, LectureState
from backend.teaching_templates.registry import resolve_request, course_prompt
from backend.teaching_templates.models import TeachingSpec

_slots = threading.BoundedSemaphore(settings.MAX_GENERATION_CONCURRENCY)
_background = set()
_STRUCTURED_PROMPT = re.compile(
    r"^(?:role|student|teacher|professor|objective|objectives|requirements|context|角色|学生|教师|目标|要求|背景)\s*[:：]",
    re.IGNORECASE,
)
_EXPLICIT_TITLE = re.compile(r"^(?:course\s+title|title|课程标题|课程主题)\s*[:：]\s*(.+)$", re.IGNORECASE)


def _initial_lecture_title(spec, prompt):
    if spec.title and spec.title.strip():
        return spec.title.strip()[:120]
    request = (spec.raw_request or prompt or "").strip()
    lines = [line.strip() for line in request.splitlines() if line.strip()]
    for line in lines[:20]:
        match = _EXPLICIT_TITLE.match(line)
        if match and match.group(1).strip():
            return match.group(1).strip()[:120]
    if not lines:
        return "正在规划课程"
    if _STRUCTURED_PROMPT.match(lines[0]):
        return "自定义课程"
    title = re.sub(r"^(?:主题|课程主题)\s*[:：]\s*", "", lines[0], flags=re.IGNORECASE)
    return title[:120].strip() or "正在规划课程"


class LectureService:
    @staticmethod
    def _launch(task_id, acquired=False):
        async def execute():
            if not acquired:
                # Recovery backlog waits for a slot; new requests retain the existing 429 rule.
                while not _slots.acquire(blocking=False):
                    await asyncio.sleep(0.1)
            await asyncio.to_thread(LectureService._run_sync, task_id)
        task = asyncio.create_task(execute())
        _background.add(task)
        task.add_done_callback(_background.discard)

    @classmethod
    async def generate_stream(cls, prompt, pdf_file=None, api_key="", model="", use_local_model=False,
                              provider: ModelProvider | None = None):
        model = model.strip()
        if not prompt.strip() or not model:
            raise HTTPException(422, "学习需求和模型名称不能为空")
        provider = resolve_model_provider(provider, use_local_model)
        api_key = api_key.strip() if provider != "ollama" else ""
        if provider != "ollama" and not api_key:
            with SessionLocal() as db:
                api_key = ModelManager.saved_config(db).key_for(provider)
            if not api_key:
                raise HTTPException(422, f"请先在模型设置中填写 {API_KEY_LABELS[provider]}")
        teaching_spec = resolve_request(prompt)
        if not _slots.acquire(blocking=False):
            raise HTTPException(429, "课程生成任务已满，请稍后重试")
        pdf_path, journal, task_id = None, None, str(uuid.uuid4())
        try:
            pdf_name = None
            if pdf_file:
                pdf_name = Path(pdf_file.filename or "material.pdf").name
                if not pdf_name.lower().endswith(".pdf"):
                    raise HTTPException(422, "请上传有效 PDF 文件")
                settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
                pdf_path = settings.UPLOAD_DIR / f"{uuid.uuid4()}_{pdf_name}"
                with pdf_path.open("wb") as destination:
                    while chunk := await pdf_file.read(1024 * 1024):
                        destination.write(chunk)
                with pdf_path.open("rb") as source:
                    if source.read(5) != b"%PDF-":
                        raise HTTPException(422, "请上传有效 PDF 文件")
            journal = TaskStore.for_sessions(SessionLocal)
            with SessionLocal() as db:
                # Inputs and uploaded bytes are durable before the task ID is returned.
                payload = {"prompt": prompt, "pdf_path": str(pdf_path) if pdf_path else "",
                           "pdf_name": pdf_name, "model": model, "provider": provider,
                           "local": provider == "ollama",
                           "student_profile": ProfileService.get_context(db)}
                payload["teaching_spec"] = teaching_spec.model_dump()
                journal.create(task_id, payload, api_key)
                db.add(GenerationTask(id=task_id, status="queued"))
                db.commit()
            ProgressStore.create(task_id, journal=journal)
            cls._launch(task_id, acquired=True)
            return task_id
        except BaseException:
            if journal:
                journal.delete(task_id)
            if pdf_path:
                pdf_path.unlink(missing_ok=True)
            _slots.release()
            raise

    @staticmethod
    def _extract_pdf(path):
        if not path:
            return "未提供 PDF，请围绕学生需求设计课程，不要虚构教材。"
        import pymupdf
        try:
            with pymupdf.open(path) as document:
                if document.needs_pass:
                    raise ValueError("PDF requires a password")
                import json
                texts = []
                has_content = False
                for index, page in enumerate(document):
                    text = page.get_text(sort=True)
                    has_content |= bool(text.strip())
                    try:
                        tables = [table.extract() for table in page.find_tables().tables]
                    except Exception:
                        tables = []
                        text += "\n[Table extraction unavailable; do not invent source table rows.]"
                    if tables:
                        text += "\n[Source tables, verbatim cells]\n" + json.dumps(tables, ensure_ascii=False)
                        has_content |= any(cell and str(cell).strip() for table in tables for row in table for cell in row)
                    texts.append(f"[Page {index + 1}]\n{text}")
                content = "\n".join(texts)
                if not has_content:
                    raise ValueError("Missing PDF text")
                return content
        except Exception as exc:
            raise HTTPException(422, "PDF 无法解析、需要密码或没有可提取内容") from exc

    @staticmethod
    def _result(lecture, markdown, pdf_name, validation=None):
        # Recovery after the business commit must report the same saved text.
        if validation is None:
            validation = validate_markdown_content(markdown)
        data = {
            "success": True, "id": lecture.id, "title": lecture.title,
            "markdown": markdown, "markdown_path": lecture.markdown_path,
            "pdf_path": pdf_url(lecture), "pdf_name": pdf_name,
            "created_at": str(lecture.created_at),
        }
        if (validation.errors or validation.warnings
                or validation.stats["block_count"] or validation.stats["visual_count"]):
            data["interactive_validation"] = validation.model_dump()
        if lecture.review_warning:
            data["review_warning"] = lecture.review_warning
        return {"type": "result", "data": data}

    @classmethod
    def _run_sync(cls, task_id):
        db = SessionLocal()
        journal, lecture_id, md_path, completed = None, None, None, False
        terminal_recorded = False
        try:
            journal = TaskStore.for_sessions(SessionLocal)
            saved = journal.get(task_id)
            if saved is None:
                raise ValueError("Task journal missing")
            payload = saved["payload"]
            spec = TeachingSpec.model_validate(payload["teaching_spec"]) if "teaching_spec" in payload else TeachingSpec(raw_request=payload["prompt"])
            job = db.get(GenerationTask, task_id)
            if job is None:
                journal.delete(task_id)
                return
            lecture_id = job.lecture_id
            lecture = db.get(Lecture, lecture_id) if lecture_id else None
            if lecture and lecture.deleted_at is not None:
                ProgressStore.push(task_id, {"type":"error", "message":"课程已移入回收站或不可用"})
                terminal_recorded = True
                return
            if job.status == "completed" and lecture and lecture.status == "completed":
                # A crash between the business commit and SSE commit must preserve section IDs.
                ProgressStore.push(task_id, cls._result(lecture, read_markdown(lecture), payload["pdf_name"]))
                terminal_recorded = True
                return
            if job.status == "failed":
                ProgressStore.push(task_id, {"type": "error", "message": job.error or "课程生成失败，请重试"})
                terminal_recorded = True
                return
            state = LectureState.model_validate(saved["state"]) if saved["state"] else None
            if "pdf_content" not in payload:
                payload["pdf_content"] = cls._extract_pdf(payload["pdf_path"])
                journal.update_payload(task_id, payload)
            if lecture is None:
                lecture = Lecture(title=_initial_lecture_title(spec, payload["prompt"]), prompt=course_prompt(spec),
                                  status="generating", pdf_path=payload["pdf_path"] or None, markdown_path="")
                db.add(lecture)
                db.flush()
                lecture_id = job.lecture_id = lecture.id
            job.status, job.error = "running", None
            lecture.status, lecture.error = "generating", None
            db.commit()
            db.rollback()
            count = len(state.completed) if state else 0
            credential = journal.credential(task_id) if count < len(STEP_LABELS) else ""
            ModelManager.configure(credential, payload["model"], payload.get("local", False), payload.get("provider"))
            def on_task_complete(output):
                nonlocal count
                if count < len(STEP_LABELS):
                    ProgressStore.push(task_id, {"type": "step", "index": count,
                                                "total": len(STEP_LABELS), "label": STEP_LABELS[count]})
                count += 1
            ProgressStore.push(task_id, {"type": "init", "steps": STEP_LABELS})
            workflow = AgentManager.lecture(task_callback=on_task_complete)
            if hasattr(workflow, "restore"):
                workflow.restore(saved["state"], checkpoint=lambda snapshot: journal.checkpoint(task_id, snapshot, STEP_LABELS))
            result = workflow.kickoff(inputs={
                "user_request": spec.raw_request, "pdf_path": payload["pdf_path"],
                "pdf_content": payload["pdf_content"], "student_profile": payload["student_profile"],
                "teaching_spec": spec.model_dump()})
            markdown = str(result).strip()
            if not markdown:
                raise ValueError("Empty lecture")
            # Use whole-document lines for the reader. This also covers custom
            # courses, restored drafts and references spanning multiple units.
            validation = validate_markdown_content(markdown)
            workflow_state = getattr(workflow, "state", None)
            if workflow_state and workflow_state.teaching_spec:
                spec = workflow_state.teaching_spec
                if spec.adaptive and not spec.resolved:
                    raise ValueError("Unresolved teaching course")
            with lecture_write_transaction(db):
                lecture = get_accessible_lecture(db, lecture_id)
                job = db.query(GenerationTask).populate_existing().filter_by(id=task_id).one()
                md_path = settings.MARKDOWN_DIR / f"{lecture_id}.md"
                MarkdownService.save_markdown(md_path, markdown)
                lecture.markdown_path = str(md_path)
                if workflow_state and workflow_state.teaching_spec:
                    lecture.prompt = course_prompt(spec)
                if spec.title:
                    lecture.title = spec.title
                else:
                    topic = workflow_state.request.topic if workflow_state and workflow_state.request else ""
                    if topic.strip():
                        lecture.title = topic.strip()[:120]
                MarkdownService.save_sections(db, lecture_id, markdown)
                if spec.units:
                    review = getattr(workflow_state, "lecture_review", None)
                    if review is None or workflow_state.review_incomplete:
                        lecture.review_warning = REVIEW_INCOMPLETE_WARNING
                    elif not review.passed or not validation.ok:
                        lecture.review_warning = "讲义已生成，有待修订"
                    else:
                        lecture.review_warning = None
                else:
                    # No semantic audit or unit retries for custom writing. A
                    # heading is optional here, so don't promote that suggestion.
                    issue = next(iter(validation.errors), None) or next(
                        (w for w in validation.warnings if w.block_kind != "markdown"), None
                    )
                    if issue:
                        label = "格式有待修订" if issue.severity == "error" else "互动建议"
                        lecture.review_warning = f"{label}（第 {issue.line} 行）：{issue.message}"
                lecture.status, job.status = "completed", "completed"
            completed = True
            ProgressStore.push(task_id, cls._result(lecture, markdown, payload["pdf_name"], validation))
            terminal_recorded = True
            # Generating a lecture remains insufficient evidence of mastery.
        except Exception as exc:
            db.rollback()
            if md_path and not completed:
                md_path.unlink(missing_ok=True)
            message = exc.detail if isinstance(exc, HTTPException) else "课程生成失败，请检查模型配置并重试"
            job = db.get(GenerationTask, task_id)
            lecture = db.get(Lecture, lecture_id) if lecture_id else None
            if lecture and lecture.deleted_at is not None:
                ProgressStore.push(task_id, {"type":"error", "message":"课程已移入回收站或不可用"})
                terminal_recorded = True
                return
            # Do not turn a committed course into a failure if event publication failed.
            if job and job.status == "completed":
                return
            if job:
                job.status, job.error = "failed", message
            if lecture:
                lecture.status, lecture.error = "failed", message
            elif journal:
                saved = journal.get(task_id)
                if saved and saved["payload"]["pdf_path"]:
                    Path(saved["payload"]["pdf_path"]).unlink(missing_ok=True)
            db.commit()
            ProgressStore.push(task_id, {"type": "error", "message": message})
            terminal_recorded = True
        finally:
            # Interrupted execution/publication leaves an unfinished journal for recovery.
            try:
                if terminal_recorded:
                    ProgressStore.push_done(task_id)
            finally:
                ModelManager.reset()
                db.close()
                _slots.release()

    @classmethod
    async def recover(cls):
        journal = TaskStore.for_sessions(SessionLocal)
        resumable = []
        with SessionLocal() as db:
            tasks = db.query(GenerationTask).filter(GenerationTask.status.in_(["queued", "running"])).all()
            for job in tasks:
                saved = journal.get(job.id)
                lecture = db.get(Lecture, job.lecture_id) if job.lecture_id else None
                if lecture and lecture.deleted_at is not None:
                    job.status, job.error = 'failed', '课程已移入回收站或不可用'
                elif saved and not saved["done"]:
                    # Validation and credential loading happen inside the isolated worker.
                    resumable.append(job.id)
                else:
                    job.status, job.error = "failed", "服务重启，任务已中断"
                    if lecture:
                        lecture.status, lecture.error = "failed", job.error
            # Legacy orphan courses have no task/checkpoint to recover.
            active_lectures = {job.lecture_id for job in tasks if job.id in resumable}
            for lecture in db.query(Lecture).filter(Lecture.status == "generating", Lecture.deleted_at.is_(None)):
                if lecture.id not in active_lectures:
                    lecture.status, lecture.error = "failed", "服务重启，任务已中断"
            db.query(Practice).filter(Practice.status == "grading", Practice.lecture_id.in_(
                db.query(Lecture.id).filter(Lecture.deleted_at.is_(None)))).update({"status": "generated"}, synchronize_session=False)
            db.commit()
            # Reconcile a completed DB transaction whose terminal event was interrupted.
            for task_id in journal.unfinished_ids():
                if task_id in resumable:
                    continue
                job = db.get(GenerationTask, task_id)
                lecture = db.get(Lecture, job.lecture_id) if job and job.lecture_id else None
                if job is None:
                    journal.delete(task_id)
                elif lecture and lecture.deleted_at is not None:
                    ProgressStore.create(task_id, journal=journal)
                    ProgressStore.push(task_id, {"type":"error", "message":"课程已移入回收站或不可用"})
                    ProgressStore.push_done(task_id)
                elif job.status in ("completed", "failed"):
                    resumable.append(task_id)
        for task_id in resumable:
            ProgressStore.create(task_id, journal=journal)
            cls._launch(task_id)

    @staticmethod
    async def drain():
        # Graceful shutdown waits for admitted work. Forced exit relies on checkpoints.
        if _background:
            await asyncio.gather(*list(_background), return_exceptions=True)
