from sqlalchemy.orm import Session

from backend.database.models import LectureSection

from backend.crews.crew_manager import CrewManager


class ChatService:

    @staticmethod
    def ask(

        db: Session,

        lecture_id: int,

        section_id: str,

        question: str

    ):

        section = db.query(

            LectureSection

        ).filter(
            LectureSection.lecture_id == lecture_id,
            LectureSection.title == section_id

        ).first()

        if section is None:

            raise ValueError(

                "Section not found."

            )

        crew = CrewManager.qa()

        result = crew.kickoff(

            inputs={

                "lecture_content": section.content,

                "section_title": section.title,

                "question": question

            }

        )

        return str(result)