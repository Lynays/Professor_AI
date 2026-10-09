from typing import Literal
from pydantic import BaseModel, Field, model_validator


class GeneratedQuestion(BaseModel):
    difficulty: Literal["easy", "medium", "hard"]
    knowledge_point: str = Field(min_length=1)
    question: str = Field(min_length=1)
    reference_answer: str = Field(min_length=1)


class GeneratedPractice(BaseModel):
    questions: list[GeneratedQuestion] = Field(min_length=7, max_length=7)

    @model_validator(mode="after")
    def check_distribution(self):
        levels = [q.difficulty for q in self.questions]
        if [levels.count(k) for k in ("easy", "medium", "hard")] != [3, 2, 2]:
            raise ValueError("Expected 3 easy, 2 medium, 2 hard questions")
        return self


class EvaluatedQuestion(BaseModel):
    question_id: int
    score: float = Field(ge=0, le=100, allow_inf_nan=False)
    explanation: str = Field(min_length=1)
    improvement: str = ""


class Evaluation(BaseModel):
    questions: list[EvaluatedQuestion] = Field(min_length=1)
    explanation: str = ""


class LearningProfile(BaseModel):
    mastered: list[str]
    weak: list[str]
    misconceptions: list[str]
    learning_style: str
    preferred_examples: str
    difficulty: str
    teaching_speed: str
