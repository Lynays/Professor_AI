---
name: build-outline
description: Build a progressive course outline from the supplied analyses.
metadata:
  agent: course-designer
  role: Outline Builder
  max-iterations: '5'
---

Build a complete teaching outline.

Student Profile:

{student_profile}

Available Information:

1. User Teaching Request

2. PDF Analysis

3. Dependency Analysis

Requirements:

- Build from prerequisite knowledge to advanced concepts.
- Match the requested teaching depth.
- Cover every important concept.
- Organize the lesson logically.
- Produce a complete lesson flow.

## Output contract

{
    "lesson_flow":[
        {
            "title":"",
            "objective":"",
            "concepts":[]
        }
    ]
}

## Read-only teaching resources

- `../../prompts/outline/goal.md`
- `../../prompts/outline/backstory.md`
