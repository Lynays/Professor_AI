from crewai import Crew
from crewai import Process

from backend.agents.request_understander import RequestUnderstanderAgent
from backend.agents.pdf_reader import PdfReaderAgent
from backend.agents.dependency_analyzer import DependencyAnalyzerAgent
from backend.agents.outline_builder import OutlineBuilderAgent
from backend.agents.outline_checker import OutlineCheckerAgent
from backend.agents.repair_agent import RepairAgent
from backend.agents.lecturer import LecturerAgent

from backend.tasks.request_understand_task import RequestUnderstandTask
from backend.tasks.pdf_reader_task import PdfReaderTask
from backend.tasks.dependency_analysis_task import DependencyAnalysisTask
from backend.tasks.outline_builder_task import OutlineBuilderTask
from backend.tasks.outline_checker_task import OutlineCheckerTask
from backend.tasks.repair_task import RepairTask
from backend.tasks.lecturer_task import LecturerTask


class LectureCrew:

    @staticmethod
    def build(task_callback=None):

        request_agent = RequestUnderstanderAgent.build()

        pdf_agent = PdfReaderAgent.build()

        dependency_agent = DependencyAnalyzerAgent.build()

        outline_agent = OutlineBuilderAgent.build()

        checker_agent = OutlineCheckerAgent.build()

        repair_agent = RepairAgent.build()

        lecturer_agent = LecturerAgent.build()

        request_task = RequestUnderstandTask.build(
            request_agent
        )

        pdf_task = PdfReaderTask.build(
            pdf_agent
        )

        dependency_task = DependencyAnalysisTask.build(
            dependency_agent,
            pdf_task
        )

        outline_task = OutlineBuilderTask.build(
            outline_agent,
            request_task,
            pdf_task,
            dependency_task
        )

        checker_task = OutlineCheckerTask.build(
            checker_agent,
            outline_task,
            pdf_task
        )

        repair_task = RepairTask.build(
            repair_agent,
            outline_task,
            checker_task
        )

        lecturer_task = LecturerTask.build(
            lecturer_agent,
            outline_task,
            repair_task,
            request_task
        )

        return Crew(

            agents=[

                request_agent,

                pdf_agent,

                dependency_agent,

                outline_agent,

                checker_agent,

                repair_agent,

                lecturer_agent

            ],

            tasks=[

                request_task,

                pdf_task,

                dependency_task,

                outline_task,

                checker_task,

                repair_task,

                lecturer_task

            ],

            process=Process.sequential,

            memory=False,

            verbose=False,

            # CrewAI 会在每个 Task 完成时自动调用这个回调，
            # 传入该 Task 的 TaskOutput。我们用它来上报进度。
            task_callback=task_callback

        )
