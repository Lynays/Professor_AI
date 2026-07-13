from fastapi import APIRouter
from fastapi import UploadFile
from fastapi import File
from fastapi import Form
from fastapi import Depends

from sqlalchemy.orm import Session

from backend.database.db import get_db

from backend.services.lecture_service import LectureService

router = APIRouter(tags=["Lecture"])


@router.post("/lecture")
async def create_lecture(

    prompt: str = Form(...),

    pdf: UploadFile | None = File(None),

    db: Session = Depends(get_db),

):

    return await LectureService.generate(

        db=db,

        prompt=prompt,

        pdf_file=pdf,

    )