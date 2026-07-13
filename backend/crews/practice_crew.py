from crewai import Crew
from crewai import Process

from backend.agents.comprehension_checker import ComprehensionCheckerAgent
from backend.agents.answer_evaluator import AnswerEvaluatorAgent
from backend.agents.student_modeler import StudentModelerAgent

from backend.tasks.comprehension_check_task import ComprehensionCheckTask
from backend.tasks.answer_evaluation_task import AnswerEvaluationTask
from backend.tasks.student_modeler_task import StudentModelerTask


class PracticeCrew:

    @staticmethod
    def build(
        lecturer_task,
    ):

        checker = ComprehensionCheckerAgent.build()

        evaluator = AnswerEvaluatorAgent.build()

        modeler = StudentModelerAgent.build()

        question_task = ComprehensionCheckTask.build(
            checker,
            lecturer_task,
        )

        evaluation_task = AnswerEvaluationTask.build(
            evaluator,
            question_task,
        )

        profile_task = StudentModelerTask.build(
            modeler,
            evaluation_task,
        )

        return Crew(

            agents=[
                checker,
                evaluator,
                modeler,
            ],

            tasks=[
                question_task,
                evaluation_task,
                profile_task,
            ],

            process=Process.sequential,

            memory=True,

            verbose=True

        )