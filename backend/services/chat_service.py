from contextlib import nullcontext
from datetime import datetime
import json
from fastapi import HTTPException
from backend.config import settings
from backend.database.models import LectureSection, ChatHistory
from backend.models.visual_context import ELLIPSE, normalized_context
from backend.runtime.agent_manager import AgentManager
from backend.core.model_manager import ModelManager
from backend.services.content_service import read_markdown
from backend.services.chat_requests import ChatAttempt
from backend.services.visual_blocks import TeachingMarkdown, chat_detail
from backend.teaching_templates.registry import course_spec
from backend.services.lecture_access import get_accessible_lecture, lecture_write_transaction


def visual_rules(snapshot):
    """Choose guidance only after checking the cited block and computing its readings."""
    if not snapshot:
        return ""
    if snapshot["kind"] == "sandbox_state":
        return (
            "注明读数为“图界面上报”。只依据当前帧的 state.summary、params 和 metrics，"
            "结合讲义与算法核对，矛盾或缺失时说明局限。排序回放要核对当帧数组、位置、"
            "方向及交换前后状态，不能从历史、示例或其他帧推断本步已经交换。"
        )
    if snapshot["kind"] != "template" or snapshot["template"] != ELLIPSE:
        return ""
    operation = (
        "点击定位最大值，所选点恰为 x=2√2、y=√2，解释为什么此处取等。"
        if snapshot["at_exact_maximum"] else
        "手动滑块未达到精确最大值。先引用 metrics.area 的未按界面舍入值，"
        "说明它严格小于 16，即便三位小数显示 16.000 也只是近似，纠正相反前提。"
    )
    return (
        "先说明本次操作和“模板已复算”的读数。" + operation +
        "椭圆内接矩形的 x、y 为半宽、半高，x²/16+y²/4=1，A=4xy。"
        "解释上界时令 u=x/4、v=y/2，则 u²+v²=1，xy=8uv，A=32uv。"
        "由 (u−v)²≥0 得 2uv≤1，所以 A≤16，当且仅当 u=v 时取等。"
    )


def resolve_reference(db, lecture_id, section_id, context, document, section_ids):
    source = context.source
    if source.kind == "assistant":
        record = db.query(ChatHistory).filter_by(id=source.chat_id, lecture_id=lecture_id).first()
        blocks = TeachingMarkdown(record.answer).manifest(lecture_id, chat=record) if record else []
    else:
        blocks = document.manifest(lecture_id, section_ids=section_ids)
    for block in blocks:
        if block["source"] != source.model_dump() or block["section_id"] != section_id:
            continue
        if context.kind == "template" and block["template"] == context.template:
            return normalized_context(context)
        if context.kind == "sandbox_state" and block["kind"] == "visual":
            return normalized_context(context)
    raise HTTPException(409, "图解来源或章节已变更，请移除引用或刷新课程后重新选择")


def recent_turn(record):
    turn = {"question": TeachingMarkdown(record.question).for_prompt(),
            "answer": TeachingMarkdown(record.answer).for_prompt()}
    if record.visual_context:
        turn["visual_summary"] = "历史读数 · " + json.loads(record.visual_context)["summary"][:160]
    return turn


def current_document(db, lecture):
    document = TeachingMarkdown(read_markdown(lecture))
    sections = db.query(LectureSection).filter_by(lecture_id=lecture.id).order_by(LectureSection.order).all()
    return document, sections, document.section_ids(sections)


def section_history(history, lecture, sections, section_id, title):
    # SQLite may reuse an ID for a different heading when revise_lecture rebuilds
    # the outline. Never match an ID alone or include an unscoped question.
    named = history.filter(ChatHistory.section == title, ChatHistory.section_id.is_not(None))
    exact = named.filter_by(section_id=section_id)
    if not lecture.lifecycle_revision:
        return exact

    # Each MCP backup is the outline immediately BEFORE its UTC timestamp.
    # Cross a revision only while the title identifies one section on both
    # sides. Even the same ID + title can be misleading after duplicate moves.
    paths = (settings.MARKDOWN_DIR / "revisions").glob(f"{lecture.id}_*.md")
    try:
        revisions = sorted(((datetime.strptime(p.stem, f"{lecture.id}_%Y%m%dT%H%M%S%fZ"), p)
                            for p in paths), reverse=True)
    except (OSError, ValueError):
        return exact
    if not revisions:
        return exact
    latest = revisions[0][0]
    if sum(s.title == title for s in sections) != 1:
        return exact.filter(ChatHistory.created_at >= latest)

    scoped = named.filter((ChatHistory.section_id == section_id) | (ChatHistory.created_at < latest))
    for boundary, path in revisions:
        if not scoped.filter(ChatHistory.created_at < boundary).with_entities(ChatHistory.id).first():
            break
        try:
            old = TeachingMarkdown(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return scoped.filter(ChatHistory.created_at >= boundary)
        if sum(h.title == title for h in old.headings) != 1:
            return scoped.filter(ChatHistory.created_at >= boundary)
    return scoped


def prepare(db, lecture, section_id, question, visual_context):
    document, sections, section_ids = current_document(db, lecture)
    snapshot = (resolve_reference(db, lecture.id, section_id, visual_context, document, section_ids)
                if visual_context else None)
    content, title = document.text, "全课问答"
    if section_id is not None:
        section = next((item for item in sections if item.id == section_id), None)
        if not section:
            raise HTTPException(404, "章节不存在")
        scoped = document.scoped_content(section_id, section_ids)
        if scoped:
            content, title = scoped
        else:
            # Legacy clients may still explicitly select an unmapped stored section.
            selected = []
            for item in sections:
                if item.order < section.order:
                    continue
                if item.order > section.order and item.level <= section.level:
                    break
                selected.append(f"{'#' * item.level} {item.title}\n{item.content}")
            content, title = "\n".join(selected), section.title
    history = db.query(ChatHistory).filter_by(lecture_id=lecture.id)
    if section_id is not None:
        history = section_history(history, lecture, sections, section_id, title)
    history = history.order_by(ChatHistory.id.desc()).limit(10).all()
    inputs = {"lecture_content": content, "section_title": title, "question": question,
              "chat_history": json.dumps([recent_turn(h) for h in reversed(history)], ensure_ascii=False),
              "visual_context": json.dumps(snapshot, ensure_ascii=False),
              "visual_rules": visual_rules(snapshot),
              "teaching_spec": course_spec(lecture.prompt).model_dump()}
    return snapshot, inputs


class ChatService:
    @staticmethod
    def submit(db, lecture_id, section_id, question, visual_context=None, request_id=None):
        lecture = get_accessible_lecture(db, lecture_id)
        attempt = ChatAttempt(lecture_id, request_id, section_id, question, visual_context) if request_id else None
        if attempt:
            _, replay = attempt.check(db)
            if replay is not None:
                return replay, False
        snapshot, inputs = prepare(db, lecture, section_id, question, visual_context)
        if attempt:
            replay = attempt.acquire(db)
            if replay is not None:
                return replay, False
        try:
            with attempt.keep_alive(db.get_bind().engine) if attempt else nullcontext():
                ModelManager.configure_saved(db)
                db.rollback()
                result = AgentManager.qa().kickoff(inputs=inputs)
                answer = str(result).strip()
                if not answer:
                    raise HTTPException(502, "AI 未返回有效回复")
                with lecture_write_transaction(db):
                    current = get_accessible_lecture(db, lecture_id)
                    claim = attempt.owned_record(db) if attempt else None
                    if claim is not None and claim.chat_id is not None:
                        return chat_detail(db.get(ChatHistory, claim.chat_id)), False
                    if visual_context:
                        document, _, section_ids = current_document(db, current)
                        resolve_reference(db, lecture_id, section_id, visual_context, document, section_ids)
                    record = ChatHistory(lecture_id=lecture_id, section=inputs["section_title"], section_id=section_id,
                                         question=question, answer=answer,
                                         visual_context=json.dumps(snapshot, ensure_ascii=False) if snapshot else None)
                    db.add(record)
                    db.flush()
                    if claim is not None:
                        claim.chat_id, claim.owner, claim.lease_until = record.id, None, None
                    response = chat_detail(record)
                return response, True
        except Exception:
            if attempt:
                attempt.release(db)
            raise

    @staticmethod
    def ask(db, lecture_id, section_id, question, visual_context=None):
        response, _ = ChatService.submit(db, lecture_id, section_id, question, visual_context)
        return response
