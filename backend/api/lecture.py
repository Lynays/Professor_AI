from backend.models.response_models import LectureDetailResponse
import asyncio
import json
from fastapi import APIRouter, UploadFile, File, Form, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse, FileResponse
from sqlalchemy.orm import Session
from backend.config import ModelProvider
from backend.core.progress_store import ProgressStore
from backend.database.db import get_db
from backend.database.models import Lecture, ChatHistory, LectureSection, GenerationTask
from backend.services.lecture_service import LectureService
from backend.services.visual_blocks import ChatSections, TeachingMarkdown, chat_detail
from backend.services.content_service import read_markdown, resolve_legacy_path, pdf_url, pdf_name
from backend.services.lecture_access import get_accessible_lecture
from backend.database import db as database

router = APIRouter(tags=["Lecture"])


@router.post("/lecture")
async def start_lecture(prompt: str = Form(...), api_key: str = Form(""),
                        model: str = Form(...), local: bool = Form(False),
                        pdf: UploadFile | None = File(None), provider: ModelProvider | None = Form(None)):
    return {"task_id": await LectureService.generate_stream(prompt, pdf, api_key, model, local, provider)}


@router.get("/lecture/tasks/{task_id}")
def get_task(task_id: str, db: Session = Depends(get_db)):
    task = db.get(GenerationTask, task_id)
    if not task:
        raise HTTPException(404, "任务不存在")
    lecture = get_accessible_lecture(db, task.lecture_id) if task.lecture_id else None
    result = {"task_id": task.id, "lecture_id": task.lecture_id,
              "status": task.status, "error": task.error}
    if task.status == "completed" and lecture and lecture.review_warning:
        result["review_warning"] = lecture.review_warning
    return result


@router.get("/lecture/stream/{task_id}")
async def stream_lecture_progress(task_id: str, request: Request):
    try:
        cursor = max(0, int(request.headers.get("last-event-id", "0")))
    except ValueError:
        cursor = 0
    async def events():
        nonlocal cursor
        while not await request.is_disconnected():
            if _course_unavailable(task_id):
                yield 'data: {"type":"error","message":"课程已移入回收站或不可用"}\n\n'
                return
            snapshot = ProgressStore.read(task_id, cursor)
            if snapshot is None:
                yield 'data: {"type":"error","message":"进度已过期，请查询任务状态或课程历史"}\n\n'
                return
            items, next_cursor, done = snapshot
            for index, item in enumerate(items, start=cursor + 1):
                if item['type'] == 'result' and _course_unavailable(task_id, item['data'].get('id')):
                    yield 'data: {"type":"error","message":"课程已移入回收站或不可用"}\n\n'
                    return
                yield f"id: {index}\ndata: {json.dumps(item, ensure_ascii=False)}\n\n"
            cursor = next_cursor
            if done:
                return
            yield ": heartbeat\n\n"
            await asyncio.sleep(1)
    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _course_unavailable(task_id, result_id=None):
    with database.SessionLocal() as db:
        task = db.get(GenerationTask, task_id)
        ids = {value for value in (result_id, task.lecture_id if task else None) if value is not None}
        for lecture_id in ids:
            lecture = db.get(Lecture, lecture_id)
            if lecture is None or lecture.deleted_at is not None:
                return True
    return False


@router.get("/lecture/{lecture_id}/pdf")
def get_pdf(lecture_id: int, db: Session = Depends(get_db)):
    lecture = get_accessible_lecture(db, lecture_id)
    if not lecture.pdf_path:
        raise HTTPException(404, "PDF 不存在")
    path = resolve_legacy_path(lecture.pdf_path)
    if not path.is_file():
        raise HTTPException(404, "PDF 文件不存在")
    return FileResponse(path, media_type="application/pdf")


@router.get("/lecture/{lecture_id}", response_model=LectureDetailResponse)
def get_lecture_detail(lecture_id: int, db: Session = Depends(get_db)):
    lecture = get_accessible_lecture(db, lecture_id)
    chats = db.query(ChatHistory).filter_by(lecture_id=lecture_id).order_by(ChatHistory.id).all()
    sections = db.query(LectureSection).filter_by(lecture_id=lecture_id).order_by(LectureSection.order).all()
    markdown = read_markdown(lecture) if lecture.markdown_path else ""
    document = TeachingMarkdown(markdown)
    section_ids = document.section_ids(sections)
    start_lines = {section_id: line for line, section_id in section_ids.items()}
    chat_sections = ChatSections(lecture, sections)
    return {"id": lecture.id, "title": lecture.title,
            "markdown": markdown, "visual_blocks": document.manifest(lecture_id, section_ids=section_ids),
            "status": lecture.status, "error": lecture.error,
            "review_warning": lecture.review_warning,
            "source_type": getattr(lecture, "source_type", None) or "web",
            "source_agent": getattr(lecture, "source_agent", None),
            "pdf_path": pdf_url(lecture), "pdf_name": pdf_name(lecture), "created_at": str(lecture.created_at),
            "sections": [{"id": s.id, "title": s.title, "level": s.level, "order": s.order, "start_line": start_lines.get(s.id)} for s in sections],
            "chats": [chat_detail(c, chat_sections) for c in chats]}
