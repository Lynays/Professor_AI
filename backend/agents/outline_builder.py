from backend.agents.base_agent import BaseProfessorAgent
from backend.core.prompt_loader import PromptLoader


class OutlineBuilderAgent(BaseProfessorAgent):

    role = "Outline Builder"

    goal = PromptLoader.load(
        "outline/goal.md"
    )

    backstory = PromptLoader.load(
        "outline/backstory.md"
    )

    max_iter = 5