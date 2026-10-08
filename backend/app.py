from backend.database.db import engine
from backend.database.models import Base
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend.api.profile import router as profile_router
from backend.api.lecture import router as lecture_router
from backend.api.settings import router as settings_router
from backend.api.history import router as history_router
from backend.api.chat import router as chat_router
from backend.api.practice import router as practice_router
@asynccontextmanager
async def lifespan(app: FastAPI):
    from backend.database.init_db import init_database
    from backend.database.db import SessionLocal
    from backend.database.models import GenerationTask, Lecture, Practice
    init_database()
    with SessionLocal() as db:
        db.query(GenerationTask).filter(GenerationTask.status.in_(["queued", "running"])).update({"status": "failed", "error": "服务重启，任务已中断"})
        db.query(Lecture).filter_by(status="generating").update({"status": "failed", "error": "服务重启，任务已中断"})
        db.query(Practice).filter_by(status="grading").update({"status": "generated"})
        db.commit()
    yield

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

@app.get("/")
async def root():
    return {
        "name": "ProfessorAI Backend",
        "status": "running"
    }

@app.exception_handler(Exception)
async def unexpected_error(request, exc):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=500, content={"detail": "服务执行失败，请检查配置或稍后重试"})
