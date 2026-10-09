---
name: analyze-material
description: Extract concepts and examples from supplied textbook text.
metadata:
  agent: material-analyst
  role: PDF Reader
  max-iterations: '8'
---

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

## Output contract

{
    "core_concepts":[],
    "definitions":[],
    "formulas":[],
    "examples":[],
    "practices":[],
    "supplementary_materials":[]
}
