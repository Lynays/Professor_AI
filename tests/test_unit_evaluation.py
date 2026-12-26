"""Part 04. Exercise the same template rules through generation, recovery and MCP."""
import asyncio
import json

import pytest

from backend.runtime.agent_manager import AgentManager
from backend.runtime.task_store import TaskStore
from backend.services.visual_blocks import TeachingMarkdown
from backend.teaching_templates.registry import resolve_request
from backend.teaching_templates.writer import character_count, deterministic_issues, evaluate_unit, terminology_report
from backend.workflows.lecture_flow import LectureFlow
from backend.workflows.models import LectureState, STEPS
from fixtures.prompt_workflow.probe import CONTEXT
from test_adaptive_teaching import AdaptiveRunner, run, selection
from test_final_review import ReviewRunner, finding, report
from test_gemini_integration import GEMINI_HOST, GEMINI_MODEL, completion, mock_transport
from test_mcp_server import _parse_tool_result, mcp_env
from test_phase1 import system
from test_teaching_templates import kickoff, sample_unit, selection as fixed_selection, sized_unit, template_flow


@pytest.fixture
def spec():
    return AdaptiveRunner("微积分入门").spec


@pytest.mark.parametrize("prefix,valid", [
    ("\r\n<!-- source: page 1 -->\r\n\r\n", True),
    ("<!-- metadata -->正文\n", False),
    ("## 开场\n\n", False),
    ("~~~python\n# 注释\n~~~\n", False),
    ("```interactive-block\n{}\n```\n", False),
    ("# 重复\n\n", False),
])
def test_first_content_must_be_the_course_title(spec, prefix, valid):
    text = prefix + sized_unit(spec, 0, 1100)
    ev = evaluate_unit(text, spec.units[0], 0, [], spec)
    assert ev.passed is valid
    if not valid:
        assert ev.score == .925 and "第 1 单元" in ev.blocking_issues[0]
        assert str(TeachingMarkdown(text).headings[-1].start) in ev.blocking_issues[0]


def test_headings_follow_section_parser_and_only_widgets_are_free(spec):
    spec.title = "Derivative"
    text = sized_unit(spec, 0, 1100).replace("# Derivative", "**Derivative**\n===")
    code = "\n\n~~~~python\n# not a heading\n~~~interactive\n~~~~"
    widget = "\n\n> ~~~interactive-visual\n> # not a heading\n> Derivative\n> ~~~"
    note = "\n\n引用[^x]\n\n[^x]: # 脚注标题"
    md = text + code + widget + note
    assert [h.title for h in TeachingMarkdown(md).headings] == ["Derivative"]
    assert character_count(text) < character_count(text + code) == character_count(text + code + widget)
    assert evaluate_unit(md, spec.units[0], 0, [], spec).passed
    assert terminology_report(md, spec) == ({"Derivative"}, {})
    assert terminology_report("# Derivative\n\n## Derivative", spec)[1]
    assert terminology_report(code + widget + "\n\n<!-- Derivative -->", spec) == (set(), {})


@pytest.mark.parametrize("title,valid", [
    ("主题\n---", True), ("#### 小节", True), ("主题\n===", False), ("##", False), ("## <!-- 注释 -->", False),
    ("    ## 缩进代码", False), ("```py\n## 注释\n```", False), ("~~~interactive\n## 演示\n~~~", False),
])
def test_later_unit_needs_a_real_heading_without_h1(spec, title, valid):
    spec.terms = []
    spec.units[0].introduce_terms = []
    text = title + "\n\n" + "例" * 1600
    ev = evaluate_unit(text, spec.units[1], 1, [sample_unit(spec, 0)], spec)
    assert ev.passed is valid
    assert bool(ev.blocking_issues) is not valid
    assert ev.breakdown["term_format"] == ev.breakdown["term_coverage"] == 1


@pytest.mark.parametrize("count,score,passed", [(2799, .8799, False), (2800, .88, True)])
def test_length_threshold_without_rounding_to_display_score(spec, count, score, passed):
    unit = spec.units[0]
    unit.min_chars, unit.max_chars = 4000, 5000
    ev = evaluate_unit(sized_unit(spec, 0, count), unit, 0, [], spec)
    assert ev.score == score and ev.passed is passed
    assert not ev.blocking_issues and str(count) in ev.issues[0]


def test_longest_alias_and_canonical_first_use_are_case_insensitive():
    spec = resolve_request(fixed_selection())
    name = "Data Manipulation Language / DML"
    text = sample_unit(spec, 0).replace(name, name.lower()) + "\n\ndMl 和 NATURAL JOIN"
    seen, failed = terminology_report(text, spec)
    assert seen == {"Relational Algebra", name, "Natural Join"} and set(failed) == {"Natural Join"}
    assert terminology_report("dml", spec)[0] == {name}
    assert terminology_report("unions rejoined", spec) == (set(), {})


def test_english_only_unit_retains_local_coverage_without_a_glossary(spec):
    spec.terms = []
    spec.units[0].introduce_terms = []
    unit = spec.units[1]
    unit.introduce_terms = ["Cache"]
    previous = ["# " + spec.title + "\n\nCache"]
    text = "## 主题\n\n" + "例" * 1600
    for suffix, covered in [("cache", True), ("caches", False), ("\n\n~~~interactive\nCache\n~~~", False)]:
        ev = evaluate_unit(text + suffix, unit, 1, previous, spec)
        assert ev.passed == covered and ev.breakdown["term_coverage"] == int(covered)


@pytest.mark.parametrize("prior_defined,local,passed", [
    (False, "derivative", False), (False, "definition", True),
    (True, "derivative", True), (True, "", False),
])
def test_term_owner_distinguishes_use_from_definition(spec, prior_defined, local, passed):
    spec.units[0].introduce_terms = []
    spec.units[1].introduce_terms = ["Derivative"]
    definition = "**Derivative（导数，微分係数）**：描述局部变化率。"
    previous = sample_unit(spec, 0) + "\n\n" + (definition if prior_defined else "Derivative")
    body = "## 例题\n\n" + (definition if local == "definition" else local) + "\n\n" + "例" * 1600
    ev = evaluate_unit(body, spec.units[1], 1, [previous], spec)
    assert ev.passed is passed and ev.breakdown["term_coverage"] == int(passed)
    if not passed:
        assert ("不重复定义" if prior_defined else "未定义") in ev.issues[0]


def test_placeholder_cannot_hide_behind_other_terms_or_a_later_paragraph():
    spec = resolve_request(fixed_selection())
    text = sample_unit(spec, 0).replace(spec.terms[0].explanation, "？！… <!-- 这里没有解释 -->")
    ev = evaluate_unit(text, spec.units[0], 0, [], spec)
    assert ev.score == .9 and not ev.passed
    assert "仅有标点" in ev.blocking_issues[0]


def test_literal_math_title_and_soft_break_before_explanation(spec):
    spec.title = "Derivative 与 $f(x)$"
    text = sample_unit(spec, 0).replace("**：", "**：\n")
    ev = evaluate_unit(text, spec.units[0], 0, [], spec)
    assert ev.score == 1 and ev.passed and not ev.issues
    wrong = text.replace("# " + spec.title, "# 另一个主题")
    assert not evaluate_unit(wrong, spec.units[0], 0, [], spec).passed


def test_higher_scoring_retry_cannot_introduce_an_extra_title():
    class Runner(ReviewRunner):
        async def arun(self, name, inputs, context=None, schema=None):
            if name == "write-lecture" and context["unit_index"] == 1:
                self.written.append((0, context))
                if context["repair_feedback"]:
                    return "# 重复标题\n\n" + sample_unit(self.spec, 0)
                return sized_unit(self.spec, 0, 600)
            return await super().arun(name, inputs, context, schema)

    runner = Runner(report())
    flow = template_flow(runner)
    kickoff(flow, runner.spec)
    assert [i for i, _ in runner.written] == [0, 0, 1, 2, 3, 4, 5] and runner.reviews == 1
    assert flow.state.lecture_parts[0] == sized_unit(runner.spec, 0, 600)
    assert not flow.state.lecture_review.passed and "600" in flow.state.lecture_review.issues[0]


@pytest.mark.parametrize("outcome", ["short", "corrected", "unresolved"])
def test_http_generation_and_sse_preserve_rule_budget_and_final_warning(system, monkeypatch, outcome):
    client, sessions, directory = system

    class Runner(AdaptiveRunner):
        async def arun(self, name, inputs, context=None, schema=None):
            if name == "write-lecture" and context["unit_index"] == 1:
                self.written.append((0, context))
                if outcome == "short" or (outcome == "corrected" and context["repair_feedback"]):
                    return sized_unit(self.spec, 0, 700)
                return "#" + sized_unit(self.spec, 0, 1100)
            return await super().arun(name, inputs, context, schema)

    runner = Runner("微积分入门")
    monkeypatch.setattr(AgentManager, "lecture", lambda task_callback=None:
                        LectureFlow.build(runner=runner, task_callback=task_callback))
    task = client.post("/api/lecture", data=dict(prompt=selection(runner.topic), local="true", model="test"))
    task_id = task.json()["task_id"]
    stream = client.get(f"/api/lecture/stream/{task_id}").text
    events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    assert [e["index"] for e in events if e["type"] == "step"] == list(range(7))
    result = events[-1]["data"]
    state = LectureState.model_validate(TaskStore.for_sessions(sessions).get(task_id)["state"])
    assert state.completed == list(STEPS) and runner.reviews == state.lecture_audits == 1
    assert [i for i, _ in runner.written] == ([0] if outcome != "short" else []) + list(range(6))
    if outcome != "short":
        retry = runner.written[1][1]
        assert retry["current_draft"] == "#" + sized_unit(runner.spec, 0, 1100)
        assert len(retry["repair_feedback"]) == 1 and "一级标题" in retry["repair_feedback"][0]
    unresolved = outcome == "unresolved"
    assert state.lecture_review.passed is not unresolved
    assert not state.review_incomplete and state.repair_checkpoint is None
    assert state.lecture_parts[0] == ("#" + sized_unit(runner.spec, 0, 1100) if unresolved
                                      else sized_unit(runner.spec, 0, 700))
    detail = client.get(f"/api/lecture/{result['id']}").json()
    path = directory / "markdown" / f"{result['id']}.md"
    assert state.markdown == result["markdown"] == detail["markdown"] == path.read_text(encoding="utf-8")
    assert result.get("review_warning") == detail.get("review_warning") == (
        "讲义已生成，有待修订" if unresolved else None
    )


def test_rule_retry_and_fact_review_keep_separate_targets_and_recover():
    class Runner(ReviewRunner):
        async def arun(self, name, inputs, context=None, schema=None):
            text = await super().arun(name, inputs, context, schema)
            if name == "write-lecture" and context["unit_index"] == 2:
                return "# 错误标题\n\n" + text
            return text

    runner = Runner(report(findings=[finding(5, "fact")]), report())
    snapshots = []
    flow = template_flow(runner, snapshots)
    markdown = kickoff(flow, runner.spec)
    assert [i for i, _ in runner.written] == [0, 1, 1, 2, 3, 4, 5, 4] and runner.reviews == 2
    feedback = runner.written[-1][1]["repair_feedback"]
    assert len(feedback) == 1 and "fact" in feedback[0] and "一级标题" not in feedback[0]
    assert not flow.state.lecture_review.passed and "一级标题" in flow.state.lecture_review.issues[0]
    pending = next(s for s in snapshots if s["pending_unit_repair"] == 1)
    resumed = Runner(report(findings=[finding(5, "fact")]), report())
    assert LectureFlow.build(runner=resumed).restore(pending).kickoff() == markdown
    assert [i for i, _ in resumed.written] == [2, 3, 4, 5, 4] and resumed.reviews == 2

    # The same 92.5% extra H1 was accepted in a pre-versioned scored report.
    legacy = next(s for s in snapshots if s["lecture_audits"] == 1)
    legacy["lecture_review"] = report(unit_scores=[100, 92.5, 100, 100, 100, 100])
    old = Runner()
    restored = LectureFlow.build(runner=old).restore(legacy)
    assert restored.kickoff() == "\n\n".join(legacy["lecture_parts"])
    assert restored.state.lecture_review.review_version == 1 and restored.state.lecture_review.passed
    assert not old.written and not old.reviews


def test_mcp_tool_keeps_weighted_fields_and_agrees_with_template_evaluation(mcp_env):
    server, hub, _, _ = mcp_env
    runner = AdaptiveRunner("微积分入门")
    spec = runner.spec

    async def scenario():
        await hub.register_client("part04", visible=True)
        draft = _parse_tool_result(await server.call_tool("create_lecture_draft", {
            "title": spec.title, "topic_request": runner.topic, "mode": "adaptive", "course_plan": runner.plan,
        }))
        assert draft["ok"]
        for text in ("#" + sized_unit(spec, 0, 1100), sized_unit(spec, 0, 700)):
            ev = evaluate_unit(text, spec.units[0], 0, [], spec)
            result = _parse_tool_result(await server.call_tool("upsert_lecture_unit", {
                "lecture_id": draft["lecture_id"], "unit_index": 1, "markdown": text,
            }))
            assert result["ok"] and result["ready_to_finalize"]
            evaluation = result["unit_evaluation"]
            assert evaluation["score"] == round(ev.score * 100, 1) and evaluation["ratio"] == ev.score
            assert evaluation["issues"] == ev.issues and evaluation["breakdown"] == ev.breakdown
            assert evaluation["passed"] == ev.passed == (ev.score == .88)

        custom = _parse_tool_result(await server.call_tool("create_lecture_draft", {
            "title": "短课", "topic_request": "简短说明", "mode": "custom", "total_units": 1,
        }))
        result = _parse_tool_result(await server.call_tool("upsert_lecture_unit", {
            "lecture_id": custom["lecture_id"], "unit_index": 1, "markdown": "不带标题的自定义课程。",
        }))
        assert result["ok"] and result["unit_evaluation"] is None

    asyncio.run(scenario())


@pytest.mark.parametrize("case", [
    "362", "4", "interactive", "python", "closed", "term-fragment",
    "close-interactive", "close-python", "open-interactive", "open-python",
])
def test_retry_through_http_sdk_and_journal(system, monkeypatch, case):
    """Use the real application and CrewAI. Only the provider HTTP response is synthetic."""
    client, sessions, directory = system
    runner = AdaptiveRunner("微积分入门")
    spec = runner.spec
    if case == "term-fragment":
        # Give unit two a required term so restoring it can outscore a full draft.
        spec.units[1].introduce_terms = spec.units[0].introduce_terms
        spec.units[0].introduce_terms = []
        runner.plan["units"][1]["introduce_terms"] = spec.units[1].introduce_terms
        runner.plan["units"][0]["introduce_terms"] = []
    parts = [sample_unit(spec, i) for i in range(6)]
    fragment = case in ("362", "4", "term-fragment")
    index = 1 if fragment else 0
    if fragment:
        draft = ("# 多余标题\n\n## 本节\n\n" + "例" * 1722 if case == "term-fragment" else
                 "# 多余标题\n\n" + sized_unit(spec, 1, 1724))
        retry = "## 四字残稿" if case == "4" else sized_unit(spec, 1, 362)
        assert character_count(draft) == 1728 and character_count(retry) == (4 if case == "4" else 362)
        original = evaluate_unit(draft, spec.units[1], 1, parts[:1], spec)
        replacement = evaluate_unit(retry, spec.units[1], 1, parts[:1], spec)
        assert original.score == (.675 if case == "term-fragment" else .925) and not original.passed
        assert replacement.score == (.601 if case == "4" else .6905) and not replacement.passed
    elif case.startswith(("open-", "close-")):
        fence = "```python" if case.endswith("python") else "~~~interactive-visual"
        suffix = "\n\n" + fence + "\n# 演示"
        open_draft = sized_unit(spec, 0, 1119 - character_count(suffix)) + "\n\n### 例题" + suffix
        assert character_count(open_draft) == 1121
        assert evaluate_unit(open_draft, spec.units[0], 0, [], spec).score == 1
        if case.startswith("close-"):
            draft = open_draft
            retry = sized_unit(spec, 0, 1123).replace("以下为", "### Derivative\n\n以下为")
            assert character_count(retry) == 1133
            assert evaluate_unit(retry, spec.units[0], 0, [], spec).score == .8
        else:
            draft, retry = "前言\n\n" + parts[0], open_draft
            assert evaluate_unit(draft, spec.units[0], 0, [], spec).score == .925
    else:
        fence = "```python" if case == "python" else "~~~interactive-visual"
        draft = parts[0] + "\n\n" + fence + "\n# 演示"
        retry = draft + "\n~~~~" if case == "closed" else draft
    parts[index] = draft
    expected = parts.copy()
    if case == "closed" or case.startswith("close-"):
        expected[index] = retry

    replies = [asyncio.run(runner.arun(skill, {})) for skill in
               ("understand-request", "plan-teaching-course", "analyze-dependencies", "build-outline", "check-outline")]
    sent = []
    pending = []
    accepted = []
    checkpoint = TaskStore.checkpoint

    def capture(store, task_id, snapshot, *args, **kwargs):
        result = checkpoint(store, task_id, snapshot, *args, **kwargs)
        if snapshot.get("pending_unit_repair") == index:
            pending.append(store.get(task_id)["state"])
        if len(snapshot["lecture_parts"]) == index + 1 and not snapshot.get("repair_checkpoint"):
            accepted.append(store.get(task_id)["state"])
        return result

    def respond(request):
        assert request.url.host == GEMINI_HOST
        body = json.loads(request.content)
        messages = "\n".join(m["content"] for m in body["messages"])
        context, _ = json.JSONDecoder().raw_decode(messages.split(CONTEXT, 1)[1])
        if "unit_index" in context:
            reply = retry if context["repair_feedback"] else parts[context["unit_index"] - 1]
        elif "lecture" in context:
            reply = report(unit_scores=[100] * 6)
        else:
            reply = replies[len(sent)]
        sent.append(context)
        return completion(GEMINI_MODEL, "Final Answer: " + reply if isinstance(reply, str) else json.dumps(reply))

    monkeypatch.setattr(TaskStore, "checkpoint", capture)
    mock_transport(monkeypatch, respond)
    task_id = client.post("/api/lecture", data=dict(
        prompt=selection(runner.topic), provider="gemini", model=GEMINI_MODEL, api_key="synthetic-test-key",
    )).json()["task_id"]
    stream = client.get(f"/api/lecture/stream/{task_id}").text
    events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    assert [e["index"] for e in events if e["type"] == "step"] == list(range(7))
    assert events[-1]["type"] == "result"
    result = events[-1]["data"]
    saved = LectureState.model_validate(TaskStore.for_sessions(sessions).get(task_id)["state"])
    assert saved.lecture_parts == expected
    assert saved.lecture_review.passed == (case == "closed") and not saved.review_incomplete
    warning = None if case == "closed" else "讲义已生成，有待修订"
    task = client.get(f"/api/lecture/tasks/{task_id}").json()
    detail = client.get(f"/api/lecture/{result['id']}").json()
    assert result.get("review_warning") == detail.get("review_warning") == task.get("review_warning") == warning
    path = directory / "markdown" / f"{result['id']}.md"
    assert path.read_text(encoding="utf-8") == result["markdown"] == detail["markdown"] == "\n\n".join(expected)
    headings = TeachingMarkdown(saved.markdown).headings
    assert len(headings) == (2 if case in ("interactive", "python") else 12)
    assert [(s["start_line"], s["level"], s["title"]) for s in detail["sections"]] == [
        (h.start, h.level, h.title) for h in headings
    ]
    assert len(sent) == 13 and saved.lecture_audits == 1 and saved.repair_checkpoint is None
    context = sent[6 + index]
    assert context["unit_index"] == index + 1 and context["current_draft"] == draft
    assert ("一级标题" if fragment or case.startswith("open-") else "未闭合") in context["repair_feedback"][0]
    if case in ("interactive", "python"):
        assert any("拼接" in issue for issue in saved.lecture_review.issues)
    if fragment:
        assert any("一级标题" in issue for issue in saved.lecture_review.issues)
        snapshot, = pending
        resumed = AdaptiveRunner(runner.topic)
        flow = LectureFlow.build(runner=resumed).restore(snapshot)
        assert flow.kickoff() == saved.markdown and not flow.state.lecture_review.passed
        assert [i for i, _ in resumed.written] == [2, 3, 4, 5] and resumed.reviews == 1
    if case.startswith(("open-", "close-")) or case == "term-fragment":
        snapshot, = accepted
        resumed = AdaptiveRunner(runner.topic)
        resumed.spec = spec
        flow = LectureFlow.build(runner=resumed).restore(snapshot)
        assert flow.kickoff() == saved.markdown and not flow.state.lecture_review.passed
        assert [i for i, _ in resumed.written] == list(range(index + 1, 6)) and resumed.reviews == 1


def test_fragment_cannot_replace_blocked_original_after_semantic_repair_or_restart():
    class Runner(ReviewRunner):
        async def arun(self, name, inputs, context=None, schema=None):
            if name == "write-lecture" and context["unit_index"] == 2:
                self.written.append((1, context))
                return "## 残稿" if self.reviews else "# 多余标题\n\n" + sample_unit(self.spec, 1)
            return await super().arun(name, inputs, context, schema)

    second = report(unit_scores=[100] * 6)
    runner = Runner(report(findings=[finding(2, "source")]), second)
    snapshots = []
    flow = template_flow(runner, snapshots)
    markdown = kickoff(flow, runner.spec)
    assert [i for i, _ in runner.written] == [0, 1, 1, 2, 3, 4, 5, 1, 1] and runner.reviews == 2
    edited = next(s for s in snapshots if s["repaired_units"] == [1])
    assert edited["lecture_parts"][1] == "## 残稿"
    resumed = Runner(second)
    restored = LectureFlow.build(runner=resumed).restore(edited)
    assert restored.kickoff() == markdown and not resumed.written and resumed.reviews == 1
    for state in (flow.state, restored.state):
        assert state.lecture_parts[1] == "# 多余标题\n\n" + sample_unit(runner.spec, 1)
        assert not state.lecture_review.passed and state.lecture_review.findings[0].category == "source"
        assert not state.review_incomplete and state.lecture_audits == 2


@pytest.mark.parametrize("block,closed", [
    ("~~~~python\n~~~\n~~~~~", True), ("~~~~python\n~~~", False),
    ("~~~interactive-visual\n```\n~~~", True), ("```python\n~~~", False),
    ("```\n``` trailing", False), ("~~~", False), ("~~~\n    ~~~", False),
    ("> ~~~interactive\n> # 演示\n> ~~~~", True),
    ("- ````python\n  ```\n  ````", True),
    ("    ~~~python\n    # 缩进代码", True),
    ("<!--\n~~~interactive\n-->", True),
])
def test_fence_closure_uses_parser_boundaries(spec, block, closed):
    text = sample_unit(spec, 0) + "\n\n" + block
    ev = evaluate_unit(text.replace("\n", "\r\n"), spec.units[0], 0, [], spec)
    assert ev.passed is closed
    assert any("未闭合" in issue and "第 1 单元" in issue for issue in ev.blocking_issues) != closed


def test_assembled_sections_must_survive_even_without_a_fence(spec):
    parts = [sample_unit(spec, i) for i in range(6)]
    parts[0] += "\n\n<!-- 元数据"
    assert all(evaluate_unit(text, spec.units[i], i, parts[:i], spec).passed for i, text in enumerate(parts))
    assert len(TeachingMarkdown("\n\n".join(parts)).headings) == 2
    assert any("拼接" in issue for issue in deterministic_issues(parts, spec))


def test_placeholder_after_heading_is_independent_of_first_mention():
    spec = resolve_request(fixed_selection())
    term = spec.terms[0]
    text = sample_unit(spec, 0).replace("以下为自拟示例。", "## Relational Algebra")
    valid = evaluate_unit(text, spec.units[0], 0, [], spec)
    assert valid.passed and valid.score == .9 and len(valid.issues) == 1
    bad = text.replace(term.explanation, "？")
    ev = evaluate_unit(bad, spec.units[0], 0, [], spec)
    assert ev.score == valid.score and not ev.passed
    assert len(ev.blocking_issues) == 1 and "仅有标点" in ev.blocking_issues[0]
    assert sum("首次出现" in issue for issue in ev.issues) == 1

    class Runner(ReviewRunner):
        async def arun(self, name, inputs, context=None, schema=None):
            if name == "write-lecture" and context["unit_index"] == 1:
                self.written.append((0, context))
                return text if context["repair_feedback"] else bad
            return await super().arun(name, inputs, context, schema)

    runner = Runner(report())
    flow = template_flow(runner)
    kickoff(flow, runner.spec)
    assert [i for i, _ in runner.written] == [0, 0, 1, 2, 3, 4, 5] and runner.reviews == 1
    assert runner.written[1][1]["repair_feedback"] == ev.issues
    assert flow.state.lecture_parts[0] == text and flow.state.lecture_review.passed


def test_alias_placeholder_after_heading_is_not_a_definition():
    spec = resolve_request(fixed_selection())
    term = next(t for t in spec.terms if t.english.endswith(" / DML"))
    text = sample_unit(spec, 0).replace(term.english, "DML").replace("以下为自拟示例。", "## DML")
    valid = evaluate_unit(text, spec.units[0], 0, [], spec)
    assert valid.passed and valid.score == .9
    bad = text.replace(term.explanation, "？")
    assert "**DML（数据操作语言，データ操作言語）**：？" in bad
    ev = evaluate_unit(bad, spec.units[0], 0, [], spec)
    assert ev.score == valid.score and not ev.passed
    assert len(ev.blocking_issues) == 1 and "仅有标点" in ev.blocking_issues[0]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("preferred,other", [
    ("closed", "open"), ("heading", "open"), ("closed", "heading"),
    ("missing", "fragment"), ("overlong", "fragment"), ("heading", "fragment"),
    ("fragment", "fragment-heading"), ("open", "fragment-open"),
    ("fragment", "fragment-open"), ("heading", "missing"), ("fragment", "shorter"),
    ("half", "below-half"), ("nested", "open"),
    ("fragment", "open"),  # Conflicting risks: keep the first draft in either order.
])
def test_rejected_drafts_preserve_integrity_in_both_orders(preferred, other, reverse):
    class Runner(AdaptiveRunner):
        async def arun(self, name, inputs, context=None, schema=None):
            if name == "write-lecture" and context["unit_index"] == 1:
                self.written.append((0, context))
                return second if context["repair_feedback"] else first
            return await super().arun(name, inputs, context, schema)

    runner = Runner("微积分入门")
    spec = runner.spec
    complete = sized_unit(spec, 0, 1100)
    closed = sized_unit(spec, 0, 1100, break_terms=("Derivative",))
    fragment = sized_unit(spec, 0, 362)
    fence = "\n\n~~~~interactive-visual\n~~~"
    candidates = {
        "closed": closed, "open": complete + fence, "heading": "#" + complete,
        "missing": "## 标题\n\n" + "例" * 1100,
        "fragment": fragment, "fragment-heading": "#" + fragment, "fragment-open": fragment + fence,
        "shorter": sized_unit(spec, 0, 150), "overlong": sized_unit(spec, 0, 5000),
        "half": "#" + sized_unit(spec, 0, 500), "below-half": sized_unit(spec, 0, 499),
        "nested": closed + "\n\n> ~~~~python\n> ~~~\n> ~~~~\n\n- ```interactive\n  {}\n  ```",
    }
    first, second = candidates[preferred], candidates[other]
    if reverse:
        first, second = second, first
    expected = first if (preferred, other) == ("fragment", "open") else candidates[preferred]
    state = run(runner).state
    assert [i for i, _ in runner.written] == [0, 0, 1, 2, 3, 4, 5]
    assert state.lecture_parts[0] == expected and not state.lecture_review.passed
    assert state.lecture_audits == 1 and state.repair_checkpoint is None


@pytest.mark.parametrize("introduce_fence", [True, False])
def test_reaudit_and_restart_agree_on_fence_risk_despite_semantic_score(introduce_fence):
    class Runner(ReviewRunner):
        async def arun(self, name, inputs, context=None, schema=None):
            if name == "write-lecture" and context["unit_index"] == 1:
                self.written.append((0, context))
                return opened if bool(self.reviews) == introduce_fence else closed
            return await super().arun(name, inputs, context, schema)

    second = report(unit_scores=[100 if introduce_fence else 80] + [95] * 5)
    runner = Runner(report(unit_scores=[87] + [95] * 5), second)
    opened = sample_unit(runner.spec, 0) + "\n\n~~~python\n# 演示"
    closed = "前言\n\n" + sample_unit(runner.spec, 0)
    snapshots = []
    flow = template_flow(runner, snapshots)
    markdown = kickoff(flow, runner.spec)
    assert [i for i, _ in runner.written] == [0, 0, 1, 2, 3, 4, 5, 0, 0] and runner.reviews == 2
    edited = next(s for s in snapshots if s["repaired_units"] == [0])
    resumed = Runner(second)
    restored = LectureFlow.build(runner=resumed).restore(edited)
    assert restored.kickoff() == markdown and not resumed.written and resumed.reviews == 1
    assert restored.state.lecture_review == flow.state.lecture_review
    assert flow.state.lecture_parts[0] == closed and len(TeachingMarkdown(markdown).headings) == 12
    assert not flow.state.lecture_review.passed and not flow.state.review_incomplete
