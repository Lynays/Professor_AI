from backend.database.db import engine
from backend.database.models import Base
from contextlib import asynccontextmanager
import asyncio
import logging
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from backend.api.profile import router as profile_router
from backend.api.lecture import router as lecture_router
from backend.api.settings import router as settings_router
from backend.api.history import router as history_router
from backend.api.chat import router as chat_router
from backend.api.practice import router as practice_router
from backend.api.lecture_library import router as lecture_library_router

logger = logging.getLogger(__name__)


def _prune_task_logs():
    from backend.config import settings
    from backend.core.progress_store import ProgressStore
    from backend.database.db import SessionLocal
    from backend.runtime.task_store import TaskStore

    limit = max(1, settings.TASK_CLEANUP_BATCH_SIZE)
    journal = TaskStore.for_sessions(SessionLocal)
    deleted = journal.prune(limit=limit)
    ProgressStore.prune_expired(limit=limit)
    return deleted


async def _maintain_task_logs():
    from backend.config import settings

    interval = max(1, settings.TASK_CLEANUP_INTERVAL_SECONDS)
    while True:
        try:
            await asyncio.to_thread(_prune_task_logs)
        except Exception as exc:
            logger.warning("Task journal cleanup failed (%s)", type(exc).__name__)
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from backend.database.init_db import init_database
    from backend.services.lecture_service import LectureService
    init_database()
    await LectureService.recover()
    maintenance = asyncio.create_task(_maintain_task_logs(), name="task-journal-maintenance")
    try:
        yield
    finally:
        maintenance.cancel()
        try:
            await maintenance
        except asyncio.CancelledError:
            pass
        await LectureService.drain()

app = FastAPI(
    title="ProfessorAI",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(settings_router, prefix="/api")
app.include_router(lecture_router, prefix="/api")
app.include_router(profile_router,prefix="/api")
app.include_router(history_router,prefix="/api")
app.include_router(chat_router, prefix="/api")
app.include_router(practice_router, prefix="/api")
app.include_router(lecture_library_router, prefix="/api")

@app.get("/")
async def root():
    return {
        "name": "ProfessorAI Backend",
        "status": "running"
    }

@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    if any(error["loc"][:2] == ("body", "visual_context") for error in exc.errors()):
        # Some invalid readings (e.g. infinity) cannot be echoed in a JSON error response.
        return JSONResponse(status_code=422, content={"detail": "图解读数无效，请移除引用或重新选择当前结果"})
    return await request_validation_exception_handler(request, exc)


@app.exception_handler(Exception)
async def unexpected_error(request, exc):
    return JSONResponse(status_code=500, content={"detail": "服务执行失败，请检查配置或稍后重试"})
