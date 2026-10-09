"""Legacy capability names delegate to selected teaching Skills."""
from backend.runtime.agent_manager import AgentManager


class InteractionCrew:
    qa = staticmethod(AgentManager.qa)
    generate = staticmethod(AgentManager.practice)
    evaluate = staticmethod(AgentManager.evaluate)
