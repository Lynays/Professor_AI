from crewai import Task


class StudentModelerTask:

    @staticmethod
    def build(
        agent,
        evaluation_task,
    ) -> Task:

        return Task(

            description="""
Update the student profile.

Analyze:

- Current lecture
- QA history
- Practice evaluation

Update:

- Mastered Concepts
- Weak Concepts
- Difficulty Recommendation
- Learning Style
""",

            context=[
                evaluation_task
            ],

            expected_output="""
{
    "mastered":[],
    "weak":[],
    "recommended_difficulty":"",
    "learning_style":""
}
""",

            agent=agent

        )