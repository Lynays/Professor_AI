---
name: update-learning-profile
description: Update the student profile only from supplied learning evidence.
metadata:
  agent: student-modeler
  role: Student Modeler
  max-iterations: '5'
---

Build or update the student's learning profile.

Evidence (JSON):
{evidence}

Do not infer mastery from seeing or generating a lecture. Mark mastered only
when supported by correct student answers. Preserve previous evidence-backed
mastery; use the supplied questions, answers and scores. Do not invent evidence.

Available information:

- Student Profile (if exists)

- Lecture Markdown

- Chat History

- Practice Results

Analyze:

1. Concepts fully mastered

2. Concepts partially understood

3. Concepts frequently misunderstood

4. Preferred learning style

5. Preferred explanation style

6. Recommended teaching depth

7. Recommended teaching speed

Return JSON only.

## Output contract

{
    "mastered":[],
    "weak":[],
    "misconceptions":[],
    "learning_style":"",
    "preferred_examples":"",
    "difficulty":"",
    "teaching_speed":""
}

## Read-only teaching resources

- `../../prompts/stu/goal.md`
- `../../prompts/stu/backstory.md`
