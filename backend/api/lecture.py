import asyncio
import json

from fastapi import APIRouter
from fastapi import UploadFile
from fastapi import File
from fastapi import Form
from fastapi import Depends
from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from backend.core.progress_store import ProgressStore, DONE
from backend.database.db import get_db
from backend.database.models import Lecture, ChatHistory
from backend.services.lecture_service import LectureService

router = APIRouter(tags=["Lecture"])


@router.post("/lecture")
async def start_lecture(

    prompt: str = Form(...),

    api_key: str = Form(...),

    model: str = Form(...),

    local: bool = Form(...),

    pdf: UploadFile | None = File(None),

):
    """
    只负责把任务丢到后台执行，立刻返回 task_id。
    前端拿到 task_id 后去连 /lecture/stream/{task_id} 订阅进度。
    """

    task_id = await LectureService.generate_stream(

        prompt=prompt,

        pdf_file=pdf,

        api_key=api_key,

        model=model,

        use_local_model=local

    )

    return {"task_id": task_id}


@router.get("/lecture/{lecture_id}")
def get_lecture_detail(lecture_id: int, db: Session = Depends(get_db)):
    """
    返回某篇课程的完整详情：markdown 正文 + PDF 路径 + 历史问答记录。
    用于点击侧边栏历史课程时，重新把内容加载回前端各个 store。
    """

    lecture = db.query(Lecture).get(lecture_id)

    if lecture is None:
        raise HTTPException(status_code=404, detail="Lecture not found")

    markdown = ""

    if lecture.markdown_path:
        try:
            with open(lecture.markdown_path, "r", encoding="utf-8") as f:
                markdown = f.read()
        except FileNotFoundError:
            markdown = ""

    chats = (
        db.query(ChatHistory)
        .filter(ChatHistory.lecture_id == lecture_id)
        .order_by(ChatHistory.created_at.asc())
        .all()
    )

    return {
        "id": lecture.id,
        "title": lecture.title,
        "markdown": markdown,
        "pdf_path": lecture.pdf_path,
        "created_at": str(lecture.created_at) if lecture.created_at else "",
        "chats": [
            {
                "question": chat.question,
                "answer": chat.answer,
            }
            for chat in chats
        ],
    }


@router.get("/lecture/stream/{task_id}")
async def stream_lecture_progress(task_id: str):
    """
    SSE 接口：把 ProgressStore 里这个 task_id 的进度事件实时推给前端。
    事件格式（每条都是一行 "data: {...}\\n\\n"）：
      {"type": "init", "steps": [...]}
      {"type": "step", "index": 0, "total": 7, "label": "..."}
      {"type": "result", "data": {...}}   # 完整 LectureResponse
      {"type": "error", "message": "..."}
    """

    async def event_generator():
        q = ProgressStore.get_queue(task_id)

        if q is None:
            yield f"data: {json.dumps({'type': 'error', 'message': 'task not found'})}\n\n"
            return

        while True:
            # q.get() 是线程安全队列（queue.Queue）的阻塞调用，
            # 不能直接在 async 函数里同步调用，否则会卡住整个事件循环，
            # 导致这段时间内其他所有请求都被阻塞。用 to_thread 丢到线程池等待。
            item = await asyncio.to_thread(q.get)

            if item is DONE:
                break

            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"

        ProgressStore.remove(task_id)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # 避免 nginx 之类的反代把 SSE 缓冲住
        },
    )