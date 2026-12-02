from pydantic import BaseModel, Field, field_validator
from typing import Literal

from backend.models.visual_context import VisualContext
from backend.config import ModelProvider


class LectureLifecycleRequest(BaseModel):
    action: Literal['archive', 'unarchive', 'trash', 'restore']
    expected_revision: int = Field(ge=0, strict=True)
    model_config = {'extra': 'forbid'}


class ChatRequest(BaseModel):
    request_id: str | None = Field(default=None, min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")
    lecture_id: int = Field(gt=0)
    section_id: int | None = Field(default=None, gt=0)
    question: str = Field(min_length=1, max_length=10000)
    visual_context: VisualContext | None = None


class SettingsRequest(BaseModel):
    api_key: str = ""
    model_name: str = Field(min_length=1)
    provider: ModelProvider | None = None
    use_local_model: bool = False

    @field_validator("model_name")
    @classmethod
    def nonblank_model(cls, value):
        if not value.strip():
            raise ValueError("模型名称不能为空")
        return value.strip()


class ProfileUpdateRequest(BaseModel):
    nickname: str = ""
    major: str = ""
    language: str = "中文"
    difficulty: str = ""
    learning_style: str = ""
    strengths: str = ""
    weaknesses: str = ""


class PracticeGenerateRequest(BaseModel):
    lecture_id: int = Field(gt=0)


class PracticeAnswer(BaseModel):
    question_id: int = Field(gt=0)
    answer: str = Field(max_length=20000)


class PracticeSubmitRequest(BaseModel):
    practice_id: int = Field(gt=0)
    answers: list[PracticeAnswer] = Field(min_length=1, max_length=7)
