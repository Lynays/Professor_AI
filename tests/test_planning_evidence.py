"""Part 06. Exercise delivered messages, persisted evidence and bounded plan corrections."""
import asyncio
import json
from types import SimpleNamespace

import pymupdf
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app import app
from backend.config import settings
from backend.core.model_manager import ModelManager
from backend.core.structured_output import StructuredOutputError, parse_output
from backend.database.models import GenerationTask
from backend.runtime.agent_runtime import AgentRuntime
from backend.runtime.task_store import TaskStore
from backend.teaching_templates.models import CoursePlan
from backend.teaching_templates.planner import BUDGETS, fill_style, plan_course
from backend.teaching_templates.registry import course_prompt, course_spec, resolve_request, universal_spec
from backend.workflows.material_evidence import check_material
from backend.workflows.models import STEP_LABELS, LectureState, MaterialAnalysis, TeachingRequest
from fixtures.prompt_workflow.probe import CONTEXT, Probe, inputs, plan
from test_adaptive_teaching import selection
from test_agent_skills import TeachingRunner
from test_gemini_integration import GEMINI_HOST, GEMINI_MODEL, ROUTER_MODEL, completion, mock_transport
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


@pytest.mark.parametrize("original,fragment", [
    ("y=10", "y=1"), ("x>100", "x>10"), ("12x=6", "2x=6"), ("2y=1", "y=1"),
    ("y=-10", "y=-1"), ("y=+10", "y=+1"), ("−2x=6", "2x=6"), ("- 2x=6", "2x=6"),
    ("+2x=6", "2x=6"), ("y=1.25", "y=1"), ("y=1.25", "y=1.2"), ("0.5x=1", "5x=1"),
    (".5x=1", "5x=1"), ("y=1,200", "y=1"), ("1,200x=1", "200x=1"),
    ("y=1e-3", "y=1"), ("y=-1.2E+10", "y=-1.2E+1"), ("y=10%", "y=10"),
    ("y=10²", "y=10"), ("y=10 + 2", "y=10"), ("y=10/2", "y=10"),
    ("xy=10", "y=10"), ("y=10x", "y=10"), ("y=10π", "y=10"), ("y=1．25", "y=1"),
    ("y=1 − 2", "y=1"), ("－2x=6", "2x=6"), ("＋2x=6", "2x=6"),
    ("y=1 200", "y=1"), ("y=1,200.05", "y=1,200"), ("y=0.01", "y=0.0"),
    ("y=10⁻³", "y=10"), ("x>10⁻³", "x>10"), ("y=10⁺³", "y=10"),
    ("2 x=6", "x=6"), ("−2.5  x=6", "x=6"), ("2\u00a0α=6", "α=6"),
    ("2\u202fx=6", "x=6"), ("2\tx=6", "x=6"),
    ("2\u2009x=6", "x=6"), ("2\u3000x=6", "x=6"), ("y=2 x", "y=2"),
])
def test_formula_and_condition_require_whole_expressions(original, fragment):
    source = f"[Page 1]\n公式：{original}。\n[Page 2]\n条件为{original}，见上页。"
    exact = dict(FORMULA, quote=original, conditions=original)
    material = MaterialAnalysis(analysis_status="related", evidence=[
        exact, dict(exact, quote=fragment), dict(exact, conditions=fragment),
    ])
    checked = check_material(material, source)
    good, bad_formula, bad_condition = checked.evidence
    assert good == material.evidence[0]
    assert checked.analysis_status == "insufficient"
    for missing in (bad_formula, bad_condition):
        assert missing.source == "unverified" and missing.reason and not missing.quote and not missing.conditions


def test_independent_occurrence_after_partial_match():
    source = "[Page 1]\ny=10, then (y=1).\n[Page 2]\nx>100; x>10."
    material = MaterialAnalysis(analysis_status="related", evidence=[dict(FORMULA, quote="y=1", conditions="x>10")])
    assert check_material(material, source) == material


def test_expression_between_prose_and_separate_lines():
    source = "[Page 1]\n2\nx=6 when the condition holds.\n[Page 2]\nx>10⁻³ for this case."
    material = MaterialAnalysis(analysis_status="related", evidence=[dict(FORMULA, quote="x=6", conditions="x>10⁻³")])
    assert check_material(material, source) == material


@pytest.mark.parametrize("header,cell,complete,partial", [
    ("金额（万元）", "29", "万元", "元"),
    ("金额（万元）", "1,200", "万元", "元"),
    ("销售额", "1,200.50万元", "万元", "元"),
    ("销售额", "29亿元", "亿元", "元"),
    ("面积 (m²)", "29", "m²", "m"),
    ("体积 [m³]", "29", "m³", "m"),
    ("密度【kg/m³】", "29", "kg/m³", "kg"),
    ("speed (m/s)", "29", "m/s", "m"),
    ("speed (m/s)", "29", "m/s", "s"),
    ("加速度", "29 m/s²", "m/s²", "m/s"),
    ("m^3", "29", "m^3", "m"),
    ("压力 (MPa)", "29", "MPa", "Pa"),
])
def test_units_require_a_complete_source_label(header, cell, complete, partial):
    tables = [[["时间", header], ["3", cell]]]
    source = "[Page 1]\n[Source tables, verbatim cells]\n" + json.dumps(tables, ensure_ascii=False)
    candidate = dict(CELL, header=header, page=1, quote=cell)
    material = MaterialAnalysis(analysis_status="related", evidence=[
        dict(candidate, unit=complete), dict(candidate, unit=partial),
    ])
    checked = check_material(material, source)
    good, bad = checked.evidence
    assert good == material.evidence[0] and good.quote == cell
    assert bad.source == "unverified" and "单位" in bad.reason and not bad.quote and not bad.unit
    assert checked.analysis_status == "insufficient" and material.analysis_status == "related"


@pytest.mark.parametrize("header,cell,unit", [
    ("金额（万元）", "29元", "元"), ("金额（万元）", "29元", "万元"),
    ("万元", "29元", "万元"), ("万元", "29元", "元"),
    ("速度 (m)/(s)", "29", "s"), ("速度 (m)/s", "29", "m"), ("面积", "29", "m²"),
])
def test_ambiguous_or_conflicting_units_are_not_confirmed(header, cell, unit):
    source = "[Page 1]\n[Source tables, verbatim cells]\n" + json.dumps([[["t", header], ["3", cell]]])
    candidate = dict(CELL, header=header, page=1, quote=cell, unit=unit)
    result = check_material(MaterialAnalysis(analysis_status="related", evidence=[candidate]), source)
    assert result.evidence[0].source == "unverified" and "单位" in result.evidence[0].reason


def test_custom_material_checkpoint_and_legacy_resume(monkeypatch):
    source = SOURCE.partition("[Page 3]")[0]
    unchecked = {"analysis_status": "related", "evidence": [dict(CELL, page=77, quote="9999"), FORMULA]}
    initial = AnalysisProbe(monkeypatch)
    initial.material = unchecked
    state = initial.run(mode="custom", pdf_text=source)
    checkpoint = initial.snapshots[1]
    assert checkpoint["material"] == state.material.model_dump() == initial.progress[1].model_dump()
    assert state.material.evidence[0].source == "unverified" and state.material.evidence[0].page is None
    resumed = AnalysisProbe(monkeypatch)
    restored = resumed.run(checkpoint=dict(checkpoint, material=unchecked))
    assert restored.material == state.material and resumed.messages == initial.messages[2:]
    assert resumed.messages[-1].context["pdf_source"] == source
    assert restored.planning_attempts == 0 and len(resumed.progress) == 5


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


@pytest.mark.parametrize("scenario", ["goal_retry", "wrong_unit", "custom", "numeric", "numeric_custom"])
def test_web_upload_through_sdk_and_retry(system, monkeypatch, scenario):
    """Real admission, PDF extraction, CrewAI, SDK serialization and SSE. No provider network."""
    client, sessions, _ = system
    topic = "讲变化率，研究生程度"
    custom = scenario in ("custom", "numeric_custom")
    numeric = scenario in ("numeric", "numeric_custom")
    exact = dict(FORMULA, quote="y=10", conditions="x>100")
    # Keep y=10 on a different page from y=10⁻³ so it cannot justify the shorter quote.
    power = dict(FORMULA, page=2, quote="y=10⁻³", condition_page=1, conditions="x>10⁻³")
    coefficient = dict(FORMULA, quote="2 x=6", conditions="z>10⁺³")
    candidates = [
        dict(exact, quote="y=1"), dict(exact, conditions="x>10"), exact,
        dict(power, quote="y=10"), dict(power, conditions="x>10"), power,
        dict(coefficient, quote="x=6"), dict(coefficient, conditions="z>10"), coefficient,
    ]
    prompt = topic if custom else selection(topic).replace("\n", "\r\n")
    spec = None if custom else fill_style(resolve_request(prompt), CoursePlan.model_validate(plan()))
    header = "distance (m)" if scenario == "goal_retry" else "speed (m/s)"
    with pymupdf.open() as doc:
        for value in ("11", "29"):
            page = doc.new_page()
            page.insert_text((50, 40), "Experiment " + ("F=ma" if value == "11" else "constant mass"))
            if numeric:
                page.insert_text((50, 160), "y=10" if value == "11" else "x>100")
                # The default PDF font lacks the superscript signs.
                page.insert_htmlbox((50, 190, 300, 260), "x>10⁻³<br>2 x=6" if value == "11" else "y=10⁻³<br>z>10⁺³")
            for x in (50, 150, 250):
                page.draw_line((x, 60), (x, 120))
            for y in (60, 90, 120):
                page.draw_line((50, y), (250, y))
            for x, y, text in ((60, 80, "time (s)"), (160, 80, header), (60, 110, "3"), (160, 110, value)):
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
            evidence = [dict(CELL, header=header)]
            if numeric:
                evidence = candidates
            elif custom:
                valid = dict(CELL, header=header, unit="m/s")
                evidence.extend([dict(valid, page=77, quote="9999"), dict(valid, table=2),
                                 dict(valid, quote="9999"), dict(FORMULA, condition_page=1, conditions="constant mass"),
                                 valid, dict(FORMULA, conditions="constant mass")])
            reply = dict(analysis_status="related", evidence=evidence)
        elif name == "CoursePlan":
            reply = plan()
            if scenario == "goal_retry" and not ctx["validation_feedback"]:
                reply["units"][2]["goal_ids"] = ["G09"]
        elif name == "LectureReview":
            reply = dict(coverage_ok=True, scope_ok=True, examples_ok=True, coherence_ok=True, unit_scores=[95]*6)
        elif name is None:
            if custom:
                return completion(GEMINI_MODEL, "Final Answer: # 变化率\n核对原表。")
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
    plan_count = {"goal_retry": 2, "wrong_unit": 1, "custom": 0, "numeric": 1, "numeric_custom": 0}[scenario]
    writing = [None] if custom else [None]*6 + ["LectureReview"]
    assert [c[0] for c in calls] == ["TeachingRequest", "MaterialAnalysis", *(["CoursePlan"] * plan_count),
                                     "Dependencies", "TeachingOutline", "OutlineReview", *writing]
    for _, message, ctx in calls[:2 + plan_count]:
        assert message.count(topic) == 1 and ctx["original_request"] == topic
        assert all(mark not in message for mark in ("two-pages.pdf", "PDF Path", "SQL", "关系代数", "员工表"))
    assert "本科入门" in calls[0][1] and "未指定" in calls[0][1]
    assert "[Page 2]" in calls[1][1] and header in calls[1][1]
    saved = TaskStore.for_sessions(sessions).get(task)
    state = saved["state"]
    assert state["planning_attempts"] == plan_count
    if numeric:
        _check_numeric_recovery(sessions, saved, calls, candidates)
        return
    if scenario != "goal_retry":
        material = state["material"]
        assert material["analysis_status"] == "insufficient"
        assert "单位" in material["evidence"][0]["reason"]
        if custom:
            missing = material["evidence"][:5]
            assert missing[1]["page"] is None and "条件" in missing[4]["reason"]
            cell, formula = material["evidence"][5:]
            assert cell["unit"] == "m/s" and cell["quote"] == "29" and formula["condition_page"] == 2
            assert calls[-1][2]["pdf_source"] == state["pdf_content"]
        else:
            missing = material["evidence"]
        assert all(e["source"] == "unverified" and e["reason"] and not e["quote"] for e in missing)
        for name, message, ctx in calls[2:]:
            if name != "LectureReview":
                assert ctx["material"] == material and "9999" not in message
        return
    retry = calls[3][2]
    assert "units[2].goal_ids[0]" in retry["validation_feedback"][0]
    assert retry["request"]["depth"] == "研究生程度" and "本科入门" in retry["student_profile"]
    assert saved["state"]["planning_attempts"] == 2 and saved["state"]["teaching_spec"] == spec.model_dump()
    assert saved["state"]["material"] == retry["material"]
    item, = retry["material"]["evidence"]
    assert item["source"] == "table" and item["page"] == 2 and item["quote"] == "29"
    assert retry["pdf_source"] == saved["state"]["pdf_content"]


def _check_numeric_recovery(sessions, saved, calls, candidates):
    """Replay pre-fix and already checked material checkpoints through API startup and the SDK."""
    store = TaskStore.for_sessions(sessions)
    initial = saved["state"]
    payload = saved["payload"]
    material = initial["material"]
    assert "y=10" in initial["pdf_content"] and "x>100" in initial["pdf_content"]
    expected = [name for name, _, _ in calls[2:]]
    unchecked = dict(analysis_status="related", evidence=candidates)
    for case, analysis in (("fresh", None), ("legacy", unchecked), ("checked", material)):
        if analysis is not None:
            calls.clear()
            checkpoint = LectureState(user_request=initial["user_request"], student_profile=initial["student_profile"],
                                      pdf_path=initial["pdf_path"], pdf_content=initial["pdf_content"],
                                      teaching_spec=payload["teaching_spec"], request=initial["request"],
                                      material=analysis, completed=["request", "material"])
            store.create(case, payload, "synthetic-key")
            store.checkpoint(case, dict(checkpoint.model_dump(), version=1 if case == "legacy" else 2), STEP_LABELS)
            with sessions() as db:
                db.add(GenerationTask(id=case, status="running"))
                db.commit()
            with TestClient(app) as restarted:
                stream = restarted.get(f"/api/lecture/stream/{case}").text
                assert stream.count('"type": "step"') == 7 and '"type": "result"' in stream
            state = store.get(case)["state"]
            assert state["pdf_content"] == initial["pdf_content"] and state["material"] == material
            assert state["planning_attempts"] == initial["planning_attempts"]
            assert [name for name, _, _ in calls] == expected
        for name, _, ctx in calls:
            if name not in ("TeachingRequest", "MaterialAnalysis", "LectureReview"):
                assert ctx["material"] == material
            if "pdf_source" in ctx:
                assert ctx["pdf_source"] == initial["pdf_content"]
    assert material["analysis_status"] == "insufficient"
    assert len(material["evidence"]) == len(candidates)
    for i in range(0, len(candidates), 3):
        formula, condition, good = material["evidence"][i:i + 3]
        assert good.items() >= candidates[i + 2].items()
        assert all(e["source"] == "unverified" and not e["quote"] and not e["conditions"]
                   for e in (formula, condition))


@pytest.mark.parametrize("provider,model,host", [
    ("gemini", GEMINI_MODEL, GEMINI_HOST),
    ("openrouter", ROUTER_MODEL, "openrouter.ai"),
    ("ollama", "llama3.2", "ollama.test"),
])
def test_sdk_json_position_only(monkeypatch, provider, model, host):
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://ollama.test")
    feedback = []

    def respond(request):
        assert request.url.host == host
        message = "\n".join(m["content"] for m in json.loads(request.content)["messages"])
        ctx = json.JSONDecoder().raw_decode(message.split(CONTEXT, 1)[1])[0]
        feedback.append(ctx["validation_feedback"])
        reply = '{\n"title":PRIVATE_DRAFT}' if len(feedback) == 1 else json.dumps(plan())
        return completion(model, reply)

    mock_transport(monkeypatch, respond)
    state = LectureState(**inputs("adaptive", ""), request=TeachingRequest(topic="变化率"),
                         material=MaterialAnalysis(), completed=["request", "material"])
    flow = SimpleNamespace(state=state, _runner=AgentRuntime(), save_partial=lambda: None)
    ModelManager.configure("synthetic-key", model, provider == "ollama", provider)
    try:
        asyncio.run(plan_course(flow))
    finally:
        ModelManager.reset()
    assert state.teaching_spec.resolved and state.planning_attempts == len(feedback) == 2
    assert feedback == [[], ["JSON 第 2 行第 9 列解析失败，请只返回合法的完整 CoursePlan JSON 对象。"]]
