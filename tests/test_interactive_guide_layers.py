"""Part 09. Inspect the delivered task without constructing an LLM."""
import pytest

from backend.core.agent_factory import AgentFactory
from backend.core.interactive_guide import interactive_instructions
from backend.models.visual_context import LIMITS
from backend.runtime.agent_runtime import AgentRuntime
from backend.services.interactive_validator import validate_markdown_content
from backend.skills.registry import NAMES
from backend.workflows.models import TeachingRequest


@pytest.fixture
def prepare(monkeypatch):
    monkeypatch.setattr(AgentFactory, "create", staticmethod(lambda **kwargs: None))

    def render(context, **inputs):
        task = "answer-question" if "question" in inputs else "write-lecture"
        _, message = AgentRuntime()._prepare(task, {"student_profile": "{}", **inputs}, context, None)
        assert message.count("双轨可互动内容规范") == 1
        return message.split("双轨可互动内容规范")[1]

    return render


def test_public_protocol_and_limits(monkeypatch):
    for i, key in enumerate(LIMITS):
        monkeypatch.setitem(LIMITS, key, 7000 + i)
    for skill in ("write-lecture", "answer-question"):
        guide = interactive_instructions(skill)
        assert all(str(limit) in guide for limit in LIMITS.values())
        assert all(word in guide for word in (
            "interactive-block", "interactive-visual", "`interactive`", "flow", "bars", "compare",
            "stepper", "quiz", "experiment", "ellipse-rectangle-v1", "JSON", r"\\frac",
            "从 0 开始", "caption", "计算规则", "自包含", "禁止外部依赖", "首次绘制", "每次操作",
            "重置", "window.ProfessorViz.reportState({summary, params, metrics})",
        ))
        assert "专题示例" not in guide
    for skill in NAMES - {"write-lecture", "answer-question"}:
        assert not interactive_instructions(skill, topic="冒泡排序")


@pytest.mark.parametrize("topic, marker", [
    ("冒泡排序", "交换前，比较 4 和 2"),
    ("椭圆内接矩形", '"type":"experiment"'),
    ("浏览器访问网页", '"type":"flow"'),
    ("拉格朗日乘数法", '"type":"bars"'),
    ("进程和线程", '"groups"'),
    ("LEFT JOIN", '"tabs"'),
])
def test_custom_course_one_relevant_valid_example(prepare, topic, marker):
    guide = prepare({"request": TeachingRequest(topic=topic)})
    assert marker in guide
    report = validate_markdown_content(guide)
    assert not report.errors and not report.warnings
    assert report.stats["block_count"] + report.stats["visual_count"] == 1


def test_unit_uses_only_its_own_topic_and_component_feedback(prepare):
    context = dict(unit_index=2, unit=dict(title="史料考证", topics=["出处辨析"]),
                   original_request="冒泡排序", request=dict(topic="椭圆"), pdf_source="浏览器访问",
                   previous_lecture="LEFT JOIN", current_draft="进程和线程", outline={"title": "拉格朗日乘数法"},
                   repair_feedback=["第 8 行 QUIZ_INVALID_ANSWER 解析有误"])
    guide = prepare(context)
    assert "若第二项正确" in guide and "专题示例" not in guide
    assert "第 8 行" not in guide and "QUIZ_INVALID_ANSWER" not in guide
    context.update(unit=dict(title="算法", topics=["Bubble Sort"]), repair_feedback=[])
    guide = prepare(context)
    assert "交换前，比较 4 和 2" in guide and "若第二项正确" not in guide
    assert '"type":"experiment"' not in guide


def test_question_does_not_select_examples_from_history_or_lecture(prepare):
    inputs = dict(lecture_content="冒泡排序", section_title="网页访问", chat_history="拉格朗日乘数")
    plain = prepare({}, question="可以再讲一遍吗？", **inputs)
    assert "专题示例" not in plain and "本次组件字段提示" not in plain
    targeted = prepare({}, question="椭圆内接矩形如何分步推导？", **inputs)
    assert '"type":"experiment"' in targeted and "highlight 展示关键式" in targeted
    assert "冒泡排序" not in targeted
