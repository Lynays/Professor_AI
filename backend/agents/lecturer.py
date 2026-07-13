from backend.agents.base_agent import BaseProfessorAgent
from backend.core.prompt_loader import PromptLoader


class LecturerAgent(BaseProfessorAgent):

    role = "Professor"

    goal = PromptLoader.load(
        "lecturer/goal.md"
    )

    backstory = PromptLoader.load(
        "lecturer/backstory.md"
    )

    max_iter = 15