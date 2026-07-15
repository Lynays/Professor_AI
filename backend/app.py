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
    Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(
    title="ProfessorAI",
    version="1.0.0"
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