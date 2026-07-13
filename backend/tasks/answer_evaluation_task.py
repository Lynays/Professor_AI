from crewai import Task


class AnswerEvaluationTask:

    @staticmethod
    def build(
        agent,
        question_task,
    ) -> Task:

        return Task(

            description="""
Evaluate the student's answers.

Student Answers:

{student_answers}

For every question provide:

- Score
- Correctness
- Detailed Explanation
- Improvement Suggestion

Finally calculate:

Overall Score (%)
""",

            context=[
                question_task
            ],

            expected_output="""
{
    "overall_score":0,

    "questions":[
        {
            "score":0,
            "correct":true,
            "explanation":"",
            "improvement":""
        }
    ]
}
""",

            agent=agent

        )