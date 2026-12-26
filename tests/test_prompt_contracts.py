"""Part 00. Replay application messages without provider calls or persistent course data."""
import json
from pathlib import Path

import pytest
import yaml

from backend.core.interactive_guide import interactive_instructions
from backend.core.model_manager import ModelManager
from backend.runtime.agent_manager import AgentManager
from backend.runtime.agent_runtime import AgentRuntime
from backend.skills.registry import NAMES, PROMPTS, SkillRegistry
from backend.teaching_templates.models import CoursePlan, LectureReview
from backend.teaching_templates.planner import fill_style
from backend.teaching_templates.registry import universal_spec
from backend.teaching_templates.writer import (
    _semantic_failing_indexes, character_count, deterministic_issues, evaluate_unit,
)
from backend.workflows.models import STEPS
from fixtures.prompt_workflow.probe import (
    CELL, CONTEXT, DRAFT, PAGE, PDF, PREVIOUS, REQUEST, SCHEMA, SPEC, Probe, plan,
)
from test_teaching_templates import sample_unit, sized_unit


@pytest.fixture(autouse=True)
def no_provider(monkeypatch):
    def forbidden():
        pytest.fail("Unexpected model construction")
    monkeypatch.setattr(ModelManager, "get_llm", staticmethod(forbidden))


# Prompt directory (goal + backstory), actual response_format, context keys.
COMMON = "original_request teaching_spec"
WRITE = COMMON + " request outline material"
UNIT = WRITE + " pdf_source unit_index unit_count unit previous_lecture repair_feedback writing_instruction"
AUDIT = "lecture teaching_spec units pdf_source review_instruction"
CONTRACTS = {
    "understand-request": ("request", "TeachingRequest", COMMON),
    "analyze-material": (None, "MaterialAnalysis", COMMON),
    "plan-teaching-course": (None, "CoursePlan", "original_request teaching_style request material "
                             "pdf_source student_profile unit_budgets validation_feedback"),
    "analyze-dependencies": ("dependency", "Dependencies", COMMON + " request material"),
    "build-outline": ("outline", "TeachingOutline", COMMON + " request material dependencies"),
    "check-outline": ("checker", "OutlineReview", COMMON + " request material dependencies outline"),
    "repair-outline": ("repair", "TeachingOutline", COMMON + " request material dependencies outline review"),
    "write-lecture": ("lecturer", None, WRITE + " pdf_source"),
    "review-teaching-course": (None, "LectureReview", AUDIT),
    "review-lecture": (None, "LectureReview", AUDIT),
    "answer-question": ("qa", None, ""),
    "generate-practice": (None, "GeneratedPractice", ""),
    "evaluate-answers": (None, "Evaluation", ""),
    "update-learning-profile": ("stu", "LearningProfile", ""),
}


def check_message(call, course_role="", version="v2"):
    skill = SkillRegistry.load(call.name, version)
    folder, schema_name, keys = CONTRACTS[call.name]
    paths = [PROMPTS / folder / file for file in ("goal.md", "backstory.md")] if folder else []
    if call.name == "write-lecture":
        paths.append(PROMPTS / "lecture.md")
        if "unit_index" in call.context:
            keys = UNIT
            if call.context["repair_feedback"]:
                keys += " current_draft"
    if version == "v2":
        paths = ([PROMPTS / folder / "backstory.md"] if folder in
                 ("request", "outline", "checker", "repair", "lecturer", "stu") else [])
        paths.append(PROMPTS / "v2/boundaries.md")
        if call.name == "plan-teaching-course":
            keys = keys.replace("teaching_style", "teaching_spec")
        if call.name.startswith("review-"):
            keys = "lecture " + COMMON + " pdf_source review_instruction"
            if "continuity_check" in call.context:
                keys += " continuity_check"
                assert call.context["continuity_check"]["changed_units"] == [2]
        if call.name in ("answer-question", "generate-practice", "evaluate-answers"):
            keys = COMMON
        if call.context.get("teaching_spec", {}).get("adaptive"):
            course_role = ""
        assert "## Read-only teaching resources" not in call.body
        assert ("For QA, practice and grading" in call.body) == (call.name in (
            "answer-question", "generate-practice", "evaluate-answers"))
    resources = tuple(path.read_text(encoding="utf-8") for path in paths)
    assert skill.resources == resources
    override = course_role and call.name in ("write-lecture", "answer-question")
    if version == "v2" and call.name == "write-lecture":
        modes = yaml.safe_load((PROMPTS.parent / "skills/write-lecture/writing-v2.yaml").read_text(encoding="utf-8"))
        mode = "course"
        if "unit_index" in call.context:
            keys += " continuity"
            mode = "revision" if "current_draft" in call.context else "unit"
        expected = modes[mode]
        assert call.goal == expected["goal"]
        assert call.role == (f"{expected['role']} · {course_role}" if override else expected["role"])
        assert call.backstory == expected["background"] + "\n\n" + resources[-1]
        assert call.body.startswith(expected["task"])
    else:
        assert call.backstory == ("\n\n".join(resources) or "你是严谨的教学助手，只根据提供的材料工作。")
        assert call.goal == skill.description
        assert call.role == (course_role if override else skill.role)
    assert set(call.context) == set(keys.split())
    body = call.body
    assert body.count(SPEC) == (version == "v1" and call.name != "update-learning-profile")
    assert body.count(CONTEXT) == bool(keys)
    if keys:
        label = SPEC if version == "v1" else "Follow the frozen teaching_spec"
        assert body.index(label) < body.index(CONTEXT)
    if schema_name:
        assert call.response_format.__name__ == schema_name
        assert body.count(SCHEMA) == 1
        assert json.loads(body.split(SCHEMA)[1]) == call.response_format.model_json_schema()
        assert "双轨可互动内容规范" not in body
    else:
        assert call.response_format is None and SCHEMA not in body
        guide = interactive_instructions(call.name)
        assert guide and body.endswith("\n\n" + guide)
        assert body.count("双轨可互动内容规范") == 1


def sequence(mode, pdf, repair=False):
    names = ["understand-request"]
    if pdf:
        names.append("analyze-material")
    if mode == "adaptive":
        names.append("plan-teaching-course")
    names.extend(["analyze-dependencies", "build-outline", "check-outline"])
    if repair:
        names.append("repair-outline")
    if mode == "custom":
        return names + ["write-lecture"]
    review = "review-teaching-course" if mode == "adaptive" else "review-lecture"
    return names + [f"write-lecture/{i}" for i in range(1, 7)] + [review]


@pytest.mark.parametrize("version", ["v1", "v2"])
@pytest.mark.parametrize("mode,pdf,count", [
    ("custom", False, 5), ("custom", True, 6),
    ("adaptive", False, 12), ("adaptive", True, 13), ("fixed", True, 12), ("fixed", False, 11),
])
def test_delivery(monkeypatch, mode, pdf, count, version):
    probe = Probe(monkeypatch)
    state = probe.run(mode, PDF if pdf else "", runner=AgentRuntime(version))
    assert len(probe.messages) == count
    assert [m.label for m in probe.messages] == sequence(mode, pdf)
    assert state.completed == list(STEPS)
    assert probe.progress == [getattr(state, step) for step in STEPS]
    assert state.repaired_outline == state.outline
    if mode != "custom":
        assert len(state.lecture_parts) == 6 and state.lecture_review.passed
        assert state.lecture_audits == 1 and not state.review_incomplete

    for call in probe.messages:
        check_message(call, state.teaching_spec.role, version)
        assert "synthetic/course.pdf" not in call.body
        name = call.name
        unit = call.context.get("unit_index", 0)
        has_source = pdf and name in ("analyze-material", "plan-teaching-course", "write-lecture",
                                      "review-teaching-course", "review-lecture")
        request = (3 if mode == "custom" else 5) + (name == "understand-request") - name.startswith("review-")
        if version == "v2":
            request = 1
            assert REQUEST in call.context["original_request"]
            assert all(REQUEST not in layer for layer in (call.role, call.goal, call.backstory))
            assert call.body.count('"raw_request":') == 0
            assert call.body.count('"teaching_spec":') == 1
        profile = name in ("understand-request", "plan-teaching-course", "build-outline", "write-lecture")
        previous = unit > 1 or name.startswith("review-")
        assert call.counts() == (request, int(has_source), int(has_source), int(profile), int(previous), 0), call.label
        if has_source and name != "analyze-material":
            assert call.context["pdf_source"] == PDF
        if unit:
            assert call.context["previous_lecture"] == "\n\n".join(state.lecture_parts[:unit - 1])


def test_outline_repair_and_post_course_skills(monkeypatch):
    probe = Probe(monkeypatch, "outline")
    one_page = "[Page 1]\n平均变化率 SINGLE6284"
    state = probe.run(pdf_text=one_page)
    assert [m.label for m in probe.messages] == sequence("adaptive", True, repair=True)
    assert len(probe.progress) == 7 and state.outline != state.repaired_outline
    repair = next(m for m in probe.messages if m.name == "repair-outline")
    assert repair.context["review"]["repair_needed"]
    assert repair.counts() == (1, 0, 0, 0, 0, 0)
    assert one_page in probe.messages[1].body
    for call in probe.messages:
        if "pdf_source" in call.context:
            assert call.context["pdf_source"] == one_page
        assert CELL not in call.body
    assert probe.messages[-2].context["outline"] == state.repaired_outline.model_dump()
    course = state.teaching_spec.model_dump()
    AgentManager.qa().kickoff(dict(lecture_content="# 函数", section_title="函数", chat_history="[]",
                                   question="函数是什么？", teaching_spec=course))
    AgentManager.practice().kickoff(dict(lecture_markdown="# 函数", teaching_spec=course))
    AgentManager.evaluate().kickoff(dict(student_answers="[]", teaching_spec=course))
    AgentManager.profile().kickoff(dict(evidence="{}"))
    assert set(CONTRACTS) == NAMES
    assert {m.name for m in probe.messages} == NAMES - {"review-lecture"}
    for call in probe.messages:
        check_message(call, course["role"])


@pytest.mark.parametrize("scenario", ["rule", "semantic"])
def test_unit_retry(monkeypatch, scenario):
    probe = Probe(monkeypatch, scenario)
    state = probe.run()
    expected = sequence("adaptive", True)
    if scenario == "rule":
        expected.insert(expected.index("write-lecture/2") + 1, "write-lecture/2")
        assert any(s["pending_unit_repair"] == 1 for s in probe.snapshots)
        assert state.lecture_audits == 1
    else:
        expected.extend(["write-lecture/2", "review-teaching-course"])
        assert state.lecture_audits == 2 and state.repaired_units == [1]
        assert DRAFT in probe.messages[-3].context["lecture"]
    assert [m.label for m in probe.messages] == expected
    assert len(probe.progress) == 7 and DRAFT not in state.markdown
    first, retry = [m for m in probe.messages if m.label == "write-lecture/2"]
    assert not first.context["repair_feedback"] and retry.context["repair_feedback"]
    assert PREVIOUS in retry.context["previous_lecture"]
    assert DRAFT in retry.context["current_draft"] and retry.body.count(DRAFT) == 1
    assert DRAFT not in retry.context["previous_lecture"]
    for call in probe.messages:
        check_message(call, state.teaching_spec.role)


def test_checkpoint_v1(monkeypatch):
    path = Path(__file__).parent / "fixtures/prompt_workflow/checkpoint-v1.json"
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    probe = Probe(monkeypatch)
    state = probe.run(checkpoint=snapshot)
    assert state.version == 2 and state.completed == list(STEPS)
    assert [m.label for m in probe.messages] == ["build-outline", "check-outline", "write-lecture"]
    assert len(probe.progress) == 4 and state.markdown
    for call in probe.messages:
        check_message(call)
        assert REQUEST in call.body


def test_fixed_snapshot_resumes_without_rewriting(monkeypatch):
    original = Probe(monkeypatch)
    course = original.run("fixed")
    snapshot = next(s for s in original.snapshots if len(s["lecture_parts"]) == 2)
    del snapshot["teaching_spec"]["adaptive"], snapshot["teaching_spec"]["resolved"]
    resumed = Probe(monkeypatch)
    state = resumed.run(checkpoint=snapshot)
    assert len(resumed.progress) == 1 and state.markdown == course.markdown
    assert resumed.messages == original.messages[-5:]


@pytest.mark.parametrize("retry", [False, True])
def test_real_executor_receives_prepared_task(monkeypatch, retry):
    """One application invocation can involve multiple framework LLM calls."""
    import asyncio
    from crewai.llms.base_llm import BaseLLM
    from backend.workflows.models import TeachingRequest
    from fixtures.prompt_workflow.probe import inputs

    data = inputs("adaptive", "")
    context = {"original_request": data["user_request"], "teaching_spec": data["teaching_spec"]}
    runtime = AgentRuntime()
    with monkeypatch.context() as patch:
        probe = Probe(patch)
        expected = asyncio.run(runtime.arun("understand-request", data, context, TeachingRequest))
    task, = probe.messages
    check_message(task)
    delivered = []

    class OfflineLLM(BaseLLM):
        def supports_function_calling(self):
            return False

        def call(self, messages, **kwargs):
            delivered.append(messages if isinstance(messages, str) else
                             "\n".join(message["content"] for message in messages))
            if retry and len(delivered) == 1:
                return "Final Answer: incomplete response"
            return expected.model_dump_json()

        async def acall(self, messages, **kwargs):
            return self.call(messages, **kwargs)

    # Restore the real factory for the second run, replacing only its LLM.
    monkeypatch.setattr(ModelManager, "get_llm", lambda: OfflineLLM(model="test-llm"))
    actual = asyncio.run(runtime.arun("understand-request", data, context, TeachingRequest))
    assert actual == expected
    assert len(delivered) == (2 if retry else 1)
    if retry:
        assert "incomplete response" in delivered[1] and REQUEST not in delivered[1]
    prompt = delivered[0]
    assert task.body in prompt
    assert prompt.count(REQUEST) == 1
    for part in (task.role, task.goal, task.backstory):
        assert part in prompt


@pytest.fixture
def spec():
    return fill_style(universal_spec("微积分入门"), CoursePlan.model_validate(plan()))


def test_review_conflict(spec):
    assert spec.units[0].goal_ids == ["G0"]
    parts = [sample_unit(spec, i) for i in range(6)]
    assert not deterministic_issues(parts, spec)
    review = LectureReview(
        coverage_ok=False, scope_ok=False, examples_ok=False, coherence_ok=False,
        missing_goal_ids=["G0"], issues=["第 1 单元来源有误"], affected_units=[1], unit_scores=[88] * 6,
    )
    selected = _semantic_failing_indexes(review, parts, spec)
    assert not review.passed and selected == [0]


def test_custom_pdf_evidence(monkeypatch):
    probe = Probe(monkeypatch)
    probe.run("custom")
    reader, writer = probe.messages[1], probe.messages[-1]
    assert reader.name == "analyze-material" and PDF in reader.body
    assert writer.name == "write-lecture" and CELL not in json.dumps(writer.context["material"])
    assert "synthetic/course.pdf" not in writer.body
    evidence = (PAGE, "[Page 2]", "时间 (s)", "距离 (m)", CELL)
    assert all(value in writer.body for value in evidence)


@pytest.mark.parametrize("case", ["h2-only", "leading-prose", "short", "early-term", "placeholder"])
def test_unit_boundaries(spec, case):
    index, previous = 0, []
    text = sized_unit(spec, 0, 1100)
    if case == "h2-only":
        text = "#" + text
    elif case == "leading-prose":
        text = "课程前言\n" + text
    elif case == "short":
        text = sized_unit(spec, 0, 700)
    elif case == "early-term":
        index, previous = 1, [text]
        spec.units[1].introduce_terms = spec.units[0].introduce_terms
        spec.units[0].introduce_terms = []
        text = "## 极限\n" + "例" * 1600
    elif case == "placeholder":
        text = text.replace(spec.terms[0].explanation, "？")
        assert "）：？" in text.replace("**", "")

    ev = evaluate_unit(text, spec.units[index], index, previous, spec)
    if case == "short":
        assert character_count(text) == 700 and spec.units[0].min_chars == 1000
        assert ev.score == 0.88 and ev.passed
        assert any("700" in issue and "1000" in issue for issue in ev.issues)
        return

    assert ev.issues
    if case in ("h2-only", "leading-prose"):
        assert ev.score == 0.925 and not ev.passed
        assert any("一级标题" in issue for issue in ev.blocking_issues)
    elif case == "early-term":
        assert ev.breakdown["term_coverage"] == 0
        assert any("前文已定义" in issue and "不重复" in issue for issue in ev.issues)
    else:
        assert ev.breakdown["term_format"] < 1 and not ev.passed
