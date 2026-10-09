"""Compatibility adapter for practice Skills."""
from backend.runtime.agent_manager import AgentManager


class PracticeCrew:
    generate = staticmethod(AgentManager.practice)
    evaluate = staticmethod(AgentManager.evaluate)
