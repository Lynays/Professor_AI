from crewai import Crew
from crewai import Process

from backend.agents.student_modeler import StudentModelerAgent
from backend.tasks.student_profile_task import StudentProfileTask


class ProfileCrew:

    @staticmethod
    def build():

        agent = StudentModelerAgent.build()

        task = StudentProfileTask.build(agent)

        return Crew(

            agents=[
                agent
            ],

            tasks=[
                task
            ],

            process=Process.sequential,

            memory=False,

            verbose=False

        )