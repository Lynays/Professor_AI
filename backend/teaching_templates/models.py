from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, ValidationInfo, model_validator


class Goal(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    id: str = Field(min_length=1)
    text: str = Field(min_length=1)


class Term(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    english: str = Field(min_length=1)
    chinese: str = Field(min_length=1)
    japanese: str = Field(min_length=1)
    explanation: str = Field(min_length=1)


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
    adaptive: bool = False
    resolved: bool = True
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
        if self.adaptive and not self.resolved:
            if self.goals or self.course_order or self.terms or self.units:
                raise ValueError("Unresolved teaching style cannot contain a course plan")
            return self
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
            terms = {t.english for t in self.terms}
            introduced = [t for u in self.units for t in u.introduce_terms]
            if len(terms) != len(self.terms) or set(introduced) != terms or len(introduced) != len(terms):
                raise ValueError("Each course term must be introduced exactly once")
        return self


class PlannedUnit(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1)
    topics: list[str] = Field(min_length=1)
    goal_ids: list[str] = Field(min_length=1)
    introduce_terms: list[str]


class CoursePlan(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1)
    role: str = Field(min_length=1)
    student: str = Field(min_length=1)
    course_basis: str = Field(min_length=1)
    goals: list[Goal] = Field(min_length=1, max_length=40)
    course_order: list[str] = Field(min_length=1, max_length=40)
    terms: list[Term] = Field(max_length=30)
    units: list[PlannedUnit] = Field(min_length=6, max_length=6)


UNIT_PASS_SCORE = 88.0


class ReviewFinding(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    unit: StrictInt = Field(ge=1)
    severity: Literal["minor", "blocking"]
    category: Literal["fact", "source", "missing_goal", "wording", "length", "other"]
    goal_id: str | None = None
    location: str = Field(min_length=1)
    evidence: str = Field(min_length=1)
    repair: str = Field(min_length=1)

    @property
    def blocking(self):
        # A factual error cannot be downgraded by labelling it minor.
        return self.severity == "blocking" or self.category not in ("wording", "length")


class LectureReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_version: Literal[1, 2] = 2
    coverage_ok: StrictBool
    scope_ok: StrictBool
    examples_ok: StrictBool
    coherence_ok: StrictBool
    missing_goal_ids: list[str] = Field(default_factory=list)
    affected_units: list[StrictInt] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    unit_scores: list[Annotated[float, Field(strict=True, ge=0, le=100, allow_inf_nan=False)]] = Field(
        default_factory=list
    )
    findings: list[ReviewFinding] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def read_checkpoint(cls, value, info: ValidationInfo):
        # Only unversioned reports embedded in LectureState predate v2. Fresh
        # responses go through standalone validation, even if the model omits the tag.
        if info.field_name == "lecture_review" and isinstance(value, dict) and "review_version" not in value:
            return {**value, "review_version": 1}
        return value

    @property
    def passed(self):
        if self.review_version == 1 and self.unit_scores:
            return all(score >= UNIT_PASS_SCORE for score in self.unit_scores)
        if self.review_version == 2 and (
            len(self.unit_scores) != 6
            or any(score < UNIT_PASS_SCORE for score in self.unit_scores)
            or self.affected_units
            or any(item.blocking for item in self.findings)
        ):
            return False
        return (
            all((self.coverage_ok, self.scope_ok, self.examples_ok, self.coherence_ok))
            and not self.missing_goal_ids
            and not self.issues
        )
