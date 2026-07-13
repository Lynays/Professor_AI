from backend.agents.base_agent import BaseProfessorAgent
from backend.core.prompt_loader import PromptLoader


class AnswerEvaluatorAgent(BaseProfessorAgent):

    role = "Answer Evaluator"

    goal = PromptLoader.load(
        "evaluator/goal.md"
    )

    backstory = PromptLoader.load(
        "evaluator/backstory.md"
    )

    max_iter = 5