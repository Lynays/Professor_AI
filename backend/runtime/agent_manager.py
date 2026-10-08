"""Capability facade; framework construction stays behind this boundary."""


class AgentManager:
    @staticmethod
    def lecture(task_callback=None):
        from backend.workflows.lecture_flow import LectureFlow
        return LectureFlow.build(task_callback=task_callback)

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
