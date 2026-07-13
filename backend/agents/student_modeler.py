from backend.agents.base_agent import BaseProfessorAgent
from backend.core.prompt_loader import PromptLoader


class StudentModelerAgent(BaseProfessorAgent):

    role = "Student Modeler"

    goal = PromptLoader.load(
        "stu/goal.md"
    )

    backstory = PromptLoader.load(
        "stu/backstory.md"
    )

    max_iter = 5