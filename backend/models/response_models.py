from pydantic import BaseModel, Field
from backend.models.ai_models import LearningProfile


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
    pdf_path: str | None
    pdf_name: str | None
    created_at: str
    sections: list[SectionResponse]
    chats: list[ChatPair]


class ChatResponse(BaseModel):
    answer: str


class SettingsResponse(BaseModel):
    success: bool
    api_key: str | None = None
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
