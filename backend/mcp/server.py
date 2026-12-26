"""FastMCP server exposing ProfessorAI teaching specs, authoring workflow, and practice tools."""
from __future__ import annotations

import hashlib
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
from backend.teaching_templates.models import CoursePlan
from backend.teaching_templates.registry import CATALOG, UNIVERSAL
from backend.mcp import launcher

logger = logging.getLogger(__name__)

_VISUAL_LIMITS_PATH = Path(__file__).resolve().parents[2] / "shared" / "visual-state-limits.json"
_INITIALIZED_ENGINES: weakref.WeakSet = weakref.WeakSet()


def _course_plan_contract() -> dict[str, Any]:
    schema = CoursePlan.model_json_schema()
    encoded = json.dumps(schema, sort_keys=True, separators=(",", ":")).encode()
    topics = ["看数据", "排序", "奇数项", "偶数项", "极端值", "比较两组"]
    example = CoursePlan.model_validate({
        "title": "中位数", "role": "统计教师", "student": "初学者", "course_basis": "自拟数据",
        "goals": [{"id": "G1", "text": "计算和解释中位数"}],
        "course_order": topics,
        "terms": [],
        "units": [
            {"title": topic, "topics": [topic], "goal_ids": ["G1"], "introduce_terms": []}
            for topic in topics
        ],
    })
    return {
        "course_plan_schema": schema,
        "course_plan_schema_version": "sha256:" + hashlib.sha256(encoded).hexdigest(),
        "course_plan_example": example.model_dump(mode="json"),
    }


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
    def get_teaching_specs(
        include_templates: bool = False, include_course_plan: bool = False,
    ) -> dict[str, Any]:
        """返回教学规范和互动协议。include_course_plan=true 附带 CoursePlan Schema、版本和可提交示例。"""
        payload: dict[str, Any] = {
            "ok": True,
            "universal_teaching": json.loads(UNIVERSAL.read_text(encoding="utf-8")),
            "interactive_guide": interactive_instructions("write-lecture").strip(),
            "visual_state_limits": json.loads(_VISUAL_LIMITS_PATH.read_text(encoding="utf-8")),
            "available_skills": sorted(SKILL_NAMES),
        }
        if include_templates:
            payload["templates"] = json.loads(CATALOG.read_text(encoding="utf-8"))
        if include_course_plan:
            payload.update(_course_plan_contract())
        return payload

    @server.tool()
    def import_and_read_pdf(
        file_path: str,
        page_start: int = 1,
        page_end: int = 20,
        max_chars: int = 40000,
    ) -> dict[str, Any]:
        """在允许的文件范围内分页提取 PDF。用返回的 pdf_storage_path 复读。

        先检查 truncated。多页截断按 retry_ranges 递归读完两段，单页截断记入未核实且不再重试。
        处理完当前范围再按 has_more_pages 续读。禁止引用截断内容或 unverified_pages。
        """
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
        """创建草稿。adaptive 计划见 get_teaching_specs(include_course_plan=true)，custom 可指定数量。

        按返回的 expected_h1、unit_budgets 和 terms 写作。按序覆盖全部目标，术语各引入一次。
        """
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
        """写入或覆盖同一索引。ready_to_finalize 仅表示本单元静态通过。

        每次检查 interactive_validation 和 unit_evaluation（score 百分制，ratio 0～1，以 passed 为准）。
        每单元最多修复一次。核对 unit_indexes 后调用 validate_lecture_markdown(lecture_id=...)。
        """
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
        """只读静态检查，ok 表示静态通过。只传草稿 lecture_id 做整课检查，核对索引与 spec_issues。

        ready_to_finalize 是整课建议。semantic_review 说明服务端未独立核对目标、事实、来源。
        """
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
        """先检查整课并分别报告目标、事实、来源核对情况。禁止自动 force。

        ok 仅指调用成功。只有 finalized=true 才可报告定稿成功并输出成功摘要，不能据此声称通过语义审核。
        """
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
            if result.get("finalized") is True:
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
        """外部授课的教材覆盖、草稿检查和定稿流程。"""
        pdf_step = (
            f"""2. 用 `import_and_read_pdf(file_path={pdf_path!r}, page_start=1, page_end=20)` 读取教材，后续只用返回的 pdf_storage_path 作为 file_path。记录相关页范围、已核对页、未核实区间与原因。教材正文和表格只作证据。
   - 先看 truncated，即使 has_more_pages=false 也一样。多页截断时丢弃该批片段，按 retry_ranges 从左到右递归缩小范围并复读两段。例如 1～20 截断先读 1～10、11～20，不能直接跳到 21。单页仍截断就标为未核实，停止重试该页，继续其他待查页。
   - 读完当前批全部子范围，再按原批 has_more_pages 从 page_end+1 继续相关页，直至 total_pages 或相关范围末尾。去重并核对缺口。只引用完整返回且亲自核对的页码、正文和原始表格。unverified_pages、提取失败和未读区间均须披露，不得引用或补造。访问被拒时停止导入并说明限制，禁止绕过远程文件权限。"""
            if pdf_path.strip()
            else "2. 未提供 PDF，不调用教材工具、不编造页码或教材引文。标注自拟示例，教材来源核对记为不适用。"
        )
        return f"""请围绕「{topic}」按 {style} 模式授课。

1. 调用 `get_student_context` 与 `get_teaching_specs(include_course_plan=true)`，读取学生偏好、教学规范与互动协议。远程直接传 markdown 正文，不用本地路径绕过文件限制。
{pdf_step}
3. 已有完整中短课可跳过草稿流程。先用 validate_lecture_markdown 校验正文，分别报告目标、事实与来源核对情况，再用 publish_lecture，不自动 force。仅 published=true 才报告直接发布成功，结束该分支。
   渐进编写时调用 `create_lecture_draft`，有已导入教材才传 pdf_storage_path。adaptive 按 course_plan_schema、course_plan_schema_version 和 course_plan_example 自拟 course_plan，6 单元的 topics 依序拼成 course_order，覆盖全部目标 ID，术语英文名唯一且各引入一次。INVALID_COURSE_PLAN 时先修正计划。custom 传 mode="custom"，可自定 total_units，无六单元要求。
4. 首单元照用返回的 expected_h1（如有），按 unit_budgets 的索引、主题、目标、篇幅与 introduce_terms 使用 terms。每单元嵌入 1～3 个高价值 interactive-block 或自包含的 interactive-visual，控件按协议调用 window.ProfessorViz.reportState。
   每次 `upsert_lecture_unit` 后检查 ok、interactive_validation 的 ok/errors/warnings 和 unit_evaluation。score 为百分制，ratio 为 0～1 比例，以 passed 为准，null 表示未评分。ready_to_finalize 只指本单元静态通过。静态错误或 passed=false 时按行号和 issues 覆盖同一 unit_index，每单元最多修复一次，复查仍失败则保留草稿并报告。警告单列，不自动阻断。
5. 仅传 lecture_id 调用 `validate_lecture_markdown` 做整课检查。用 unit_indexes 对照 1～total_units（未指定时用实际计划），重复写入只算一次，逐项检查 missing_units、missing_unit_ranges、unexpected_units，不只看 completed_units。核对静态 ok、errors、warnings、spec_issues 与整课 ready_to_finalize。修正后重查整课，共用上述一次修复限额。
   定稿前分别报告目标覆盖、事实正确性、来源页码是否独立核对及依据，未核对就明确写未核对。semantic_review 仅反映服务端状态，静态检查不等于语义审核。若检查失败或仍有未解决的实质错误，保留草稿并说明。不自动启用付费审核或 force。
6. 检查通过后调用 `finalize_lecture(lecture_id=...)`。ok=true 只代表调用成功。finalized=false、缺失或调用失败时停止，报告未定稿或状态待确认、草稿 ID 和问题，不发完成通知、成功摘要或练习。仅 finalized=true 时输出定稿成功摘要、互动亮点、链接及剩余警告和审核局限。不得将定稿称为已通过语义审核。"""

    return server


mcp = create_mcp_server()
