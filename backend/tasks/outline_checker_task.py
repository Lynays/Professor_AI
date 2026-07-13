from crewai import Task


class OutlineCheckerTask:

    @staticmethod
    def build(
        agent,
        outline_task,
        pdf_task,
    ) -> Task:

        return Task(

            description="""
Review the teaching outline.

Verify:

- Complete concept coverage
- Correct teaching order
- Appropriate teaching depth
- Redundant sections
- Missing sections

Provide detailed feedback.

Do not repair the outline.
""",

            context=[
                outline_task,
                pdf_task
            ],

            expected_output="""
{
    "coverage_score":0,
    "ordering_ok":true,
    "depth_ok":true,
    "redundancy_found":false,
    "missing_topics":[],
    "repair_needed":true,
    "repair_suggestions":[]
}
""",

            agent=agent

        )