from backend.agents.base_agent import BaseProfessorAgent
from backend.core.prompt_loader import PromptLoader


class OutlineCheckerAgent(BaseProfessorAgent):

    role = "Outline Checker"

    goal = PromptLoader.load(
        "checker/goal.md"
    )

    backstory = PromptLoader.load(
        "checker/backstory.md"
    )

    max_iter = 5