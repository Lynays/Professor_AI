from pydantic import BaseModel, Field
from backend.models.visual_context import Source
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
    source_type: str = 'web'
    source_agent: str | None = None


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
    start_line: int | None = None
    id: int
    title: str
    level: int
    order: int


class VisualBlock(BaseModel):
    source: Source
    section_id: int | None
    start_line: int
    end_line: int
    kind: Literal["block", "visual"]
    template: str | None


class ChatResponse(BaseModel):
    answer: str
    chat_id: int
    section_id: int | None
    visual_blocks: list[VisualBlock]
    visual_context: dict | None


class ChatPair(ChatResponse):
    question: str


class LectureDetailResponse(BaseModel):
    id: int
    title: str
    markdown: str
    status: str
    error: str | None
    review_warning: str | None = None
    source_type: str = "web"
    source_agent: str | None = None
    pdf_path: str | None
    pdf_name: str | None
    created_at: str
    sections: list[SectionResponse]
    chats: list[ChatPair]
    visual_blocks: list[VisualBlock]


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


class PracticeHistorySummary(BaseModel):
    practice_id: int
    status: str
    total_score: float
    passed: bool
    created_at: str


class PracticeLatestQuestion(BaseModel):
    id: int
    difficulty: str
    knowledge_point: str
    question: str
    student_answer: str | None = None
    score: float | None = None
    explanation: str | None = None
    reference_answer: str | None = None


class PracticeLatestDetail(BaseModel):
    practice_id: int
    status: str
    total_score: float = 0
    passed: bool = False
    explanation: str = ""
    created_at: str = ""
    questions: list[PracticeLatestQuestion]


class LecturePracticeStateResponse(BaseModel):
    lecture_id: int
    latest: PracticeLatestDetail | None = None
    history: list[PracticeHistorySummary] = Field(default_factory=list)


class PracticeSaveAnswersResponse(ApiResponse):
    practice_id: int
    status: str


class StudentProfileResponse(BaseModel):
    profile: LearningProfile | None
