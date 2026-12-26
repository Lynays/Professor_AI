"""Part 03. Observe delivered unit requests and replay durable repair boundaries offline."""
import asyncio
import json

import pytest
from fastapi import HTTPException

from backend.database.models import GenerationTask
from backend.runtime.agent_manager import AgentManager
from backend.runtime.task_store import TaskStore
from backend.services.lecture_service import LectureService
from backend.workflows.lecture_flow import LectureFlow
from backend.workflows.models import LectureState, REVIEW_INCOMPLETE_WARNING, STEP_LABELS, STEPS
from fixtures.prompt_workflow.probe import CELL, PDF, Probe
from test_final_review import ReviewRunner, finding, report
from test_phase1 import system
from test_teaching_templates import kickoff, selection, template_flow


@pytest.mark.parametrize("reverse", [False, True])
def test_two_units_receive_only_their_draft_and_located_evidence(monkeypatch, reverse):
    findings = [finding(i, "source", goal_id="G05") | dict(
        location=f"例题{i}", evidence=f"第 2 页表格 CELL{i}", repair=f"FIX{i}"
    ) for i in (2, 5)]
    notes = ["第 5 单元 G02 NOTE5", "G02 NOTE2", "第 2 单元和第 5 单元 BOTH", "UNLOCATED"]
    if reverse:
        findings.reverse()
        notes.reverse()

    class LocalProbe(Probe):
        async def answer(self, call):
            if call.name == "review-teaching-course" and "DRAFT2" in call.context["lecture"]:
                return report(findings=findings, issues=notes, missing_goal_ids=["G05"])
            text = await super().answer(call)
            i = call.context.get("unit_index")
            if i in (2, 5):
                marker = "REVISED" if call.context["repair_feedback"] else "DRAFT"
                text += f"\n<!-- {marker}{i} -->"
            return text

    probe = LocalProbe(monkeypatch)
    state = probe.run()
    original = next(s for s in probe.snapshots if s["lecture_audits"] == 1)["lecture_parts"]
    retries = [m for m in probe.messages if m.context.get("repair_feedback")]
    assert [m.label for m in retries] == ["write-lecture/2", "write-lecture/5"]
    for call, i, other in zip(retries, (2, 5), (5, 2)):
        ctx = call.context
        assert ctx["current_draft"] == original[i - 1]
        assert ctx["previous_lecture"] == "\n\n".join(state.lecture_parts[:i - 1])
        assert ctx["pdf_source"] == PDF and CELL in call.body
        assert "只读前文" in ctx["writing_instruction"]
        assert f"完整第 {i} 单元" in ctx["writing_instruction"]
        feedback = "\n".join(ctx["repair_feedback"])
        assert ("补齐目标 G05" in feedback) == (i == 5)
        for prefix in ("例题", "CELL", "FIX", "NOTE"):
            assert feedback.count(f"{prefix}{i}") == 1
            assert f"{prefix}{other}" not in call.body
        assert f"DRAFT{other}" not in call.body and call.body.count(f"DRAFT{i}") == 1
        assert "UNLOCATED" not in call.body and "BOTH" not in call.body
    for i in (0, 2, 3, 5):
        assert state.lecture_parts[i] == original[i]
    assert state.lecture_review.passed and state.lecture_audits == 2
    assert state.repair_checkpoint is None and state.completed == list(STEPS)


@pytest.mark.parametrize("failure", [None, HTTPException(502), TimeoutError()])
def test_score_only_review_then_rule_repair_uses_latest_candidate(monkeypatch, failure):
    class NestedProbe(Probe):
        async def answer(self, call):
            if call.name == "review-teaching-course" and not any(
                m.context.get("repair_feedback") for m in self.messages
            ):
                return report(unit_scores=[95, 87, 95, 95, 95, 95])
            if call.context.get("repair_feedback"):
                if "SHORT" not in call.context["current_draft"]:
                    return "## SHORT"
                if failure:
                    raise failure
            return await super().answer(call)

    probe = NestedProbe(monkeypatch)
    state = probe.run(pdf_text="")
    semantic, rule = [m.context for m in probe.messages if m.context.get("repair_feedback")]
    assert semantic["unit_index"] == rule["unit_index"] == 2
    assert "自拟示例" in semantic["pdf_source"]
    note, = semantic["repair_feedback"]
    assert "G02" in note and "复核" in note and "不虚构" in note
    assert rule["current_draft"] == "## SHORT" and "SHORT" not in semantic["current_draft"]
    assert rule["repair_feedback"][0] == note and "字符数" in rule["repair_feedback"][1]
    assert ("SHORT" in state.markdown) == bool(failure)
    assert state.lecture_audits == 2 and state.repair_checkpoint is None
    pending = next(s for s in probe.snapshots if s["pending_unit_repair"] == 1)
    resumed = Probe(monkeypatch)
    restored = resumed.run(checkpoint=pending)
    assert [m.name for m in resumed.messages] == ["review-teaching-course"]
    assert restored.lecture_parts[1] == "## SHORT" and restored.repair_checkpoint is None
    # A legacy nested retry has no intermediate text. Preserve the audited course.
    pending.pop("repair_checkpoint")
    legacy = Probe(monkeypatch)
    restored = legacy.run(checkpoint=pending)
    assert not legacy.messages and restored.lecture_parts == pending["lecture_parts"]
    assert not restored.lecture_review.passed and restored.lecture_audits == 2


def test_rule_recovery_checks_identity_version_and_unit(monkeypatch):
    probe = Probe(monkeypatch, "rule")
    probe.run()
    snapshot = next(s for s in probe.snapshots if s["pending_unit_repair"] == 1)
    for change in (dict(flow_id="different"), dict(version=2), dict(pending_index=0), dict(rule_draft=" ")):
        with pytest.raises(ValueError):
            LectureState.model_validate(snapshot | {"repair_checkpoint": snapshot["repair_checkpoint"] | change})
    resumed = Probe(monkeypatch)
    state = resumed.run(checkpoint=snapshot)
    assert state.lecture_parts[1] == snapshot["repair_checkpoint"]["rule_draft"]
    assert [m.context.get("unit_index") for m in resumed.messages] == [3, 4, 5, 6, None]
    assert state.pending_unit_repair is state.repair_checkpoint is None


@pytest.mark.parametrize("blocker", [dict(missing_goal_ids=["G01"]), dict(findings=[finding(1, "source")])])
def test_higher_score_with_blocker_rolls_back_report_even_after_restart(blocker):
    first = report(unit_scores=[91] * 6, **blocker)
    second = report(unit_scores=[100] * 6, **blocker)
    snapshots = []
    runner = ReviewRunner(first, second)
    flow = template_flow(runner, snapshots)
    kickoff(flow, runner.spec)
    before = next(s for s in snapshots if s["lecture_audits"] == 1)
    edited = next(s for s in snapshots if s["repaired_units"] == [0])
    assert "revised 1" in edited["lecture_parts"][0]
    resumed = ReviewRunner(second)
    restarted = LectureFlow.build(runner=resumed).restore(edited)
    assert restarted.kickoff() == flow.state.markdown == "\n\n".join(before["lecture_parts"])
    assert not resumed.written and resumed.reviews == 1
    for state in (flow.state, restarted.state):
        assert not state.review_incomplete and not state.lecture_review.passed
        assert state.lecture_review.model_dump() == before["lecture_review"]
        assert state.repair_checkpoint is None and state.lecture_audits == 2


@pytest.mark.parametrize("stage,expected_writes", [
    ("admitted", []), ("generated", [4]), ("before_review", []), ("sealed", []),
])
def test_sqlite_resume_selects_by_blockers_before_scores(system, monkeypatch, stage, expected_writes):
    client, sessions, directory = system
    # Unit 2 still has a blocker despite its higher score. Unit 5 fixed its
    # blocker despite the lower score. Neither report covers the mixed result.
    first = report(unit_scores=[90, 88, 90, 90, 99, 90],
                   findings=[finding(5, "source"), finding(2, "fact")])
    second = report(unit_scores=[90, 99, 90, 90, 90, 90], findings=[finding(2, "fact")])
    runner = ReviewRunner(first, second)
    snapshots = []
    flow = template_flow(runner, snapshots)
    markdown = kickoff(flow, runner.spec)
    assert "revised 2" not in markdown and "revised 5" in markdown
    assert flow.state.review_incomplete and not flow.state.lecture_review.unit_scores
    checkpoints = [s for s in snapshots if s["repair_checkpoint"]]
    entry = {
        "admitted": checkpoints[0],
        "generated": next(s for s in checkpoints if s["repaired_units"] == [1]),
        "before_review": next(s for s in checkpoints if s["repaired_units"] == [1, 4]),
        "sealed": next(s for s in snapshots if s["lecture_audits"] == 2),
    }[stage]
    store = TaskStore.for_sessions(sessions)
    task_id = f"repair-{stage}"
    with sessions() as db:
        db.add(GenerationTask(id=task_id, status="running"))
        db.commit()
    store.create(task_id, dict(prompt=selection(), teaching_spec=runner.spec.model_dump(), pdf_path="",
                              pdf_name=None, pdf_content="", student_profile="{}", model="test", local=True), "")
    store.checkpoint(task_id, entry, STEP_LABELS)
    class ResumedRunner(ReviewRunner):
        async def arun(self, name, inputs, context=None, schema=None):
            if name == "write-lecture":
                number = context["unit_index"]
                self.written.append((number - 1, context))
                return context["current_draft"] + f"\n<!-- revised {number} -->"
            return await super().arun(name, inputs, context, schema)

    resumed = ResumedRunner(second)
    monkeypatch.setattr(AgentManager, "lecture", lambda task_callback=None:
                        LectureFlow.build(runner=resumed, task_callback=task_callback))

    async def restart():
        await LectureService.recover()
        await LectureService.drain()

    asyncio.run(restart())
    assert [i for i, _ in resumed.written] == expected_writes
    assert resumed.reviews == int(stage in ("generated", "before_review"))
    saved = LectureState.model_validate(store.get(task_id)["state"])
    assert saved.pending_unit_repair is saved.repair_checkpoint is None and saved.lecture_audits == 2
    if stage == "admitted":
        assert saved.lecture_parts == entry["lecture_parts"] and not saved.review_incomplete
        assert saved.lecture_review.model_dump() == entry["lecture_review"]
        warning = "讲义已生成，有待修订"
    else:
        assert saved.markdown == markdown and saved.lecture_review == flow.state.lecture_review
        warning = REVIEW_INCOMPLETE_WARNING
    stream = client.get(f"/api/lecture/stream/{task_id}").text
    events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    assert [e["index"] for e in events if e["type"] == "step"] == list(range(7))
    result = events[-1]["data"]
    detail = client.get(f"/api/lecture/{result['id']}").json()
    path = directory / "markdown" / f"{result['id']}.md"
    assert path.read_text(encoding="utf-8") == saved.markdown == result["markdown"] == detail["markdown"]
    assert result["review_warning"] == detail["review_warning"] == warning
