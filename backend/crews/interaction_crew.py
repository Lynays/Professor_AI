from crewai import Crew, Process, Task
from backend.core.agent_factory import AgentFactory
from backend.models.ai_models import GeneratedPractice, Evaluation


class InteractionCrew:
    @staticmethod
    def build(role, description, expected, schema=None):
        agent = AgentFactory.create(role=role, goal=expected,
                                    backstory="你是严谨的中文教学助手。只根据提供的材料工作。",
                                    verbose=False)
        task = Task(agent=agent, description=description,
                    expected_output=expected, **({"output_pydantic": schema} if schema else {}))
        return Crew(agents=[agent], tasks=[task], process=Process.sequential,
                    memory=False, verbose=False)

    @classmethod
    def qa(cls):
        return cls.build("Lecture Assistant", """
根据课程材料回答学生问题，使用中文 Markdown。不知道时明确说明，不编造材料。
课程材料：{lecture_content}
章节：{section_title}
最近问答：{chat_history}
问题：{question}
""", "准确、清晰的中文回复")

    @classmethod
    def generate(cls):
        return cls.build("Assessment Designer", """
根据讲义生成恰好 7 道理解和应用题：3 easy、2 medium、2 hard。
每题包含 difficulty、knowledge_point、question、reference_answer。
讲义：{lecture_markdown}
""", "包含 questions 数组的 JSON", GeneratedPractice)

    @classmethod
    def evaluate(cls):
        return cls.build("Answer Evaluator", """
对提供的全部题目和学生答案逐题评分。不要生成新题。
每题分数为 0～100；空答案为 0 分。必须原样返回每个 question_id。
每题提供 score、explanation、improvement，并给出总体 explanation。
题目、参考答案、学生答案：{student_answers}
""", "包含 questions 和 explanation 的 JSON", Evaluation)
