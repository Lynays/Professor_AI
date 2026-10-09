from backend.models.response_models import LectureDetailResponse
import asyncio
import json
from fastapi import APIRouter, UploadFile, File, Form, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse, FileResponse
from sqlalchemy.orm import Session
from backend.core.progress_store import ProgressStore
from backend.database.db import get_db
from backend.database.models import Lecture, ChatHistory, LectureSection, GenerationTask
from backend.services.lecture_service import LectureService
from backend.services.content_service import read_markdown, resolve_legacy_path, pdf_url, pdf_name

router = APIRouter(tags=["Lecture"])


@router.post("/lecture")
async def start_lecture(prompt: str = Form(...), api_key: str = Form(""),
                        model: str = Form(...), local: bool = Form(False),
                        pdf: UploadFile | None = File(None)):
    return {"task_id": await LectureService.generate_stream(prompt, pdf, api_key, model, local)}


@router.get("/lecture/tasks/{task_id}")
def get_task(task_id: str, db: Session = Depends(get_db)):
    task = db.get(GenerationTask, task_id)
    if not task:
        raise HTTPException(404, "任务不存在")
    return {"task_id": task.id, "lecture_id": task.lecture_id,
            "status": task.status, "error": task.error}


@router.get("/lecture/stream/{task_id}")
async def stream_lecture_progress(task_id: str, request: Request):
    try:
        cursor = max(0, int(request.headers.get("last-event-id", "0")))
    except ValueError:
        cursor = 0
    async def events():
        nonlocal cursor
        while not await request.is_disconnected():
            snapshot = ProgressStore.read(task_id, cursor)
            if snapshot is None:
                yield 'data: {"type":"error","message":"进度已过期，请查询任务状态或课程历史"}\n\n'
                return
            items, next_cursor, done = snapshot
            for index, item in enumerate(items, start=cursor + 1):
                yield f"id: {index}\ndata: {json.dumps(item, ensure_ascii=False)}\n\n"
            cursor = next_cursor
            if done:
                return
            yield ": heartbeat\n\n"
            await asyncio.sleep(1)
    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/lecture/{lecture_id}/pdf")
def get_pdf(lecture_id: int, db: Session = Depends(get_db)):
    lecture = db.get(Lecture, lecture_id)
    if not lecture or not lecture.pdf_path:
        raise HTTPException(404, "PDF 不存在")
    path = resolve_legacy_path(lecture.pdf_path)
    if not path.is_file():
        raise HTTPException(404, "PDF 文件不存在")
    return FileResponse(path, media_type="application/pdf")


@router.get("/lecture/{lecture_id}", response_model=LectureDetailResponse)
def get_lecture_detail(lecture_id: int, db: Session = Depends(get_db)):
    lecture = db.get(Lecture, lecture_id)
    if not lecture:
        raise HTTPException(404, "课程不存在")
    chats = db.query(ChatHistory).filter_by(lecture_id=lecture_id).order_by(ChatHistory.id).all()
    sections = db.query(LectureSection).filter_by(lecture_id=lecture_id).order_by(LectureSection.order).all()
    return {"id": lecture.id, "title": lecture.title,
            "markdown": read_markdown(lecture) if lecture.markdown_path else "",
            "status": lecture.status, "error": lecture.error,
            "pdf_path": pdf_url(lecture), "pdf_name": pdf_name(lecture), "created_at": str(lecture.created_at),
            "sections": [{"id": s.id, "title": s.title, "level": s.level, "order": s.order} for s in sections],
            "chats": [{"question": c.question, "answer": c.answer} for c in chats]}
