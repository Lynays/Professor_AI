---
name: repair-outline
description: Repair only the issues identified in the outline review.
metadata:
  agent: course-designer
  role: Outline Repair Specialist
  max-iterations: '5'
---

Repair the lesson outline according to the checker report.

If repair_needed == false:

Return the original outline unchanged.

Otherwise:

- Add missing concepts.
- Improve teaching order.
- Remove redundant sections.
- Adjust explanation depth.

Only modify the necessary parts.

## Output contract

A repaired teaching outline.

Return the repaired outline as JSON using the same lesson_flow structure as build-outline.

## Read-only teaching resources

- `../../prompts/repair/goal.md`
- `../../prompts/repair/backstory.md`
