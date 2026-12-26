"""Offline acceptance and recovery contracts for the two template reviewers."""
import json

import pytest
from fastapi import HTTPException

from backend.runtime.agent_manager import AgentManager
from backend.runtime.task_store import TaskStore
from backend.teaching_templates.models import LectureReview
from backend.teaching_templates.registry import resolve_request
from backend.workflows.lecture_flow import LectureFlow
from backend.workflows.models import REVIEW_INCOMPLETE_WARNING, STEPS
from fixtures.prompt_workflow.probe import plan
from test_adaptive_teaching import AdaptiveRunner, run
from test_agent_skills import TeachingRunner
from test_phase1 import system
from test_teaching_templates import TemplateRunner, kickoff, selection, template_flow


def report(**changes):
    return dict(coverage_ok=True, scope_ok=True, examples_ok=True, coherence_ok=True,
                unit_scores=[88] * 6) | changes


def finding(unit, category, severity="blocking", goal_id=None):
    return dict(unit=unit, severity=severity, category=category, goal_id=goal_id,
                location="例题第二行", evidence="对照合成示例", repair="核对并修正该行")


class ReviewRunner(TemplateRunner):
    def __init__(self, *reports):
        super().__init__(resolve_request(selection()))
        self.reports = iter(reports)

    async def arun(self, name, inputs, context=None, schema=None):
        if name == "review-lecture":
            self.reviews += 1
            result = next(self.reports)
            if isinstance(result, Exception):
                raise result
            return result
        result = await super().arun(name, inputs, context, schema)
        if name == "write-lecture" and self.reviews:
            result += f"\n<!-- revised {context['unit_index']} -->"
        return result


def test_high_scores_do_not_excuse_missing_goal_or_source_error():
    class ConflictingReview(AdaptiveRunner):
        async def arun(self, name, inputs, context=None, schema=None):
            if name == "review-teaching-course":
                self.reviews += 1
                return report(coverage_ok=False, scope_ok=False, examples_ok=False, coherence_ok=False,
                              missing_goal_ids=["G0"], affected_units=[1], issues=["第 1 单元来源有误"])
            return await super().arun(name, inputs, context, schema)

    runner = ConflictingReview("微积分入门")
    runner.plan = plan()
    state = run(runner).state
    assert state.teaching_spec.units[0].goal_ids == ["G0"]
    assert runner.reviews == 2 and state.repaired_units == [0]
    assert state.completed == list(STEPS) and state.markdown == "\n\n".join(state.lecture_parts)
    assert not state.lecture_review.passed and not state.review_incomplete


def test_scores_goal_mapping_and_blockers_select_only_evidenced_units():
    runner = ReviewRunner(report(
        unit_scores=[88, 87, 90, 92, 99, 88],
        missing_goal_ids=["G01"], affected_units=[2, 2],
        findings=[finding(3, "length", "minor"), finding(4, "source", "minor"),
                  finding(6, "fact"), finding(6, "fact")],
    ), report())
    flow = template_flow(runner)
    kickoff(flow, runner.spec)
    assert flow.state.repaired_units == [0, 1, 3, 5]
    assert runner.reviews == 2 and flow.state.lecture_review.passed
    assert not flow.state.review_incomplete


def test_unscored_new_result_is_not_a_legacy_checkpoint():
    unscored = report()
    del unscored["unit_scores"]
    runner = ReviewRunner(unscored)
    flow = template_flow(runner)
    assert kickoff(flow, runner.spec)
    assert flow.state.review_incomplete and not flow.state.lecture_review.passed
    assert runner.reviews == 1 and len(runner.written) == 6


@pytest.mark.parametrize("invalid", [
    dict(review_version=1), dict(coverage_ok=False), dict(issues=["无法判定严重程度"]),
    dict(missing_goal_ids=["UNKNOWN"]), dict(affected_units=[0]), dict(affected_units=[7]),
    dict(affected_units=[True]), dict(findings=[finding(7, "fact")]),
    dict(findings=[finding(2, "missing_goal", goal_id="G01")]),
    dict(unit_scores=[]), dict(unit_scores=[99] * 5), dict(unit_scores=[95] * 7),
    *[dict(unit_scores=[x] + [90] * 5) for x in (float("inf"), float("nan"), -1, 101, True, "95")],
])
def test_invalid_or_ambiguous_review_is_incomplete_without_rewrites(invalid):
    runner = ReviewRunner(report(**invalid))
    flow = template_flow(runner)
    assert kickoff(flow, runner.spec)
    assert runner.reviews == 1 and len(runner.written) == 6
    assert flow.state.review_incomplete and not flow.state.lecture_review.passed
    assert not flow.state.lecture_review.unit_scores


@pytest.mark.parametrize("scored", [False, True])
def test_unversioned_checkpoint_replays_legacy_decision(scored):
    snapshots = []
    runner = ReviewRunner(report())
    markdown = kickoff(template_flow(runner, snapshots), runner.spec)
    checkpoint = next(s for s in snapshots if s["lecture_audits"] == 1)
    legacy = report(coverage_ok=False, missing_goal_ids=["G01"], issues=["个别措辞可再精炼"],
                    unit_scores=[88, 92, 95, 90, 89, 94]) if scored else report()
    if not scored:
        del legacy["unit_scores"]
    checkpoint["lecture_review"] = legacy
    resumed = ReviewRunner()
    flow = LectureFlow.build(runner=resumed).restore(checkpoint)
    assert flow.kickoff() == markdown
    assert flow.state.lecture_review.review_version == 1 and flow.state.lecture_review.passed
    assert not resumed.written and not resumed.reviews


def test_unscored_legacy_failure_resumes_targeted_repair_then_uses_v2():
    snapshots = []
    runner = ReviewRunner(report())
    kickoff(template_flow(runner, snapshots), runner.spec)
    checkpoint = next(s for s in snapshots if s["lecture_audits"] == 1)
    checkpoint["lecture_review"] = dict(coverage_ok=False, scope_ok=True, examples_ok=True,
                                        coherence_ok=True, missing_goal_ids=["G01"])
    resumed = ReviewRunner(report())
    flow = LectureFlow.build(runner=resumed).restore(checkpoint)
    assert flow.kickoff()
    assert [index for index, _ in resumed.written] == [0] and resumed.reviews == 1
    assert flow.state.lecture_review.review_version == 2 and flow.state.lecture_review.passed


@pytest.mark.parametrize("mixed", [False, True])
def test_rollback_checkpoints_only_the_retained_text_and_corresponding_report(mixed):
    first = report(unit_scores=[82, 83 if mixed else 90] + [90] * 4, issues=["原稿问题"])
    second = report(unit_scores=[70, 90] + [90] * 4, issues=["修订稿问题"])
    snapshots = []
    runner = ReviewRunner(first, second)
    markdown = kickoff(template_flow(runner, snapshots), runner.spec)
    assert "revised 1" not in markdown and ("revised 2" in markdown) == mixed
    final = [s for s in snapshots if s["lecture_audits"] == 2]
    assert final and "markdown" not in final[0]["completed"]
    for snapshot in final:
        assert "\n\n".join(snapshot["lecture_parts"]) == markdown
        assert snapshot["review_incomplete"] == mixed
        review = snapshot["lecture_review"]
        assert "修订稿问题" not in review["issues"]
        if mixed:
            assert review["unit_scores"] == [] and "原稿问题" not in review["issues"]
        else:
            assert review["unit_scores"] == first["unit_scores"] and review["issues"] == first["issues"]
    resumed = ReviewRunner()
    assert LectureFlow.build(runner=resumed).restore(final[0]).kickoff() == markdown
    assert not resumed.written and not resumed.reviews


def test_readable_courses_keep_distinct_warnings_on_reconnect_and_history(system, monkeypatch):
    client, sessions, _ = system
    hard = report(findings=[finding(1, "source")])
    minor = report(findings=[finding(1, "wording", "minor")])
    cases = [
        (ReviewRunner(hard, hard), "讲义已生成，有待修订", False),
        (ReviewRunner(minor), None, True),
        (ReviewRunner(HTTPException(502, "模拟异常")), REVIEW_INCOMPLETE_WARNING, False),
        (TeachingRunner(), None, None),
    ]
    history = []
    for runner, warning, passed in cases:
        monkeypatch.setattr(AgentManager, "lecture", lambda task_callback=None:
                            LectureFlow.build(runner=runner, task_callback=task_callback))
        prompt = selection() if passed is not None else "学习函数"
        task_id = client.post("/api/lecture", data=dict(prompt=prompt, local="true", model="test")).json()["task_id"]
        stream = f"/api/lecture/stream/{task_id}"
        events = client.get(stream).text
        reconnect = client.get(stream, headers={"Last-Event-ID": "7"}).text
        for body in (events, reconnect):
            results = [json.loads(line[6:])["data"] for line in body.splitlines()
                       if line.startswith('data: {"type": "result"')]
            assert len(results) == 1 and results[0].get("review_warning") == warning
            assert results[0]["markdown"]
        state = TaskStore.for_sessions(sessions).get(task_id)["state"]
        assert state["markdown"] == results[0]["markdown"]
        if passed is None:
            assert state["lecture_review"] is None and state["lecture_audits"] == 0
        else:
            assert state["lecture_review"]["review_version"] == 2
            assert LectureReview.model_validate(state["lecture_review"]).passed == passed
            assert state["review_incomplete"] == (warning == REVIEW_INCOMPLETE_WARNING)
            assert runner.reviews == (2 if warning == "讲义已生成，有待修订" else 1)
        history.append((task_id, results[0]["id"], warning, state["markdown"]))
    for task_id, lecture_id, warning, markdown in reversed(history):
        task = client.get(f"/api/lecture/tasks/{task_id}").json()
        detail = client.get(f"/api/lecture/{lecture_id}").json()
        assert task["status"] == detail["status"] == "completed"
        assert task.get("review_warning") == detail["review_warning"] == warning
        assert detail["markdown"] == markdown and detail["sections"]
