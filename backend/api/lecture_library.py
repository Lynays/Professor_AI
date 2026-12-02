from typing import Literal
from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session
from backend.database.db import get_db
from backend.models.request_models import LectureLifecycleRequest
from backend.models.response_models import LectureLibraryResponse, LectureLifecycleResponse
from backend.services.lecture_lifecycle_service import LectureLifecycleService

router = APIRouter(tags=['Lecture library'])


@router.get('/lecture-library', response_model=LectureLibraryResponse)
def list_library(view: Literal['active','archived','trash'] = 'active',
                 limit: int = Query(30,ge=1,le=100), cursor: str | None = Query(None,max_length=1024),
                 db: Session = Depends(get_db)):
    return LectureLifecycleService.list(db,view,limit,cursor)


@router.patch('/lecture/{lecture_id}/lifecycle',response_model=LectureLifecycleResponse)
def change_lifecycle(req: LectureLifecycleRequest, lecture_id: int = Path(gt=0), db: Session = Depends(get_db)):
    return LectureLifecycleService.change(db,lecture_id,req.action,req.expected_revision)
