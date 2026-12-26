"""Part 06. Exercise delivered messages, persisted evidence and bounded plan corrections."""
import asyncio
import json

import pymupdf
import pytest
from fastapi import HTTPException

from backend.core.structured_output import StructuredOutputError, parse_output
from backend.runtime.agent_runtime import AgentRuntime
from backend.runtime.task_store import TaskStore
from backend.teaching_templates.models import CoursePlan
from backend.teaching_templates.planner import BUDGETS, fill_style
from backend.teaching_templates.registry import course_prompt, course_spec, resolve_request, universal_spec
from backend.workflows.models import MaterialAnalysis, TeachingRequest
from fixtures.prompt_workflow.probe import CONTEXT, Probe, inputs, plan
from test_adaptive_teaching import selection
from test_agent_skills import TeachingRunner
from test_gemini_integration import GEMINI_HOST, GEMINI_MODEL, completion, mock_transport
from test_phase1 import system
from test_teaching_templates import sample_unit

SOURCE = """[Page 1]
实验结果
F=ma
[Source tables, verbatim cells]
[[["时间 (s)", "距离 (m)"], ["3", "11"]]]
[Page 2]
实验结果
条件为质量不变
[Source tables, verbatim cells]
[[["时间 (s)", "距离 (m)"], ["3", "29"]]]
[Page 3]
[Table extraction unavailable; do not invent source table rows.]"""
CELL = dict(source="table", page=2, table=1, row=2, column=2, header="距离 (m)", unit="m", quote="29")
FORMULA = dict(source="formula", page=1, quote="F=ma", condition_page=2, conditions="质量不变")


class AnalysisProbe(Probe):
    material = {}
    bad_plan = None

    async def answer(self, call):
        if call.name == "analyze-material":
            return self.material
        if call.name == "plan-teaching-course" and not call.context["validation_feedback"] and self.bad_plan:
            return self.bad_plan
        return await super().answer(call)

    @property
    def plans(self):
        return [m.context for m in self.messages if m.name == "plan-teaching-course"]


@pytest.mark.parametrize("mode", ["custom", "adaptive"])
@pytest.mark.parametrize("depth", ["", "研究生程度"])
def test_explicit_only_and_conflicting_preferences(monkeypatch, mode, depth):
    text = "讲傅里叶变换" + ("，要求" + depth if depth else "")
    prompt = selection(text) if mode == "adaptive" else text
    data = inputs(mode, "")
    data.update(user_request=text, teaching_spec=resolve_request(prompt).model_dump(), student_profile=json.dumps({
        "user_preferences": {"difficulty": "本科入门"},
        "evidence_based_profile": {"difficulty": "高中基础"},
    }, ensure_ascii=False))
    probe = AnalysisProbe(monkeypatch)
    original = probe.answer

    async def reply(call):
        if call.name == "understand-request":
            return {"topic": "傅里叶变换", "depth": depth}
        return await original(call)

    probe.answer = reply
    state = probe.run(checkpoint=data)
    request = probe.messages[0]
    assert request.context["original_request"] == text and request.body.count(text) == 1
    assert "未指定" in request.body and "推测" in request.body and "明确偏好" in request.body
    assert "本科入门" in request.body and "高中基础" in request.body
    assert state.request.model_dump() == dict(topic="傅里叶变换", depth=depth, target_audience="",
                                              teaching_style="", special_requirements=[])
    assert len(probe.progress) == 7 and len(probe.messages) == (5 if mode == "custom" else 12)
    if probe.plans:
        assert probe.plans[0]["request"] == state.request.model_dump()
        assert probe.plans[0]["student_profile"] == data["student_profile"]
        assert "无教材" in probe.plans[0]["pdf_source"]


def test_resource_versions_and_frozen_snapshot(monkeypatch):
    old = universal_spec("傅里叶变换")
    old_snapshot = course_prompt(old)
    data = inputs("adaptive", SOURCE)
    data.update(user_request=old.raw_request, teaching_spec=course_spec(old_snapshot).model_dump())
    previous = Probe(monkeypatch)
    previous.run(checkpoint=data, runner=AgentRuntime("v2"))
    assert "PDF Path" in previous.messages[1].body and "SQL" in previous.messages[2].body
    assert course_prompt(course_spec(old_snapshot)) == old_snapshot
    current = Probe(monkeypatch)
    current.run(pdf_text=SOURCE)
    assert current.messages[0].context["teaching_spec"]["version"] == 2
    assert resolve_request(selection("主题").replace('"template_version": 1', '"template_version": 2')).version == 2
    for msg in current.messages[:3]:
        for mark in ("PDF Path", "员工", "关系代数", "SQL", "数据库", "employee/department"):
            assert mark not in msg.body + msg.goal + msg.backstory + msg.role
    assert SOURCE in current.messages[1].body and "分页正文" in current.messages[1].body
    assert "条件" in current.messages[1].body and "表头" in current.messages[1].body
    assert "不继承其他课程" in current.messages[2].body


@pytest.mark.parametrize("material,status", [
    ({}, "insufficient"),
    ({"analysis_status": "related"}, "insufficient"),
    ({"analysis_status": "unrelated"}, "insufficient"),
    ({"analysis_status": "unrelated", "reason": "可读内容均超出指定范围"}, "unrelated"),
    ({"core_concepts": ["旧摘要"]}, "unknown"),
])
def test_empty_or_legacy_analysis(monkeypatch, material, status):
    probe = AnalysisProbe(monkeypatch)
    probe.material = material
    readable = SOURCE.partition("[Page 3]")[0]
    state = probe.run(pdf_text=readable)
    assert probe.plans[0]["material"]["analysis_status"] == status
    assert state.material.evidence == [] and probe.plans[0]["pdf_source"] == readable
    assert len(probe.messages) == 13 and len(probe.progress) == 7
    assert MaterialAnalysis.model_validate(state.material.model_dump()) == state.material


def test_table_and_condition_must_match_their_original_page(monkeypatch):
    probe = AnalysisProbe(monkeypatch)
    probe.material = dict(analysis_status="related", evidence=[
        CELL, FORMULA, dict(CELL, page=1, quote="11"), dict(CELL, page=1),
        dict(CELL, page=3), dict(CELL, header="速度"), dict(CELL, unit="kg"),
        dict(CELL, row=3), dict(CELL, column=1), dict(CELL, table=2),
        dict(FORMULA, condition_page=1), dict(FORMULA, conditions=""), dict(CELL, page=77),
    ])
    state = probe.run(pdf_text=SOURCE)
    material = probe.plans[0]["material"]
    assert material == state.material.model_dump() and material["analysis_status"] == "insufficient"
    assert probe.plans[0]["pdf_source"] == SOURCE
    first, second, third, *missing = material["evidence"]
    assert first.items() >= CELL.items() and second.items() >= FORMULA.items()
    assert third["page"] == 1 and third["quote"] == "11"
    assert all(item["source"] == "unverified" and item["reason"] and not item["quote"] for item in missing)
    assert missing[-2]["page"] is None
    assert missing[-1]["page"] == 3 and "提取失败" in missing[-1]["reason"]
    partial = next(s for s in probe.snapshots if s["teaching_spec"]["resolved"] and len(s["completed"]) == 2)
    resumed = AnalysisProbe(monkeypatch)
    restored = resumed.run(checkpoint=partial)
    assert not resumed.plans and restored.material == state.material and restored.pdf_content == SOURCE


def test_extraction_gap_survives_retry_even_if_analysis_omits_it(monkeypatch):
    probe = AnalysisProbe(monkeypatch)
    probe.material = {"analysis_status": "related", "evidence": [CELL]}
    state = probe.run(pdf_text=SOURCE)
    cell, gap = state.material.evidence
    assert cell.quote == "29" and gap.page == 3 and "提取失败" in gap.reason
    admitted = next(s for s in probe.snapshots if s["planning_attempts"] == 1)
    retry = AnalysisProbe(monkeypatch)
    restored = retry.run(checkpoint=admitted)
    assert restored.planning_attempts == 2 and retry.plans == probe.plans
    assert restored.material == state.material and restored.material.analysis_status == "insufficient"


@pytest.mark.parametrize("case,expected", [
    ("invalid_id", "units[2].goal_ids[0]"), ("missing_goal", "goals[2].id"),
    ("duplicate_term", "units[2].introduce_terms[0]"), ("glossary", "terms[1].english"),
    ("order", "units[1].topics[0]"), ("short", "6 个单元"), ("missing", "units"),
    ("type", "units[2].topics[0]"), ("json", "第 2 行第 9 列"),
])
def test_second_plan_gets_only_safe_local_feedback(monkeypatch, case, expected):
    invalid = plan()
    invalid["title"] = "PRIVATE_DRAFT"
    if case == "invalid_id":
        invalid["units"][2]["goal_ids"] = ["G09"]
    elif case == "missing_goal":
        invalid["units"][2]["goal_ids"] = ["G0"]
    elif case == "duplicate_term":
        invalid["units"][2]["introduce_terms"] = invalid["units"][0]["introduce_terms"]
    elif case == "glossary":
        invalid["terms"] *= 2
    elif case == "order":
        invalid["course_order"][1:3] = reversed(invalid["course_order"][1:3])
    elif case == "short":
        invalid["units"].pop()
    elif case == "missing":
        del invalid["units"]
    elif case == "type":
        invalid["units"][2]["topics"][0] = {"bad": "PRIVATE_DRAFT"}
    elif case == "json":
        invalid = '{\n"title":PRIVATE_DRAFT}'
    probe = AnalysisProbe(monkeypatch)
    probe.bad_plan = invalid
    state = probe.run()
    first, retry = probe.plans
    assert first["validation_feedback"] == [] and dict(retry, validation_feedback=[]) == first
    feedback = " ".join(retry["validation_feedback"])
    assert expected in feedback and "完整 CoursePlan" in feedback
    assert not any(key in feedback for key in ("502", "PRIVATE_DRAFT", "Traceback", "input_value"))
    if case == "json":
        assert "units" not in feedback and "goal" not in feedback
    if case == "invalid_id":
        assert "G09" in feedback and "第 3 单元" in feedback
    assert state.planning_attempts == 2 and len(probe.progress) == 7 and len(probe.messages) == 14
    assert [(u.min_chars, u.max_chars) for u in state.teaching_spec.units] == BUDGETS
    exhausted = next(s for s in probe.snapshots if s["planning_attempts"] == 2)
    resume = AnalysisProbe(monkeypatch)
    with pytest.raises(HTTPException, match="主题课程规划"):
        resume.run(checkpoint=exhausted)
    assert not resume.messages


def test_generic_parser_keeps_public_error():
    with pytest.raises(StructuredOutputError) as error:
        parse_output({}, TeachingRequest)
    assert error.value.status_code == 502 and error.value.detail == "AI 返回的数据格式无效，请重试"
    with pytest.raises(StructuredOutputError):
        parse_output({"topic": "   "}, TeachingRequest)


def test_web_upload_through_sdk_and_retry(system, monkeypatch):
    """Real admission, PDF extraction, CrewAI, SDK serialization and SSE. No provider network."""
    client, sessions, _ = system
    topic = "讲变化率，研究生程度"
    prompt = selection(topic).replace("\n", "\r\n")
    spec = fill_style(resolve_request(prompt), CoursePlan.model_validate(plan()))
    with pymupdf.open() as doc:
        for value in ("11", "29"):
            page = doc.new_page()
            page.insert_text((50, 40), "Experiment")
            for x in (50, 150, 250):
                page.draw_line((x, 60), (x, 120))
            for y in (60, 90, 120):
                page.draw_line((50, y), (250, y))
            for x, y, text in ((60, 80, "time (s)"), (160, 80, "distance (m)"), (60, 110, "3"), (160, 110, value)):
                page.insert_text((x, y), text)
        pdf = doc.tobytes()
    calls = []
    runner = TeachingRunner()

    def respond(request):
        assert request.url.host == GEMINI_HOST
        body = json.loads(request.content)
        name = body.get("response_format", {}).get("json_schema", {}).get("name")
        message = "\n".join(m["content"] for m in body["messages"])
        ctx = json.JSONDecoder().raw_decode(message.split(CONTEXT, 1)[1])[0]
        calls.append((name, message, ctx))
        if name == "TeachingRequest":
            reply = dict(topic="变化率", target_audience="", teaching_style="", depth="研究生程度",
                         special_requirements=[])
        elif name == "MaterialAnalysis":
            reply = dict(analysis_status="related", evidence=[dict(CELL, header="distance (m)")])
        elif name == "CoursePlan":
            reply = plan()
            if not ctx["validation_feedback"]:
                reply["units"][2]["goal_ids"] = ["G09"]
        elif name == "LectureReview":
            reply = dict(coverage_ok=True, scope_ok=True, examples_ok=True, coherence_ok=True, unit_scores=[95]*6)
        elif name is None:
            return completion(GEMINI_MODEL, "Final Answer: " + sample_unit(spec, ctx["unit_index"] - 1))
        else:
            skill = {"Dependencies": "analyze-dependencies", "TeachingOutline": "build-outline",
                     "OutlineReview": "check-outline"}[name]
            reply = asyncio.run(runner.arun(skill, {}))
        return completion(GEMINI_MODEL, json.dumps(reply, ensure_ascii=False))

    mock_transport(monkeypatch, respond)
    assert client.put("/api/profile", json={"difficulty": "本科入门"}).status_code == 200
    task = client.post("/api/lecture", data=dict(prompt=prompt, model=GEMINI_MODEL, provider="gemini",
                                                 api_key="synthetic-key"),
                       files={"pdf": ("two-pages.pdf", pdf, "application/pdf")}).json()["task_id"]
    stream = client.get(f"/api/lecture/stream/{task}").text
    events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    assert [e["index"] for e in events if e["type"] == "step"] == list(range(7))
    assert events[-1]["type"] == "result" and "G09" not in stream
    assert [c[0] for c in calls] == ["TeachingRequest", "MaterialAnalysis", "CoursePlan", "CoursePlan",
                                     "Dependencies", "TeachingOutline", "OutlineReview", *([None]*6), "LectureReview"]
    for _, message, ctx in calls[:4]:
        assert message.count(topic) == 1 and ctx["original_request"] == topic
        assert all(mark not in message for mark in ("two-pages.pdf", "PDF Path", "SQL", "关系代数", "员工表"))
    assert "本科入门" in calls[0][1] and "未指定" in calls[0][1]
    assert "[Page 2]" in calls[1][1] and "distance (m)" in calls[1][1]
    retry = calls[3][2]
    assert "units[2].goal_ids[0]" in retry["validation_feedback"][0]
    assert retry["request"]["depth"] == "研究生程度" and "本科入门" in retry["student_profile"]
    saved = TaskStore.for_sessions(sessions).get(task)
    assert saved["state"]["planning_attempts"] == 2 and saved["state"]["teaching_spec"] == spec.model_dump()
    assert saved["state"]["material"] == retry["material"]
    item, = retry["material"]["evidence"]
    assert item["source"] == "table" and item["page"] == 2 and item["quote"] == "29"
    assert retry["pdf_source"] == saved["state"]["pdf_content"]
