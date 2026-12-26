"""Part 08. Observe serialized messages, accepted prefixes and SQLite restart."""
import json
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from backend.app import app
from backend.config import settings
from backend.database.models import GenerationTask
from backend.runtime.task_store import TaskStore
from backend.services.lecture_service import LectureService, _slots
from backend.teaching_templates.models import TeachingSpec
from backend.teaching_templates.writer import evaluate_unit
from backend.workflows.models import STEP_LABELS
from fixtures.prompt_workflow.probe import CONTEXT, SCHEMA, Probe
from test_adaptive_teaching import selection
from test_final_review import finding, report
from test_gemini_integration import GEMINI_HOST, GEMINI_MODEL, ROUTER_MODEL, completion, mock_transport
from test_outline_mapping import (
    LOCATIONS, TOPICS, checkpoint, dependencies, join_plan, lesson, outline, report as outline_report, textbook,
)
from test_phase1 import system
from test_teaching_templates import sample_unit, sized_unit


SHORT = "日本語で教科書風に、偶数の和が偶数であることを定義、証明の順で120字以内。"
JOIN = "只讲 JOIN，沿用门店案例，不讲索引。"
SYMBOL = "记 $R$ 为门店表，$S$ 为订单表。"
CASE = "贯穿案例：青松店有两张订单，白石店没有订单。"
QUESTION = "待解问题：白石店会消失吗？"
CONTINUED = "沿用青松店案例，$R$ 与 $S$ 的内连接产生两行。"
ANSWER = "回答开篇问题：白石店会消失吗？内连接会丢失它，左连接会保留它。"


def _messages(request, host=GEMINI_HOST):
    assert request.url.host == host
    body = json.loads(request.content)
    name = body.get("response_format", {}).get("json_schema", {}).get("name")
    message = "\n".join(m["content"] for m in body["messages"])
    if not name and SCHEMA in message:
        name = json.JSONDecoder().raw_decode(message.split(SCHEMA, 1)[1])[0]["title"]
    return name, message, json.JSONDecoder().raw_decode(message.split(CONTEXT, 1)[1])[0]


def _result(client, task):
    stream = client.get(f"/api/lecture/stream/{task}").text
    events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    assert [e["index"] for e in events if e["type"] == "step"] == list(range(7))
    assert events[-1]["type"] == "result"
    status = client.get(f"/api/lecture/tasks/{task}").json()
    assert status["status"] == "completed"
    markdown = client.get(f"/api/lecture/{status['lecture_id']}").json()["markdown"]
    assert events[-1]["data"]["markdown"] == markdown
    return markdown


def test_custom_short_proof_http_sdk(system, monkeypatch):
    client, sessions, _ = system
    calls = []
    proof = "## 定義\n偶数とは整数の2倍である。\n## 証明\n整数 $m,n$ に対し $2m+2n=2(m+n)$ も偶数である。"

    def respond(request):
        name, message, ctx = _messages(request)
        calls.append((name, message, ctx))
        if not name:
            return completion(GEMINI_MODEL, "Final Answer: " + proof)
        reply = {"TeachingRequest": dict(topic="偶数", teaching_style="口头长讲"),
                 "Dependencies": dict(prerequisites=[]),
                 "TeachingOutline": dict(mapping_version=2, lesson_flow=[lesson("定義"), lesson("証明")]),
                 "OutlineReview": outline_report()}[name]
        return completion(GEMINI_MODEL, json.dumps(reply, ensure_ascii=False))

    mock_transport(monkeypatch, respond)
    task = client.post("/api/lecture", data=dict(prompt=SHORT, model=GEMINI_MODEL, provider="gemini",
                                                 api_key="synthetic-key")).json()["task_id"]
    assert _result(client, task) == proof
    assert [c[0] for c in calls] == ["TeachingRequest", "Dependencies", "TeachingOutline", "OutlineReview", None]
    _, message, ctx = calls[-1]
    assert ctx["original_request"] == SHORT and ctx["outline"] == TaskStore.for_sessions(sessions).get(task)["state"]["repaired_outline"]
    assert "unit" not in ctx and "current_draft" not in ctx and "continuity" not in ctx
    assert message.count("双轨可互动内容规范") == 1
    assert all(s in message for s in ("自定义整课讲师", "完整 Markdown 讲义", "教材体", "先给定义再证明"))
    assert all(s not in message for s in ("六单元", "90 分钟", "10000", "Do not write like a textbook",
                                          "complete university lecture", "previous_lecture"))


def test_unit_scope_revision_and_sqlite_restart(system, monkeypatch):
    client, sessions, _ = system
    calls, snapshots = [], {}
    plan = join_plan()
    original = TaskStore.checkpoint

    class Interrupted(BaseException):
        """Simulate a worker disappearing immediately after the SQLite commit."""

    def record(self, task_id, state, labels):
        original(self, task_id, state, labels)
        n = len(state["lecture_parts"])
        if n in (2, 3) and n not in snapshots:
            snapshots[n] = deepcopy(self.get(task_id)["state"])
        if task_id == "restart-2" and n == 3:
            raise Interrupted

    monkeypatch.setattr(TaskStore, "checkpoint", record)

    def respond(request):
        name, message, ctx = _messages(request)
        calls.append((name, message, ctx))
        if name is None:
            n = ctx["unit_index"]
            part = sample_unit(TeachingSpec.model_validate(ctx["teaching_spec"]), n - 1)
            if n == 1:
                part += "\n" + "\n".join((SYMBOL, CASE, QUESTION))
                if ctx.get("current_draft"):
                    part += "\n记 $K$ 为门店编号。"
            if n == 3:
                part += "\n" + CONTINUED
            if n == 6:
                part += "\n" + ANSWER
            return completion(GEMINI_MODEL, "Final Answer: " + part)
        if name == "TeachingOutline":
            reply = outline(plan)
            if "review" not in ctx:
                reply["lesson_flow"][1]["prerequisites"] = []
        elif name == "LectureReview":
            reply = report() if "$K$" in ctx["lecture"] else report(findings=[finding(1, "fact")])
        else:
            reply = {"TeachingRequest": dict(topic="数据库"),
                     "MaterialAnalysis": dict(analysis_status="related", evidence=[
                         dict(source="text", page=i, quote=q) for i, q in enumerate(LOCATIONS, 2)]),
                     "CoursePlan": plan, "Dependencies": dependencies(TOPICS[1]),
                     "OutlineReview": outline_report(True)}[name]
        return completion(GEMINI_MODEL, json.dumps(reply, ensure_ascii=False))

    mock_transport(monkeypatch, respond)
    task = client.post("/api/lecture", data=dict(prompt=selection(JOIN), model=GEMINI_MODEL, provider="gemini",
                                                 api_key="synthetic-key"),
                       files={"pdf": ("book.pdf", textbook(LOCATIONS), "application/pdf")}).json()["task_id"]
    markdown = _result(client, task)
    journal = TaskStore.for_sessions(sessions)
    saved = journal.get(task)
    state = saved["state"]
    writers = [(msg, ctx) for name, msg, ctx in calls if name is None]
    assert [ctx["unit_index"] for _, ctx in writers] == [1, 2, 3, 4, 5, 6, 1]
    assert state["repaired_units"] == [0] and state["lecture_audits"] == 2
    assert state["outline"] != state["repaired_outline"]
    for i, (msg, ctx) in enumerate(writers):
        n = ctx["unit_index"]
        assert msg.count("双轨可互动内容规范") == 1
        assert "complete Markdown lecture" not in msg and "complete university lecture" not in msg
        assert ctx["original_request"] == JOIN and ctx["request"]["topic"] == "数据库"
        assert ctx["teaching_spec"] == writers[0][1]["teaching_spec"]
        assert ctx["outline"] == state["repaired_outline"]
        unit = ctx["unit"]
        assert state["teaching_spec"]["units"][n-1].items() <= unit.items()
        assert unit["goals"] == [plan["goals"][n-1]]
        assert unit["terms"] == (plan["terms"] if n == 1 else [])
        assert unit["evidence_ids"] == [n] and unit["lesson"] == ctx["outline"]["lesson_flow"][n-1]
        assert f"[Page {n+1}]" in ctx["pdf_source"] and LOCATIONS[n-1] in ctx["pdf_source"]
        assert ctx["pdf_source"].count("[Page ") == 1 and "transactions" not in msg
        if i < 6:
            assert "current_draft" not in ctx and not ctx["repair_feedback"]
            assert all(s in msg for s in ("单元讲师", "只交付指定单元", "你只负责当前单元", "只写本单元"))
        else:
            assert all(s in msg for s in ("单元修订编辑", "只修订指定单元", "局部修订", "只在 current_draft"))
            assert ctx["current_draft"] == snapshots[2]["lecture_parts"][0] and ctx["repair_feedback"]
            assert not ctx["previous_lecture"] and not ctx["continuity"]
    third, last = writers[2][1], writers[5][1]
    assert third["previous_lecture"] == "\n\n".join(snapshots[2]["lecture_parts"])
    first = third["continuity"][0]
    assert first["goal_ids"] == ["G01"] and first["defined_terms"] == ["Join"]
    assert SYMBOL in first["symbols"] and CASE in first["examples"] and QUESTION in first["open_questions"]
    assert CONTINUED in last["continuity"][2]["examples"] and QUESTION in last["continuity"][0]["open_questions"]
    assert ANSWER in markdown and CONTINUED in markdown
    check = calls[-1][2]["continuity_check"]
    assert check["changed_units"] == [1] and check["check_units"] == [2, 3, 4, 5, 6]
    assert "记 $K$ 为门店编号。" in check["units"][0]["symbols"]
    assert not check["units"][0]["open_questions"]

    uninterrupted = list(calls)
    for n in (2, 3):
        key = f"restart-{n}"
        calls.clear()
        journal.create(key, saved["payload"], "synthetic-key")
        journal.checkpoint(key, snapshots[n], STEP_LABELS)
        with sessions() as db:
            db.add(GenerationTask(id=key, status="running"))
            db.commit()
        if n == 2:
            assert _slots.acquire(blocking=False)
            with pytest.raises(Interrupted):
                LectureService._run_sync(key)
            assert len(calls) == 1 and calls[0] == uninterrupted[9]
            assert journal.get(key)["state"] == snapshots[3]
        with TestClient(app) as restarted:
            assert _result(restarted, key) == markdown
        assert calls == uninterrupted[7+n:]
        assert journal.get(key)["state"]["lecture_parts"] == state["lecture_parts"]


def test_mapped_sources_preserve_formula_conditions_and_table_rows(monkeypatch):
    snapshot = checkpoint(6)
    snapshot["pdf_content"] = (
        '[Page 1]\ny=2x\n[Page 2]\nx>0\n[Page 3]\n[Source tables, verbatim cells]\n'
        '[[["Time", "Speed (m/s)"], ["1", "29"], ["2", "UNASSIGNED"]]]'
    )
    snapshot["material"]["evidence"] = [
        dict(source="formula", page=1, quote="y=2x", condition_page=2, conditions="x>0"),
        dict(source="table", page=3, table=1, row=2, column=2, header="Speed (m/s)", unit="m/s", quote="29"),
    ]
    for key in ("outline", "repaired_outline"):
        for item in snapshot[key]["lesson_flow"][2:]:
            item["evidence_ids"] = []
    probe = Probe(monkeypatch)
    state = probe.run(checkpoint=snapshot)
    formula, table, empty = [m.context["pdf_source"] for m in probe.messages[:3]]
    assert "[Page 1]\ny=2x" in formula and "[Page 2]\nx>0" in formula and "Speed" not in formula
    assert '[["Time", "Speed (m/s)"], ["1", "29"]]' in table and "[Page 3]" in table
    assert "UNASSIGNED" not in table and "y=2x" not in table
    assert "不得编造" in empty and "[Page" not in empty
    assert state.pdf_content == snapshot["pdf_content"] and "UNASSIGNED" in probe.messages[-1].body


@pytest.mark.parametrize("rejected", ["first", "retry"])
def test_rejected_rule_draft_never_enters_continuity(monkeypatch, rejected):
    class Drafts(Probe):
        async def answer(self, call):
            if call.context.get("unit_index") == 1:
                if call.context.get("current_draft"):
                    return ("## 例题：拒绝 $Z$？" if rejected == "retry" else
                            await super().answer(call) + "\n" + SYMBOL)
                if rejected == "first":
                    return "## 例题：拒绝 $Z$？"
                return "# JOIN\n" + SYMBOL + "\n" + "正文" * 280
            return await super().answer(call)

    probe = Drafts(monkeypatch)
    state = probe.run(checkpoint=checkpoint(6))
    assert [m.context.get("unit_index") for m in probe.messages] == [1, 1, 2, 3, 4, 5, 6, None]
    for msg in probe.messages[2:-1]:
        assert SYMBOL in msg.context["continuity"][0]["symbols"]
        assert "$Z$" not in msg.body
    assert "$Z$" not in state.markdown


def test_batch_revision_isolated_until_reaudit_even_on_restart(monkeypatch):
    class Batch(Probe):
        async def answer(self, call):
            if call.name == "review-teaching-course":
                targets = [1] if "$Z$" in call.context["lecture"] else [1, 3]
                return report(findings=[finding(n, "fact") for n in targets])
            n = call.context.get("unit_index")
            text = await super().answer(call)
            if n == 1:
                return text + ("\n新案例：记 $Z$ 为订单。" if call.context.get("current_draft")
                               else "\n" + CASE + "\n" + SYMBOL)
            if n == 3 and call.context.get("current_draft"):
                return text + "\n" + CONTINUED
            return text

    probe = Batch(monkeypatch)
    state = probe.run(checkpoint=checkpoint(6))
    first_edit = next(s for s in probe.snapshots if s["repaired_units"] == [0])
    assert "$Z$" in first_edit["lecture_parts"][0]
    assert "$Z$" not in state.markdown and CONTINUED in state.markdown
    assert state.review_incomplete
    resumed = Batch(monkeypatch)
    assert resumed.run(checkpoint=first_edit).markdown == state.markdown
    assert resumed.messages == probe.messages[-2:]
    later, review = resumed.messages
    assert CASE in later.context["continuity"][0]["examples"] and "$Z$" not in later.body
    assert "$Z$" in review.context["continuity_check"]["units"][0]["symbols"][0]
    assert review.context["continuity_check"]["references_to_verify"] == [
        dict(from_unit=1, used_in=3, symbols=["$R$", "$S$"], terms=[])]


@pytest.mark.parametrize("provider,model,host", [
    ("gemini", GEMINI_MODEL, GEMINI_HOST),
    ("openrouter", ROUTER_MODEL, "openrouter.ai"),
    ("ollama", "llama3.2", "ollama.test"),
])
@pytest.mark.parametrize("case", ["removed", "premature", "retry", "normal"])
def test_batch_prefix_for_rules_and_selection(system, monkeypatch, provider, model, host, case):
    """An unapproved edit cannot revoke or grant first-use credit in unit three."""
    client, sessions, directory = system
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://ollama.test")
    plan = join_plan()
    plan["terms"].extend([
        dict(english="Tuple", chinese="元组", japanese="タプル", explanation="表中的一行。"),
        dict(english="Attribute", chinese="属性", japanese="属性", explanation="表中的一列。"),
    ])
    plan["units"][0]["introduce_terms"] = ["Tuple", "Attribute"]
    first_use = 3 if case == "premature" else 1
    plan["units"][first_use - 1]["introduce_terms"].append("Join")
    definition = "**Join（连接，結合）**：根据条件匹配两张表的行。"
    calls = []
    journal = TaskStore.for_sessions(sessions)
    checkpoint_call = TaskStore.checkpoint
    snapshots = []

    def record(self, task_id, state, labels):
        checkpoint_call(self, task_id, state, labels)
        if state["repaired_units"] == [0] and not snapshots:
            snapshots.append(self.get(task_id)["state"])

    monkeypatch.setattr(TaskStore, "checkpoint", record)

    def respond(request):
        name, message, ctx = _messages(request, host)
        calls.append((name, message, ctx))
        if name is None:
            n = ctx["unit_index"]
            draft = ctx.get("current_draft")
            spec = TeachingSpec.model_validate(ctx["teaching_spec"])
            part = sample_unit(spec, n - 1)
            if n == 1:
                part += "\n海棠店有两张订单。"
                if draft:
                    part += "\n首单元候选。"
                    if case in ("removed", "retry"):
                        part = part.replace(definition, "")
                    elif case == "premature":
                        part += "\n" + definition
            if n == 3:
                if case == "retry" and draft and "三行" in draft:
                    # 85% for length alone. The full retry must score 100%, not
                    # 80% from the provisional first unit losing its definition.
                    part = sized_unit(spec, 2, 1125)
                else:
                    if draft and "三行" in draft:
                        part = part.replace(definition, "")
                    part += "\nJoin 得到" + ("两行。" if draft else "三行。")
            return completion(model, "Final Answer: " + part)
        if name == "LectureReview":
            targets = [1, 3] if "三行" in ctx["lecture"] else ([] if case == "normal" else [1])
            reply = report(findings=[finding(i, "fact") for i in targets])
        elif name == "TeachingOutline":
            reply = outline(plan)
            if "review" not in ctx:
                reply["lesson_flow"][1]["prerequisites"] = []
        else:
            reply = {"TeachingRequest": dict(topic="JOIN"), "CoursePlan": plan,
                     "MaterialAnalysis": dict(analysis_status="related", evidence=[
                         dict(source="text", page=i, quote=q) for i, q in enumerate(LOCATIONS, 2)]),
                     "Dependencies": dependencies(TOPICS[1]), "OutlineReview": outline_report(True)}[name]
        return completion(model, json.dumps(reply, ensure_ascii=False))

    def verify(api, task_id):
        markdown = _result(api, task_id)
        status = api.get(f"/api/lecture/tasks/{task_id}").json()
        path = directory / "markdown" / f"{status['lecture_id']}.md"
        state = journal.get(task_id)["state"]
        parts = state["lecture_parts"]
        assert path.read_text(encoding="utf-8") == markdown == state["markdown"] == "\n\n".join(parts)
        assert state["lecture_audits"] == 2 and state["repaired_units"] == [0, 2]
        assert state["pending_unit_repair"] is state["repair_checkpoint"] is None
        assert ("首单元候选" in parts[0]) == (case == "normal")
        assert "Join 得到两行" in parts[2] and "三行" not in parts[2]
        assert definition in parts[first_use - 1] and markdown.count(definition) == 1
        spec = TeachingSpec.model_validate(state["teaching_spec"])
        assert evaluate_unit(parts[2], spec.units[2], 2, parts[:2], spec).score == 1
        assert state["review_incomplete"] == (case != "normal")
        return markdown

    mock_transport(monkeypatch, respond)
    task = client.post("/api/lecture", data=dict(prompt=selection(JOIN), model=model, provider=provider,
                                                 api_key="synthetic-key"),
                       files={"pdf": ("book.pdf", textbook(LOCATIONS), "application/pdf")}).json()["task_id"]
    markdown = verify(client, task)
    retry = case in ("premature", "retry")
    assert len(calls) == 17 + int(retry)
    assert [c[0] for c in calls[13:]] == ["LectureReview", None, None] + [None] * retry + ["LectureReview"]
    pending, = snapshots
    assert "首单元候选" in pending["lecture_parts"][0]
    prefix = [pending["repair_checkpoint"]["originals"]["0"], pending["lecture_parts"][1]]
    for _, _, ctx in calls[15:-1]:
        assert ctx["unit_index"] == 3 and ctx["previous_lecture"] == "\n\n".join(prefix)
    if case == "premature":
        assert "Join 首次出现" in calls[16][2]["repair_feedback"][-1]
        assert definition not in calls[16][2]["current_draft"]
    elif case == "retry":
        assert "字符数 1125" in calls[16][2]["repair_feedback"][-1]

    # Replay the persisted boundary after editing unit one but before admitting unit three.
    expected = calls[15:]
    calls.clear()
    key = "restart-batch"
    journal.create(key, journal.get(task)["payload"], "synthetic-key")
    journal.checkpoint(key, pending, STEP_LABELS)
    with sessions() as db:
        db.add(GenerationTask(id=key, status="running"))
        db.commit()
    with TestClient(app) as restarted:
        assert verify(restarted, key) == markdown
    assert calls == expected
