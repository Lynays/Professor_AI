"""Internal schemas mirror existing tasks; public DTOs are unchanged."""
from typing import Literal

from pydantic import BaseModel, Field, StrictBool, StrictInt, model_validator
from backend.teaching_templates.models import TeachingSpec, LectureReview


class TeachingRequest(BaseModel):
    topic: str = Field(min_length=1, pattern=r"\S")
    target_audience: str = ""
    teaching_style: str = ""
    depth: str = ""
    special_requirements: list[str] = Field(default_factory=list)


class MaterialEvidence(BaseModel):
    """Candidate locations in the extracted snapshot, never a verification claim."""

    source: Literal["unknown", "text", "table", "formula", "supplement", "unverified"] = "unknown"
    page: int | None = Field(default=None, ge=1, strict=True)
    quote: str = ""
    table: int | None = Field(default=None, ge=1, strict=True)
    row: int | None = Field(default=None, ge=1, strict=True)
    column: int | None = Field(default=None, ge=1, strict=True)
    header: str = ""
    unit: str = ""
    conditions: str = ""
    condition_page: int | None = Field(default=None, ge=1, strict=True)
    reason: str = ""


class MaterialAnalysis(BaseModel):
    core_concepts: list[str] = Field(default_factory=list)
    definitions: list[str] = Field(default_factory=list)
    formulas: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)
    practices: list[str] = Field(default_factory=list)
    supplementary_materials: list[str] = Field(default_factory=list)
    evidence: list[MaterialEvidence] = Field(default_factory=list)
    analysis_status: Literal["unknown", "related", "unrelated", "insufficient"] = "unknown"
    reason: str = ""

    @model_validator(mode="after")
    def check_summary(self):
        has_content = any(item.strip() for group in (
            self.core_concepts, self.definitions, self.formulas, self.examples,
            self.practices, self.supplementary_materials,
        ) for item in group) or any(
            e.source in ("text", "table", "formula") and e.page and e.quote.strip() for e in self.evidence
        )
        if self.analysis_status == "unrelated" and not has_content and self.reason.strip():
            return self
        if not has_content or self.analysis_status == "unrelated":
            self.analysis_status = "insufficient"
            self.reason = self.reason or "没有可核对的教材分析结果。"
        return self


class Prerequisite(BaseModel):
    concept: str = Field(pattern=r"\S")
    prerequisite: str = Field(pattern=r"\S")
    kind: Literal["required", "inline", "optional"]
    reason: str = Field(pattern=r"\S")
    before_unit: StrictInt | None = Field(default=None, ge=1)


class Dependencies(BaseModel):
    # Legacy analyses only supplied these three lists.
    required_prerequisites: list[str] = Field(default_factory=list)
    must_explain_before_main_topic: list[str] = Field(default_factory=list)
    recommended_order: list[str] = Field(default_factory=list)
    # None identifies a legacy reply. An explicit [] still selects the new contract.
    prerequisites: list[Prerequisite] | None = None
    plan_conflict: str = ""

    @model_validator(mode="before")
    @classmethod
    def require_analysis(cls, value):
        if (isinstance(value, dict) and value.get("prerequisites") is None and not value.get("plan_conflict")
                and not {"required_prerequisites", "must_explain_before_main_topic", "recommended_order"} <= value.keys()):
            raise ValueError("Missing prerequisite analysis")
        return value


class LessonItem(BaseModel):
    title: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    concepts: list[str]
    unit_index: StrictInt | None = Field(default=None, ge=1)
    goal_ids: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    introduce_terms: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    evidence_ids: list[StrictInt] = Field(default_factory=list)
    question: str = ""
    example: str = ""
    reasoning: str = ""
    pitfall: str = ""
    transition: str = ""


class TeachingOutline(BaseModel):
    mapping_version: Literal[1, 2] = 1
    lesson_flow: list[LessonItem] = Field(min_length=1)

    @model_validator(mode="after")
    def recognize_mapping(self):
        # Neither a missing tag nor a stale tag may hide a partial mapping.
        if any(item.unit_index is not None or item.goal_ids or item.topics or item.introduce_terms
               or item.prerequisites or item.evidence_ids or item.question or item.example
               or item.reasoning or item.pitfall or item.transition for item in self.lesson_flow):
            self.mapping_version = 2
        return self


class OutlineReview(BaseModel):
    coverage_score: float = Field(ge=0, le=100, allow_inf_nan=False)
    ordering_ok: StrictBool
    depth_ok: StrictBool
    redundancy_found: StrictBool
    missing_topics: list[str]
    repair_needed: StrictBool
    repair_suggestions: list[str]
    affected_units: list[StrictInt] = Field(default_factory=list)

    @model_validator(mode="after")
    def reconcile(self):
        if (not self.ordering_ok or not self.depth_ok or self.redundancy_found
                or self.missing_topics or self.affected_units):
            self.repair_needed = True
        return self


STEPS = ("request", "material", "dependencies", "outline", "review", "repaired_outline", "markdown")
STEP_LABELS = ["理解学习需求", "分析教材内容（无 PDF 时跳过教材）", "分析知识点依赖",
               "构建课程大纲", "检查大纲质量", "修订课程大纲", "生成讲义"]
REVIEW_INCOMPLETE_WARNING = "讲义已生成，终审未完成"
REVIEW_FAILURE_PREFIX = "讲义审核异常："


class RepairCheckpoint(BaseModel):
    """Only live while a unit call or a batch of semantic edits is outstanding."""

    version: Literal[1] = 1
    flow_id: str = Field(min_length=1)
    pending_index: int | None = None
    rule_draft: str | None = None
    # First-review versions, keyed by zero-based unit, for rollback after restart.
    originals: dict[int, str] = Field(default_factory=dict)


class LectureState(BaseModel):
    id: str = ""
    version: int = 2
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
    teaching_spec: TeachingSpec | None = None
    lecture_parts: list[str] = Field(default_factory=list)
    lecture_review: LectureReview | None = None
    review_incomplete: bool = False
    lecture_audits: int = Field(default=0, ge=0, le=2)
    repaired_units: list[int] = Field(default_factory=list)
    pending_unit_repair: int | None = None
    repair_checkpoint: RepairCheckpoint | None = None
    planning_attempts: int = Field(default=0, ge=0, le=2)

    @model_validator(mode="before")
    @classmethod
    def migrate_checkpoint(cls, value):
        if not isinstance(value, dict):
            return value
        if value.get("version") == 1:
            value = {**value, "version": 2}
        review = value.get("lecture_review")
        if "review_incomplete" not in value and isinstance(review, dict) and value.get("lecture_audits") == 2:
            issues = review.get("issues")
            # Older failed audits used a synthetic review with this first issue.
            if isinstance(issues, list) and issues and isinstance(issues[0], str) and issues[0].startswith(REVIEW_FAILURE_PREFIX):
                value = {**value, "review_incomplete": True}
        return value

    @model_validator(mode="after")
    def valid_checkpoint(self):
        if self.version != 2 or self.completed != list(STEPS[:len(self.completed)]):
            raise ValueError("Invalid or incompatible workflow checkpoint")
        if self.teaching_spec and self.teaching_spec.adaptive and not self.teaching_spec.resolved and len(self.completed) > 2:
            raise ValueError("Adaptive teaching must be planned before dependencies")
        for step in self.completed:
            if not getattr(self, step):
                raise ValueError("Checkpoint is missing a completed step output")
        if self.lecture_parts:
            if not self.teaching_spec or len(self.lecture_parts) > len(self.teaching_spec.units) or len(self.completed) < 6:
                raise ValueError("Invalid lecture unit checkpoint")
            if any(not part.strip() for part in self.lecture_parts):
                raise ValueError("Empty lecture unit checkpoint")
        if len(set(self.repaired_units)) != len(self.repaired_units) or any(i < 0 or i >= len(self.lecture_parts) for i in self.repaired_units):
            raise ValueError("Invalid repaired unit checkpoint")
        if self.pending_unit_repair is not None and not (0 <= self.pending_unit_repair <= len(self.lecture_parts)):
            raise ValueError("Invalid pending repair checkpoint")
        repair = self.repair_checkpoint
        if repair is not None:
            if (repair.flow_id != self.id or not self.teaching_spec or not self.teaching_spec.units
                    or len(self.completed) != 6 or self.lecture_audits >= 2):
                raise ValueError("Repair checkpoint does not belong to this active workflow")
            index = repair.pending_index
            if self.lecture_review is None:
                if (index != len(self.lecture_parts) or index >= len(self.teaching_spec.units)
                        or not repair.rule_draft or repair.originals):
                    raise ValueError("Invalid initial unit repair")
            elif (len(self.lecture_parts) != len(self.teaching_spec.units)
                  or not set(repair.originals).issubset(self.repaired_units)
                  or any(not text.strip() for text in repair.originals.values())
                  or (index is not None and (not 0 <= index < len(self.lecture_parts) or index in self.repaired_units))):
                raise ValueError("Invalid semantic repair")
            if repair.rule_draft is not None:
                if not repair.rule_draft.strip() or index is None or index != self.pending_unit_repair:
                    raise ValueError("Rule candidate does not match the admitted unit")
            elif self.pending_unit_repair is not None:
                raise ValueError("Missing rule candidate")
        if self.lecture_review or self.lecture_audits or self.pending_unit_repair is not None:
            if not self.teaching_spec or not self.teaching_spec.units or len(self.completed) < 6:
                raise ValueError("Review/repair requires a template and completed planning")
        if self.lecture_audits and self.lecture_review is None:
            raise ValueError("Audit checkpoint is missing its review")
        if self.teaching_spec and self.teaching_spec.units and "markdown" in self.completed:
            if len(self.lecture_parts) != len(self.teaching_spec.units) or not self.lecture_review:
                raise ValueError("Completed template course requires generated units and review")
        return self
