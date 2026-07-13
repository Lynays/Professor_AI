from crewai import Task


class LecturerTask:

    @staticmethod
    def build(
        agent,
        outline_task,
        repair_task,
        request_task,
    ) -> Task:

        return Task(

            description="""
 Deliver a complete university lecture on the assigned topic as though you are teaching a student in a live classroom.
 
 Student Profile:

{student_profile}

    IMPORTANT:
    The entire lesson MUST be written in CHINESE.
    Do NOT use any other language unless explicitly required.
    Requirements:

    - Explain step by step.
    - Use analogies when it truly help students to understanding.
    - Use examples.
    - Explain prerequisites first.
    - Do NOT skip intermediate reasoning.
    - Assume the student's level specified earlier.
    - Guide the student to understand ideas through logical reasoning instead of presenting conclusions directly.

    Negative Constraints:

    To ensure the highest teaching quality, strictly follow the constraints below:
    - Do not write like a textbook, encyclopedia, or reference manual.
    - Do not simply list concepts or knowledge points without explanation.
    - Do not introduce formal definitions before guiding the student through the reasoning behind them.
    - Do not sacrifice technical accuracy for the sake of simplicity.
    - Do not rely heavily on analogies. Use them only when necessary to clarify difficult concepts, and always return to the formal explanation afterward.
    - Do not repeat concepts that have already been sufficiently explained unless they are being connected to new ideas.
    - Do not prioritize covering more topics at the expense of depth and understanding. It is better to explain fewer concepts thoroughly than to cover many superficially.
    - Do not assume the student already understands any technical terminology. Introduce every new term clearly before using it.
    - Do not make large conceptual jumps. Every new idea should build naturally upon previously established knowledge.
    - Do not overwhelm the student with unnecessary details that do not contribute to understanding the core concept.
    - Do not merely describe how a concept, algorithm, protocol, or mechanism works. Always explain why it exists, what problem it solves, and why it was designed that way.
    """,

            context=[
                outline_task,
                repair_task,
                request_task
            ],

            expected_output="""
A complete Markdown lecture.

The lecture should:

- Read like a real university lecture.
- Build understanding step by step.
- Use Markdown headings naturally.
- Maintain logical continuity.
- Avoid textbook-style listing.
""",

            agent=agent

        )