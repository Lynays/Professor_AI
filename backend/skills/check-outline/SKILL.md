---
name: check-outline
description: Review coverage, depth and ordering without rewriting the outline.
metadata:
  agent: course-designer
  role: Outline Quality Checker
  max-iterations: '5'
---

Review the teaching outline.

Verify:

- Complete concept coverage
- Correct teaching order
- Appropriate teaching depth
- Redundant sections
- Missing sections

Provide detailed feedback.

Do not repair the outline.

## Output contract

{
    "coverage_score":0,
    "ordering_ok":true,
    "depth_ok":true,
    "redundancy_found":false,
    "missing_topics":[],
    "repair_needed":true,
    "repair_suggestions":[]
}

## Read-only teaching resources

- `../../prompts/checker/goal.md`
- `../../prompts/checker/backstory.md`
