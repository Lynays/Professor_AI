from backend.crews.crew_manager import CrewManager
from backend.database.models import (
    StudentProfile,
    Lecture,
    ChatHistory,
    Practice,
    PracticeQuestion,
)
import json


class ProfileService:

    @staticmethod
    def update(
        db,
        lecture_id
    ):

        lecture = db.query(Lecture).get(lecture_id)

        chats = db.query(ChatHistory).filter(
            ChatHistory.lecture_id == lecture_id
        ).all()

        practice = db.query(Practice).filter(
            Practice.lecture_id == lecture_id
        ).first()

        questions = []

        if practice:

            questions = db.query(
                PracticeQuestion
            ).filter(
                PracticeQuestion.practice_id == practice.id
            ).all()

        profile = db.query(
            StudentProfile
        ).first()

        old_profile = ""

        if profile:

            old_profile = json.dumps({

                "mastered": profile.mastered,

                "weak": profile.weak,

                "misconceptions": profile.misconceptions,

                "learning_style": profile.learning_style,

                "preferred_examples": profile.preferred_examples,

                "difficulty": profile.difficulty,

                "teaching_speed": profile.teaching_speed

            }, ensure_ascii=False)

        if lecture and lecture.markdown_path:

            with open(
                    lecture.markdown_path,
                    "r",
                    encoding="utf-8"
            ) as f:
                lecture_markdown = f.read()

        else:

            lecture_markdown = ""

        crew = CrewManager.profile()

        result = crew.kickoff(

            inputs={

                "old_profile": old_profile,

                "lecture": lecture_markdown,

                "chat_history": str(chats),

                "practice": str(questions)

            }

        )

        data = json.loads(str(result))

        if profile is None:

            profile = StudentProfile()

            db.add(profile)

        profile.mastered = json.dumps(data["mastered"], ensure_ascii=False)

        profile.weak = json.dumps(data["weak"], ensure_ascii=False)

        profile.misconceptions = json.dumps(
            data["misconceptions"],
            ensure_ascii=False
        )

        profile.learning_style = data["learning_style"]

        profile.preferred_examples = data["preferred_examples"]

        profile.difficulty = data["difficulty"]

        profile.teaching_speed = data["teaching_speed"]

        db.commit()

        return profile

    @staticmethod
    def get_context(db):

        profile = db.query(StudentProfile).first()

        if profile is None:

            return ""

        return f"""
Student Profile

Mastered:
{profile.mastered}

Weak:
{profile.weak}

Misconceptions:
{profile.misconceptions}

Learning Style:
{profile.learning_style}

Preferred Examples:
{profile.preferred_examples}

Difficulty:
{profile.difficulty}

Teaching Speed:
{profile.teaching_speed}
"""