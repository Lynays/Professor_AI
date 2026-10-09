import json
from fastapi import HTTPException
from backend.core.model_manager import ModelManager
from backend.core.structured_output import parse_output
from backend.runtime.agent_manager import AgentManager
from backend.database.models import Lecture, Practice, PracticeQuestion
from backend.models.ai_models import GeneratedPractice, Evaluation
from backend.services.content_service import read_markdown
from backend.teaching_templates.registry import course_spec


class PracticeService:
    @staticmethod
    def generate(db, lecture_id):
        lecture = db.get(Lecture, lecture_id)
        if not lecture:
            raise HTTPException(404, "课程不存在")
        markdown = read_markdown(lecture)
        ModelManager.configure_saved(db)
        output = parse_output(AgentManager.practice().kickoff(
            inputs={"lecture_markdown": markdown, "teaching_spec": course_spec(lecture.prompt).model_dump()}), GeneratedPractice)
        practice = Practice(lecture_id=lecture_id)
        db.add(practice)
        db.flush()
        questions = []
        for item in output.questions:
            question = PracticeQuestion(practice_id=practice.id, **item.model_dump())
            db.add(question)
            questions.append(question)
        db.commit()
        return {"success": True, "practice_id": practice.id,
                "questions": [{"id": q.id, "difficulty": q.difficulty,
                               "knowledge_point": q.knowledge_point, "question": q.question}
                              for q in questions]}

    @staticmethod
    def submit_answers(db, req):
        practice = db.get(Practice, req.practice_id)
        if not practice:
            raise HTTPException(404, "练习不存在")
        questions = db.query(PracticeQuestion).filter_by(practice_id=practice.id).order_by(PracticeQuestion.id).all()
        ids = [a.question_id for a in req.answers]
        if len(ids) != len(set(ids)) or set(ids) != {q.id for q in questions}:
            raise HTTPException(422, "请提交本次练习全部题目，不能重复或包含其他练习的题目")
        if practice.status == "submitted":
            return PracticeService.result(practice, questions)
        if practice.status == "grading":
            raise HTTPException(409, "本次练习正在评分")
        # Conditional claim prevents duplicate graders across simultaneous requests.
        claimed = db.query(Practice).filter_by(id=practice.id, status="generated").update({"status": "grading"})
        db.commit()
        if not claimed:
            raise HTTPException(409, "本次练习正在评分或已提交")
        try:
            answers = {a.question_id: a.answer for a in req.answers}
            evidence = [{"question_id": q.id, "question": q.question,
                         "reference_answer": q.reference_answer, "answer": answers[q.id]}
                        for q in questions]
            ModelManager.configure_saved(db)
            lecture = db.get(Lecture, practice.lecture_id)
            output = parse_output(AgentManager.evaluate().kickoff(inputs={
                "student_answers": json.dumps(evidence, ensure_ascii=False),
                "teaching_spec": course_spec(lecture.prompt).model_dump()}), Evaluation)
            grades = {g.question_id: g for g in output.questions}
            if len(grades) != len(output.questions) or set(grades) != set(ids):
                raise HTTPException(502, "AI 评分题目与本次练习不一致")
            for q in questions:
                q.student_answer = answers[q.id]
                q.score = grades[q.id].score if answers[q.id].strip() else 0
                q.explanation = grades[q.id].explanation
            practice.total_score = round(sum(q.score for q in questions) / len(questions), 2)
            practice.passed = practice.total_score >= 80
            practice.explanation = output.explanation
            practice.status = "submitted"
            db.commit()
        except Exception:
            db.rollback()
            db.query(Practice).filter_by(id=req.practice_id).update({"status": "generated"})
            db.commit()
            raise
        return PracticeService.result(practice, questions)

    @staticmethod
    def result(practice, questions):
        return {"success": True, "practice_id": practice.id,
                "score": practice.total_score, "passed": practice.passed,
                "explanation": practice.explanation or "",
                "questions": [{"question_id": q.id, "score": q.score,
                               "explanation": q.explanation or "",
                               "reference_answer": q.reference_answer or ""} for q in questions]}
