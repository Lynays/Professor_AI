import json
from fastapi import HTTPException
from backend.core.model_manager import ModelManager
from backend.core.structured_output import parse_output
from backend.runtime.agent_manager import AgentManager
from backend.database.models import Lecture, Practice, PracticeQuestion
from backend.models.ai_models import GeneratedPractice, Evaluation
from backend.services.content_service import read_markdown
from backend.teaching_templates.registry import course_spec
from backend.services.lecture_access import get_accessible_lecture, lecture_write_transaction


class PracticeService:
    @staticmethod
    def generate(db, lecture_id):
        lecture = get_accessible_lecture(db, lecture_id)
        markdown = read_markdown(lecture)
        ModelManager.configure_saved(db)
        spec = course_spec(lecture.prompt).model_dump()
        db.rollback()
        output = parse_output(AgentManager.practice().kickoff(
            inputs={"lecture_markdown": markdown, "teaching_spec": spec}), GeneratedPractice)
        with lecture_write_transaction(db):
            get_accessible_lecture(db, lecture_id)
            practice = Practice(lecture_id=lecture_id)
            db.add(practice)
            db.flush()
            questions = []
            for item in output.questions:
                question = PracticeQuestion(practice_id=practice.id, **item.model_dump())
                db.add(question)
                questions.append(question)
            db.flush()
            result = {"success": True, "practice_id": practice.id,
                      "questions": [{"id": q.id, "difficulty": q.difficulty,
                                     "knowledge_point": q.knowledge_point, "question": q.question}
                                    for q in questions]}
        return result

    @staticmethod
    def submit_answers(db, req):
        with lecture_write_transaction(db):
            practice = db.query(Practice).populate_existing().filter_by(id=req.practice_id).first()
            if not practice:
                raise HTTPException(404, "练习不存在")
            lecture = get_accessible_lecture(db, practice.lecture_id)
            lecture_id = lecture.id
            questions = db.query(PracticeQuestion).filter_by(practice_id=practice.id).order_by(PracticeQuestion.id).all()
            ids = [a.question_id for a in req.answers]
            if len(ids) != len(set(ids)) or set(ids) != {q.id for q in questions}:
                raise HTTPException(422, "请提交本次练习全部题目，不能重复或包含其他练习的题目")
            if practice.status == "submitted":
                return PracticeService.result(practice, questions)
            if practice.status == "grading":
                raise HTTPException(409, "本次练习正在评分")
            claimed = db.query(Practice).filter_by(id=practice.id, status="generated").update({"status": "grading"}, synchronize_session=False)
            if not claimed:
                raise HTTPException(409, "本次练习正在评分或已提交")
            answers = {a.question_id: a.answer for a in req.answers}
            evidence = [{"question_id": q.id, "question": q.question,
                         "reference_answer": q.reference_answer, "answer": answers[q.id]} for q in questions]
            spec = course_spec(lecture.prompt).model_dump()
            ModelManager.configure_saved(db)
        try:
            output = parse_output(AgentManager.evaluate().kickoff(inputs={
                "student_answers": json.dumps(evidence, ensure_ascii=False),
                "teaching_spec": spec}), Evaluation)
            grades = {g.question_id: g for g in output.questions}
            if len(grades) != len(output.questions) or set(grades) != set(ids):
                raise HTTPException(502, "AI 评分题目与本次练习不一致")
            with lecture_write_transaction(db):
                get_accessible_lecture(db, lecture_id)
                practice = db.query(Practice).populate_existing().filter_by(id=req.practice_id).one()
                if practice.status != 'grading':
                    raise HTTPException(409, '本次评分状态已变化，请重新加载')
                questions = db.query(PracticeQuestion).populate_existing().filter_by(practice_id=practice.id).order_by(PracticeQuestion.id).all()
                for q in questions:
                    q.student_answer = answers[q.id]
                    q.score = grades[q.id].score if answers[q.id].strip() else 0
                    q.explanation = grades[q.id].explanation
                practice.total_score = round(sum(q.score for q in questions) / len(questions), 2)
                practice.passed = practice.total_score >= 80
                practice.explanation = output.explanation
                practice.status = "submitted"
                result = PracticeService.result(practice, questions)
        except Exception:
            db.rollback()
            with lecture_write_transaction(db):
                db.query(Practice).filter(Practice.id == req.practice_id, Practice.status == 'grading',
                    Practice.lecture_id.in_(db.query(Lecture.id).filter(Lecture.deleted_at.is_(None)))).update(
                        {"status": "generated"}, synchronize_session=False)
            raise
        return result

    @staticmethod
    def result(practice, questions):
        return {"success": True, "practice_id": practice.id,
                "score": practice.total_score, "passed": practice.passed,
                "explanation": practice.explanation or "",
                "questions": [{"question_id": q.id, "score": q.score,
                               "explanation": q.explanation or "",
                               "reference_answer": q.reference_answer or ""} for q in questions]}
