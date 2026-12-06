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
            previous_status = practice.status or "generated"
            claimed = db.query(Practice).filter(
                Practice.id == practice.id,
                Practice.status.in_(["generated", "pending_review"]),
            ).update({"status": "grading"}, synchronize_session=False)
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
                        {"status": previous_status}, synchronize_session=False)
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

    @staticmethod
    def get_lecture_practices(db, lecture_id: int):
        get_accessible_lecture(db, lecture_id)
        rows = (
            db.query(Practice)
            .filter_by(lecture_id=lecture_id)
            .order_by(Practice.id.desc())
            .limit(10)
            .all()
        )
        history = [
            {
                "practice_id": item.id,
                "status": item.status or "generated",
                "total_score": float(item.total_score or 0),
                "passed": bool(item.passed),
                "created_at": str(item.created_at) if item.created_at else "",
            }
            for item in rows
        ]
        latest = None
        if rows:
            current = rows[0]
            questions = (
                db.query(PracticeQuestion)
                .filter_by(practice_id=current.id)
                .order_by(PracticeQuestion.id)
                .all()
            )
            is_submitted = current.status == "submitted"
            latest = {
                "practice_id": current.id,
                "status": current.status or "generated",
                "total_score": float(current.total_score or 0),
                "passed": bool(current.passed),
                "explanation": current.explanation or "",
                "created_at": str(current.created_at) if current.created_at else "",
                "questions": [
                    {
                        "id": q.id,
                        "difficulty": q.difficulty,
                        "knowledge_point": q.knowledge_point or "",
                        "question": q.question,
                        "student_answer": q.student_answer,
                        "score": q.score if is_submitted else None,
                        "explanation": (q.explanation or "") if is_submitted else None,
                        "reference_answer": (q.reference_answer or "") if is_submitted else None,
                    }
                    for q in questions
                ],
            }
        return {"lecture_id": lecture_id, "latest": latest, "history": history}

    @staticmethod
    def save_answers(db, req):
        with lecture_write_transaction(db):
            practice = db.query(Practice).populate_existing().filter_by(id=req.practice_id).first()
            if not practice:
                raise HTTPException(404, "练习不存在")
            get_accessible_lecture(db, practice.lecture_id)
            questions = db.query(PracticeQuestion).filter_by(practice_id=practice.id).order_by(PracticeQuestion.id).all()
            ids = [a.question_id for a in req.answers]
            if len(ids) != len(set(ids)) or set(ids) != {q.id for q in questions}:
                raise HTTPException(422, "请提交本次练习全部题目，不能重复或包含其他练习的题目")
            if practice.status == "submitted":
                raise HTTPException(409, "本次练习已完成批改，无法覆盖作答")
            if practice.status == "grading":
                raise HTTPException(409, "本次练习正在评分")
            answers = {a.question_id: a.answer for a in req.answers}
            for q in questions:
                q.student_answer = answers[q.id]
            practice.status = "pending_review"
            return {"success": True, "practice_id": practice.id, "status": "pending_review"}

    @staticmethod
    def save_external_practice(db, lecture_id: int, questions_payload: list[dict]):
        output = GeneratedPractice.model_validate({"questions": questions_payload})
        with lecture_write_transaction(db):
            get_accessible_lecture(db, lecture_id)
            practice = Practice(lecture_id=lecture_id, status="generated")
            db.add(practice)
            db.flush()
            questions = []
            for item in output.questions:
                question = PracticeQuestion(practice_id=practice.id, **item.model_dump())
                db.add(question)
                questions.append(question)
            db.flush()
            return {
                "success": True,
                "lecture_id": lecture_id,
                "practice_id": practice.id,
                "status": "generated",
                "questions": [
                    {
                        "id": q.id,
                        "difficulty": q.difficulty,
                        "knowledge_point": q.knowledge_point or "",
                        "question": q.question,
                    }
                    for q in questions
                ],
            }

    @staticmethod
    def list_pending_practices(db, lecture_id: int | None = None):
        query = (
            db.query(Practice, Lecture)
            .join(Lecture, Lecture.id == Practice.lecture_id)
            .filter(Lecture.deleted_at.is_(None), Practice.status == "pending_review")
        )
        if lecture_id is not None:
            query = query.filter(Practice.lecture_id == lecture_id)
        rows = query.order_by(Practice.id.desc()).all()
        items = []
        for practice, lecture in rows:
            questions = (
                db.query(PracticeQuestion)
                .filter_by(practice_id=practice.id)
                .order_by(PracticeQuestion.id)
                .all()
            )
            items.append({
                "practice_id": practice.id,
                "lecture_id": lecture.id,
                "lecture_title": lecture.title or "未命名课程",
                "status": practice.status,
                "created_at": str(practice.created_at) if practice.created_at else "",
                "questions": [
                    {
                        "question_id": q.id,
                        "difficulty": q.difficulty,
                        "knowledge_point": q.knowledge_point or "",
                        "question": q.question,
                        "reference_answer": q.reference_answer or "",
                        "student_answer": q.student_answer or "",
                    }
                    for q in questions
                ],
            })
        return items

    @staticmethod
    def apply_external_grades(db, practice_id: int, evaluation_payload: dict):
        output = Evaluation.model_validate(evaluation_payload)
        grades = {g.question_id: g for g in output.questions}
        if len(grades) != len(output.questions):
            raise HTTPException(422, "评分结果存在重复 question_id")
        with lecture_write_transaction(db):
            practice = db.query(Practice).populate_existing().filter_by(id=practice_id).first()
            if not practice:
                raise HTTPException(404, "练习不存在")
            get_accessible_lecture(db, practice.lecture_id)
            if practice.status == "grading":
                raise HTTPException(409, "本次练习正在由网页评分，暂不可覆盖")
            if practice.status == "submitted":
                raise HTTPException(409, "本次练习已完成批改，无法重复提交")
            questions = (
                db.query(PracticeQuestion)
                .populate_existing()
                .filter_by(practice_id=practice.id)
                .order_by(PracticeQuestion.id)
                .all()
            )
            if practice.status == "generated" and all(q.student_answer is None for q in questions):
                raise HTTPException(409, "学生尚未保存作答，无法批改")
            expected_ids = {q.id for q in questions}
            if set(grades) != expected_ids:
                raise HTTPException(422, "评分题目编号与本次练习不一致")
            for q in questions:
                answer_text = (q.student_answer or "").strip()
                grade = grades[q.id]
                q.score = grade.score if answer_text else 0.0
                explanation = grade.explanation.strip()
                if grade.improvement and grade.improvement.strip():
                    explanation = f"{explanation}\n\n改进建议：{grade.improvement.strip()}"
                q.explanation = explanation
            practice.total_score = round(sum(q.score for q in questions) / len(questions), 2)
            practice.passed = practice.total_score >= 80
            practice.explanation = output.explanation
            practice.status = "submitted"
            result = PracticeService.result(practice, questions)
            result["lecture_id"] = practice.lecture_id
            return result
