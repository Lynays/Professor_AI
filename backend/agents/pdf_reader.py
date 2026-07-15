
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

    collection_name="pdf_reader_sentence_transformer", #避免和以前使用过云端模型的冲突 / Avoid the conflic if you used cloud model before
            config={

                "embedding_model": {

                    "provider": "sentence-transformer",

                    "config": {

                        "model_name": "BAAI/bge-small-en-v1.5"

                    }

                }

            }
        )
    ]