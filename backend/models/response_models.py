from pydantic import BaseModel


class ApiResponse(BaseModel):

    success: bool

    message: str = ""


class LectureResponse(ApiResponse):

    lecture_id: int | None = None

    markdown: str | None = None


class ChatResponse(ApiResponse):

    answer: str


class PracticeResponse(ApiResponse):

    score: float

    explanation: str