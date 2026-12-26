"""Stable progress phases with conditional model calls and durable typed results."""
from crewai.flow.flow import Flow, start, listen
from pydantic import PrivateAttr
from backend.runtime.agent_runtime import AgentRuntime
from backend.teaching_templates.models import TeachingSpec
from backend.workflows.material_evidence import check_material
from backend.workflows.outline_mapping import check_dependencies, checked_review, checked_revision
from backend.workflows.models import (
    LectureState, TeachingRequest, MaterialAnalysis, Dependencies, TeachingOutline, OutlineReview,
)


class LectureFlow(Flow[LectureState]):
    # CrewAI 1.14.7 auto-creates embedding memory unless explicitly opted out.
    # Teaching context/checkpoints are owned by this application, as in the old Crew(memory=False).
    _skip_auto_memory: bool = PrivateAttr(default=True)
    _runner: object = PrivateAttr(default=None)
    _task_callback: object = PrivateAttr(default=None)
    _checkpoint: object = PrivateAttr(default=None)
    _restored: dict = PrivateAttr(default_factory=dict)

    @classmethod
    def build(cls, task_callback=None, runner=None):
        flow = cls(tracing=False, suppress_flow_events=True)
        flow._runner = runner or AgentRuntime()
        flow._task_callback = task_callback
        return flow

    def restore(self, state=None, checkpoint=None):
        self._restored = LectureState.model_validate(state).model_dump() if state else {}
        self._checkpoint = checkpoint
        return self

    def kickoff(self, inputs=None, **kwargs):
        return super().kickoff(inputs={**(inputs or {}), **self._restored}, **kwargs)

    async def _execute(self, field, skill_name, schema, context):
        if field in self.state.completed:
            return getattr(self.state, field)
        self._ensure_spec()
        context = {**context, "original_request": self.state.user_request, "teaching_spec": self.state.teaching_spec}
        value = await self._runner.arun(skill_name, self.state.model_dump(), context=context, schema=schema)
        if schema:
            from backend.core.structured_output import parse_output
            value = parse_output(value, schema)
        elif not isinstance(value, str) or not value.strip():
            raise ValueError("Empty lecture output")
        return self._complete(field, value)

    def _ensure_spec(self):
        if self.state.teaching_spec is None:
            self.state.teaching_spec = TeachingSpec(raw_request=self.state.user_request)

    def save_partial(self):
        if self._checkpoint:
            self._checkpoint(self.state.model_dump(mode="json"))

    def _complete(self, field, value):
        if field == "material" and self.state.pdf_path:
            value = check_material(value, self.state.pdf_content)
        elif field == "dependencies":
            value = check_dependencies(self.state, value)
        elif field == "review":
            value = checked_review(self.state, value)
        elif field == "repaired_outline":
            value = checked_revision(self.state, value)
        setattr(self.state, field, value)
        self.state.completed.append(field)
        if self._checkpoint:
            self._checkpoint(self.state.model_dump(mode="json"))
        if self._task_callback:
            self._task_callback(value)
        return value

    @start()
    async def understand_request(self):
        return await self._execute("request", "understand-request", TeachingRequest, {})

    @listen(understand_request)
    async def analyze_material(self):
        if "material" in self.state.completed:
            # Earlier checkpoints could contain unchecked model locations.
            if self.state.pdf_path:
                self.state.material = check_material(self.state.material, self.state.pdf_content)
            return self.state.material
        if not self.state.pdf_path:
            return self._complete("material", MaterialAnalysis())
        return await self._execute("material", "analyze-material", MaterialAnalysis, {})

    @listen(analyze_material)
    async def analyze_dependencies(self):
        self._ensure_spec()
        if "dependencies" in self.state.completed:
            self.state.dependencies = check_dependencies(self.state, self.state.dependencies)
            return self.state.dependencies
        if self.state.teaching_spec.adaptive and not self.state.teaching_spec.resolved:
            from backend.teaching_templates.planner import plan_course
            await plan_course(self)
        return await self._execute("dependencies", "analyze-dependencies", Dependencies,
                                   {"request": self.state.request, "material": self.state.material})

    def _outline_context(self):
        # _execute supplies the original request and frozen goals/units once.
        return {"request": self.state.request, "material": self.state.material,
                "dependencies": self.state.dependencies}

    @listen(analyze_dependencies)
    async def build_outline(self):
        return await self._execute("outline", "build-outline", TeachingOutline, self._outline_context())

    @listen(build_outline)
    async def check_outline(self):
        if "review" in self.state.completed and "repaired_outline" not in self.state.completed:
            self.state.review = checked_review(self.state, self.state.review)
            return self.state.review
        return await self._execute("review", "check-outline", OutlineReview,
                                   {**self._outline_context(), "outline": self.state.outline})

    @listen(check_outline)
    async def repair_outline(self):
        if "repaired_outline" in self.state.completed:
            if "markdown" not in self.state.completed and self.state.outline.mapping_version == 2:
                self.state.repaired_outline = checked_revision(self.state, self.state.repaired_outline)
            return self.state.repaired_outline
        if not self.state.review.repair_needed:
            return self._complete("repaired_outline", self.state.outline.model_copy(deep=True))
        return await self._execute("repaired_outline", "repair-outline", TeachingOutline,
                                   {**self._outline_context(), "outline": self.state.outline, "review": self.state.review})

    @listen(repair_outline)
    async def write_lecture(self):
        if "markdown" in self.state.completed:
            return self.state.markdown
        self._ensure_spec()
        if self.state.teaching_spec.units:
            from backend.teaching_templates.writer import write_course
            return self._complete("markdown", await write_course(self))
        from backend.workflows.custom_evidence import custom_pdf_source
        # Keep the typed custom handoff independent of the checkpoint. _execute
        # supplies the original request and course settings alongside the summary.
        return await self._execute("markdown", "write-lecture", None, {
            "request": self.state.request.model_copy(deep=True),
            "outline": self.state.repaired_outline.model_copy(deep=True),
            "material": self.state.material.model_copy(deep=True),
            "pdf_source": custom_pdf_source(self.state)})
