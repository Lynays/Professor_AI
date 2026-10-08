from backend.models.response_models import PracticeGenerateResponse, PracticeSubmitResponse
from fastapi import APIRouter, Depends, BackgroundTasks
from sqlalchemy.orm import Session
from backend.database.db import get_db
from backend.database.models import Practice
from backend.models.request_models import PracticeGenerateRequest, PracticeSubmitRequest
from backend.services.practice_service import PracticeService
from backend.services.profile_service import ProfileService

router = APIRouter(tags=["Practice"])


@router.post("/practice/generate", response_model=PracticeGenerateResponse)
def generate(req: PracticeGenerateRequest, db: Session = Depends(get_db)):
    return PracticeService.generate(db, req.lecture_id)


@router.post("/practice/submit", response_model=PracticeSubmitResponse)
def submit(req: PracticeSubmitRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    already_submitted = db.get(Practice, req.practice_id)
    already_submitted = already_submitted and already_submitted.status == "submitted"
    result = PracticeService.submit_answers(db, req)
    if not already_submitted:
        background_tasks.add_task(ProfileService.schedule, db.get(Practice, req.practice_id).lecture_id)
    return result
