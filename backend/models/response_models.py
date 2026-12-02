from pydantic import BaseModel, Field
from backend.config import ModelProvider
from backend.models.ai_models import LearningProfile
from typing import Literal


class LectureLibraryItem(BaseModel):
    id: int
    title: str
    status: str
    lifecycle: Literal['active', 'archived', 'trashed']
    created_at: str
    archived_at: str | None
    deleted_at: str | None
    lifecycle_revision: int
    allowed_actions: list[Literal['archive', 'unarchive', 'trash', 'restore']]
    blocked_reason: str | None


class LectureLibraryCounts(BaseModel):
    active: int
    archived: int
    trash: int


class LectureLibraryResponse(BaseModel):
    items: list[LectureLibraryItem]
    next_cursor: str | None
    counts: LectureLibraryCounts


class LectureLifecycleResponse(BaseModel):
    success: bool = True
    lecture: LectureLibraryItem


class ApiResponse(BaseModel):
    success: bool = True
    message: str = ""


class LectureResponse(ApiResponse):
    id: int
    title: str
    markdown: str
    markdown_path: str
    pdf_path: str | None = None
    pdf_name: str | None = None
    created_at: str


class SectionResponse(BaseModel):
    id: int
    title: str
    level: int
    order: int


class ChatPair(BaseModel):
    question: str
    answer: str


class LectureDetailResponse(BaseModel):
    id: int
    title: str
    markdown: str
    status: str
    error: str | None
    review_warning: str | None = None
    pdf_path: str | None
    pdf_name: str | None
    created_at: str
    sections: list[SectionResponse]
    chats: list[ChatPair]


class ChatResponse(BaseModel):
    answer: str


class SettingsResponse(BaseModel):
    success: bool
    provider: ModelProvider | None = None
    has_api_key: bool | None = None
    model_name: str | None = None
    use_local_model: bool | None = None


class PracticeQuestionResponse(BaseModel):
    id: int
    difficulty: str
    knowledge_point: str
    question: str


class PracticeGenerateResponse(ApiResponse):
    practice_id: int
    questions: list[PracticeQuestionResponse]


class QuestionGradeResponse(BaseModel):
    question_id: int
    score: float = Field(ge=0, le=100)
    explanation: str
    reference_answer: str


class PracticeSubmitResponse(ApiResponse):
    practice_id: int
    score: float
    passed: bool
    explanation: str
    questions: list[QuestionGradeResponse]


class StudentProfileResponse(BaseModel):
    profile: LearningProfile | None
