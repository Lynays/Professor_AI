from crewai import Task


class OutlineBuilderTask:

    @staticmethod
    def build(
        agent,
        request_task,
        pdf_task,
        dependency_task,
    ) -> Task:

        return Task(

            description="""
Build a complete teaching outline.

Student Profile:

{student_profile}

Available Information:

1. User Teaching Request

2. PDF Analysis

3. Dependency Analysis

Requirements:

- Build from prerequisite knowledge to advanced concepts.
- Match the requested teaching depth.
- Cover every important concept.
- Organize the lesson logically.
- Produce a complete lesson flow.
""",

            context=[
                request_task,
                pdf_task,
                dependency_task
            ],

            expected_output="""
{
    "lesson_flow":[
        {
            "title":"",
            "objective":"",
            "concepts":[]
        }
    ]
}
""",

            agent=agent

        )