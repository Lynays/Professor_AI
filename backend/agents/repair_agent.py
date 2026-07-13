from backend.agents.base_agent import BaseProfessorAgent
from backend.core.prompt_loader import PromptLoader


class RepairAgent(BaseProfessorAgent):

    role = "Outline Repair Specialist"

    goal = PromptLoader.load(
        "repair/goal.md"
    )

    backstory = PromptLoader.load(
        "repair/backstory.md"
    )

    max_iter = 5