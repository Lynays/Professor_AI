"""Exercise the real CrewAI/SDK boundary after all six units are available."""
import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from backend.config import settings
from backend.runtime.agent_manager import AgentManager
from backend.runtime.agent_runtime import AgentRuntime
from backend.runtime.task_store import TaskStore
from backend.teaching_templates.models import LectureReview
from backend.teaching_templates.writer import write_course
from backend.workflows.lecture_flow import LectureFlow
from backend.workflows.models import LectureState, REVIEW_INCOMPLETE_WARNING
from test_final_review import ReviewRunner, finding, report
from test_gemini_integration import GEMINI_HOST, GEMINI_MODEL, ROUTER_MODEL, completion, mock_transport
from test_phase1 import system
from test_teaching_templates import kickoff, sample_unit, selection, template_flow


@pytest.mark.parametrize("provider,model,host", [
    ("openrouter", ROUTER_MODEL, "openrouter.ai"),
    ("ollama", "llama3.2", "ollama.test"),
    ("gemini", GEMINI_MODEL, GEMINI_HOST),
])
@pytest.mark.parametrize("stage", ["initial", "reaudit", "revision"])
@pytest.mark.parametrize("failure", ["502", "404", "connect", "timeout", "invalid"])
def test_provider_failure_retains_readable_course(system, monkeypatch, provider, model, host, stage, failure):
    client, sessions, directory = system
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://ollama.test")
    calls, requests = [], []

    class Runner(ReviewRunner):
        async def arun(self, name, inputs, context=None, schema=None):
            if name == "review-lecture":
                calls.append("reaudit" if calls else "initial")
            elif name == "write-lecture" and calls:
                calls.append("revision")
            else:
                return await super().arun(name, inputs, context, schema)
            return await AgentRuntime().arun(name, inputs, context=context, schema=schema)

    runner = Runner()
    original = [sample_unit(runner.spec, i) for i in range(6)]
    revised = original[0] + "\n\n第七次写作已更正。"
    first = report(unit_scores=[99] * 6, missing_goal_ids=["G01"], findings=[finding(1, "source")])
    monkeypatch.setattr(AgentManager, "lecture", lambda task_callback=None:
                        LectureFlow.build(runner=runner, task_callback=task_callback))

    def respond(request):
        assert request.url.host == host
        requests.append(calls[-1])
        if calls[-1] != stage:
            content = json.dumps(first) if calls[-1] == "initial" else "Final Answer: " + revised
            return completion(model, content)
        if failure in ("502", "404"):
            return httpx.Response(int(failure), headers={"x-should-retry": "false"},
                                  json={"error": {"message": "synthetic-provider-detail"}})
        if failure == "connect":
            raise httpx.ConnectError("offline", request=request)
        if failure == "timeout":
            raise httpx.ReadTimeout("offline", request=request)
        return completion(model, "" if stage == "revision" else "not-valid-json")

    mock_transport(monkeypatch, respond)
    task_id = client.post("/api/lecture", data=dict(
        prompt=selection(), provider=provider, model=model, api_key="synthetic-test-key",
    )).json()["task_id"]
    stream = client.get(f"/api/lecture/stream/{task_id}").text
    events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    assert calls == {"initial": ["initial"], "revision": ["initial", "revision"],
                     "reaudit": ["initial", "revision", "reaudit"]}[stage]
    assert stage in requests and len(runner.written) == 6
    assert events[-1]["type"] == "result"
    result = events[-1]["data"]
    task = client.get(f"/api/lecture/tasks/{task_id}").json()
    detail = client.get(f"/api/lecture/{result['id']}").json()
    state = TaskStore.for_sessions(sessions).get(task_id)["state"]
    warning = "讲义已生成，有待修订" if stage == "revision" else REVIEW_INCOMPLETE_WARNING
    assert result["review_warning"] == task["review_warning"] == detail["review_warning"] == warning
    assert task["status"] == detail["status"] == "completed" and detail["sections"]
    assert state["review_incomplete"] == (stage != "revision")
    review = LectureReview.model_validate(state["lecture_review"])
    assert not review.passed
    if stage == "revision":
        assert review.missing_goal_ids == ["G01"] and review.unit_scores == [99] * 6
    if stage == "reaudit":
        original[0] = revised
    assert state["lecture_parts"] == original
    saved = (directory / "markdown" / f"{result['id']}.md").read_text(encoding="utf-8")
    assert saved == result["markdown"] == detail["markdown"] == "\n\n".join(original)
    for marker in ("synthetic-provider-detail", "synthetic-test-key"):
        assert marker not in stream and marker not in json.dumps(state)


def test_interrupted_multi_unit_revision_only_reuses_a_matching_report():
    class FailingRevision(ReviewRunner):
        async def arun(self, name, inputs, context=None, schema=None):
            if name == "write-lecture" and inputs["lecture_review"] and context["unit_index"] == 2:
                raise HTTPException(502, "模拟修订失败")
            return await super().arun(name, inputs, context, schema)

    runner = FailingRevision(report(unit_scores=[99] * 6, findings=[finding(1, "fact"), finding(2, "source")]))
    snapshots = []
    flow = template_flow(runner, snapshots)
    markdown = kickoff(flow, runner.spec)
    assert "revised" not in markdown and not flow.state.repaired_units
    assert not flow.state.review_incomplete and not flow.state.lecture_review.passed
    assert runner.reviews == 1 and flow.state.lecture_review.unit_scores == [99] * 6

    # New checkpoints can restore the same originals even across a restart.
    partial = next(s for s in snapshots if s["repaired_units"] == [0])
    restored = LectureFlow.build(runner=FailingRevision()).restore(partial)
    assert restored.kickoff() == markdown
    assert restored.state.lecture_review == flow.state.lecture_review
    assert not restored.state.review_incomplete and restored.state.repair_checkpoint is None

    # In pre-Part 03 checkpoints only the mixed draft is available.
    partial.pop("repair_checkpoint")
    resumed_snapshots = []
    resumed = LectureFlow.build(runner=FailingRevision()).restore(partial, checkpoint=resumed_snapshots.append)
    mixed = resumed.kickoff()
    assert mixed == "\n\n".join(partial["lecture_parts"]) and "revised 1" in mixed
    assert resumed.state.review_incomplete and not resumed.state.lecture_review.unit_scores
    for checkpoints, expected in ((snapshots, markdown), (resumed_snapshots, mixed)):
        sealed = next(s for s in checkpoints if s["lecture_audits"] == 2)
        assert "markdown" not in sealed["completed"] and sealed["pending_unit_repair"] is None
        retry = ReviewRunner()
        assert LectureFlow.build(runner=retry).restore(sealed).kickoff() == expected
        assert not retry.written and not retry.reviews


@pytest.fixture(scope="module")
def draft():
    snapshots = []
    source = ReviewRunner(report())
    kickoff(template_flow(source, snapshots), source.spec)
    return next(s for s in snapshots if len(s["lecture_parts"]) == 6)


@pytest.mark.parametrize("error", [ValueError("bug"), RuntimeError("bug"), HTTPException(400), asyncio.CancelledError()])
@pytest.mark.parametrize("revision", [False, True])
def test_programming_errors_and_cancellation_propagate(draft, error, revision):
    class BrokenRunner(ReviewRunner):
        async def arun(self, name, inputs, context=None, schema=None):
            if name == ("write-lecture" if revision else "review-lecture"):
                raise error
            return await super().arun(name, inputs, context, schema)

    runner = BrokenRunner(report(missing_goal_ids=["G01"]))
    flow = SimpleNamespace(state=LectureState.model_validate(draft), _runner=runner, save_partial=lambda: None)
    with pytest.raises(type(error)) as caught:
        asyncio.run(write_course(flow))
    assert caught.value is error


def test_checkpoint_connection_failure_is_not_a_model_error(draft):
    def unavailable():
        raise ConnectionError("checkpoint unavailable")

    flow = SimpleNamespace(state=LectureState.model_validate(draft), _runner=ReviewRunner(report()),
                           save_partial=unavailable)
    with pytest.raises(ConnectionError, match="checkpoint unavailable"):
        asyncio.run(write_course(flow))
