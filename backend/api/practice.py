from fastapi import APIRouter
from fastapi import Depends

from sqlalchemy.orm import Session

from backend.database.db import get_db

from backend.models.request_models import PracticeSubmitRequest

from backend.services.practice_service import PracticeService

router = APIRouter(tags=["Practice"])


@router.post("/practice/generate")
def generate(
    lecture_id: int,
    db: Session = Depends(get_db)
):

    return PracticeService.generate(
        db,
        lecture_id
    )


@router.post("/practice/submit")
def submit(

    req: PracticeSubmitRequest,

    db: Session = Depends(get_db)

):

    return PracticeService.submit_answers(

        db,

        req

    )