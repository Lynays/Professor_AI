"""FastMCP server exposing ProfessorAI teaching specs, authoring workflow, and practice tools."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Literal
import weakref

from fastapi import HTTPException
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import ValidationError

from backend.core.interactive_guide import interactive_instructions
from backend.database import db as database
from backend.database.init_db import init_database
from backend.services.course_publish_service import CoursePublishError, CoursePublishService
from backend.services.practice_service import PracticeService
from backend.services.profile_service import ProfileService
from backend.skills.registry import NAMES as SKILL_NAMES, SkillRegistry
from backend.teaching_templates.registry import CATALOG, UNIVERSAL
from backend.mcp import launcher

logger = logging.getLogger(__name__)

_VISUAL_LIMITS_PATH = Path(__file__).resolve().parents[2] / "shared" / "visual-state-limits.json"
_INITIALIZED_ENGINES: weakref.WeakSet = weakref.WeakSet()


def _ensure_db_ready() -> None:
    engine = database.engine
    if engine not in _INITIALIZED_ENGINES:
        init_database(engine)
        _INITIALIZED_ENGINES.add(engine)


def _error_payload(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, CoursePublishError):
        return {"ok": False, "error_code": exc.code, "message": exc.message}
    if isinstance(exc, HTTPException):
        detail = exc.detail
        if isinstance(detail, dict):
            return {
                "ok": False,
                "error_code": detail.get("code", f"HTTP_{exc.status_code}"),
                "message": detail.get("message", str(detail)),
            }
        return {"ok": False, "error_code": f"HTTP_{exc.status_code}", "message": str(detail)}
    if isinstance(exc, ValidationError):
        return {"ok": False, "error_code": "VALIDATION_ERROR", "message": str(exc)}
    return {"ok": False, "error_code": "INTERNAL_ERROR", "message": str(exc)}


def create_mcp_server(
    *,
    in_process_hub=None,
    streamable_http_path: str = "/mcp",
    transport_security: TransportSecuritySettings | None = None,
    allow_local_file_paths: bool = True,
) -> FastMCP:
    server = FastMCP(
        name="professor-ai",
        instructions=(
            "ProfessorAI 教学与课程发布服务。支持读取学习者画像与教学规范、提取 PDF 教材与表格、"
            "按 6 单元渐进编写并实时呈现在网页端、静态校验双轨互动块（interactive-block / interactive-visual）、"
            "发布课后练习、批改作答以及依据学习反馈原地修订讲义。"
        ),
        streamable_http_path=streamable_http_path,
        transport_security=transport_security,
    )

    # ── MCP Resources (5 read-only resources) ────────────────────────────────

    @server.resource("professor://specs/universal-teaching", mime_type="application/json")
    def resource_universal_teaching() -> str:
        """通用自适应 MIT 课堂式教学规范 JSON。"""
        return UNIVERSAL.read_text(encoding="utf-8")

    @server.resource("professor://specs/templates", mime_type="application/json")
    def resource_templates() -> str:
        """内置教学模板列表 JSON。"""
        return CATALOG.read_text(encoding="utf-8")

    @server.resource("professor://specs/interactive-blocks", mime_type="text/markdown")
    def resource_interactive_blocks() -> str:
        """双轨可互动内容规范（interactive-block & interactive-visual）与状态上报限额。"""
        limits = _VISUAL_LIMITS_PATH.read_text(encoding="utf-8")
        return (
            interactive_instructions("write-lecture").strip()
            + "\n\n### ProfessorViz.reportState 限额（shared/visual-state-limits.json）\n"
            + f"```json\n{limits.strip()}\n```\n"
        )

    @server.resource("professor://specs/skills/{skill_name}", mime_type="text/markdown")
    def resource_skill(skill_name: str) -> str:
        """按白名单读取 ProfessorAI 教学 Skill 指导文档与关联 Prompt 资源。"""
        if skill_name not in SKILL_NAMES:
            allowed = ", ".join(sorted(SKILL_NAMES))
            raise ValueError(f"Unknown teaching skill '{skill_name}'. Allowed: {allowed}")
        skill = SkillRegistry.load(skill_name)
        sections = [
            f"# Skill: {skill.name}",
            f"- description: {skill.description}",
            f"- agent: {skill.agent}",
            f"- role: {skill.role}",
            "",
            skill.instructions,
        ]
        if skill.resources:
            sections.append("\n---\n## Attached Prompt Resources\n")
            for idx, res in enumerate(skill.resources, start=1):
                sections.append(f"### Resource {idx}\n{res}")
        return "\n".join(sections)

    @server.resource("professor://profile/current", mime_type="application/json")
    def resource_current_profile() -> str:
        """当前学生的显式偏好与基于学习证据的画像 JSON。"""
        _ensure_db_ready()
        with database.SessionLocal() as db:
            return ProfileService.get_context(db)

    # ── MCP Tools (Phase 1 Core + Phase 2 Practice & Revision) ───────────────

    @server.tool()
    def get_student_context() -> dict[str, Any]:
        """读取当前学生偏好、证据学习画像及最近 10 节活跃课程，便于因材施教。"""
        try:
            _ensure_db_ready()
            with database.SessionLocal() as db:
                return {"ok": True, **CoursePublishService.get_student_context(db)}
        except Exception as exc:
            return _error_payload(exc)

    @server.tool()
    def get_teaching_specs(include_templates: bool = False) -> dict[str, Any]:
        """直接返回通用教学规范、双轨互动块协议与上报限额（兼容不主动读取 Resource 的客户端）。"""
        payload: dict[str, Any] = {
            "ok": True,
            "universal_teaching": json.loads(UNIVERSAL.read_text(encoding="utf-8")),
            "interactive_guide": interactive_instructions("write-lecture").strip(),
            "visual_state_limits": json.loads(_VISUAL_LIMITS_PATH.read_text(encoding="utf-8")),
            "available_skills": sorted(SKILL_NAMES),
        }
        if include_templates:
            payload["templates"] = json.loads(CATALOG.read_text(encoding="utf-8"))
        return payload

    @server.tool()
    def import_and_read_pdf(
        file_path: str,
        page_start: int = 1,
        page_end: int = 20,
        max_chars: int = 40000,
    ) -> dict[str, Any]:
        """校验并导入本地 PDF 到 uploads/，分页提取排序正文与原表格 JSON。"""
        try:
            return {
                "ok": True,
                **CoursePublishService.import_and_read_pdf(
                    file_path=file_path,
                    page_start=page_start,
                    page_end=page_end,
                    max_chars=max_chars,
                    allow_local_file_paths=allow_local_file_paths,
                ),
            }
        except Exception as exc:
            return _error_payload(exc)

    @server.tool()
    def list_lectures(
        view: Literal["active", "archived", "trash"] = "active",
        limit: int = 20,
    ) -> dict[str, Any]:
        """列出课程库（活跃 / 已归档 / 回收站），返回课程 ID、标题、状态、来源与网页直达链接。"""
        try:
            _ensure_db_ready()
            with database.SessionLocal() as db:
                return {"ok": True, **CoursePublishService.list_lectures(db, view=view, limit=limit)}
        except Exception as exc:
            return _error_payload(exc)

    @server.tool()
    def get_lecture(lecture_id: int, include_markdown: bool = True) -> dict[str, Any]:
        """获取单节课程详情、章节目录、互动块清单、聊天记录及 PDF 路径。"""
        try:
            _ensure_db_ready()
            with database.SessionLocal() as db:
                return {
                    "ok": True,
                    **CoursePublishService.get_lecture(db, lecture_id=lecture_id, include_markdown=include_markdown),
                }
        except Exception as exc:
            return _error_payload(exc)

    @server.tool()
    async def create_lecture_draft(
        title: str,
        topic_request: str,
        mode: Literal["adaptive", "custom"] = "adaptive",
        pdf_storage_path: str | None = None,
        course_plan: dict[str, Any] | None = None,
        total_units: int | None = None,
        source_agent: str = "external-agent",
    ) -> dict[str, Any]:
        """创建 draft 草稿课程并触发三态智能窗口调度（空闲复用 / 忙碌退避后台 / 未开自动拉起后端+前端+浏览器）。"""
        try:
            _ensure_db_ready()
            with database.SessionLocal() as db:
                draft = CoursePublishService.create_draft(
                    db,
                    title=title,
                    topic_request=topic_request,
                    mode=mode,
                    pdf_storage_path=pdf_storage_path,
                    course_plan=course_plan,
                    total_units=total_units,
                    source_agent=source_agent,
                )
            dispatch = await launcher.ensure_services_and_dispatch(
                lecture_id=draft["lecture_id"],
                title=draft["title"],
                total_units=draft["total_units"],
                source_agent=source_agent,
                mode="draft",
                in_process_hub=in_process_hub,
            )
            return {
                "ok": True,
                **draft,
                "url": dispatch.get("url", draft["url"]),
                "dispatch_decision": dispatch["decision"],
                "dispatch": dispatch,
            }
        except Exception as exc:
            return _error_payload(exc)

    @server.tool()
    async def upsert_lecture_unit(
        lecture_id: int,
        unit_index: int,
        markdown: str | None = None,
        markdown_file_path: str | None = None,
        label: str | None = None,
        validate: bool = True,
    ) -> dict[str, Any]:
        """写入或覆盖第 unit_index 单元讲义，执行双轨互动块静态质检与模板打分，并实时通知网页无闪烁刷新。"""
        try:
            _ensure_db_ready()
            with database.SessionLocal() as db:
                result = CoursePublishService.upsert_unit(
                    db,
                    lecture_id=lecture_id,
                    unit_index=unit_index,
                    markdown=markdown,
                    markdown_file_path=markdown_file_path,
                    validate=validate,
                    allow_local_file_paths=allow_local_file_paths,
                )
            await launcher.notify_workspace(
                event="lecture_updated",
                lecture_id=lecture_id,
                title=result["title"],
                completed_units=result["completed_units"],
                total_units=result["total_units"],
                label=label or f"第 {unit_index} 单元已更新",
                in_process_hub=in_process_hub,
            )
            return {"ok": True, **result}
        except Exception as exc:
            return _error_payload(exc)

    @server.tool()
    def validate_lecture_markdown(
        markdown: str | None = None,
        markdown_file_path: str | None = None,
        lecture_id: int | None = None,
    ) -> dict[str, Any]:
        """纯只读静态质检：检查双轨互动块 JSON/沙箱规则、标题结构以及可选课程模板达标情况。"""
        try:
            _ensure_db_ready()
            with database.SessionLocal() as db:
                return CoursePublishService.validate_markdown(
                    db,
                    markdown=markdown,
                    markdown_file_path=markdown_file_path,
                    lecture_id=lecture_id,
                    allow_local_file_paths=allow_local_file_paths,
                )
        except Exception as exc:
            return _error_payload(exc)

    @server.tool()
    async def finalize_lecture(
        lecture_id: int,
        title: str | None = None,
        review_warning: str | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """对草稿课程执行全篇终检并定稿为 completed，释放窗口占用并解锁网页问答与课后练习。"""
        try:
            _ensure_db_ready()
            with database.SessionLocal() as db:
                result = CoursePublishService.finalize_lecture(
                    db,
                    lecture_id=lecture_id,
                    title=title,
                    review_warning=review_warning,
                    force=force,
                )
            if result.get("finalized"):
                await launcher.notify_workspace(
                    event="lecture_completed",
                    lecture_id=lecture_id,
                    title=result["title"],
                    in_process_hub=in_process_hub,
                )
            return {"ok": True, **result}
        except Exception as exc:
            return _error_payload(exc)

    @server.tool()
    async def publish_lecture(
        title: str,
        markdown: str | None = None,
        markdown_file_path: str | None = None,
        topic_request: str = "",
        pdf_file_path: str | None = None,
        review_warning: str | None = None,
        force: bool = False,
        source_agent: str = "external-agent",
    ) -> dict[str, Any]:
        """中短课一站式发布：静态质检后直接入库为 completed，并按三态窗口调度呈现在网页端。"""
        try:
            _ensure_db_ready()
            with database.SessionLocal() as db:
                result = CoursePublishService.publish_lecture(
                    db,
                    title=title,
                    markdown=markdown,
                    markdown_file_path=markdown_file_path,
                    topic_request=topic_request,
                    pdf_file_path=pdf_file_path,
                    review_warning=review_warning,
                    force=force,
                    source_agent=source_agent,
                    allow_local_file_paths=allow_local_file_paths,
                )
            if not result.get("published"):
                return {"ok": False, **result}
            dispatch = await launcher.ensure_services_and_dispatch(
                lecture_id=result["lecture_id"],
                title=result["title"],
                total_units=None,
                source_agent=source_agent,
                mode="published",
                in_process_hub=in_process_hub,
            )
            return {
                "ok": True,
                **result,
                "url": dispatch.get("url", result["url"]),
                "dispatch_decision": dispatch["decision"],
                "dispatch": dispatch,
            }
        except Exception as exc:
            return _error_payload(exc)

    # ── Phase 2 Module A Tools: Keyless Practice & Grading ───────────────────

    @server.tool()
    async def save_practice_set(
        lecture_id: int,
        questions: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """为指定课程预生成 7 道课后练习（严格 3 easy / 2 medium / 2 hard）并推送通知到网页。"""
        try:
            _ensure_db_ready()
            with database.SessionLocal() as db:
                result = PracticeService.save_external_practice(db, lecture_id, questions)
            await launcher.notify_workspace(
                event="practice_ready",
                lecture_id=lecture_id,
                practice_id=result["practice_id"],
                in_process_hub=in_process_hub,
            )
            return {"ok": True, **result}
        except Exception as exc:
            return _error_payload(exc)

    @server.tool()
    def list_pending_practices(lecture_id: int | None = None) -> dict[str, Any]:
        """拉取全部待批改（status='pending_review'）的学生课后练习作答。"""
        try:
            _ensure_db_ready()
            with database.SessionLocal() as db:
                items = PracticeService.list_pending_practices(db, lecture_id=lecture_id)
            return {"ok": True, "items": items, "count": len(items)}
        except Exception as exc:
            return _error_payload(exc)

    @server.tool()
    async def submit_practice_grades(
        practice_id: int,
        questions: list[dict[str, Any]],
        explanation: str = "",
    ) -> dict[str, Any]:
        """将外部大脑的逐题批改得分与解析写回数据库，并推送 practice_graded 刷新网页成绩单。"""
        try:
            _ensure_db_ready()
            with database.SessionLocal() as db:
                result = PracticeService.apply_external_grades(
                    db,
                    practice_id,
                    {"questions": questions, "explanation": explanation},
                )
            await launcher.notify_workspace(
                event="practice_graded",
                lecture_id=result["lecture_id"],
                practice_id=practice_id,
                in_process_hub=in_process_hub,
            )
            return {"ok": True, **result}
        except Exception as exc:
            return _error_payload(exc)

    # ── Phase 2 Module B Tools: Feedback, Revision, Rollback, Profile ────────

    @server.tool()
    def get_lecture_learning_feedback(lecture_id: int) -> dict[str, Any]:
        """汇总学生在指定课程下的全部追问（含图解引用读数）与练习薄弱点，指导精准修订。"""
        try:
            _ensure_db_ready()
            with database.SessionLocal() as db:
                return {"ok": True, **CoursePublishService.get_learning_feedback(db, lecture_id)}
        except Exception as exc:
            return _error_payload(exc)

    @server.tool()
    async def revise_lecture(
        lecture_id: int,
        markdown: str | None = None,
        markdown_file_path: str | None = None,
        section_id: int | None = None,
        title: str | None = None,
        review_warning: str | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """原地修订讲义（支持全篇替换或按 section_id 精准替换单节），自动备份旧版并无闪烁刷新网页。"""
        try:
            _ensure_db_ready()
            with database.SessionLocal() as db:
                result = CoursePublishService.revise_lecture(
                    db,
                    lecture_id=lecture_id,
                    markdown=markdown,
                    markdown_file_path=markdown_file_path,
                    section_id=section_id,
                    title=title,
                    review_warning=review_warning,
                    force=force,
                    allow_local_file_paths=allow_local_file_paths,
                )
            if not result.get("revised"):
                return {"ok": False, **result}
            await launcher.notify_workspace(
                event="lecture_updated",
                lecture_id=lecture_id,
                title=result["title"],
                label="讲义已根据学习反馈修订更新",
                in_process_hub=in_process_hub,
            )
            return {"ok": True, **result}
        except Exception as exc:
            return _error_payload(exc)

    @server.tool()
    async def rollback_lecture_revision(
        lecture_id: int,
        revision_filename: str | None = None,
    ) -> dict[str, Any]:
        """一键恢复讲义修订前的备份快照，并实时刷新网页显示。"""
        try:
            _ensure_db_ready()
            with database.SessionLocal() as db:
                result = CoursePublishService.rollback_lecture_revision(
                    db,
                    lecture_id=lecture_id,
                    revision_filename=revision_filename,
                )
            await launcher.notify_workspace(
                event="lecture_updated",
                lecture_id=lecture_id,
                title=result["title"],
                label="讲义已回滚至历史备份版本",
                in_process_hub=in_process_hub,
            )
            return {"ok": True, **result}
        except Exception as exc:
            return _error_payload(exc)

    @server.tool()
    def update_student_learning_profile(
        mastered: list[str],
        weak: list[str],
        misconceptions: list[str],
        learning_style: str,
        preferred_examples: str,
        difficulty: str,
        teaching_speed: str,
        evidence_summary: str,
    ) -> dict[str, Any]:
        """基于真实问答或练习证据更新学生学习画像（严禁仅凭生成课程推定已掌握）。"""
        try:
            _ensure_db_ready()
            with database.SessionLocal() as db:
                result = CoursePublishService.update_student_profile_from_evidence(
                    db,
                    profile_data={
                        "mastered": mastered,
                        "weak": weak,
                        "misconceptions": misconceptions,
                        "learning_style": learning_style,
                        "preferred_examples": preferred_examples,
                        "difficulty": difficulty,
                        "teaching_speed": teaching_speed,
                    },
                    evidence_summary=evidence_summary,
                )
            return {"ok": True, **result}
        except Exception as exc:
            return _error_payload(exc)

    # ── MCP Prompt ───────────────────────────────────────────────────────────

    @server.prompt()
    def author_professor_course(
        topic: str,
        pdf_path: str = "",
        style: str = "adaptive",
    ) -> str:
        """标准 6 步教授式双轨互动课程编排工作流。"""
        pdf_step = (
            f"2. 调用 `import_and_read_pdf(file_path={pdf_path!r})` 分页通读本地教材正文与原始表格，以教材为主要依据，不虚构未提取表格。"
            if pdf_path.strip()
            else "2. 未提供 PDF 教材：围绕学生主题自主设计教学示例，并在文中明确标注自拟示例。"
        )
        return f"""请担任 ProfessorAI 的教授大脑，围绕主题「{topic}」（模式：{style}）严格按以下 6 步完成一门高质量交互式课程：

1. 先调用 `get_student_context` 和 `get_teaching_specs`，获取学生学习偏好、证据画像、MIT 课堂式教学规范与双轨互动块（`interactive-block` / `interactive-visual`）协议。
{pdf_step}
3. 调用 `create_lecture_draft(...)` 建立草稿并自动调度/拉起网页课堂窗口：若为 `adaptive` 模式，需先设计符合 6 单元结构、覆盖全部目标且术语唯一引入的 `course_plan` 并传入；若为 `custom` 模式，传 `mode="custom"`（可按需指定 `total_units`）。
4. 逐单元撰写 Markdown 讲义，每单元嵌入 1～3 个高价值 `interactive-block` 或完全自包含的 `interactive-visual`（带交互控件时务必调用 `window.ProfessorViz.reportState(...)`）。若讲义包含大量 KaTeX 公式或 `<script>`，可先写入临时 `.md` 文件再通过 `markdown_file_path` 调用 `upsert_lecture_unit`。若返回互动块 `error` 或模板分 `< 88%`，按报错行号原地重调同一 `unit_index` 修正（每单元最多修复 1 次）。
5. 全部单元完成后调用 `finalize_lecture(lecture_id=...)` 完成终检、定稿并解锁网页问答与练习；如适用，可顺手调用 `save_practice_set` 预生成 7 道课后练习（3 easy / 2 medium / 2 hard）。
6. 向用户输出课程摘要、核心交互实验亮点与网页直达链接。"""

    return server


mcp = create_mcp_server()
