from backend.models.response_models import ChatResponse
from fastapi import APIRouter, Depends, BackgroundTasks, HTTPException
from sqlalchemy.orm import Session
from backend.database.db import get_db
from backend.models.request_models import ChatRequest
from backend.services.chat_service import ChatService
from backend.services.profile_service import ProfileService

router = APIRouter(tags=["Chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    if not req.question.strip():
        raise HTTPException(422, "问题不能为空")
    answer = ChatService.ask(db, req.lecture_id, req.section_id, req.question)
    background_tasks.add_task(ProfileService.schedule, req.lecture_id)
    return {"answer": answer}
