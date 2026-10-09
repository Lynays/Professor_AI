from crewai import Agent

from backend.core.model_manager import ModelManager


class AgentFactory:

    @staticmethod
    def create(
        role: str,
        goal: str,
        backstory: str,
        *,
        tools=None,
        max_iter=5,
        max_rpm=12,
        verbose=False,
    ):

        return Agent(
            role=role,
            goal=goal,
            backstory=backstory,
            llm=ModelManager.get_llm(),
            tools=tools or [],
            verbose=verbose,
            max_iter=max_iter,
            max_rpm=max_rpm,
        )