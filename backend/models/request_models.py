from pydantic import BaseModel


class LectureRequest(BaseModel):

    prompt: str


class ChatRequest(BaseModel):

    lecture_id: int

    section: str

    question: str


class SettingsRequest(BaseModel):

    api_key: str

    model_name: str

    use_local_model: bool


class PracticeSubmitRequest(BaseModel):

    practice_id: int

    answer: str

from pydantic import BaseModel


class PracticeAnswer(BaseModel):

    question_id: int

    answer: str


class PracticeSubmitRequest(BaseModel):

    practice_id: int

    answers: list[PracticeAnswer]

class ProfileUpdateRequest(BaseModel):

    nickname: str

    major: str

    language: str

    difficulty: str

    learning_style: str

    strengths: str

    weaknesses: str