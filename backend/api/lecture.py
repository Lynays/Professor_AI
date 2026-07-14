import asyncio
import json

from fastapi import APIRouter
from fastapi import UploadFile
from fastapi import File
from fastapi import Form
from fastapi.responses import StreamingResponse

from backend.core.progress_store import ProgressStore, DONE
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
