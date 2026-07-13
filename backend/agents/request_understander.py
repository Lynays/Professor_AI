from backend.core.agent_factory import AgentFactory
from backend.core.prompt_loader import PromptLoader


class RequestUnderstanderAgent:

    @staticmethod
    def build():

        return AgentFactory.create(

            role="Request Understander",

            goal=PromptLoader.load(
                "request/goal.md"
            ),

            backstory=PromptLoader.load(
                "request/backstory.md"
            ),

            max_iter=3

        )