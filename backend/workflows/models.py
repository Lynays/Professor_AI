"""Internal schemas mirror existing tasks; public DTOs are unchanged."""
from pydantic import BaseModel, Field, StrictBool, model_validator


class TeachingRequest(BaseModel):
    topic: str = Field(min_length=1)
    target_audience: str
    teaching_style: str
    depth: str
    special_requirements: list[str]


class MaterialAnalysis(BaseModel):
    core_concepts: list[str] = Field(default_factory=list)
    definitions: list[str] = Field(default_factory=list)
    formulas: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)
    practices: list[str] = Field(default_factory=list)
    supplementary_materials: list[str] = Field(default_factory=list)


class Dependencies(BaseModel):
    required_prerequisites: list[str]
    must_explain_before_main_topic: list[str]
    recommended_order: list[str]


class LessonItem(BaseModel):
    title: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    concepts: list[str]


class TeachingOutline(BaseModel):
    lesson_flow: list[LessonItem] = Field(min_length=1)


class OutlineReview(BaseModel):
    coverage_score: float = Field(ge=0, le=100, allow_inf_nan=False)
    ordering_ok: StrictBool
    depth_ok: StrictBool
    redundancy_found: StrictBool
    missing_topics: list[str]
    repair_needed: StrictBool
    repair_suggestions: list[str]


STEPS = ("request", "material", "dependencies", "outline", "review", "repaired_outline", "markdown")
STEP_LABELS = ["理解学习需求", "分析教材内容（无 PDF 时跳过教材）", "分析知识点依赖",
               "构建课程大纲", "检查大纲质量", "修订课程大纲", "生成讲义"]


class LectureState(BaseModel):
    id: str = ""
    version: int = 1
    user_request: str = ""
    pdf_path: str = ""
    pdf_content: str = ""
    student_profile: str = ""
    completed: list[str] = Field(default_factory=list)
    request: TeachingRequest | None = None
    material: MaterialAnalysis | None = None
    dependencies: Dependencies | None = None
    outline: TeachingOutline | None = None
    review: OutlineReview | None = None
    repaired_outline: TeachingOutline | None = None
    markdown: str = ""

    @model_validator(mode="after")
    def valid_checkpoint(self):
        if self.version != 1 or self.completed != list(STEPS[:len(self.completed)]):
            raise ValueError("Invalid or incompatible workflow checkpoint")
        for step in self.completed:
            if not getattr(self, step):
                raise ValueError("Checkpoint is missing a completed step output")
        return self
