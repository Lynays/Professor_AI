"""Legacy construction adapter for the recoverable lecture Flow."""
from backend.runtime.agent_manager import AgentManager


class LectureCrew:
    @staticmethod
    def build(task_callback=None):
        return AgentManager.lecture(task_callback=task_callback)
