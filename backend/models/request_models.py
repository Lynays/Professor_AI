from pydantic import BaseModel
from typing import List
from typing import Optional


# ===========================
# Lecture
# ===========================

class LectureRequest(BaseModel):

    prompt: str

    api_key: str

    model_name: str

    use_local_model: bool


# ===========================
# Chat
# ===========================

class ChatRequest(BaseModel):

    lecture_id: int

    section_id: str

    question: str


# ===========================
# Settings
# ===========================

class SettingsRequest(BaseModel):

    api_key: str

    model_name: str

    use_local_model: bool


# ===========================
# Profile
# ===========================

class ProfileUpdateRequest(BaseModel):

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

class PracticeAnswer(BaseModel):

    question_id: int

    answer: str


class PracticeSubmitRequest(BaseModel):

    practice_id: int

    answers: List[PracticeAnswer]


# ===========================
# QA
# ===========================

class QARequest(BaseModel):

    lecture_id: int

    section: Optional[str] = ""

    question: str