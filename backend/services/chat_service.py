import json
from fastapi import HTTPException
from backend.database.models import Lecture, LectureSection, ChatHistory
from backend.runtime.agent_manager import AgentManager
from backend.core.model_manager import ModelManager
from backend.services.content_service import read_markdown
from backend.teaching_templates.registry import course_spec
from backend.services.lecture_access import get_accessible_lecture, lecture_write_transaction


class ChatService:
    @staticmethod
    def ask(db, lecture_id, section_id, question):
        lecture = get_accessible_lecture(db, lecture_id)
        content = read_markdown(lecture)
        title = "全课问答"
        if section_id is not None:
            section = db.query(LectureSection).filter_by(
                lecture_id=lecture_id, id=section_id).first()
            if not section:
                raise HTTPException(404, "章节不存在")
            # Include descendants until the next heading at the same/higher level.
            sections = db.query(LectureSection).filter_by(lecture_id=lecture_id).order_by(LectureSection.order).all()
            selected = []
            for item in sections:
                if item.order < section.order:
                    continue
                if item.order > section.order and item.level <= section.level:
                    break
                selected.append(f"{'#' * item.level} {item.title}\n{item.content}")
            content, title = "\n".join(selected), section.title
        history = db.query(ChatHistory).filter_by(lecture_id=lecture_id).order_by(ChatHistory.id.desc()).limit(10).all()
        ModelManager.configure_saved(db)
        inputs = {
            "lecture_content": content, "section_title": title, "question": question,
            "chat_history": json.dumps([{"question": h.question, "answer": h.answer}
                                        for h in reversed(history)], ensure_ascii=False),
            "teaching_spec": course_spec(lecture.prompt).model_dump()}
        db.rollback()
        result = AgentManager.qa().kickoff(inputs=inputs)
        answer = str(result).strip()
        if not answer:
            raise HTTPException(502, "AI 未返回有效回复")
        with lecture_write_transaction(db):
            get_accessible_lecture(db, lecture_id)
            db.add(ChatHistory(lecture_id=lecture_id, section=title,
                               question=question, answer=answer))
        return answer
