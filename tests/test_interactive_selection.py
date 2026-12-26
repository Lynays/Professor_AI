"""Part 09 P1. A widget correction must preserve the chapter owning the figure."""
import json

import pytest
from fastapi.testclient import TestClient

from backend.app import app
from backend.config import settings
from backend.database.models import GenerationTask, LectureSection
from backend.runtime.task_store import TaskStore
from backend.services.interactive_validator import validate_markdown_content
from backend.teaching_templates.models import TeachingSpec
from backend.teaching_templates.writer import evaluate_unit
from backend.workflows.lecture_flow import LectureFlow
from backend.workflows.models import STEP_LABELS
from test_adaptive_teaching import AdaptiveRunner, run, selection, subject_plan
from test_final_review import report
from test_gemini_integration import (
    GEMINI_HOST, GEMINI_MODEL, ROUTER_MODEL, completion, gemini_system, mock_transport, post_settings,
)
from test_interactive_delivery import BAD_QUIZ, QUIZ, block
from test_outline_mapping import dependencies, outline, report as outline_report
from test_phase1 import system
from test_teaching_templates import sample_unit
from test_visual_context import ELLIPSE
from test_writing_delivery import _messages


def drafts(spec, case):
    body = sample_unit(spec, 1).replace("### 输入与输出", "### 矩形面积实验" if case != "single" else "输入与输出")
    body += "\n\n本节专属矩形。\n\n" + ELLIPSE
    complete = body + block(BAD_QUIZ)
    valid = body + block(QUIZ)
    broken = valid.replace("## 极限的直观含义", "极限的直观含义").replace("### 矩形面积实验", "矩形面积实验")
    if case == "normal":
        return complete, valid, valid
    if case == "reverse":
        return broken, complete, complete
    return complete, broken, complete


@pytest.mark.parametrize("provider,model,host", [
    ("gemini", GEMINI_MODEL, GEMINI_HOST),
    ("openrouter", ROUTER_MODEL, "openrouter.ai"),
    ("ollama", "llama3.2", "ollama.test"),
])
@pytest.mark.parametrize("case", ["lost", "single", "reverse", "normal"])
def test_quiz_repair_keeps_section_and_citation_after_restart(gemini_system, monkeypatch, provider, model, host, case):
    client, sessions, directory = gemini_system
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://ollama.test")
    topic = "微积分入门"
    plan = subject_plan(topic)
    journal = TaskStore.for_sessions(sessions)
    checkpoint = TaskStore.checkpoint
    snapshots, calls, questions = [], [], []

    def record(store, task_id, state, labels):
        checkpoint(store, task_id, state, labels)
        if len(state["lecture_parts"]) == 2 and not state["repair_checkpoint"] and not snapshots:
            snapshots.append(store.get(task_id)["state"])

    def respond(request):
        name, message, ctx = _messages(request, host)
        if "Current Section:" in message:
            questions.append(message)
            return completion(model, "Final Answer: 半宽为 2.83。")
        calls.append((name, ctx))
        if name is None:
            spec = TeachingSpec.model_validate(ctx["teaching_spec"])
            n = ctx["unit_index"]
            if n == 2:
                first, retry, _ = drafts(spec, case)
                part = retry if ctx.get("current_draft") else first
            else:
                part = sample_unit(spec, n - 1) + f"\n\n邻章标记{n}。"
            return completion(model, "Final Answer: " + part)
        reply = {
            "TeachingRequest": dict(topic=topic), "CoursePlan": plan,
            "Dependencies": dependencies(plan["course_order"][1]), "TeachingOutline": outline(plan),
            "OutlineReview": outline_report(), "LectureReview": report(unit_scores=[100] * 6),
        }[name]
        return completion(model, json.dumps(reply, ensure_ascii=False))

    def verify(api, key):
        stream = api.get(f"/api/lecture/stream/{key}").text
        events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
        assert [e["index"] for e in events if e["type"] == "step"] == list(range(7))
        assert events[-1]["type"] == "result"
        result = events[-1]["data"]
        job = api.get(f"/api/lecture/tasks/{key}").json()
        course = result["id"]
        detail = api.get(f"/api/lecture/{course}").json()
        state = journal.get(key)["state"]
        spec = TeachingSpec.model_validate(state["teaching_spec"])
        first, retry, expected = drafts(spec, case)
        parts = state["lecture_parts"]
        evaluations = [evaluate_unit(text, spec.units[1], 1, parts[:1], spec, check_interactive=True)
                       for text in (first, retry)]
        assert [ev.score for ev in evaluations] == {
            "normal": [1, 1], "reverse": [.925, 1],
        }.get(case, [1, .925])
        assert [ev.passed for ev in evaluations] == [False, case == "normal"]
        assert parts[1] == expected
        saved = (directory / "markdown" / f"{course}.md").read_text(encoding="utf-8")
        assert saved == result["markdown"] == detail["markdown"] == state["markdown"] == "\n\n".join(parts)
        assert calls[-1][0] == "LectureReview" and calls[-1][1]["lecture"] == saved
        assert state["lecture_audits"] == 1 and not state["review_incomplete"]
        assert state["pending_unit_repair"] is state["repair_checkpoint"] is None
        warning = None if case == "normal" else "讲义已生成，有待修订"
        assert job.get("review_warning") == detail["review_warning"] == result.get("review_warning") == warning
        validation = result["interactive_validation"]
        assert validation == validate_markdown_content(saved).model_dump()
        assert [e["code"] for e in validation["errors"]] == ([] if not warning else ["QUIZ_INVALID_ANSWER"])
        assert state["lecture_review"]["issues"] == (evaluations[int(case == "reverse")].issues if warning else [])

        title = "极限的直观含义" if case == "single" else "矩形面积实验"
        figure, quiz = detail["visual_blocks"]
        with sessions() as db:
            rows = db.query(LectureSection).filter_by(lecture_id=course).order_by(LectureSection.order).all()
            assert len(rows) == len(detail["sections"]) == (11 if case == "single" else 12)
            section, = [row for row in rows if row.title == title]
            assert figure["section_id"] == quiz["section_id"] == section.id
            assert "本节专属矩形" in section.content and "邻章标记" not in section.content
            section_id = section.id
        reference = dict(version=1, kind="template", template=figure["template"], source=figure["source"],
                         selection=dict(mode="slider", x=2.83))
        response = api.post("/api/chat", json=dict(lecture_id=course, section_id=section_id,
                            visual_context=reference, question="这里的半宽是多少？"))
        assert response.status_code == 200 and response.json()["visual_context"]["metrics"]["x"] == 2.83
        assert f"Current Section:\n{title}" in questions[-1]
        assert "本节专属矩形" in questions[-1] and "邻章标记" not in questions[-1]
        return saved

    monkeypatch.setattr(TaskStore, "checkpoint", record)
    mock_transport(monkeypatch, respond)
    assert post_settings(client, provider, model, "synthetic").status_code == 200
    task = client.post("/api/lecture", data=dict(
        prompt=selection(topic), provider=provider, model=model, api_key="synthetic",
    )).json()["task_id"]
    saved = verify(client, task)
    assert len(calls) == 13 and len(questions) == 1
    assert [ctx["unit_index"] for name, ctx in calls if name is None] == [1, 2, 2, 3, 4, 5, 6]
    snapshot, = snapshots
    assert calls[8][1]["previous_lecture"] == "\n\n".join(snapshot["lecture_parts"])
    remaining = calls[8:]
    calls.clear()
    key = "restart-after-choice"
    journal.create(key, journal.get(task)["payload"], "synthetic")
    journal.checkpoint(key, snapshot, STEP_LABELS)
    with sessions.begin() as db:
        db.add(GenerationTask(id=key, status="running"))
    with TestClient(app) as restarted:
        assert verify(restarted, key) == saved
    assert calls == remaining and len(questions) == 2


def test_reaudit_restores_structured_original_and_matching_report():
    class Runner(AdaptiveRunner):
        async def arun(self, name, inputs, context=None, schema=None):
            if name == "review-teaching-course":
                self.reviews += 1
                return report(unit_scores=[100, 80 if self.reviews == 1 else 100, 100, 100, 100, 100])
            if name == "write-lecture" and context["unit_index"] == 2:
                self.written.append((1, context))
                # Neither the initial rule retry nor the semantic retry improves
                # its own draft. Compare both rejected versions after re-audit.
                return broken if self.reviews else original
            return await super().arun(name, inputs, context, schema)

    runner = Runner("微积分入门")
    original, broken, _ = drafts(runner.spec, "lost")
    snapshots = []
    live = run(runner, snapshots)
    assert [i for i, _ in runner.written] == [0, 1, 1, 2, 3, 4, 5, 1, 1]
    pending = next(s for s in snapshots if s["repaired_units"] == [1])
    assert pending["lecture_parts"][1] == broken
    resumed = Runner(runner.topic)
    resumed.reviews = 1
    restored = LectureFlow.build(runner=resumed).restore(pending)
    assert restored.kickoff() == live.state.markdown and not resumed.written
    for state in (live.state, restored.state):
        assert state.lecture_audits == 2 and not state.review_incomplete
        assert state.lecture_parts[1] == original and not state.lecture_review.passed
        assert state.lecture_review.unit_scores[1] == 80
        issue, = state.lecture_review.issues
        assert "QUIZ_INVALID_ANSWER" in issue
