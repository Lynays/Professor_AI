import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from backend.database.init_db import init_database
from backend.database.models import ChatHistory
from backend.models.visual_context import SandboxState, Slider, TemplateCitation, normalized_context
from backend.runtime.agent_manager import AgentManager
from backend.services.visual_blocks import TeachingMarkdown
from test_phase1 import FakeCrew, make_lecture, system

FIXTURES = Path(__file__).with_name("fixtures")
ELLIPSE = '~~~interactive-block\n{"type":"experiment","template":"ellipse-rectangle-v1"}\n~~~'
SORT = (Path(__file__).resolve().parents[1] / "frontend/e2e/fixtures/sorting.md").read_text()


@pytest.mark.parametrize("case", json.loads((FIXTURES/"visual-markdown.json").read_text()), ids=lambda c: c["name"])
def test_shared_fence_positions(case):
    doc = TeachingMarkdown(case["markdown"])
    sections = [SimpleNamespace(id=s["order"], **s) for s in doc.sections()]
    manifest = doc.manifest(3, sections=sections)
    assert [[b["start_line"], b["end_line"], b["kind"], b["section_id"] or 0] for b in manifest] == case["blocks"]
    assert len({b["source"]["block_id"] for b in manifest}) == len(manifest)
    assert len(doc.for_prompt().split("〔图解 · ")) == len(manifest) + 1
    assert "unused duplicate" not in doc.for_prompt()


@pytest.mark.parametrize("case", [case for case in json.loads((FIXTURES/"visual-markdown.json").read_text())
                                 if "lecture_block" in case], ids=lambda case: case["name"])
def test_submit_footnote_citation(case, system, monkeypatch):
    client, sessions, directory = system
    course = make_lecture(sessions, directory, case["markdown"])
    calls = []
    monkeypatch.setattr(AgentManager, "qa", lambda: FakeCrew(handler=lambda inputs: calls.append(inputs) or case["markdown"]))
    detail = client.get(f"/api/lecture/{course}").json()
    assert detail["visual_blocks"] == [case["lecture_block"]]
    block = case["lecture_block"]
    for _ in range(2):  # Cite the lecture figure, then the same figure in the answer.
        context = dict(version=1, kind="sandbox_state", source=block["source"],
                       state=dict(summary="已就绪", params={}, metrics={"step":1}))
        response = client.post("/api/chat", json=dict(lecture_id=course, question="读数？",
                               section_id=block["section_id"], visual_context=context))
        assert response.status_code == 200
        assert json.loads(calls[-1]["visual_context"])["state"] == context["state"]
        block, = response.json()["visual_blocks"]
        assert block["source"]["kind"] == "assistant" and block["section_id"] == case["lecture_block"]["section_id"]
    assert "ProfessorViz" not in calls[-1]["chat_history"]


@pytest.mark.parametrize("case", json.loads((FIXTURES/"ellipse-readings.json").read_text()))
def test_readings(case):
    selection = case["selection"]
    data = TemplateCitation(version=1, kind="template", template="ellipse-rectangle-v1",
                            source={"kind": "lecture", "block_id": "abc"}, selection=selection)
    metrics = normalized_context(data)["metrics"]
    assert [f"{n:.3f}" for n in metrics.values()] == case["display"]
    assert (metrics["area"] == 16) == (selection["mode"] == "maximum")


@pytest.mark.parametrize("x", [0, 4, 1.001, float("inf"), "2.83", True])
def test_invalid_half_width(x):
    with pytest.raises(ValidationError):
        Slider(mode="slider", x=x)


def test_two_lesson_citations_and_replay(system, monkeypatch):
    client, sessions, directory = system
    course = make_lecture(sessions, directory, "# 重名\n"+ELLIPSE+"\n## 重名\n"+ELLIPSE)
    detail = client.get(f"/api/lecture/{course}").json()
    a, b = detail["visual_blocks"]
    assert a["section_id"] != b["section_id"] and a["source"] != b["source"]
    calls = []
    monkeypatch.setattr(AgentManager, "qa", lambda: FakeCrew(handler=lambda inputs: calls.append(inputs) or SORT))
    first = dict(version=1, source=b["source"], kind="template", template="ellipse-rectangle-v1",
                 selection={"mode":"slider","x":2.83})
    body = dict(lecture_id=course, section_id=b["section_id"], question="为什么？", visual_context=first)
    answer = client.post("/api/chat", json=body).json()
    assert answer["visual_context"]["metrics"]["area"] < 16
    assert answer["visual_blocks"][0]["source"]["chat_id"] == answer["chat_id"]
    second = client.post("/api/chat", json={**body,"visual_context":{**first,"selection":{"mode":"maximum"}}}).json()
    assert second["visual_context"]["metrics"]["area"] == 16
    history = json.loads(calls[-1]["chat_history"])
    assert "手动半宽 2.830" in history[0]["visual_summary"] and "<script>" not in history[0]["answer"]
    assert '"selection"' not in calls[-1]["chat_history"]
    assert json.loads(calls[-1]["visual_context"]) == second["visual_context"]
    sort = dict(kind="sandbox_state", version=1, source=answer["visual_blocks"][0]["source"],
                state=dict(summary="升序 · 比较 4 和 2", params=dict(array=[4,2,5], positions=[1,2]), metrics=dict(step=1)))
    assert client.post("/api/chat", json={**body, "visual_context":sort}).status_code == 200
    assert json.loads(calls[-1]["visual_context"])["state"] == sort["state"]
    assert client.post("/api/chat", json={k:v for k,v in body.items() if k != "visual_context"}).status_code == 200
    assert calls[-1]["visual_context"] == "null"
    replay = client.get(f"/api/lecture/{course}").json()["chats"]
    assert replay[0]["answer"] == SORT.strip() and replay[0]["visual_context"] == answer["visual_context"]
    assert replay[2]["visual_context"]["state"] == sort["state"]
    assert replay[-1]["section_id"] == b["section_id"] and replay[-1]["visual_context"] is None
    invalid = [{**body, "section_id":a["section_id"]},
               {**body, "visual_context":{**first, "source":{**b["source"], "block_id":"outdated"}}},
               {**body, "visual_context":{**sort, "source": b["source"]}},
               {**body, "visual_context":{**sort, "source":{**sort["source"],"chat_id":second["chat_id"]}}}]
    other_dir = directory / "other"
    other_dir.mkdir()
    other = make_lecture(sessions, other_dir)
    invalid.append({**body, "lecture_id":other, "section_id":None,"visual_context":sort})
    for request in invalid:
        assert client.post("/api/chat", json=request).status_code == 409
    with sessions() as db:
        assert db.query(ChatHistory).count() == 4


@pytest.mark.parametrize("case", json.loads((FIXTURES/"visual-states.json").read_text()), ids=lambda c: c["name"])
def test_frame_contract(case):
    if case["valid"]:
        SandboxState.model_validate(case["state"])
    else:
        with pytest.raises(ValidationError):
            SandboxState.model_validate(case["state"])


def test_chat_history_upgrade_and_rollback(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/chat.db")
    with engine.begin() as db:
        db.exec_driver_sql("CREATE TABLE chat_history (id INTEGER PRIMARY KEY, answer TEXT, question TEXT)")
        db.exec_driver_sql("INSERT INTO chat_history VALUES (1,'old answer','old question')")
    init_database(engine)
    init_database(engine)
    with engine.begin() as db:
        assert db.exec_driver_sql("SELECT answer,section_id,visual_context FROM chat_history").one() == ("old answer",None,None)
        checksum = db.exec_driver_sql("SELECT checksum FROM schema_migrations WHERE version=4").scalar()
        migration = Path("backend/database/migrations/004_chat_visual_context.sql")
        assert checksum == hashlib.sha256(migration.read_bytes()).hexdigest()
        db.execute(text("DELETE FROM schema_migrations WHERE version>=4"))
        db.exec_driver_sql("ALTER TABLE chat_history DROP COLUMN section_id")
        db.exec_driver_sql("ALTER TABLE chat_history DROP COLUMN visual_context")
        db.exec_driver_sql("ALTER TABLE chat_history ADD COLUMN visual_context INTEGER")
    with pytest.raises(RuntimeError, match="visual_context"):
        init_database(engine)
    assert "section_id" not in {c["name"] for c in inspect(engine).get_columns("chat_history")}


def test_request_migration_from_version_four(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/v4.db")
    init_database(engine)
    with engine.begin() as db:
        db.exec_driver_sql("DROP TABLE chat_requests")
        db.exec_driver_sql("DELETE FROM schema_migrations WHERE version >= 5")
        db.exec_driver_sql("INSERT INTO lectures(id) VALUES (1), (2)")
        db.exec_driver_sql("INSERT INTO chat_history(lecture_id, answer) VALUES (1, '旧回答')")
    init_database(engine)
    init_database(engine)
    insert = "INSERT INTO chat_requests(lecture_id,request_id,digest) VALUES (?, 'repeat', 'digest')"
    with engine.begin() as db:
        assert db.exec_driver_sql("SELECT answer FROM chat_history").scalar_one() == "旧回答"
        assert db.exec_driver_sql("SELECT MAX(version) FROM schema_migrations").scalar_one() >= 5
        db.exec_driver_sql(insert, (1,))
        db.exec_driver_sql(insert, (2,))
        with pytest.raises(IntegrityError):
            db.exec_driver_sql(insert, (1,))


@pytest.mark.parametrize("number", ["1e999", "NaN", "1" + "0"*400])
def test_unrepresentable_reading_returns_recoverable_error(system, number):
    client, _, _ = system
    payload = '{"lecture_id":1,"question":"这里？","visual_context":{"version":1,"kind":"sandbox_state",' \
              '"source":{"kind":"lecture","block_id":"abc"},"state":{"summary":"帧","metrics":{},"params":{"x":' + number + '}}}}'
    response = client.post("/api/chat", content=payload.encode(), headers={"Content-Type":"application/json"})
    assert response.status_code == 422 and "移除引用" in response.json()["detail"]


def test_block_hash_normalizes_line_endings_and_preserves_content_whitespace():
    source = "~~~interactive-visual\n  <p>数值</p>  \n\n~~~"
    def block_id(markdown):
        return TeachingMarkdown(markdown).manifest(1)[0]["source"]["block_id"]
    assert block_id(source) == block_id(source.replace("\n", "\r\n"))
    assert block_id(source) != block_id(source.replace("  \n", "\n"))
    assert block_id(source) != block_id(source.replace("\n\n", "\n"))


def test_legacy_chapter_and_footnote_bindings(system, monkeypatch):
    from backend.database.models import LectureSection
    client, sessions, directory = system
    fixture = json.loads((FIXTURES / "legacy-visual-course.json").read_text())
    course = make_lecture(sessions, directory, fixture["markdown"])
    with sessions.begin() as db:
        db.query(LectureSection).delete()
        db.add_all([LectureSection(lecture_id=course, **row) for row in fixture["sections"]])
    detail = client.get(f"/api/lecture/{course}").json()
    assert detail["sections"] == fixture["api_sections"]
    blocks = detail["visual_blocks"]
    assert blocks == fixture["visual_blocks"]
    assert [(b["section_id"], b["start_line"], b["end_line"]) for b in blocks] == [(13,13,15),(13,21,24),(15,32,34)]
    assert [b["source"]["block_id"] for b in (blocks[0], blocks[-1])] == fixture["body_ids"]
    assert {s["id"]:s["start_line"] for s in detail["sections"]} == {11:1,12:None,13:9,14:26,15:29}
    calls = []
    monkeypatch.setattr(AgentManager, "qa", lambda: FakeCrew(handler=lambda inputs: calls.append(inputs) or fixture["markdown"]))
    for b in blocks:
        context = dict(version=1,source=b["source"])
        if b["kind"] == "block":
            context.update(kind="template",template="ellipse-rectangle-v1",selection={"mode":"maximum"})
        else:
            context.update(kind="sandbox_state",state=dict(summary="交换前",params={"pair":[4,2]},metrics={"step":1}))
        body = dict(lecture_id=course,section_id=b["section_id"],question="此处？",visual_context=context)
        assert client.post("/api/chat",json={**body,"section_id":12}).status_code == 409
        answer = client.post("/api/chat",json=body)
        assert answer.status_code == 200
        assert all(item["section_id"] == b["section_id"] for item in answer.json()["visual_blocks"])
    assert calls[0]["section_title"] == "数值实验"
    assert calls[0]["lecture_content"] == fixture["markdown"][fixture["markdown"].index("# 数值实验"):]
    assert "第二次讨论" in calls[-1]["lecture_content"] and "第一次讨论" not in calls[-1]["lecture_content"]
    assert "reportState" not in calls[-1]["chat_history"]


@pytest.mark.parametrize("case", json.loads((FIXTURES/"experiment-grammar.json").read_text()))
def test_template_grammar(case):
    doc = TeachingMarkdown("~~~interactive-block\n"+case["code"]+"\n~~~")
    assert (doc.manifest(1)[0]["template"] == "ellipse-rectangle-v1") == case["valid"]


def test_committed_chat_retry(system, monkeypatch):
    client, sessions, directory = system
    course = make_lecture(sessions, directory, ELLIPSE)
    block = client.get(f"/api/lecture/{course}").json()["visual_blocks"][0]
    calls = []
    monkeypatch.setattr(AgentManager, "qa", lambda: FakeCrew(handler=lambda inputs: calls.append(inputs) or "同一回答"))
    body = dict(lecture_id=course, request_id="first", question="为什么？",visual_context={
        "version":1,"kind":"template","source":block["source"],"template":block["template"],"selection":{"mode":"maximum"}})
    first = client.post("/api/chat",json=body).json()
    replay = client.post("/api/chat",json=body).json()
    assert first == replay and len(calls) == 1
    with sessions() as db:
        assert [row.id for row in db.query(ChatHistory)] == [first["chat_id"]]
    body["visual_context"]["selection"] = {"mode":"slider","x":2.83}
    conflict = client.post("/api/chat",json=body)
    assert conflict.status_code == 409 and conflict.json()["detail"]["code"] == "request_id_conflict"
    assert client.post("/api/chat",json={**body,"request_id":"second"}).json()["chat_id"] != first["chat_id"]
    with sessions() as db:
        assert len(calls) == db.query(ChatHistory).count() == 2


def test_concurrent_request_owner_and_profile(system, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from backend.services.profile_service import ProfileService
    from backend.database.models import ChatRequestRecord
    client, sessions, directory = system
    course = make_lecture(sessions, directory)
    entered, proceed = Event(), Event()
    calls, schedules = [], []
    def answer(inputs):
        calls.append(inputs)
        entered.set()
        assert proceed.wait(10)
        return "唯一回答"
    monkeypatch.setattr(AgentManager, "qa", lambda: FakeCrew(handler=answer))
    monkeypatch.setattr(ProfileService, "schedule", schedules.append)
    body = dict(lecture_id=course, question="并发提问", request_id="concurrent")
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(client.post, "/api/chat", json=body)
        try:
            assert entered.wait(10)
            pending = client.post("/api/chat",json=body)
            assert pending.status_code == 409 and pending.json()["detail"]["code"] == "request_processing"
            assert client.post("/api/chat",json={**body,"question":"不同内容"}).json()["detail"]["code"] == "request_id_conflict"
        finally:
            proceed.set()
        saved = first.result().json()
    assert saved["chat_id"] == client.post("/api/chat",json=body).json()["chat_id"]
    with sessions() as db:
        assert db.query(ChatRequestRecord).one().chat_id == saved["chat_id"]
        assert db.query(ChatHistory).count() == len(calls) == len(schedules) == 1


def test_running_chat_at_second_721(system, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from backend.services import chat_requests

    client, sessions, directory = system
    course = make_lecture(sessions, directory)
    clock = SimpleNamespace(now=1000)
    monkeypatch.setattr(chat_requests, "time", SimpleNamespace(time=lambda: clock.now))
    monkeypatch.setattr(chat_requests.settings, "MODEL_REQUEST_TIMEOUT_SECONDS", 360)
    entered, finish = Event(), Event()
    calls = []

    def answer(inputs):
        calls.append(inputs)
        if len(calls) == 1:
            entered.set()
            assert finish.wait(5)
            return "第一次回答"
        return "重复的模型调用"

    monkeypatch.setattr(AgentManager, "qa", lambda: FakeCrew(handler=answer))
    body = dict(lecture_id=course, question="长时间提问", request_id="long-running")
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(client.post, "/api/chat", json=body)
        try:
            assert entered.wait(5)
            clock.now += 721
            retry = client.post("/api/chat", json=body)
            assert retry.status_code == 409 and retry.json()["detail"]["code"] == "request_processing"
        finally:
            finish.set()
        saved = first.result().json()
    assert saved["answer"] == "第一次回答"
    assert client.post("/api/chat", json=body).json() == saved
    with sessions() as db:
        assert len(calls) == db.query(ChatHistory).count() == 1


def _long_running_worker(database_url, course, entered):
    # Isolated process with its own SQLAlchemy pool and a controllable model call.
    from threading import Event
    from sqlalchemy.orm import Session
    from backend.core.model_manager import ModelManager
    from backend.services import chat_requests
    from backend.services.chat_service import ChatService

    clock = SimpleNamespace(now=1000)
    chat_requests.time = SimpleNamespace(time=lambda: clock.now)
    chat_requests.settings.MODEL_REQUEST_TIMEOUT_SECONDS = 360
    chat_requests._HEARTBEAT_SECONDS = 0.02

    def answer(inputs):
        clock.now = 1600
        entered.set()
        Event().wait(30)
        raise AssertionError("worker should have exited during the call")

    ModelManager.configure_saved = lambda db: None
    AgentManager.qa = lambda: FakeCrew(handler=answer)
    with Session(create_engine(database_url)) as db:
        ChatService.submit(db, course, None, "跨进程提问", request_id="worker")


def test_durable_heartbeat_and_crashed_worker_recovery(system, monkeypatch):
    import multiprocessing
    from time import monotonic, sleep
    from backend.database.models import ChatRequestRecord
    from backend.services import chat_requests

    client, sessions, directory = system
    course = make_lecture(sessions, directory)
    with sessions() as db:
        database_url = str(db.get_bind().url)
    clock = SimpleNamespace(now=1721)
    monkeypatch.setattr(chat_requests, "time", SimpleNamespace(time=lambda: clock.now))
    ctx = multiprocessing.get_context("spawn")
    entered = ctx.Event()
    worker = ctx.Process(target=_long_running_worker, args=(database_url, course, entered))
    body = dict(lecture_id=course, question="跨进程提问", request_id="worker")
    calls = []
    monkeypatch.setattr(AgentManager, "qa", lambda: FakeCrew(handler=lambda inputs: calls.append(inputs) or "接管完成"))
    worker.start()
    try:
        assert entered.wait(20)
        deadline = monotonic() + 5
        while monotonic() < deadline:
            with sessions() as db:
                if db.query(ChatRequestRecord).one().lease_until == 2320:
                    break
            sleep(0.01)
        else:
            pytest.fail("heartbeat did not extend the lease on the shared database")
        assert client.post("/api/chat", json=body).json()["detail"]["code"] == "request_processing"
        assert not calls
    finally:
        worker.terminate()
        worker.join(10)
    assert not worker.is_alive()
    clock.now = 2321
    saved = client.post("/api/chat", json=body).json()
    assert saved["answer"] == "接管完成"
    assert client.post("/api/chat", json=body).json() == saved
    with sessions() as db:
        assert len(calls) == db.query(ChatHistory).count() == 1
        row = db.query(ChatRequestRecord).one()
        assert row.chat_id == saved["chat_id"] and row.owner is None and row.lease_until is None


def test_model_failure_and_lease_takeover(system, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from fastapi import HTTPException
    from backend.database.models import ChatRequestRecord
    client, sessions, directory = system
    course = make_lecture(sessions, directory)
    entered, proceed = Event(), Event()
    calls = []
    def answer(inputs):
        calls.append(inputs)
        if len(calls) == 1:
            raise HTTPException(503, "模型暂时不可用")
        if len(calls) == 2:
            entered.set()
            assert proceed.wait(10)
            return "已失去处理资格的回答"
        return "恢复后的回答"
    monkeypatch.setattr(AgentManager, "qa", lambda: FakeCrew(handler=answer))
    body = dict(lecture_id=course,question="可恢复",request_id="recover")
    assert client.post("/api/chat",json=body).status_code == 503
    with ThreadPoolExecutor(1) as pool:
        late = pool.submit(client.post,"/api/chat",json=body)
        try:
            assert entered.wait(10)
            with sessions.begin() as db:
                # Explicitly revoke the late worker while it is still inside the model.
                # Its next heartbeat and its final write must both respect ownership.
                claim = db.query(ChatRequestRecord).one()
                claim.owner, claim.lease_until = "revoked-owner", 0
            winner = client.post("/api/chat",json=body).json()
            assert winner["answer"] == "恢复后的回答"
        finally:
            proceed.set()
        late_response = late.result()
        assert late_response.status_code == 200 and late_response.json() == winner
    assert client.post("/api/chat",json=body).json() == winner
    with sessions() as db:
        assert [row.answer for row in db.query(ChatHistory)] == ["恢复后的回答"]


def test_unconfirmed_legacy_section_does_not_guess(system, monkeypatch):
    from backend.database.models import LectureSection
    client, sessions, directory = system
    course = make_lecture(sessions,directory, ELLIPSE + "\n# 标题\n" + ELLIPSE)
    with sessions.begin() as db:
        row = db.query(LectureSection).one()
        row.content = "旧版文本，无法对齐"
        unknown_id = row.id
    detail = client.get(f"/api/lecture/{course}").json()
    assert [b["section_id"] for b in detail["visual_blocks"]] == [None,None]
    assert detail["sections"][0]["start_line"] is None
    calls = []
    monkeypatch.setattr(AgentManager,"qa",lambda: FakeCrew(handler=lambda inputs: calls.append(inputs) or "收到"))
    body = dict(lecture_id=course,question="图中？",visual_context={"version":1,"kind":"template",
        "source":detail["visual_blocks"][-1]["source"],"template":"ellipse-rectangle-v1","selection":{"mode":"maximum"}})
    assert client.post("/api/chat",json={**body,"section_id":unknown_id}).status_code == 409
    assert client.post("/api/chat",json=body).status_code == 200
    assert calls[-1]["section_title"] == "全课问答" and calls[-1]["lecture_content"] == detail["markdown"]


@pytest.mark.parametrize("case", [c for c in json.loads((FIXTURES/"experiment-grammar.json").read_text()) if c["valid"]])
def test_template_submits_for_both_sources(case, system, monkeypatch):
    client, sessions, directory = system
    markdown = "~~~interactive-block\n" + case["code"] + "\n~~~"
    course = make_lecture(sessions,directory,markdown)
    monkeypatch.setattr(AgentManager,"qa",lambda: FakeCrew(markdown))
    lecture = client.get(f"/api/lecture/{course}").json()
    reply = client.post("/api/chat",json={"lecture_id":course,"question":"举例"}).json()
    for record in [lecture, reply]:
        block = record["visual_blocks"][0]
        body = dict(lecture_id=course,section_id=block["section_id"],question="为什么？",visual_context={
            "version":1,"kind":"template","source":block["source"],"template":block["template"],"selection":{"mode":"maximum"}})
        assert client.post("/api/chat",json=body).json()["visual_context"]["metrics"]["area"] == 16
