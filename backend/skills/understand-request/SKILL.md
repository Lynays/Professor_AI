---
name: understand-request
description: Analyze the learning request and explicit student preferences.
metadata:
  agent: course-designer
  role: Request Understander
  max-iterations: '3'
---

Analyze the user's teaching request.

User Request:
{user_request}

Student Profile:

{student_profile}

Extract the following information:

- Topic
- Target Audience
- Teaching Style
- Teaching Depth
- Special Requirements

Do not infer unsupported information.
Return JSON only.

## Output contract

{
    "topic":"",
    "target_audience":"",
    "teaching_style":"",
    "depth":"",
    "special_requirements":[]
}

## Read-only teaching resources

- `../../prompts/request/goal.md`
- `../../prompts/request/backstory.md`
