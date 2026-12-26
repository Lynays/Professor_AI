"""Part 09. Compare the web result with the actual MCP tool, offline."""
import asyncio
import json

import pytest

from backend.mcp.server import create_mcp_server
from backend.models.visual_context import LIMITS
from backend.runtime.task_store import TaskStore
from backend.teaching_templates.models import TeachingSpec
from backend.workflows.lecture_flow import LectureFlow
from backend.workflows.models import LectureState, REVIEW_INCOMPLETE_WARNING
from test_adaptive_teaching import AdaptiveRunner, selection, subject_plan
from test_final_review import report
from test_gemini_integration import GEMINI_MODEL, completion, mock_transport
from test_mcp_server import _parse_tool_result
from test_outline_mapping import dependencies, lesson, outline, report as outline_report
from test_phase1 import system
from test_teaching_templates import sample_unit
from test_writing_delivery import _messages


QUIZ = '{"type":"quiz","question":"1+1","options":["2","3"],"answer":0,"explanation":"相加得到 2"}'
BAD_QUIZ = QUIZ.replace('"answer":0', '"answer":2')


def block(code, lang="interactive-block"):
    return f"\n\n~~~{lang}\n{code}\n~~~"


def visual(code):
    return block("<!-- title: 演示 -->\n" + code, "interactive-visual")


def generate(system, monkeypatch, topic, write, *, adaptive=False, invalid_review=False):
    client, sessions, _ = system
    calls = []
    plan = subject_plan(topic) if adaptive else None

    def respond(request):
        name, message, ctx = _messages(request)
        calls.append((name, message, ctx))
        if name is None:
            return completion(GEMINI_MODEL, "Final Answer: " + write(ctx))
        if name == "LectureReview" and invalid_review:
            return completion(GEMINI_MODEL, "invalid")
        reply = {
            "TeachingRequest": dict(topic=topic),
            "CoursePlan": plan,
            "Dependencies": dependencies(plan["course_order"][1]) if plan else dict(prerequisites=[]),
            "TeachingOutline": outline(plan) if plan else dict(mapping_version=2, lesson_flow=[lesson(topic)]),
            "OutlineReview": outline_report(),
            "LectureReview": report(unit_scores=[100] * 6),
        }[name]
        return completion(GEMINI_MODEL, json.dumps(reply, ensure_ascii=False))

    mock_transport(monkeypatch, respond)
    task = client.post("/api/lecture", data=dict(
        prompt=selection(topic) if adaptive else topic, model=GEMINI_MODEL, provider="gemini", api_key="synthetic",
    )).json()["task_id"]
    stream = client.get(f"/api/lecture/stream/{task}").text
    events = [json.loads(s[6:]) for s in stream.splitlines() if s.startswith("data: ")]
    assert [e["index"] for e in events if e["type"] == "step"] == list(range(7))
    assert events[-1]["type"] == "result"
    result = events[-1]["data"]
    job = client.get(f"/api/lecture/tasks/{task}").json()
    detail = client.get(f"/api/lecture/{result['id']}").json()
    state = LectureState.model_validate(TaskStore.for_sessions(sessions).get(task)["state"])
    assert job["status"] == detail["status"] == "completed"
    assert result.get("review_warning") == job.get("review_warning") == detail["review_warning"]
    assert state.markdown == detail["markdown"] == result["markdown"]
    mcp = create_mcp_server()
    validation = _parse_tool_result(asyncio.run(mcp.call_tool(
        "validate_lecture_markdown", {"markdown": detail["markdown"]},
    )))
    assert validation == result["interactive_validation"]
    assert all(("双轨可互动内容规范" in msg) == (name is None) for name, msg, _ in calls)
    return calls, state, result


@pytest.mark.parametrize("case", ["valid", "errors", "advice", "plain"])
def test_custom_report_without_extra_calls(system, monkeypatch, case):
    valid = block(QUIZ, "interactive") + visual("<svg><path/></svg>")
    errors = (block("{bad}") + block(BAD_QUIZ) + visual('<script src="https://example.org/app.js"></script>')
              + visual("<svg><g></svg>") + "\n\n~~~interactive-block\n" + QUIZ)
    payload = dict(summary="读" * (LIMITS["summary"] + 1), params={}, metrics={})
    advice = visual("<button>重置</button>") + visual(
        f"<script>window.ProfessorViz.reportState({json.dumps(payload)})</script>"
    )
    text = {"valid": "# 自测" + valid, "errors": "# 检测" + errors, "advice": "# 操作" + advice,
            "plain": "一句话。\n\n~~~~markdown\n~~~interactive-block\n{bad}\n~~~\n~~~~"}[case]
    topic = "冒泡排序" if case == "valid" else "史料考证"
    calls, state, result = generate(system, monkeypatch, topic, lambda ctx: text)
    assert [c[0] for c in calls] == ["TeachingRequest", "Dependencies", "TeachingOutline", "OutlineReview", None]
    assert ("交换前，比较 4 和 2" in calls[-1][1]) == (case == "valid")
    assert state.markdown == text and state.lecture_review is None and not state.lecture_parts
    validation = result["interactive_validation"]
    assert validation["ok"] == (case != "errors")
    if case == "errors":
        assert {(e["code"], e["line"]) for e in validation["errors"]} == {
            ("BLOCK_INVALID_JSON", 3), ("QUIZ_INVALID_ANSWER", 7), ("VISUAL_EXTERNAL_URL", 11),
            ("VISUAL_UNBALANCED_TAGS", 16), ("UNCLOSED_FENCE", 21),
        }
        assert "有待修订" in result["review_warning"] and "第 " in result["review_warning"]
    elif case == "advice":
        assert [w["code"] for w in validation["warnings"]] == ["VISUAL_MISSING_REPORT_STATE", "VISUAL_STATE_LIMIT"]
        assert "互动建议（第 3 行）" in result["review_warning"]
    else:
        assert not result.get("review_warning")
        for key in ("block_count", "visual_count"):
            assert validation["stats"][key] == int(case == "valid")


@pytest.mark.parametrize("outcome", ["repaired", "unresolved", "incomplete", "advice"])
def test_unit_retry_and_review_status(system, monkeypatch, outcome):
    snapshots = []
    checkpoint = TaskStore.checkpoint

    def record(self, task_id, state, labels):
        checkpoint(self, task_id, state, labels)
        if state.get("pending_unit_repair") == 1:
            snapshots.append(self.get(task_id)["state"])

    monkeypatch.setattr(TaskStore, "checkpoint", record)

    def write(ctx):
        text = sample_unit(TeachingSpec.model_validate(ctx["teaching_spec"]), ctx["unit_index"] - 1)
        if ctx["unit_index"] != 2:
            return text
        if outcome == "advice":
            return text + visual("<input type=range>")
        return text + block(QUIZ if ctx.get("current_draft") and outcome == "repaired" else BAD_QUIZ)

    topic = "微积分入门"
    calls, state, result = generate(system, monkeypatch, topic, write, adaptive=True,
                                    invalid_review=outcome == "incomplete")
    writers = [(msg, ctx) for name, msg, ctx in calls if name is None]
    assert [ctx["unit_index"] for _, ctx in writers] == [1, 2] + ([] if outcome == "advice" else [2]) + [3, 4, 5, 6]
    assert sum(name == "LectureReview" for name, _, _ in calls) == 1
    assert state.lecture_review.passed == (outcome in ("advice", "repaired"))
    assert state.review_incomplete == (outcome == "incomplete")
    assert result.get("review_warning") == {
        "incomplete": REVIEW_INCOMPLETE_WARNING, "unresolved": "讲义已生成，有待修订",
    }.get(outcome)
    if outcome == "advice":
        assert result["interactive_validation"]["warnings"][0]["code"] == "VISUAL_MISSING_REPORT_STATE"
        return
    message, retry = writers[2]
    assert BAD_QUIZ in retry["current_draft"] and "若第二项正确" in message
    issue, = retry["repair_feedback"]
    assert "第 2 单元第 " in issue and "[QUIZ_INVALID_ANSWER]" in issue
    assert writers[3][1]["previous_lecture"] == "\n\n".join(state.lecture_parts[:2])
    assert (BAD_QUIZ in state.markdown) == (outcome != "repaired")
    if outcome == "unresolved":
        assert issue in state.lecture_review.issues
        runner = AdaptiveRunner(topic)
        restored = LectureFlow.build(runner=runner).restore(snapshots[0])
        assert restored.kickoff() == state.markdown
        assert [i for i, _ in runner.written] == [2, 3, 4, 5]
        assert not restored.state.lecture_review.passed
