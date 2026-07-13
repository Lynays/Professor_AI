from crewai import Task


class StudentProfileTask:

    @staticmethod
    def build(agent):

        return Task(

            description="""
Build or update the student's learning profile.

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
""",

            expected_output="""
{
    "mastered":[],
    "weak":[],
    "misconceptions":[],
    "learning_style":"",
    "preferred_examples":"",
    "difficulty":"",
    "teaching_speed":""
}
""",

            agent=agent

        )