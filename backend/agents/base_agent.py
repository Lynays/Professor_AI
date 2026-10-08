from crewai import Agent

from backend.core.model_manager import ModelManager


class BaseProfessorAgent:

    role = ""
    goal = ""
    backstory = ""

    max_iter = 5

    max_rpm = 12

    tools = []

    @classmethod
    def build(cls):

        return Agent(

            role=cls.role,

            goal=cls.goal,

            backstory=cls.backstory,

            llm=ModelManager.get_llm(),

            tools=cls.tools,

            verbose=False,

            max_iter=cls.max_iter,

            max_rpm=cls.max_rpm

        )