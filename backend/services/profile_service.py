import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from backend.core.model_manager import ModelManager
from backend.core.structured_output import parse_output
from backend.runtime.agent_manager import AgentManager
from backend.database.db import SessionLocal
from backend.database.models import StudentProfile, Profile, ChatHistory, Practice, PracticeQuestion
from backend.models.ai_models import LearningProfile
from backend.services.lecture_access import get_accessible_lecture, lecture_write_transaction
from fastapi import HTTPException

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="profile-update")
_lock = threading.Lock()
_pending = threading.BoundedSemaphore(32)
_fields = list(LearningProfile.model_fields)


def user_preferences(db):
    manual = db.query(Profile).first()
    return {key: getattr(manual, key) for key in (
        "nickname", "major", "language", "difficulty", "learning_style", "strengths", "weaknesses")} if manual else {}


def correct_answer(question):
    # There is no separate correctness field. Partial credit or a passing
    # average alone cannot establish a correct answer. Accept an explicit
    # affirmative verdict on the first line, never a substring like 部分正确.
    if not (question.student_answer or "").strip() or (question.score or 0) <= 0:
        return False
    verdict = (question.explanation or "").strip().partition("\n")[0].strip().rstrip("。.")
    if verdict in ("部分正确", "错误", "未答"):
        return False
    return question.score == 100 or verdict == "正确"


def profile_values(profile, data, evidence):
    previous = ProfileService.data(profile)
    values = data.model_dump()
    practice = evidence["practice"]
    supported = {q["knowledge_point"] for q in practice if q["correct_answer"] and q["knowledge_point"]}
    # Older profiles may name the whole course topic. Keep that granularity
    # only when every submitted answer supports it and the model proposes it.
    if practice and all(q["correct_answer"] for q in practice):
        supported.add(evidence["lecture_title"])
    additions = [item for item in values["mastered"] if item in supported]
    values["mastered"] = list(dict.fromkeys(previous["mastered"] + additions))
    if not supported:
        for key in ("weak", "misconceptions"):
            values[key] = list(dict.fromkeys(previous[key] + values[key]))
    for key in ("learning_style", "preferred_examples", "difficulty", "teaching_speed"):
        if not values[key].strip():
            values[key] = previous[key]
    return values


class ProfileService:
    @staticmethod
    def data(profile):
        if not profile:
            return None
        data = {field: getattr(profile, field) or "" for field in _fields}
        for field in ("mastered", "weak", "misconceptions"):
            try:
                data[field] = json.loads(data[field]) if data[field] else []
            except ValueError:
                data[field] = []
        return data

    @staticmethod
    def update(db, lecture_id):
        with _lock:
            try:
                lecture = get_accessible_lecture(db, lecture_id)
            except HTTPException:
                db.rollback()
                return
            chats = db.query(ChatHistory).filter_by(lecture_id=lecture_id).all()
            practices = db.query(Practice).filter_by(lecture_id=lecture_id, status="submitted").all()
            questions = db.query(PracticeQuestion).filter(
                PracticeQuestion.practice_id.in_([p.id for p in practices])).all() if practices else []
            if not chats and not questions:
                return  # Merely generating a lecture is not evidence of mastery.
            profile = db.query(StudentProfile).first()
            evidence = {
                "old_profile": ProfileService.data(profile),
                "user_preferences": user_preferences(db),
                "lecture_title": lecture.title,
                "chats": [{"question": c.question, "assistant_explanation": c.answer} for c in chats],
                "practice": [{"question_id": q.id, "question": q.question, "knowledge_point": q.knowledge_point,
                              "answer_source": "student", "answer": q.student_answer,
                              "reference_answer": q.reference_answer, "score": q.score, "correct_answer": correct_answer(q),
                              "grading_explanation": q.explanation} for q in questions],
            }
            ModelManager.configure_saved(db)
            db.rollback()
            data = parse_output(AgentManager.profile().kickoff(inputs={
                "evidence": json.dumps(evidence, ensure_ascii=False)}), LearningProfile)
            with lecture_write_transaction(db):
                try:
                    get_accessible_lecture(db, lecture_id)
                except HTTPException:
                    return  # A deleted course cannot contribute late profile evidence.
                profile = db.query(StudentProfile).populate_existing().first()
                if profile is None:
                    profile = StudentProfile()
                    db.add(profile)
                for field, value in profile_values(profile, data, evidence).items():
                    setattr(profile, field, json.dumps(value, ensure_ascii=False)
                            if isinstance(value, list) else value)

    @staticmethod
    def schedule(lecture_id):
        if not _pending.acquire(blocking=False):
            logging.getLogger(__name__).warning("Learning profile update queue is full")
            return None
        def run():
            with SessionLocal() as db:
                try:
                    ProfileService.update(db, lecture_id)
                except Exception:
                    db.rollback()
                    logging.getLogger(__name__).warning("Learning profile update failed for lecture %s", lecture_id)
                finally:
                    _pending.release()
        try:
            return _executor.submit(run)
        except RuntimeError:
            _pending.release()
            logging.getLogger(__name__).warning("Learning profile executor unavailable")
            return None

    @staticmethod
    def get_context(db):
        return json.dumps({"user_preferences": user_preferences(db),
                           "evidence_based_profile": ProfileService.data(db.query(StudentProfile).first()),
                           "priority": "Use explicit user preferences over inferred preferences."}, ensure_ascii=False)
