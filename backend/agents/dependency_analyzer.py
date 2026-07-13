from backend.agents.base_agent import BaseProfessorAgent
from backend.core.prompt_loader import PromptLoader


class DependencyAnalyzerAgent(BaseProfessorAgent):

    role = "Dependency Analyzer"

    goal = PromptLoader.load(
        "dependency/goal.md"
    )

    backstory = PromptLoader.load(
        "dependency/backstory.md"
    )

    max_iter = 5