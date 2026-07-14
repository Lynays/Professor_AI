from pydantic import BaseModel
from typing import Optional
from typing import List


# ===========================
# Base Response
# ===========================

class ApiResponse(BaseModel):

    success: bool

    message: str = ""


# ===========================
# Lecture
# ===========================

class LectureResponse(ApiResponse):

    id: int

    title: str

    markdown: str

    markdown_path: str

    pdf_path: Optional[str] = None

    pdf_name: Optional[str] = None

    created_at: str


# ===========================
# Chat
# ===========================

class ChatResponse(ApiResponse):

    answer: str

    section: Optional[str] = None


# ===========================
# Settings
# ===========================

class SettingsResponse(ApiResponse):

    api_key: str

    model_name: str

    use_local_model: bool


# ===========================
# Profile
# ===========================

class ProfileResponse(ApiResponse):

    nickname: str

    major: str

    language: str

    difficulty: str

    learning_style: str

    strengths: str

    weaknesses: str


# ===========================
# Practice
# ===========================

class PracticeQuestionResponse(BaseModel):

    id: int

    difficulty: str

    knowledge_point: str

    question: str


class PracticeGenerateResponse(ApiResponse):

    practice_id: int

    questions: List[PracticeQuestionResponse]


class PracticeSubmitResponse(ApiResponse):

    score: float

    passed: bool

    explanation: str


# ===========================
# Student Profile (AI Profile)
# ===========================

class StudentProfileResponse(ApiResponse):

    mastered: str

    weak: str

    misconceptions: str

    learning_style: str

    preferred_examples: str

    difficulty: str

    teaching_speed: str