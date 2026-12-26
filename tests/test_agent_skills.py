"""Real Flow orchestration, a deterministic Agent boundary, and durable API recovery."""
import hashlib
import asyncio
import json
import sqlite3
import threading
import time
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from test_phase1 import system, make_lecture, practice_output
from backend.app import app
from backend.core.agent_factory import AgentFactory
from backend.core.progress_store import ProgressStore
from backend.database.models import GenerationTask, Lecture, LectureSection
from backend.runtime.agent_manager import AgentManager
from backend.runtime.agent_runtime import AgentRuntime
from backend.runtime.task_store import TaskStore
from backend.skills.registry import SkillRegistry, NAMES
from backend.workflows.lecture_flow import LectureFlow
from backend.workflows.models import LectureState, REVIEW_INCOMPLETE_WARNING, STEPS, STEP_LABELS


class TeachingRunner:
    def __init__(self, repair=False):
        self.repair = repair
        self.calls = []

    async def arun(self, name, inputs, context=None, schema=None):
        self.calls.append((name, inputs, context))
        values = {
            "understand-request": {"topic": "函数", "target_audience": "初学者", "teaching_style": "逐步解释",
                                   "depth": "入门", "special_requirements": []},
            "analyze-material": {"core_concepts": ["函数"], "definitions": [], "formulas": [],
                                 "examples": [], "practices": [], "supplementary_materials": []},
            "analyze-dependencies": {"required_prerequisites": [], "must_explain_before_main_topic": [],
                                     "recommended_order": ["函数"]},
            "build-outline": {"lesson_flow": [{"title": "函数", "objective": "理解函数", "concepts": ["函数"]}]},
            "check-outline": {"coverage_score": 100, "ordering_ok": True, "depth_ok": True,
                              "redundancy_found": False, "missing_topics": [], "repair_needed": self.repair,
                              "repair_suggestions": ["加入例子"] if self.repair else []},
            "repair-outline": {"lesson_flow": [{"title": "函数与例子", "objective": "理解并应用", "concepts": ["函数"]}]},
            "write-lecture": "# 函数\n逐步解释。\n## 示例\n一个完整例子。",
        }
        return values[name]


def completed_state(pdf=False, repair=False):
    flow = LectureFlow.build(runner=TeachingRunner(repair))
    flow.kickoff(inputs={"user_request": "学习函数", "pdf_path": "book.pdf" if pdf else "",
                         "pdf_content": "[Page 1]\n函数教材" if pdf else "未提供 PDF",
                         "student_profile": '{"user_preferences":{"language":"中文"}}'})
    return flow.state.model_dump(mode="json")


@pytest.mark.parametrize("pdf,repair,expected", [(False, False, 5), (True, False, 6), (False, True, 6), (True, True, 7)])
def test_conditional_model_calls_keep_seven_phases(pdf, repair, expected):
    runner, callbacks, snapshots = TeachingRunner(repair), [], []
    flow = LectureFlow.build(runner=runner, task_callback=callbacks.append).restore(checkpoint=snapshots.append)
    markdown = flow.kickoff(inputs={"user_request": "函数", "pdf_path": "book.pdf" if pdf else ""})
    assert markdown.startswith("# 函数")
    assert len(runner.calls) == expected and len(callbacks) == len(snapshots) == 7
    assert flow.state.completed == list(STEPS)
    assert [len(snapshot["completed"]) for snapshot in snapshots] == list(range(1, 8))
    assert "api_key" not in snapshots[-1]
    if not repair:
        assert flow.state.repaired_outline == flow.state.outline
    assert "Supplied context" not in markdown
    final_context = runner.calls[-1][2]
    assert final_context["outline"] == flow.state.repaired_outline


@pytest.mark.parametrize("prefix", [1, 3, 5, 7])
def test_resume_skips_every_completed_model_call(prefix):
    snapshot = completed_state()
    snapshot["completed"] = snapshot["completed"][:prefix]
    runner, callbacks = TeachingRunner(), []
    flow = LectureFlow.build(runner=runner, task_callback=callbacks.append).restore(snapshot)
    assert flow.kickoff() == snapshot["markdown"]
    expected_names = [name for field, name in zip(STEPS, ["understand-request", "analyze-material", "analyze-dependencies",
                     "build-outline", "check-outline", "repair-outline", "write-lecture"])
                     if STEPS.index(field) >= prefix and name not in ("analyze-material", "repair-outline")]
    assert [call[0] for call in runner.calls] == expected_names
    assert len(callbacks) == 7 - prefix


def test_invalid_boolean_fails_before_lecture_generation():
    runner = TeachingRunner()
    original = runner.arun
    async def invalid(name, inputs, context=None, schema=None):
        result = await original(name, inputs, context, schema)
        if name == "check-outline": result["repair_needed"] = "false"
        return result
    runner.arun = invalid
    flow = LectureFlow.build(runner=runner)
    with pytest.raises(HTTPException) as exc:
        flow.kickoff(inputs={"user_request": "函数"})
    assert exc.value.status_code == 502
    assert flow.state.completed == list(STEPS[:4])
    assert "write-lecture" not in [call[0] for call in runner.calls]


def test_invalid_checkpoint_rejected():
    snapshot = completed_state()
    snapshot["completed"] = ["request", "outline"]
    with pytest.raises(ValueError): LectureState.model_validate(snapshot)


def test_skills_load_existing_prompts_and_do_not_interpret_json():
    for name in NAMES:
        skill = SkillRegistry.load(name)
        assert skill.name == name and skill.agent and skill.description
    skill = SkillRegistry.load("understand-request")
    rendered = skill.render({"user_request": '{"example": "data"}', "student_profile": "中文"})
    assert '"special_requirements":[]' in rendered
    assert '{"example": "data"}' in rendered
    assert skill.resources
    with pytest.raises(ValueError): SkillRegistry.load("../../.env")
    with pytest.raises(ValueError): skill.render({"user_request": "missing profile"})


def test_runtime_calls_standalone_agent_with_schema(monkeypatch):
    captured = []
    class FakeAgent:
        def kickoff(self, messages, response_format=None):
            captured.append((messages, response_format))
            return SimpleNamespace(pydantic=response_format.model_validate(practice_output()))
        async def kickoff_async(self, messages, response_format=None):
            return self.kickoff(messages, response_format)
    monkeypatch.setattr(AgentFactory, "create", lambda **kwargs: FakeAgent())
    from backend.models.ai_models import GeneratedPractice
    result = AgentManager.practice().kickoff({"lecture_markdown": "# 教学"})
    assert len(result.questions) == 7
    assert captured[0][1] is GeneratedPractice
    assert "# 教学" in captured[0][0] and "Return JSON matching this schema" in captured[0][0]


def test_runtime_plain_text_uses_raw_not_output_representation(monkeypatch):
    monkeypatch.setattr(AgentFactory, "create", lambda **kwargs: SimpleNamespace(
        kickoff=lambda *args, **kwargs: SimpleNamespace(raw="回答正文")))
    assert AgentManager.qa().kickoff({"lecture_content": "课文", "section_title": "章节",
                                    "chat_history": "[]", "question": "问题"}) == "回答正文"


def test_journal_encrypts_credentials_and_preserves_absolute_cursor(tmp_path):
    store = TaskStore(tmp_path / "workflow")
    store.create("job", {"prompt": "学习", "model": "test", "local": False}, "distinct-secret-key")
    assert b"distinct-secret-key" not in store.path.read_bytes()
    assert store.credential("job") == "distinct-secret-key"
    state = completed_state()
    store.checkpoint("job", state, STEP_LABELS)
    store.push("job", {"type": "step", "index": 0, "total": 7, "label": STEP_LABELS[0]})
    assert store.progress("job", 6)[1] == 8
    assert [event["index"] for event in store.progress("job", 6)[0]] == [5, 6]
    restarted = TaskStore(tmp_path / "workflow")
    assert restarted.credential("job") == "distinct-secret-key"
    store.finish("job")
    assert store.get("job")["credential"] is None
    assert store.path.stat().st_mode & 0o777 == 0o600
    assert (store.directory / "credentials.key").stat().st_mode & 0o777 == 0o600


def test_task_journal_migration_is_repeatable_and_keeps_legacy_terminal_time(tmp_path):
    directory=tmp_path/'legacy-workflow';directory.mkdir()
    database=directory/'tasks.db'
    with sqlite3.connect(database) as connection:
        connection.execute("""CREATE TABLE tasks (
            id TEXT PRIMARY KEY, payload TEXT NOT NULL, credential BLOB,
            state TEXT, events TEXT NOT NULL DEFAULT '[]',
            done INTEGER NOT NULL DEFAULT 0, updated REAL NOT NULL)""")
        connection.execute("INSERT INTO tasks(id,payload,done,updated) VALUES('old','{}',1,12)")
        connection.commit()
    store=TaskStore(directory)
    assert store.get('old')['finished_at']==12
    reopened=TaskStore(directory)
    assert reopened.get('old')['finished_at']==12
    with sqlite3.connect(database) as connection:
        assert connection.execute('SELECT version,checksum FROM schema_migrations').fetchall()[0][0]==1


def test_task_journal_migration_rolls_back_interruption_and_checks_checksum(tmp_path,monkeypatch):
    import backend.runtime.task_store as task_store_module
    directory=tmp_path/'interrupt-workflow'
    migrations=tmp_path/'migrations';migrations.mkdir()
    script=migrations/'001_interrupted.sql'
    script.write_text('ALTER TABLE tasks ADD COLUMN finished_at REAL;\nINVALID SQL;\n')
    monkeypatch.setattr(task_store_module,'_MIGRATIONS_DIR',migrations)
    with pytest.raises(sqlite3.OperationalError): TaskStore(directory)
    script.write_text('ALTER TABLE tasks ADD COLUMN finished_at REAL;\n')
    store=TaskStore(directory)
    assert 'finished_at' in {row[1] for row in sqlite3.connect(store.path).execute('PRAGMA table_info(tasks)')}
    with sqlite3.connect(store.path) as connection:
        connection.execute("UPDATE schema_migrations SET checksum='wrong'")
    with pytest.raises(RuntimeError,match='checksum mismatch'): TaskStore(directory)


def test_expired_task_cleanup_is_bounded_and_preserves_active_rows(tmp_path,monkeypatch):
    store=TaskStore(tmp_path/'workflow')
    monkeypatch.setattr('backend.runtime.task_store.settings.TASK_TTL_SECONDS',10)
    for task_id in ('old-a','old-b','recent','active'):
        store.create(task_id,{'prompt':'synthetic'},'')
    for task_id in ('old-a','old-b','recent'):
        store.finish(task_id)
    with store._connection(write=True) as connection:
        connection.execute("UPDATE tasks SET finished_at=0,updated=0 WHERE id IN ('old-a','old-b')")
        connection.execute("UPDATE tasks SET finished_at=15,updated=15 WHERE id='recent'")
    assert store.prune(limit=1,now=20)==1
    assert store.get('old-a') is None and store.get('old-b') is not None
    assert store.get('active') is not None and store.get('recent') is not None
    assert store.prune(limit=1,now=20)==1
    assert store.get('old-b') is None and store.get('active') is not None


def test_expired_progress_read_does_not_extend_task_retention(tmp_path,monkeypatch):
    store=TaskStore(tmp_path/'workflow')
    store.create('expired',{'prompt':'synthetic'},'');store.finish('expired')
    with store._connection(write=True) as connection:
        connection.execute("UPDATE tasks SET finished_at=0,updated=0 WHERE id='expired'")
    monkeypatch.setattr('backend.runtime.task_store.settings.TASK_TTL_SECONDS',10)
    monkeypatch.setattr('backend.runtime.task_store.time.time',lambda:10)
    assert store.progress('expired') is None
    assert store.get('expired')['updated']==0


def test_lifespan_maintenance_retries_and_runs_until_cancelled(monkeypatch):
    import backend.app as app_module
    from backend.config import settings
    calls=[]
    def prune():
        calls.append(1)
        if len(calls)==1:
            raise RuntimeError('synthetic failure')
    monkeypatch.setattr(app_module,'_prune_task_logs',prune)
    monkeypatch.setattr(settings,'TASK_CLEANUP_INTERVAL_SECONDS',1)
    real_sleep=asyncio.sleep
    async def yield_soon(_seconds):
        await real_sleep(0)
    monkeypatch.setattr(app_module.asyncio,'sleep',yield_soon)
    async def exercise():
        worker=asyncio.create_task(app_module._maintain_task_logs())
        while len(calls)<3:
            await real_sleep(.001)
        worker.cancel()
        try:
            await worker
        except asyncio.CancelledError:
            pass
    asyncio.run(exercise())
    assert len(calls)>=3


def seed_recoverable(sessions, directory, *, prefix=3, status="running", pdf=False):
    snapshot = completed_state(pdf=pdf)
    snapshot["completed"] = list(STEPS[:prefix])
    pdf_path = ""
    if pdf:
        import pymupdf
        doc = pymupdf.open(); page = doc.new_page(); page.insert_text((30,30), "Teaching functions")
        path = directory / "book.pdf"; path.write_bytes(doc.tobytes()); doc.close()
        pdf_path = str(path)
        snapshot["pdf_path"] = pdf_path
    with sessions() as db:
        lecture = Lecture(title="恢复课程", prompt="学习函数", status="generating", markdown_path="", pdf_path=pdf_path or None)
        db.add(lecture); db.flush()
        task_id, lecture_id = "recoverable-task", lecture.id
        db.add(GenerationTask(id=task_id, lecture_id=lecture_id, status=status)); db.commit()
    store = TaskStore.for_sessions(sessions)
    store.create(task_id, {"prompt": "学习函数", "pdf_path": pdf_path, "pdf_name": "book.pdf" if pdf else None,
                          "pdf_content": snapshot["pdf_content"], "student_profile": snapshot["student_profile"],
                          "model": "test-model", "local": True}, "not-in-flow-state")
    store.checkpoint(task_id, snapshot, STEP_LABELS)
    return store, task_id, lecture_id


@pytest.mark.parametrize("pdf", [False, True])
def test_startup_recovers_same_course_and_sse_cursor(system, monkeypatch, pdf):
    client, sessions, directory = system
    store, task_id, lecture_id = seed_recoverable(sessions, directory, pdf=pdf)
    runner = TeachingRunner()
    monkeypatch.setattr(AgentManager, "lecture", lambda task_callback=None: LectureFlow.build(runner=runner, task_callback=task_callback))
    # Simulate an empty in-memory event buffer at process startup.
    ProgressStore._tasks.pop(task_id, None)
    with TestClient(app) as restarted:
        stream = restarted.get(f"/api/lecture/stream/{task_id}", headers={"Last-Event-ID": "4"}).text
        assert "id: 5" in stream and "id: 4\n" not in stream
        assert '"type": "result"' in stream
        task = restarted.get(f"/api/lecture/tasks/{task_id}").json()
        assert task == {"task_id": task_id, "lecture_id": lecture_id, "status": "completed", "error": None}
        detail = restarted.get(f"/api/lecture/{lecture_id}").json()
        assert detail["status"] == "completed" and detail["sections"]
        if pdf:
            assert restarted.get(detail["pdf_path"]).content == (directory / "book.pdf").read_bytes()
        replay = restarted.get(f"/api/lecture/stream/{task_id}").text
        assert replay.count('"type": "step"') == 7
    assert [call[0] for call in runner.calls] == ["build-outline", "check-outline", "write-lecture"]
    with sessions() as db:
        assert db.query(Lecture).count() == 1
    assert store.get(task_id)["credential"] is None


@pytest.mark.parametrize("review_warning", [None, REVIEW_INCOMPLETE_WARNING])
def test_recover_after_business_commit_does_not_replace_sections(system, monkeypatch, review_warning):
    _, sessions, directory = system
    store, task_id, lecture_id = seed_recoverable(sessions, directory, prefix=7)
    with sessions() as db:
        lecture = db.get(Lecture, lecture_id)
        path = directory / "committed.md"; path.write_text("# 已提交\n正文")
        lecture.status, lecture.markdown_path = "completed", str(path)
        lecture.review_warning = review_warning
        db.get(GenerationTask, task_id).status = "completed"
        from backend.services.markdown_service import MarkdownService
        MarkdownService.save_sections(db, lecture_id, path.read_text()); db.commit()
        section_id = db.query(LectureSection).one().id
    def forbidden(*args, **kwargs): raise AssertionError("Committed course must not execute AI")
    monkeypatch.setattr(AgentManager, "lecture", forbidden)
    with TestClient(app) as restarted:
        replay = restarted.get(f"/api/lecture/stream/{task_id}").text
        assert replay.count('"type": "result"') == 1
        result = next(json.loads(line[6:])["data"] for line in replay.splitlines() if line.startswith('data: {"type": "result"'))
        assert result.get("review_warning") == review_warning
        assert restarted.get(f"/api/lecture/tasks/{task_id}").json().get("review_warning") == review_warning
        detail = restarted.get(f"/api/lecture/{lecture_id}").json()
        assert detail["sections"][0]["id"] == section_id and detail["review_warning"] == review_warning
    assert store.get(task_id)["done"]


def test_unrecoverable_checkpoint_fails_without_new_lecture(system):
    _, sessions, directory = system
    store, task_id, lecture_id = seed_recoverable(sessions, directory)
    with store._connection(write=True) as conn:
        conn.execute("UPDATE tasks SET state=? WHERE id=?", ('{"version":99}', task_id))
    with TestClient(app) as restarted:
        assert '"type": "error"' in restarted.get(f"/api/lecture/stream/{task_id}").text
        assert restarted.get(f"/api/lecture/tasks/{task_id}").json()["status"] == "failed"
    with sessions() as db: assert db.query(Lecture).count() == 1


def test_new_job_routes_through_real_flow_and_keeps_contract(system, monkeypatch):
    client, sessions, _ = system
    runner = TeachingRunner()
    monkeypatch.setattr(AgentManager, "lecture", lambda task_callback=None: LectureFlow.build(runner=runner, task_callback=task_callback))
    response = client.post("/api/lecture", data={"prompt": "学习函数", "model": "local-test", "local": "true"})
    assert response.status_code == 200 and set(response.json()) == {"task_id"}
    replay = client.get(f"/api/lecture/stream/{response.json()['task_id']}").text
    events = [json.loads(line[6:]) for line in replay.splitlines() if line.startswith("data: ")]
    assert [item["type"] for item in events] == ["init"] + ["step"] * 7 + ["result"]
    assert set(events[-1]["data"]) == {"success", "id", "title", "markdown", "markdown_path", "pdf_path", "pdf_name", "created_at"}
    assert len(runner.calls) == 5


def test_openapi_and_frontend_api_sources_match_frozen_baseline():
    root = Path(__file__).resolve().parents[1]
    expected_openapi = json.loads((root / "docs/evidence/refactor/openapi-baseline.json").read_text())
    extension = json.loads((root / "docs/evidence/lecture-lifecycle-2026-10-11/openapi-extension.json").read_text())
    assert set(extension['paths']) == {'/api/lecture-library', '/api/lecture/{lecture_id}/lifecycle'}
    assert not set(extension['paths']) & set(expected_openapi['paths'])
    assert not set(extension['schemas']) & set(expected_openapi['components']['schemas'])
    expected_openapi['paths'].update(extension['paths'])
    expected_openapi['components']['schemas'].update(extension['schemas'])
    schemas = expected_openapi['components']['schemas']
    provider = {"anyOf": [{"type": "string", "enum": ["openrouter", "gemini", "ollama"]}, {"type": "null"}],
                "title": "Provider"}
    for name in ("SettingsRequest", "SettingsResponse", "Body_start_lecture_api_lecture_post"):
        schemas[name]["properties"]["provider"] = provider
    settings_properties = schemas["SettingsResponse"]["properties"]
    del settings_properties["api_key"]
    settings_properties["has_api_key"] = {"anyOf": [{"type": "boolean"}, {"type": "null"}], "title": "Has Api Key"}
    evidence = root / "docs/evidence/interactive-teaching"
    visual = json.loads((evidence / "openapi-extension.json").read_text())
    assert not schemas.keys() & visual["schemas"].keys()
    schemas.update(visual["schemas"])
    for name, delta in visual["extensions"].items():
        assert not schemas[name]["properties"].keys() & delta["properties"].keys()
        schemas[name]["properties"].update(delta["properties"])
        schemas[name]["required"].extend(delta["required"])
        if "required_order" in delta:
            assert set(schemas[name]["required"]) == set(delta["required_order"])
            schemas[name]["required"] = delta["required_order"]
    schemas["LectureDetailResponse"]["properties"]["review_warning"] = {
        "anyOf": [{"type": "string"}, {"type": "null"}], "title": "Review Warning",
    }
    mcp_evidence = root / "docs/evidence/mcp"
    mcp_openapi = json.loads((mcp_evidence / "openapi-extension.json").read_text(encoding="utf-8"))
    assert not set(mcp_openapi["paths"]) & set(expected_openapi["paths"])
    assert not set(mcp_openapi["schemas"]) & set(schemas)
    expected_openapi["paths"].update(mcp_openapi["paths"])
    schemas.update(mcp_openapi["schemas"])
    for name, delta in mcp_openapi["extensions"].items():
        assert not schemas[name]["properties"].keys() & delta["properties"].keys()
        schemas[name]["properties"].update(delta["properties"])
        schemas[name]["required"].extend(delta["required"])
    assert app.openapi() == expected_openapi
    baseline = json.loads((root / "docs/evidence/refactor/frontend-baseline.json").read_text())
    # UI changes are now explicitly authorized; protect the API contracts instead.
    expected = {name: sha for name, sha in baseline.items() if name.startswith("frontend/src/api/")}
    api_extension = json.loads((root / "docs/evidence/lecture-lifecycle-2026-10-11/frontend-api-extension.json").read_text())
    assert set(api_extension) == {'frontend/src/api/lectureLibrary.ts'}
    expected.update(api_extension)
    actual = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
              for p in sorted((root / "frontend/src/api").rglob("*")) if p.is_file()}
    expected.update(json.loads((evidence / "frontend-api-extension.json").read_text()))
    mcp_api_ext = json.loads((mcp_evidence / "frontend-api-extension.json").read_text(encoding="utf-8"))
    assert set(mcp_api_ext) == {
        "frontend/src/api/lecture.ts",
        "frontend/src/api/lectureLibrary.ts",
        "frontend/src/api/practice.ts",
    }
    expected.update(mcp_api_ext)
    lecture_api = "frontend/src/api/lecture.ts"
    lecture_source = (root / lecture_api).read_bytes().replace(b"\r\n", b"\n")
    review_warning = b"    review_warning?: string | null;\n"
    assert lecture_source.count(review_warning) == 2
    del expected["frontend/src/api/settings.ts"], actual["frontend/src/api/settings.ts"]
    assert actual == expected


def test_all_http_capabilities_use_selected_skills(system, monkeypatch):
    """Services, registry, structured adapter and real Flow all run; only the provider is fake."""
    import asyncio
    import re
    from backend.services.profile_service import ProfileService
    from backend.database.models import Practice, StudentProfile
    client, sessions, _ = system
    calls = []
    role_to_skill = {SkillRegistry.load(name).role: name for name in NAMES}
    role_to_skill["自定义整课讲师"] = "write-lecture"
    async def respond(name, messages):
        calls.append((name, messages))
        if name == "answer-question": return "根据本课，函数将输入映射为输出。"
        if name == "generate-practice": return practice_output()
        if name == "evaluate-answers":
            evidence = json.loads(re.search(r"题目、参考答案、学生答案：(.*)", messages).group(1))
            return {"questions": [{"question_id": q["question_id"], "score": 90, "explanation": "正确", "improvement": ""}
                                  for q in evidence], "explanation": "掌握良好"}
        if name == "update-learning-profile":
            assert '"score": 90' in messages and '"answer": "学生解答"' in messages
            return {"mastered": ["基础"], "weak": [], "misconceptions": [], "learning_style": "例子",
                    "preferred_examples": "具体函数", "difficulty": "入门", "teaching_speed": "慢"}
        return await TeachingRunner().arun(name, {})
    class Provider:
        def __init__(self, name): self.name = name
        async def kickoff_async(self, messages, response_format=None):
            result = await respond(self.name, messages)
            return SimpleNamespace(raw=result) if isinstance(result, str) else SimpleNamespace(pydantic=response_format.model_validate(result))
        def kickoff(self, messages, response_format=None):
            return asyncio.run(self.kickoff_async(messages, response_format))
    monkeypatch.setattr(AgentFactory, "create", lambda **kwargs: Provider(role_to_skill[kwargs["role"]]))
    client.put("/api/profile", json={"language": "日语", "difficulty": "入门"})
    task_id = client.post("/api/lecture", data={"prompt": "函数", "model": "test", "local": "true"}).json()["task_id"]
    assert '"type": "result"' in client.get(f"/api/lecture/stream/{task_id}").text
    lecture_id = client.get(f"/api/lecture/tasks/{task_id}").json()["lecture_id"]
    question = client.post("/api/chat", json={"lecture_id": lecture_id, "question": "函数是什么"})
    assert question.status_code == 200 and "函数" in question.json()["answer"]
    practice = client.post("/api/practice/generate", json={"lecture_id": lecture_id}).json()
    assert len(practice["questions"]) == 7 and "reference_answer" not in practice["questions"][0]
    payload = {"practice_id": practice["practice_id"], "answers": [
        {"question_id": question["id"], "answer": "学生解答"} for question in practice["questions"]]}
    result = client.post("/api/practice/submit", json=payload)
    assert result.status_code == 200 and result.json()["score"] == 90
    assert client.post("/api/practice/submit", json=payload).json() == result.json()
    with sessions() as db:
        ProfileService.update(db, lecture_id)
        assert db.get(Practice, practice["practice_id"]).status == "submitted"
        assert json.loads(db.query(StudentProfile).one().mastered) == ["基础"]
    assert [name for name, _ in calls] == ["understand-request", "analyze-dependencies", "build-outline", "check-outline",
                                          "write-lecture", "answer-question", "generate-practice", "evaluate-answers", "update-learning-profile"]
    assert "日语" in next(messages for name, messages in calls if name == "write-lecture")


def test_credentials_created_concurrently_are_decryptable(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    store = TaskStore(tmp_path / "workflow")
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda index: store.create(str(index), {"prompt": "课"}, f"secret-{index}"), range(2)))
    restarted = TaskStore(tmp_path / "workflow")
    assert [restarted.credential(str(index)) for index in range(2)] == ["secret-0", "secret-1"]


def test_real_crewai_agent_executor_without_provider_network(monkeypatch):
    """Exercise CrewAI's actual standalone executor and structured output conversion."""
    from crewai.llms.base_llm import BaseLLM
    from backend.core.model_manager import ModelManager
    from backend.models.ai_models import GeneratedPractice
    class FixedLLM(BaseLLM):
        def call(self, messages, **kwargs):
            return "Final Answer: " + json.dumps(practice_output(), ensure_ascii=False)
        async def acall(self, messages, **kwargs):
            return self.call(messages, **kwargs)
    monkeypatch.setattr(ModelManager, "get_llm", lambda: FixedLLM(model="test-llm"))
    result = AgentManager.practice().kickoff({"lecture_markdown": "# 函数"})
    assert isinstance(result, GeneratedPractice) and len(result.questions) == 7
    import asyncio
    result = asyncio.run(AgentRuntime().arun("generate-practice", {"lecture_markdown": "# 函数"}, schema=GeneratedPractice))
    assert isinstance(result, GeneratedPractice) and len(result.questions) == 7


def test_recovery_survives_real_process_kill(system):
    import os
    import subprocess
    import sys
    import time
    client, sessions, directory = system
    store, task_id, lecture_id = seed_recoverable(sessions, directory, prefix=3)
    marker = directory / "worker-entered.txt"
    with sessions() as db: database_url = str(db.get_bind().url)
    environment = {**os.environ, "DATABASE_URL": database_url, "STORAGE_DIR": str(directory / "storage"),
                   "UPLOAD_DIR": str(directory / "uploads"), "MARKDOWN_DIR": str(directory / "markdown"),
                   "OTEL_SDK_DISABLED": "true", "CREWAI_DISABLE_TELEMETRY": "true"}
    worker = Path(__file__).parent / "helpers/recovery_worker.py"
    process = subprocess.Popen([sys.executable, str(worker), "pause", str(marker)], env=environment,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 15
        while not marker.exists() and time.monotonic() < deadline:
            if process.poll() is not None:
                raise AssertionError(process.stderr.read().decode())
            time.sleep(0.05)
        assert marker.exists() and marker.read_text() == "build-outline"
    finally:
        process.kill(); process.wait(timeout=5)
        process.stderr.close()
    assert store.get(task_id)["state"]["completed"] == list(STEPS[:3])
    assert not store.get(task_id)["done"]
    restarted = subprocess.run([sys.executable, str(worker), "resume", str(marker)], env=environment,
                               capture_output=True, text=True, timeout=20)
    assert restarted.returncode == 0, restarted.stderr
    assert client.get(f"/api/lecture/tasks/{task_id}").json()["status"] == "completed"
    detail = client.get(f"/api/lecture/{lecture_id}").json()
    assert detail["markdown"] == "# 恢复函数\n从持久化检查点继续。"
    with sessions() as db: assert db.query(Lecture).count() == 1
    assert store.get(task_id)["credential"] is None


def test_fully_generated_checkpoint_delivers_without_credentials(system, monkeypatch):
    _, sessions, directory = system
    store, task_id, lecture_id = seed_recoverable(sessions, directory, prefix=7)
    (store.directory / "credentials.key").unlink()
    runner = TeachingRunner()
    monkeypatch.setattr(AgentManager, "lecture", lambda task_callback=None: LectureFlow.build(runner=runner, task_callback=task_callback))
    with TestClient(app) as restarted:
        assert '"type": "result"' in restarted.get(f"/api/lecture/stream/{task_id}").text
        assert restarted.get(f"/api/lecture/{lecture_id}").json()["status"] == "completed"
    assert not runner.calls


def test_cancelled_upload_releases_admission_slot(system, monkeypatch):
    import asyncio
    from backend.services import lecture_service
    slot = threading.BoundedSemaphore(1)
    monkeypatch.setattr(lecture_service, "_slots", slot)
    class CancelledUpload:
        filename = "book.pdf"
        async def read(self, size): raise asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(lecture_service.LectureService.generate_stream("函数", CancelledUpload(), model="test", use_local_model=True))
    assert slot.acquire(blocking=False)
    slot.release()


def test_all_preexisting_markdown_documents_remain_unchanged():
    from markdown_baselines import assert_historical_markdown
    root = Path(__file__).resolve().parents[1]
    baseline = json.loads((root / "docs/evidence/refactor/markdown-baseline.json").read_text())
    assert len(baseline) == 28
    assert_historical_markdown(root, baseline)
