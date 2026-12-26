"""Capability facade; framework construction stays behind this boundary."""


class _LectureRuntime:
    """Select resources before state migration. CrewAI registers steps on LectureFlow itself."""

    def __init__(self, task_callback):
        from backend.workflows.lecture_flow import LectureFlow
        self._flow = LectureFlow.build(task_callback=task_callback)

    def restore(self, state=None, checkpoint=None):
        from backend.runtime.agent_runtime import AgentRuntime
        if state is not None:
            # A journal read carries job metadata separately from checkpoint fields.
            # Never infer a prompt version from a template or workflow version.
            version = getattr(state, "prompt_version", state.get("prompt_version", "v1"))
            self._flow._runner = AgentRuntime(version)
        self._flow.restore(state, checkpoint)
        return self

    def __getattr__(self, name):
        return getattr(self._flow, name)


class AgentManager:
    @staticmethod
    def lecture(task_callback=None):
        return _LectureRuntime(task_callback)

    @staticmethod
    def qa():
        from backend.runtime.agent_runtime import SkillInvocation
        return SkillInvocation("answer-question")

    @staticmethod
    def practice():
        from backend.runtime.agent_runtime import SkillInvocation
        from backend.models.ai_models import GeneratedPractice
        return SkillInvocation("generate-practice", GeneratedPractice)

    @staticmethod
    def evaluate():
        from backend.runtime.agent_runtime import SkillInvocation
        from backend.models.ai_models import Evaluation
        return SkillInvocation("evaluate-answers", Evaluation)

    @staticmethod
    def profile():
        from backend.runtime.agent_runtime import SkillInvocation
        from backend.models.ai_models import LearningProfile
        return SkillInvocation("update-learning-profile", LearningProfile)
