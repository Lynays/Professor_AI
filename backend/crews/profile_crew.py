"""Compatibility adapter for the evidence-based profile Skill."""
from backend.runtime.agent_manager import AgentManager


class ProfileCrew:
    build = staticmethod(AgentManager.profile)
