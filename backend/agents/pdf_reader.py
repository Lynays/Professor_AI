from crewai_tools import PDFSearchTool

from backend.agents.base_agent import BaseProfessorAgent


class PdfReaderAgent(BaseProfessorAgent):

    role = "PDF Reader"

    goal = """
Read the uploaded PDF.

Extract

Core Concepts

Definitions

Formula

Examples

Exercises

Supplementary Materials
"""

    backstory = """
You are an expert technical document analyst.

You identify the hierarchy of knowledge inside
educational material and never miss important concepts.
"""

    max_iter = 8

    tools = [
        PDFSearchTool(
            config=dict(
                embedder=dict(
                    provider="huggingface",
                    config=dict(
                        model="intfloat/multilingual-e5-small",
                    ),
                ),
            )
        )
    ]