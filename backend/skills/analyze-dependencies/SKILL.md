---
name: analyze-dependencies
description: Identify prerequisite concepts and their teaching order.
metadata:
  agent: course-designer
  role: Dependency Analyzer
  max-iterations: '5'
---

Analyze prerequisite knowledge required for the concepts extracted from the PDF.

Determine:

- prerequisite concepts
- missing foundations
- recommended teaching order

Focus on conceptual dependency rather than document order.

## Output contract

{
    "required_prerequisites":[],
    "must_explain_before_main_topic":[],
    "recommended_order":[]
}

## Read-only teaching resources

- `../../prompts/dependency/goal.md`
- `../../prompts/dependency/backstory.md`
