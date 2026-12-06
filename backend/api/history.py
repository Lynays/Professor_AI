from fastapi import APIRouter
from fastapi import Depends
from sqlalchemy.orm import Session

from backend.database.db import get_db
from backend.database.models import Lecture
from backend.services.content_service import pdf_name, pdf_url
from backend.services.lecture_access import active_lectures

router = APIRouter(tags=["History"])


@router.get("/history/lectures")
def get_lecture_history(db: Session = Depends(get_db)):

    lectures = (
        active_lectures(db.query(Lecture))
        .order_by(Lecture.created_at.desc())
        .all()
    )

    return [
        {
            "id": lecture.id,
            "title": lecture.title,
            "status": lecture.status,
            "createdAt": str(lecture.created_at) if lecture.created_at else "",
        }
        for lecture in lectures
    ]


@router.get("/history/pdfs")
def get_pdf_history(db: Session = Depends(get_db)):

    # Lecture 表里 pdf_path 不为空的记录，就是曾经上传过 PDF 的课程
    lectures = (
        active_lectures(db.query(Lecture))
        .filter(Lecture.pdf_path.isnot(None))
        .filter(Lecture.pdf_path != "")
        .order_by(Lecture.created_at.desc())
        .all()
    )

    result = []

    for lecture in lectures:

        # pdf_path 可能为跨平台路径，统一复用 pdf_name 还原用户友好的文件名
        filename = pdf_name(lecture) or ""

        result.append({
            "id": lecture.id,
            "filename": filename,
            "path": pdf_url(lecture),
        })

    return result
