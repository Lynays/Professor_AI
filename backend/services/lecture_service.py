import os
import uuid
from pathlib import Path
import asyncio
from sqlalchemy.orm import Session

from backend.crews.crew_manager import CrewManager
from backend.core.model_manager import ModelManager
from backend.database.models import Lecture
from backend.models.response_models import LectureResponse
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

            api_key: str = "",

            model: str = "",

            use_local_model: bool = False,
    ):

        cls.UPLOAD_DIR.mkdir(exist_ok=True)
        cls.MARKDOWN_DIR.mkdir(exist_ok=True)


        # -----------------------------
        # Save uploaded PDF
        # -----------------------------

        pdf_name = None
        pdf_path = None

        if pdf_file is not None:
            pdf_name = pdf_file.filename
            ...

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

            title=prompt[:40].strip(),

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

        ModelManager.configure(

            api_key=api_key,

            model=model,

            use_local_model=use_local_model

        )


        crew = CrewManager.lecture()

        from backend.services.profile_service import ProfileService

        profile_context = ProfileService.get_context(db)

        result = await asyncio.to_thread(
            crew.kickoff,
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

        return LectureResponse(
            success=True,
            message="Lecture generated.",
            id=lecture.id,
            title=lecture.title,
            markdown=markdown,
            markdown_path=lecture.markdown_path,
            pdf_path=lecture.pdf_path,
            pdf_name=pdf_name,
            created_at=str(lecture.created_at)
        )
