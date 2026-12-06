from backend.models.response_models import (
    LecturePracticeStateResponse,
    PracticeGenerateResponse,
    PracticeSaveAnswersResponse,
    PracticeSubmitResponse,
)
from fastapi import APIRouter, Depends, BackgroundTasks, Path
from sqlalchemy.orm import Session
from backend.database.db import get_db
from backend.database.models import Practice
from backend.models.request_models import PracticeGenerateRequest, PracticeSubmitRequest
from backend.services.practice_service import PracticeService
from backend.services.profile_service import ProfileService

router = APIRouter(tags=["Practice"])


@router.get("/practice/lecture/{lecture_id}", response_model=LecturePracticeStateResponse)
def get_lecture_practice(lecture_id: int = Path(gt=0), db: Session = Depends(get_db)):
    return PracticeService.get_lecture_practices(db, lecture_id)


@router.post("/practice/generate", response_model=PracticeGenerateResponse)
def generate(req: PracticeGenerateRequest, db: Session = Depends(get_db)):
    return PracticeService.generate(db, req.lecture_id)


@router.post("/practice/save-answers", response_model=PracticeSaveAnswersResponse)
def save_answers(req: PracticeSubmitRequest, db: Session = Depends(get_db)):
    return PracticeService.save_answers(db, req)


@router.post("/practice/submit", response_model=PracticeSubmitResponse)
def submit(req: PracticeSubmitRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    already_submitted = db.get(Practice, req.practice_id)
    already_submitted = already_submitted and already_submitted.status == "submitted"
    result = PracticeService.submit_answers(db, req)
    if not already_submitted:
        background_tasks.add_task(ProfileService.schedule, db.get(Practice, req.practice_id).lecture_id)
    return result
