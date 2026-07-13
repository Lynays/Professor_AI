from crewai import Task


class DependencyAnalysisTask:

    @staticmethod
    def build(
        agent,
        pdf_reader_task
    ):

        return Task(

            description="""
Analyze prerequisite knowledge required for the concepts extracted from the PDF.

Determine:

- prerequisite concepts
- missing foundations
- recommended teaching order

Focus on conceptual dependency rather than document order.
""",

            context=[
                pdf_reader_task
            ],

            expected_output="""
{
    "required_prerequisites":[],
    "must_explain_before_main_topic":[],
    "recommended_order":[]
}
""",

            agent=agent

        )