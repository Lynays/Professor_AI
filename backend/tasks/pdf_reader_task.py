from crewai import Task


class PdfReaderTask:

    @staticmethod
    def build(agent):

        return Task(

            description="""
Analyze the supplied PDF text. If none was supplied, return empty arrays; do not invent a document.

PDF Path:

{pdf_content}

Extract:

- Core Concepts
- Definitions
- Formulas
- Examples
- Practice Problems
- Supplementary Materials

The analysis should preserve the logical structure of the original document.
""",

            expected_output="""
{
    "core_concepts":[],
    "definitions":[],
    "formulas":[],
    "examples":[],
    "practices":[],
    "supplementary_materials":[]
}
""",

            agent=agent

        )