from backend.database.models import Lecture
from backend.crews.crew_manager import CrewManager
from backend.database.models import (
    Lecture,
    Practice,
    PracticeQuestion,
)
from backend.services.profile_service import ProfileService
class PracticeService:

    @staticmethod
    def generate(

        db,

        lecture_id

    ):

        lecture = db.query(

            Lecture

        ).filter(

            Lecture.id == lecture_id

        ).first()

        if lecture is None:

            raise ValueError("Lecture not found.")

        crew = CrewManager.practice()

        result = crew.kickoff(

            inputs={

                "lecture_markdown": lecture.markdown

            }

        )

        return result

    @staticmethod
    def submit_answers(

            db,

            req

    ):

        practice = db.query(

            Practice

        ).filter(

            Practice.id == req.practice_id

        ).first()

        if practice is None:
            raise ValueError("Practice not found.")

        # 保存学生答案

        for ans in req.answers:

            q = db.query(

                PracticeQuestion

            ).filter(

                PracticeQuestion.id == ans.question_id

            ).first()

            if q:
                q.student_answer = ans.answer

        db.commit()

        # 调Evaluator

        crew = CrewManager.practice()
        # 调 Evaluator
        crew = CrewManager.practice()

        result = crew.kickoff(
            inputs={
                "practice_id": practice.id
            }
        )

        # 这里假设 Evaluator 返回 JSON
        # {
        #     "overall_score": 85,
        #     "questions":[...]
        # }

        overall = result["overall_score"]

        practice.total_score = overall
        practice.passed = overall >= 80

        db.commit()

        if not practice.passed:
            return {

                "passed": False,

                "score": overall,

                "new_practice": PracticeService.generate(

                    db,

                    practice.lecture_id

                )

            }

        ProfileService.update(

            db=db,

            lecture_id=practice.lecture_id

        )
        return {

            "passed": True,

            "score": overall

        }