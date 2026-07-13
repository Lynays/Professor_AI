from crewai import Task


class RequestUnderstandTask:

    @staticmethod
    def build(agent: any) -> Task:

        return Task(

            description="""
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
""",

            expected_output="""
{
    "topic":"",
    "target_audience":"",
    "teaching_style":"",
    "depth":"",
    "special_requirements":[]
}
""",

            agent=agent

        )