import os
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from backend.crews.crew_manager import CrewManager

from backend.database.models import Lecture
from backend.services.markdown_service import MarkdownService


class LectureService:

    UPLOAD_DIR = Path("uploads")
    MARKDOWN_DIR = Path("outputs")

    @classmethod
    async def generate(
        cls,
        db: Session,
        prompt: str,
        pdf_file=None,
    ):

        cls.UPLOAD_DIR.mkdir(exist_ok=True)
        cls.MARKDOWN_DIR.mkdir(exist_ok=True)

        pdf_path = None

        # -----------------------------
        # Save uploaded PDF
        # -----------------------------

        if pdf_file is not None:

            filename = (
                f"{uuid.uuid4()}_"
                f"{pdf_file.filename}"
            )

            pdf_path = cls.UPLOAD_DIR / filename

            with open(pdf_path, "wb") as f:

                f.write(await pdf_file.read())

            pdf_path = str(pdf_path)

        # -----------------------------
        # Create lecture record
        # -----------------------------

        lecture = Lecture(

            title="Untitled",

            prompt=prompt,

            pdf_path=pdf_path,

            markdown_path=""

        )

        db.add(lecture)

        db.commit()

        db.refresh(lecture)

        # -----------------------------
        # Execute Crew
        # -----------------------------

        crew = CrewManager.lecture()

        from backend.services.profile_service import ProfileService

        profile_context = ProfileService.get_context(db)

        result = crew.kickoff(
            inputs={
                "user_request": prompt,
                "pdf_path": pdf_path,
                "student_profile": profile_context
            }
        )

        markdown = str(result)

        # -----------------------------
        # Save markdown
        # -----------------------------

        md_path = cls.MARKDOWN_DIR / f"{lecture.id}.md"

        with open(

            md_path,

            "w",

            encoding="utf-8"

        ) as f:

            f.write(markdown)

        lecture.markdown_path = str(md_path)

        MarkdownService.save_markdown(

            md_path,

            markdown

        )

        MarkdownService.save_sections(

            db,

            lecture.id,

            markdown

        )

        ProfileService.update(
            db=db,
            lecture_id=lecture.id
        )

        db.commit()

        return {

            "lecture_id": lecture.id,

            "markdown": markdown

        }
