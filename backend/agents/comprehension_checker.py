from backend.agents.base_agent import BaseProfessorAgent
from backend.core.prompt_loader import PromptLoader


class ComprehensionCheckerAgent(BaseProfessorAgent):

    role = "Comprehension Checker"

    goal = PromptLoader.load(
        "practice/goal.md"
    )

    backstory = PromptLoader.load(
        "practice/backstory.md"
    )

    max_iter = 5