from pydantic import BaseModel, Field, StrictBool, model_validator


class Goal(BaseModel):
    id: str
    text: str


class Term(BaseModel):
    english: str
    chinese: str
    japanese: str
    explanation: str


class TeachingUnit(BaseModel):
    title: str
    topics: list[str]
    goal_ids: list[str]
    introduce_terms: list[str]
    min_chars: int = Field(ge=1)
    max_chars: int = Field(ge=1)


class TeachingSpec(BaseModel):
    id: str = "custom"
    version: int = 1
    title: str = ""
    description: str = ""
    raw_request: str = ""
    additional_request: str = ""
    role: str = ""
    student: str = ""
    method: str = ""
    classroom_style: str = ""
    language: str = ""
    terminology_rule: str = ""
    course_basis: str = ""
    explanation_steps: list[str] = Field(default_factory=list)
    goals: list[Goal] = Field(default_factory=list)
    course_order: list[str] = Field(default_factory=list)
    terms: list[Term] = Field(default_factory=list)
    avoid: list[str] = Field(default_factory=list)
    duration_minutes: int = 0
    min_chars: int = 0
    max_chars: int = 0
    units: list[TeachingUnit] = Field(default_factory=list)

    @model_validator(mode="after")
    def consistent_units(self):
        if self.id != "custom":
            goal_ids = {g.id for g in self.goals}
            if not self.units or len(goal_ids) != len(self.goals):
                raise ValueError("Invalid teaching template goals/units")
            if {g for u in self.units for g in u.goal_ids} != goal_ids:
                raise ValueError("Units must cover all teaching goals")
            if [t for u in self.units for t in u.topics] != self.course_order:
                raise ValueError("Units must preserve course order")
            if any(u.min_chars > u.max_chars for u in self.units):
                raise ValueError("Invalid unit character budget")
            if sum(u.min_chars for u in self.units) < self.min_chars or sum(u.max_chars for u in self.units) > self.max_chars:
                raise ValueError("Unit budgets must fit the lecture budget")
        return self


class LectureReview(BaseModel):
    coverage_ok: StrictBool
    scope_ok: StrictBool
    examples_ok: StrictBool
    coherence_ok: StrictBool
    missing_goal_ids: list[str] = Field(default_factory=list)
    affected_units: list[int] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)

    @property
    def passed(self):
        return all((self.coverage_ok, self.scope_ok, self.examples_ok, self.coherence_ok)) and not self.missing_goal_ids and not self.issues
