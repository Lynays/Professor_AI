from backend.agents.base_agent import BaseProfessorAgent


class PdfReaderAgent(BaseProfessorAgent):
    role = "PDF Reader"
    goal = "分析已提取的教材文本，识别核心概念、定义、公式、示例与练习。无教材时不要虚构来源。"
    backstory = "你是技术教材分析专家，保留页码来源与概念结构。"
    max_iter = 8
