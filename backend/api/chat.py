from fastapi import APIRouter
from fastapi import Depends

from sqlalchemy.orm import Session

from backend.database.db import get_db

from backend.models.request_models import ChatRequest

from backend.services.chat_service import ChatService

router = APIRouter(tags=["Chat"])


@router.post("/chat")

def chat(

    req: ChatRequest,

    db: Session = Depends(get_db)

):

    answer = ChatService.ask(

        db,

        req.lecture_id,

        req.section_id,

        req.question

    )

    return {

        "answer": answer

    }