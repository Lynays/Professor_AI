from crewai import Task


class ComprehensionCheckTask:

    @staticmethod
    def build(
        agent,
        lecturer_task,
    ) -> Task:

        return Task(

            description="""
Generate a complete post-lecture assessment.

Requirements:

Generate exactly:

- 3 Easy questions
- 2 Medium questions
- 2 Hard questions

Each question must include:

- Question
- Difficulty
- Reference Answer

The assessment should evaluate understanding instead of memorization.
""",

            context=[
                lecturer_task
            ],

            expected_output="""
{
    "questions":[
        {
            "difficulty":"easy",
            "question":"",
            "reference_answer":""
        }
    ]
}
""",

            agent=agent

        )