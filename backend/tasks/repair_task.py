from crewai import Task


class RepairTask:

    @staticmethod
    def build(
        agent,
        outline_task,
        checker_task,
    ) -> Task:

        return Task(

            description="""
Repair the lesson outline according to the checker report.

If repair_needed == false:

Return the original outline unchanged.

Otherwise:

- Add missing concepts.
- Improve teaching order.
- Remove redundant sections.
- Adjust explanation depth.

Only modify the necessary parts.
""",

            context=[
                outline_task,
                checker_task
            ],

            expected_output="""
A repaired teaching outline.
""",

            agent=agent

        )