"""Part 07. Replay the actual lecture route and inspect SDK requests before network I/O."""
import json
from copy import deepcopy

import pymupdf
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app import app
from backend.config import settings
from backend.database.models import GenerationTask
from backend.runtime.task_store import TaskStore
from backend.teaching_templates.models import CoursePlan
from backend.teaching_templates.planner import fill_style
from backend.teaching_templates.registry import resolve_request
from backend.workflows.lecture_flow import LectureFlow
from backend.workflows.models import STEP_LABELS, STEPS, LectureState, OutlineReview, TeachingOutline
from fixtures.prompt_workflow.probe import CONTEXT, SCHEMA
from test_adaptive_teaching import selection, subject_plan
from test_gemini_integration import GEMINI_HOST, GEMINI_MODEL, ROUTER_MODEL, completion, mock_transport
from test_phase1 import system
from test_teaching_templates import sample_unit

JOIN = "只讲 JOIN，教材其余章节不在本次范围内"
TOPICS = ["连接问题", "连接条件", "内连接", "左连接", "多重匹配", "结果核对"]
LOCATIONS = ["Join problem", "Join predicate", "Inner join", "Left join", "Multiple matches", "Check results"]


def join_plan():
    plan = subject_plan("SQL 查询基础")
    plan.update(title="JOIN", course_order=TOPICS,
                terms=[dict(english="Join", chinese="连接", japanese="結合", explanation="根据条件匹配两张表的行。")])
    for i, topic in enumerate(TOPICS):
        plan["goals"][i]["text"] = "解释" + topic
        plan["units"][i].update(title=topic, topics=[topic], introduce_terms=["Join"] if i == 0 else [])
    return plan


def lesson(topic):
    return dict(title=topic, objective="解释" + topic, concepts=[topic], question="如何理解" + topic,
                example="自拟案例", reasoning="逐步比较", pitfall="区分输入和结果", transition="回看问题")


def outline(plan):
    return dict(mapping_version=2, lesson_flow=[
        dict(lesson(unit["title"]), unit_index=n, goal_ids=unit["goal_ids"], topics=unit["topics"],
             introduce_terms=unit["introduce_terms"], evidence_ids=[n] if plan["title"] == "JOIN" else [],
             prerequisites=["基础概念"] if n == 2 else [])
        for n, unit in enumerate(plan["units"], 1)
    ])


def dependencies(concept, before=2):
    return dict(required_prerequisites=[], must_explain_before_main_topic=[], recommended_order=[],
                prerequisites=[dict(concept=concept, prerequisite="基础概念", kind="required",
                                    reason="解释概念所需", before_unit=before)], plan_conflict="")


def report(bad=False):
    return dict(coverage_score=45, ordering_ok=not bad, depth_ok=True, redundancy_found=False,
                missing_topics=["基础概念"] if bad else [], repair_needed=False,
                affected_units=[2] if bad else [], repair_suggestions=["补足前置说明"] if bad else [])


def textbook(locations):
    with pymupdf.open() as doc:
        for label in ["Database survey: storage, transactions, indexing", *locations, "Recovery"]:
            doc.new_page().insert_text((40, 60), label)
        return doc.tobytes()


def request_course(system, monkeypatch, topic, plan, *, provider="gemini", revision=None, reject=False):
    client, sessions, _ = system
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://ollama.test")
    model, host = {"gemini": (GEMINI_MODEL, GEMINI_HOST), "openrouter": (ROUTER_MODEL, "openrouter.ai"),
                   "ollama": ("llama3.2", "ollama.test")}[provider]
    prompt = selection(topic) if plan else topic
    spec = fill_style(resolve_request(prompt), CoursePlan.model_validate(plan)) if plan else None
    calls = []
    join = topic == JOIN
    draft = outline(plan) if plan else dict(mapping_version=2, lesson_flow=[
        lesson("背景"), dict(lesson(topic), prerequisites=["基础概念"])])
    if join:
        draft["lesson_flow"][1]["prerequisites"] = []
    if revision:
        draft, repaired, review, deps = revision
    locations = LOCATIONS if join else []
    if not plan and any(item.get("evidence_ids") for item in draft["lesson_flow"]):
        locations = ["Cities and society", "Painting", "Perspective"]

    def respond(request):
        assert request.url.host == host
        body = json.loads(request.content)
        name = body.get("response_format", {}).get("json_schema", {}).get("name")
        message = "\n".join(m["content"] for m in body["messages"])
        if not name and SCHEMA in message:
            name = json.JSONDecoder().raw_decode(message.split(SCHEMA, 1)[1])[0]["title"]
        ctx = json.JSONDecoder().raw_decode(message.split(CONTEXT, 1)[1])[0]
        calls.append((name, message, ctx))
        if name == "TeachingRequest":
            reply = dict(topic="JOIN" if join else topic)
        elif name == "MaterialAnalysis":
            reply = dict(analysis_status="related", evidence=[
                dict(source="text", page=i, quote=q) for i, q in enumerate(locations, 2)])
        elif name == "CoursePlan":
            reply = plan
        elif name == "Dependencies":
            reply = deps if revision else dependencies(plan["course_order"][1] if plan else topic, 2 if plan else None)
        elif name == "TeachingOutline":
            reply = deepcopy(draft)
            if revision and "review" in ctx:
                reply = repaired
            elif "review" in ctx:
                reply["lesson_flow"][1]["prerequisites"] = ["基础概念"]
                reply["lesson_flow"][3]["example"] = "无关重写"
        elif name == "OutlineReview":
            reply = review if revision else report(join)
        elif name == "LectureReview":
            reply = dict(coverage_ok=True, scope_ok=True, examples_ok=True, coherence_ok=True, unit_scores=[95]*6)
        else:
            assert name is None
            text = sample_unit(spec, ctx["unit_index"] - 1) if plan else "# 背景\n说明。\n## " + topic + "\n举例。"
            return completion(model, "Final Answer: " + text)
        return completion(model, json.dumps(reply, ensure_ascii=False))

    mock_transport(monkeypatch, respond)
    task = client.post("/api/lecture", data=dict(prompt=prompt, model=model, provider=provider,
                                                 api_key="synthetic-key"),
                       files={"pdf": ("book.pdf", textbook(locations), "application/pdf")} if locations else None
                       ).json()["task_id"]
    stream = client.get(f"/api/lecture/stream/{task}").text
    events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    if reject:
        state = TaskStore.for_sessions(sessions).get(task)["state"]
        assert events[-1]["type"] == "error" and "大纲" in events[-1]["message"]
        assert state["completed"] == list(STEPS[:5]) and state["repaired_outline"] is None
        assert [e["index"] for e in events if e["type"] == "step"] == list(range(5))
        assert all(name is not None for name, _, _ in calls)
        return state, calls
    assert [e["index"] for e in events if e["type"] == "step"] == list(range(7))
    assert events[-1]["type"] == "result"
    status = client.get(f"/api/lecture/tasks/{task}").json()
    assert status["status"] == "completed"
    assert client.get(f"/api/lecture/{status['lecture_id']}").json()["markdown"]
    return TaskStore.for_sessions(sessions).get(task)["state"], calls


def test_join_http_sdk_conflicting_review(system, monkeypatch):
    plan = join_plan()
    state, calls = request_course(system, monkeypatch, JOIN, plan)
    names = [c[0] for c in calls]
    assert names == ["TeachingRequest", "MaterialAnalysis", "CoursePlan", "Dependencies",
                     "TeachingOutline", "OutlineReview", "TeachingOutline", *([None] * 6), "LectureReview"]
    assert "transactions" in calls[1][1] and "Recovery" in calls[1][1]
    for name, message, ctx in calls[3:7]:
        assert ctx["original_request"] == JOIN and ctx["request"] == state["request"]
        assert ctx["teaching_spec"]["goals"] == plan["goals"]
        assert ctx["teaching_spec"]["units"] == state["teaching_spec"]["units"]
        assert ctx["material"] == state["material"]
        assert "transactions" not in message and "Recovery" not in message
        if name != "Dependencies":
            assert ctx["dependencies"] == state["dependencies"]
    assert "本次范围" in calls[4][1]
    assert state["review"]["repair_needed"] and calls[6][2]["review"] == state["review"]
    assert state["review"]["coverage_score"] == 45 and not state["review"]["ordering_ok"]
    assert state["outline"]["lesson_flow"][1]["prerequisites"] == []
    final = state["repaired_outline"]["lesson_flow"]
    assert state["repaired_outline"]["mapping_version"] == 2
    for i, item in enumerate(final):
        assert item["unit_index"] == i+1 and item["goal_ids"] == [f"G{i+1:02}"]
        assert item["title"] == TOPICS[i] and item["topics"] == [TOPICS[i]]
        assert item["introduce_terms"] == (["Join"] if i == 0 else [])
        assert item["evidence_ids"] == [i+1]
        evidence = state["material"]["evidence"][i]
        assert (evidence["page"], evidence["quote"]) == (i+2, LOCATIONS[i])
        if i != 1:
            assert item == state["outline"]["lesson_flow"][i]
    assert len(final) == 6 and final[1]["prerequisites"] == ["基础概念"]
    assert all(ctx["outline"] == state["repaired_outline"] for _, _, ctx in calls[7:13])


@pytest.mark.parametrize("topic,adaptive", [("微积分入门", True), ("文艺复兴历史", True), ("文艺复兴历史", False)])
def test_no_pdf_http_sdk_skip_repair(system, monkeypatch, topic, adaptive):
    state, calls = request_course(system, monkeypatch, topic, subject_plan(topic) if adaptive else None)
    names = [c[0] for c in calls]
    assert "MaterialAnalysis" not in names and names.count("TeachingOutline") == 1
    assert names.count("CoursePlan") == int(adaptive)
    message, ctx = calls[names.index("Dependencies")][1:]
    assert "前置知识" in message and "extracted from the PDF" not in message
    assert "Exam" not in message and ctx["original_request"] == topic
    check = calls[names.index("OutlineReview")][2]
    assert check["dependencies"] == state["dependencies"] and check["request"] == state["request"]
    assert state["repaired_outline"] == state["outline"] and not state["review"]["repair_needed"]
    if not adaptive:
        items = state["outline"]["lesson_flow"]
        assert len(items) == 2 and all(not item["goal_ids"] and item["unit_index"] is None for item in items)
        assert names.count(None) == 1


def checkpoint(prefix=5):
    plan = join_plan()
    spec = fill_style(resolve_request(selection(JOIN)), CoursePlan.model_validate(plan))
    snapshot = dict(user_request=JOIN, teaching_spec=spec.model_dump(), planning_attempts=1,
                    completed=list(STEPS[:prefix]), request={"topic": "JOIN"},
                    pdf_path="book.pdf",
                    pdf_content="[Page 1]\nSurvey\n" + "\n".join(
                        f"[Page {i}]\n{q}" for i, q in enumerate(LOCATIONS, 2)),
                    material=dict(analysis_status="related", evidence=[
                        dict(source="text", page=i, quote=q) for i, q in enumerate(LOCATIONS, 2)]))
    if prefix >= 3:
        snapshot["dependencies"] = dependencies(TOPICS[1])
    if prefix >= 4:
        snapshot["outline"] = outline(plan)
        snapshot["outline"]["lesson_flow"][1]["prerequisites"] = []
    if prefix >= 5:
        snapshot["review"] = report(True)
    if prefix >= 6:
        snapshot["repaired_outline"] = outline(plan)
    return snapshot


class Resume:
    """Stop on entry to the existing writer, after the last planning checkpoint."""
    def __init__(self, **answers):
        self.answers = answers
        self.calls = []
        self.saved = []

    async def arun(self, name, inputs, context, schema=None):
        self.calls.append(name)
        if name == "write-lecture":
            raise RuntimeError("entered writer")
        return self.answers[name]

    def run(self, snapshot):
        self.flow = LectureFlow.build(runner=self).restore(snapshot, self.saved.append)
        self.flow.kickoff()


@pytest.mark.parametrize("field", ["goal_ids", "unit_index", "topics", "introduce_terms", "prerequisites",
                                  "lost_source", "invented_source", "downgrade", "missing_unit"])
def test_reject_revision_before_checkpoint(field):
    candidate = outline(join_plan())
    items = candidate["lesson_flow"]
    if field == "goal_ids":
        items[1][field] = ["G404"]
    elif field == "unit_index":
        items[1][field] = 1
    elif field == "topics":
        items[2][field], items[3][field] = items[3][field], items[2][field]
    elif field == "introduce_terms":
        items[3][field] = ["Join"]
    elif field == "prerequisites":
        items[2][field], items[1][field] = items[1][field], []
    elif field == "lost_source":
        items[1]["evidence_ids"] = []
    elif field == "invented_source":
        items[1]["evidence_ids"].append(77)
    elif field == "downgrade":
        candidate = dict(lesson_flow=[dict(title="旧", objective="旧", concepts=[])])
    else:
        items.pop()
    probe = Resume(**{"repair-outline": candidate})
    before = checkpoint()
    with pytest.raises(HTTPException) as err:
        probe.run(before)
    assert err.value.status_code == 502 and "修订" in err.value.detail
    expected = {"lost_source": "教材定位", "invented_source": "evidence_ids", "downgrade": "映射",
                "missing_unit": "缺少计划单元", "prerequisites": "前置知识"}
    assert expected.get(field, field) in err.value.detail
    assert probe.calls == ["repair-outline"] and not probe.saved
    assert probe.flow.state.outline == LectureState.model_validate(before).outline
    assert probe.flow.state.completed == list(STEPS[:5]) and probe.flow.state.repaired_outline is None


@pytest.mark.parametrize("prefix", [3, 4, 5, 6])
def test_resume_uses_frozen_plan_and_rechecks_report(prefix):
    probe = Resume(**{"build-outline": checkpoint()["outline"], "check-outline": report(),
                      "repair-outline": outline(join_plan())})
    state = checkpoint(prefix)
    if prefix == 5:
        state["review"] = report()  # Even an all-clear report cannot waive missing dependencies.
    with pytest.raises(RuntimeError, match="entered writer"):
        probe.run(state)
    assert probe.calls == ["build-outline", "check-outline", "repair-outline", "write-lecture"][prefix - 3:]
    assert probe.flow.state.teaching_spec.model_dump() == state["teaching_spec"]
    assert probe.flow.state.planning_attempts == 1 and probe.flow.state.review.repair_needed
    assert probe.flow.state.review.affected_units == [2]
    assert probe.flow.state.repaired_outline.lesson_flow[1].prerequisites == ["基础概念"]
    if prefix < 6:
        assert "基础概念" in probe.flow.state.review.repair_suggestions[-1]
        assert probe.saved[-1]["completed"] == list(STEPS[:6])


@pytest.mark.parametrize("bad", ["conflict", "outside"])
def test_conflict_does_not_replan_even_after_restart(bad):
    deps = dependencies(TOPICS[1])
    if bad == "conflict":
        deps["plan_conflict"] = "必须先讲后续单元，原单元无法局部补足"
    else:
        deps["prerequisites"][0]["before_unit"] = 7
    for prefix in (2, 3):
        probe = Resume(**{"analyze-dependencies": deps})
        state = checkpoint(prefix)
        if prefix == 3:
            state["dependencies"] = deps
        with pytest.raises(HTTPException) as err:
            probe.run(state)
        assert "前置知识" in err.value.detail and err.value.status_code == 502
        assert probe.calls == (["analyze-dependencies"] if prefix == 2 else [])
        assert probe.flow.state.planning_attempts == 1 and not probe.saved
        assert probe.flow.state.teaching_spec.model_dump() == state["teaching_spec"]


def test_legacy_outline_and_dependencies_resume_without_guessing():
    state = checkpoint(4)
    state["dependencies"] = dict(required_prerequisites=[], must_explain_before_main_topic=[],
                                 recommended_order=["其他主题"])
    state["outline"] = dict(lesson_flow=[dict(title="已有标题", objective="已有目标", concepts=["已有概念"])])
    probe = Resume(**{"check-outline": report()})
    with pytest.raises(RuntimeError, match="entered writer"):
        probe.run(state)
    assert probe.calls == ["check-outline", "write-lecture"]
    result = probe.flow.state.repaired_outline
    assert result.mapping_version == 1 and result == probe.flow.state.outline
    assert len(result.lesson_flow) == 1 and result.lesson_flow[0].unit_index is None
    assert result.lesson_flow[0].title == "已有标题"


@pytest.mark.parametrize("defect", [dict(missing_topics=["缺项"]), dict(ordering_ok=False),
                                     dict(depth_ok=False), dict(redundancy_found=True)])
def test_review_flags_override_false_independently_of_score(defect):
    assert OutlineReview(**dict(report(), coverage_score=100, **defect)).repair_needed
    assert not OutlineReview(**report()).repair_needed


def test_mixed_mapping_is_repaired_even_with_a_clean_review():
    state = checkpoint(4)
    state["dependencies"]["prerequisites"] = []
    draft = state["outline"]
    del draft["mapping_version"]
    items = draft["lesson_flow"]
    del items[0]["unit_index"]
    items[2]["goal_ids"] = ["G04"]  # A real ID, assigned to the wrong unit.
    items[3]["topics"], items[4]["topics"] = items[4]["topics"], items[3]["topics"]
    items[5]["introduce_terms"] = ["Join"]
    probe = Resume(**{"check-outline": report(), "repair-outline": outline(join_plan())})
    with pytest.raises(RuntimeError, match="entered writer"):
        probe.run(state)
    assert probe.calls == ["check-outline", "repair-outline", "write-lecture"]
    assert probe.flow.state.review.affected_units == [1, 3, 4, 5, 6]
    final = probe.flow.state.repaired_outline.lesson_flow
    assert [t for item in final for t in item.topics] == state["teaching_spec"]["course_order"]
    assert [t for item in final for t in item.introduce_terms] == ["Join"]
    assert final[1] == probe.flow.state.outline.lesson_flow[1]


def test_two_custom_chapters_can_repair_without_goal_ids():
    state = checkpoint()
    state.update(user_request="文艺复兴", teaching_spec=resolve_request("文艺复兴").model_dump(),
                 request={"topic": "文艺复兴"}, pdf_path="", pdf_content="", material={}, planning_attempts=0,
                 dependencies=dependencies("文艺复兴", None),
                 outline=dict(mapping_version=2, lesson_flow=[lesson("背景"), lesson("文艺复兴")]))
    candidate = deepcopy(state["outline"])
    candidate["lesson_flow"][1]["prerequisites"] = ["基础概念"]
    candidate["lesson_flow"][0]["title"] = "无关重写"
    probe = Resume(**{"repair-outline": candidate})
    with pytest.raises(RuntimeError, match="entered writer"):
        probe.run(state)
    first, second = probe.flow.state.repaired_outline.lesson_flow
    assert first.title == "背景" and second.prerequisites == ["基础概念"]
    assert not first.goal_ids and not second.goal_ids
    assert probe.calls == ["repair-outline", "write-lecture"]


def revision_case(case):
    if case.startswith("extra"):
        plan = join_plan()
        original, fixed = outline(plan), outline(plan)
        original["lesson_flow"].append(dict(lesson("事务管理"), unit_index=7, topics=["事务管理"],
                                             goal_ids=[], evidence_ids=[]))
        review = dict(report(), affected_units=[7], repair_suggestions=["第 7 项超范围，删除事务管理"])
        if case == "extra_ambiguous":
            # The extra cannot make an unidentifiable in-scope row disposable.
            original["lesson_flow"][2].update(unit_index=1, goal_ids=["G02"])
        elif case == "extra_incomplete":
            original["lesson_flow"].pop(2)
            review["affected_units"] = [6]
        elif case == "extra_middle":
            original["lesson_flow"].insert(2, original["lesson_flow"].pop())
            review["affected_units"] = [3]
            review["repair_suggestions"] = ["删除第 3 项事务管理"]
        return JOIN, plan, (original, fixed, review, dependencies(TOPICS[1]))

    if case.startswith("reorder"):
        chapters = [dict(lesson(t), evidence_ids=[i])
                    for i, t in enumerate(("城市与社会", "绘画变革", "透视法基础"), 1)]
        revised = deepcopy([chapters[0], chapters[2], chapters[1]])
        review = dict(report(), ordering_ok=False, affected_units=[2, 3],
                      repair_suggestions=["第 2、3 章错序，先讲透视法基础"])
        if case == "reorder_plain":
            for item in chapters + revised:
                item.pop("evidence_ids")
        elif case == "reorder_without_finding":
            review.update(ordering_ok=True, repair_suggestions=["调整例子"])
        elif case == "reorder_unrelated":
            revised.reverse()
        elif case == "reorder_drop":
            revised.pop()
        elif case == "reorder_wrong_source":
            revised[1]["evidence_ids"] = [2]
        elif case == "reorder_double":
            revised[1]["evidence_ids"] = [2, 3]
        elif case == "reorder_rewrite":
            revised[0]["example"] = revised[1]["example"] = "无关改写"
        return "文艺复兴", None, (dict(mapping_version=2, lesson_flow=chapters),
                                dict(mapping_version=2, lesson_flow=revised), review, dict(prerequisites=[]))

    if case in ("swap", "misplaced", "both", "missing", "ambiguous"):
        plan = join_plan()
        original, fixed = outline(plan), outline(plan)
        items = original["lesson_flow"]
        items[2], items[3] = items[3], items[2]
        review = dict(report(), ordering_ok=False, affected_units=[3, 4])
        if case == "missing":
            items.pop(3)
            review.update(missing_topics=[TOPICS[2]], affected_units=[3])
        elif case == "ambiguous":
            items[2].update(unit_index=1, goal_ids=["G02"])
        elif case in ("misplaced", "both"):
            for i in (2, 3):
                fixed["lesson_flow"][i]["evidence_ids"] = [3, 4] if case == "both" else [6-i]
        return JOIN, plan, (original, fixed, review, dependencies(TOPICS[1]))

    chapters = [lesson(t) for t in ("城市与社会", "绘画变革", "艺术影响")]
    revised = deepcopy(chapters)
    review = dict(report(True), ordering_ok=True)
    deps = dependencies("绘画变革", None)
    if case == "deduplicate":
        chapters.insert(2, deepcopy(chapters[1]))
        review = dict(report(), redundancy_found=True, affected_units=[3], repair_suggestions=["删除第 3 章重复内容"])
        deps = dict(prerequisites=[])
    else:
        revised.insert(1, dict(lesson("基础概念"), prerequisites=["基础概念"]))
        if case == "append":
            revised.append(lesson("数据库复习"))
        elif case == "overwrite":
            revised[2] = deepcopy(revised[3])
        elif case == "unresolved":
            revised[1] = lesson("绘画变革")
    return "文艺复兴", None, (dict(mapping_version=2, lesson_flow=chapters),
                            dict(mapping_version=2, lesson_flow=revised), review, deps)


@pytest.mark.parametrize("provider", ["gemini", "openrouter", "ollama"])
@pytest.mark.parametrize("case", ["swap", "misplaced", "both", "missing", "insert", "append", "deduplicate"])
def test_revision_identity_http_sdk(system, monkeypatch, provider, case):
    topic, plan, revision = revision_case(case)
    reject = case in ("misplaced", "both", "append")
    state, calls = request_course(system, monkeypatch, topic, plan, provider=provider,
                                  revision=revision, reject=reject)
    assert state["planning_attempts"] == int(bool(plan))
    assert [name for name, _, _ in calls].count("TeachingOutline") == 2
    if reject:
        return
    expected = revision[1]["lesson_flow"]
    final = state["repaired_outline"]["lesson_flow"]
    assert [item["title"] for item in final] == [item["title"] for item in expected]
    assert [item["concepts"] for item in final] == [item["concepts"] for item in expected]
    writers = [ctx for name, _, ctx in calls if name is None]
    assert len(writers) == (6 if plan else 1)
    assert all(ctx["outline"] == state["repaired_outline"] for ctx in writers)
    if plan:
        for i, item in enumerate(final):
            assert item["evidence_ids"] == [i+1] and item["topics"] == [TOPICS[i]]
            assert writers[i]["material"]["evidence"][i]["page"] == i+2


@pytest.mark.parametrize("case", ["swap", "missing", "insert", "deduplicate", "misplaced", "both",
                                  "ambiguous", "append", "overwrite", "unresolved"])
@pytest.mark.parametrize("prefix", [5, 6])
def test_revision_identity_resume(prefix, case):
    topic, plan, (original, fixed, review, deps) = revision_case(case)
    snapshot = checkpoint(prefix)
    snapshot.update(outline=original, review=review, dependencies=deps)
    if not plan:
        snapshot.update(user_request=topic, teaching_spec=resolve_request(topic).model_dump(),
                        request={"topic": topic}, pdf_path="", pdf_content="", material={}, planning_attempts=0)
    if prefix == 6:
        snapshot["repaired_outline"] = fixed
    probe = Resume(**{"repair-outline": fixed})
    if case in ("swap", "missing", "insert", "deduplicate"):
        with pytest.raises(RuntimeError, match="entered writer"):
            probe.run(snapshot)
        assert probe.calls == (["repair-outline", "write-lecture"] if prefix == 5 else ["write-lecture"])
        assert probe.flow.state.repaired_outline == TeachingOutline.model_validate(fixed)
    else:
        with pytest.raises(HTTPException) as err:
            probe.run(snapshot)
        assert err.value.status_code == 502 and not probe.saved
        assert probe.calls == (["repair-outline"] if prefix == 5 else [])


def test_move_keeps_the_original_units_own_example():
    _, _, (original, fixed, review, deps) = revision_case("swap")
    original["lesson_flow"][2]["example"] = "左连接原例"
    snapshot = dict(checkpoint(), outline=original, review=review, dependencies=deps)
    probe = Resume(**{"repair-outline": fixed})
    with pytest.raises(RuntimeError, match="entered writer"):
        probe.run(snapshot)
    final = probe.flow.state.repaired_outline.lesson_flow
    assert final[3].example == "左连接原例" and final[3].evidence_ids == [4]


@pytest.mark.parametrize("provider", ["gemini", "openrouter", "ollama"])
@pytest.mark.parametrize("case", ["extra", "reorder", "reorder_plain", "extra_ambiguous", "reorder_without_finding",
                                  "reorder_wrong_source", "reorder_drop"])
def test_local_operations_http_sdk(system, monkeypatch, provider, case):
    topic, plan, revision = revision_case(case)
    reject = case not in ("extra", "reorder", "reorder_plain")
    state, calls = request_course(system, monkeypatch, topic, plan, provider=provider,
                                  revision=revision, reject=reject)
    assert state["planning_attempts"] == int(bool(plan))
    assert [name for name, _, _ in calls].count("TeachingOutline") == 2
    if reject:
        return
    expected = TeachingOutline.model_validate(revision[1]).model_dump()
    sessions = system[1]
    journal = TaskStore.for_sessions(sessions)
    with sessions() as db:
        payload = journal.get(db.query(GenerationTask).one().id)["payload"]

    def verify_writing(saved):
        assert saved["repaired_outline"] == expected
        writers = [ctx for name, _, ctx in calls if name is None]
        assert len(writers) == (6 if plan else 1)
        assert all(ctx["outline"] == expected and ctx["material"] == state["material"] for ctx in writers)
        if case == "reorder_plain":
            assert not state["pdf_path"] and not state["material"]["evidence"]
            return
        pages = [state["material"]["evidence"][item["evidence_ids"][0]-1]["page"]
                 for item in saved["repaired_outline"]["lesson_flow"]]
        assert pages == (list(range(2, 8)) if plan else [2, 4, 3])

    verify_writing(state)
    for prefix in (5, 6):
        calls.clear()
        task = f"restore-{prefix}"
        snapshot = dict(state, completed=list(STEPS[:prefix]), repaired_outline=expected if prefix == 6 else None,
                        markdown="", lecture_parts=[], lecture_review=None, lecture_audits=0)
        journal.create(task, payload, "synthetic-recovery")
        journal.checkpoint(task, snapshot, STEP_LABELS)
        with sessions() as db:
            db.add(GenerationTask(id=task, status="running"))
            db.commit()
        with TestClient(app) as restarted:
            stream = restarted.get(f"/api/lecture/stream/{task}").text
            events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
            assert events[-1]["type"] == "result"
            assert [e["index"] for e in events if e["type"] == "step"] == list(range(7))
        assert [name for name, _, _ in calls if name] == (
            (["TeachingOutline"] if prefix == 5 else []) + (["LectureReview"] if plan else []))
        verify_writing(journal.get(task)["state"])


@pytest.mark.parametrize("prefix", [5, 6])
@pytest.mark.parametrize("case", ["extra", "extra_middle", "extra_incomplete", "extra_ambiguous", "reorder",
                                  "reorder_drop", "reorder_unrelated", "reorder_without_finding",
                                  "reorder_rewrite", "reorder_wrong_source", "reorder_double"])
def test_local_operations_resume(prefix, case):
    topic, plan, (original, fixed, review, deps) = revision_case(case)
    snapshot = dict(checkpoint(prefix), outline=original, review=review, dependencies=deps)
    if not plan:
        snapshot.update(user_request=topic, teaching_spec=resolve_request(topic).model_dump(),
                        request={"topic": topic}, planning_attempts=0)
    if prefix == 6:
        snapshot["repaired_outline"] = fixed
    probe = Resume(**{"repair-outline": fixed})
    if case in ("extra", "extra_middle", "reorder", "reorder_rewrite"):
        with pytest.raises(RuntimeError, match="entered writer"):
            probe.run(snapshot)
        expected = revision_case("reorder")[2][1] if case == "reorder_rewrite" else fixed
        assert probe.flow.state.repaired_outline == TeachingOutline.model_validate(expected)
    else:
        with pytest.raises(HTTPException) as exc:
            probe.run(snapshot)
        assert exc.value.status_code == 502 and not probe.saved
        assert "write-lecture" not in probe.calls


@pytest.mark.parametrize("resolved", [True, False])
def test_custom_concept_must_be_taught_not_just_renamed(resolved):
    topic, _, (original, fixed, review, deps) = revision_case("insert")
    del fixed["lesson_flow"][1]["prerequisites"]
    if not resolved:
        deps = dict(prerequisites=[])
        fixed["lesson_flow"].pop(1)
        fixed["lesson_flow"][1]["title"] += "与基础概念"
    snapshot = dict(checkpoint(), user_request=topic, request={"topic": topic}, planning_attempts=0,
                    teaching_spec=resolve_request(topic).model_dump(), pdf_path="", pdf_content="", material={},
                    outline=original, review=review, dependencies=deps)
    probe = Resume(**{"repair-outline": fixed})
    if resolved:
        with pytest.raises(RuntimeError, match="entered writer"):
            probe.run(snapshot)
        assert probe.flow.state.repaired_outline == TeachingOutline.model_validate(fixed)
    else:
        with pytest.raises(HTTPException, match="缺少"):
            probe.run(snapshot)
        assert not probe.saved and probe.calls == ["repair-outline"]
