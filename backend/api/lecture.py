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
async def start_lecture(

    prompt: str = Form(...),

    api_key: str = Form(...),

    model: str = Form(...),

    local: bool = Form(...),

    pdf: UploadFile | None = File(None),

    db: Session = Depends(get_db)

):
    print("==========")

    print(prompt)
    print(api_key)
    print(model)
    print(local)

    print("==========")

    return await LectureService.generate(

        db=db,

        prompt=prompt,

        pdf_file=pdf,

        api_key=api_key,

        model=model,

        use_local_model=local

    )