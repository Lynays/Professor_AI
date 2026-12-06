"""Tests for Phase 2: keyless practice loop, revision/rollback via MCP, v5->v6 migration, and HTTP MCP auth."""
import asyncio
import json
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from backend.app import app, attach_http_mcp, lifespan
from backend.config import settings
from backend.database import db as database
from backend.database.db import configure_sqlite_engine
from backend.database.init_db import init_database
from backend.database.models import Lecture
from backend.mcp.server import create_mcp_server
from backend.services import lecture_service, profile_service
from backend.services.workspace_hub import WorkspaceHub, workspace_hub


def _seven_questions():
    return [
        {
            "difficulty": diff,
            "knowledge_point": f"知识点 {idx + 1}",
            "question": f"第 {idx + 1} 题题干",
            "reference_answer": f"第 {idx + 1} 题参考答案",
        }
        for idx, diff in enumerate(["easy"] * 3 + ["medium"] * 2 + ["hard"] * 2)
    ]


def _parse_tool_result(raw):
    if isinstance(raw, tuple) and len(raw) == 2 and isinstance(raw[1], dict):
        return raw[1]
    if isinstance(raw, list) and raw:
        return json.loads(raw[0].text)
    return raw


@pytest.fixture
def phase2_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path}/phase2.db",
        connect_args={"check_same_thread": False, "timeout": 5.0},
    )
    configure_sqlite_engine(engine)
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessions)
    monkeypatch.setattr(lecture_service, "SessionLocal", sessions)
    monkeypatch.setattr(profile_service, "SessionLocal", sessions)
    import backend.database.init_db as init_module
    monkeypatch.setattr(init_module, "init_database", lambda: init_database(engine))
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(settings, "MARKDOWN_DIR", tmp_path / "markdown")
    (tmp_path / "uploads").mkdir(parents=True, exist_ok=True)
    (tmp_path / "markdown").mkdir(parents=True, exist_ok=True)
    workspace_hub.reset()
    with TestClient(app) as client:
        yield client, sessions, tmp_path
    workspace_hub.reset()
    engine.dispose()


def test_p2_e2e_1_keyless_practice_loop(phase2_client):
    client, sessions, _ = phase2_client
    hub = WorkspaceHub()
    mcp_server = create_mcp_server(in_process_hub=hub)

    pub = _parse_tool_result(asyncio.run(mcp_server.call_tool("publish_lecture", {
        "title": "概率论入门",
        "markdown": "# 概率论入门\n\n## 条件概率\n\n贝叶斯公式直觉。",
        "source_agent": "agy",
    })))
    assert pub["ok"] is True
    lecture_id = pub["lecture_id"]

    # Detail and library must expose source_type='mcp' & source_agent='agy'
    detail = client.get(f"/api/lecture/{lecture_id}").json()
    assert detail["source_type"] == "mcp"
    assert detail["source_agent"] == "agy"
    lib = client.get("/api/lecture-library").json()
    assert lib["items"][0]["source_type"] == "mcp"
    assert lib["items"][0]["source_agent"] == "agy"

    # Before saving practice set, GET returns latest=None
    empty_state = client.get(f"/api/practice/lecture/{lecture_id}")
    assert empty_state.status_code == 200
    assert empty_state.json()["latest"] is None

    # MCP generates 7 questions
    saved = _parse_tool_result(asyncio.run(mcp_server.call_tool("save_practice_set", {
        "lecture_id": lecture_id,
        "questions": _seven_questions(),
    })))
    assert saved["ok"] is True
    practice_id = saved["practice_id"]
    q_ids = [q["id"] for q in saved["questions"]]
    assert len(q_ids) == 7

    # Web loads latest practice -> reference_answer hidden before submission
    loaded = client.get(f"/api/practice/lecture/{lecture_id}").json()
    assert loaded["latest"]["practice_id"] == practice_id
    assert loaded["latest"]["status"] == "generated"
    assert loaded["latest"]["questions"][0]["reference_answer"] is None

    # Keyless web saves student answers (question 7 intentionally left blank -> must score 0!)
    save_resp = client.post("/api/practice/save-answers", json={
        "practice_id": practice_id,
        "answers": [
            {"question_id": qid, "answer": "" if idx == 6 else f"我的答案 {idx + 1}"}
            for idx, qid in enumerate(q_ids)
        ],
    })
    assert save_resp.status_code == 200
    assert save_resp.json()["status"] == "pending_review"

    # Refreshing page preserves saved answers!
    reloaded = client.get(f"/api/practice/lecture/{lecture_id}").json()
    assert reloaded["latest"]["status"] == "pending_review"
    assert reloaded["latest"]["questions"][0]["student_answer"] == "我的答案 1"

    # MCP lists pending practices and submits grades
    pending = _parse_tool_result(asyncio.run(mcp_server.call_tool("list_pending_practices", {"lecture_id": lecture_id})))
    assert pending["ok"] is True and pending["count"] == 1
    assert pending["items"][0]["practice_id"] == practice_id

    tab = asyncio.run(hub.register_client("practice-tab", visible=True))
    graded = _parse_tool_result(asyncio.run(mcp_server.call_tool("submit_practice_grades", {
        "practice_id": practice_id,
        "questions": [
            {"question_id": qid, "score": 95, "explanation": "思路清晰", "improvement": ""}
            for qid in q_ids
        ],
        "explanation": "整体掌握良好，注意完成最后一题。",
    })))
    assert graded["ok"] is True
    # Blank answer on Q7 must be forced to 0: (95 * 6 + 0) / 7 = 81.43
    assert graded["score"] == round(95 * 6 / 7, 2)
    assert graded["passed"] is True
    assert graded["questions"][6]["score"] == 0.0

    # SSE event practice_graded pushed to live tab
    evt = tab.queue.get_nowait()
    assert evt["type"] == "practice_graded" and evt["practice_id"] == practice_id

    # Web refreshes and sees full graded scorecard + reference answers
    final_state = client.get(f"/api/practice/lecture/{lecture_id}").json()
    assert final_state["latest"]["status"] == "submitted"
    assert final_state["latest"]["total_score"] == round(95 * 6 / 7, 2)
    assert final_state["latest"]["questions"][0]["reference_answer"] == "第 1 题参考答案"


def test_p2_e2e_3_migration_from_v5_to_v6_creates_backup(tmp_path):
    db_path = tmp_path / "v5.db"
    engine = create_engine(f"sqlite:///{db_path}")
    # First create a full v6 DB, then downgrade it to realistic v5 state
    init_database(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("DELETE FROM schema_migrations WHERE version = 6")
        conn.exec_driver_sql("ALTER TABLE lectures DROP COLUMN source_type")
        conn.exec_driver_sql("ALTER TABLE lectures DROP COLUMN source_agent")
        conn.exec_driver_sql("INSERT INTO lectures(id, title, status) VALUES (42, '历史课程', 'completed')")

    # Upgrade from v5 -> v6 must backup DB and backfill source_type='web'
    init_database(engine)
    init_database(engine)  # Idempotent checksum check on second boot
    with engine.connect() as conn:
        row = conn.execute(text("SELECT id, title, source_type, source_agent FROM lectures WHERE id=42")).one()
        assert row == (42, "历史课程", "web", None)
        max_ver = conn.execute(text("SELECT MAX(version) FROM schema_migrations")).scalar_one()
        assert max_ver == 6

    backups = list(tmp_path.glob("v5.db.backups/*.sqlite"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as bconn:
        cols = {r[1] for r in bconn.execute("PRAGMA table_info(lectures)")}
        assert "source_type" not in cols
    engine.dispose()


def test_p2_e2e_4_http_mcp_bearer_auth_and_tool_list(tmp_path, monkeypatch):
    # Empty token must be refused
    with pytest.raises(RuntimeError, match="MCP_HTTP_TOKEN"):
        attach_http_mcp(FastAPI(), "")

    engine = create_engine(f"sqlite:///{tmp_path}/http_mcp.db", connect_args={"check_same_thread": False})
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessions)
    monkeypatch.setattr(lecture_service, "SessionLocal", sessions)
    import backend.database.init_db as init_module
    monkeypatch.setattr(init_module, "init_database", lambda: init_database(engine))

    remote_app = FastAPI(lifespan=lifespan)
    attach_http_mcp(remote_app, "super-secret-token-123")

    init_payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "remote-test", "version": "1.0"},
        },
    }
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }

    with TestClient(remote_app) as client:
        # Missing token -> 401
        r_no_auth = client.post("/mcp", json=init_payload, headers=headers)
        assert r_no_auth.status_code == 401

        # Wrong token -> 401
        r_wrong = client.post("/mcp", json=init_payload, headers={**headers, "Authorization": "Bearer wrong"})
        assert r_wrong.status_code == 401

        # Valid Bearer token -> 200 MCP initialize succeeds on both /mcp and /mcp/
        for endpoint in ("/mcp", "/mcp/"):
            r_ok = client.post(
                endpoint,
                json=init_payload,
                headers={**headers, "Authorization": "Bearer super-secret-token-123"},
            )
            assert r_ok.status_code == 200
            assert "professor-ai" in r_ok.text
    engine.dispose()


def test_issue_05_remote_http_file_access_and_extension_whitelist(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/sec.db", connect_args={"check_same_thread": False})
    sessions = sessionmaker(bind=engine)
    init_database(engine)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessions)
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(settings, "MARKDOWN_DIR", tmp_path / "markdown")
    monkeypatch.setattr(settings, "MCP_ALLOWED_IMPORT_DIRS", "")
    (tmp_path / "uploads").mkdir(parents=True, exist_ok=True)
    (tmp_path / "markdown").mkdir(parents=True, exist_ok=True)

    secret_env = tmp_path / ".env"
    secret_env.write_text("OPENROUTER_API_KEY=sk-secret-do-not-leak\n", encoding="utf-8")
    outside_md = tmp_path / "outside.md"
    outside_md.write_text("# 外置笔记\n\n正文", encoding="utf-8")
    allowed_dir = tmp_path / "allowed"
    allowed_dir.mkdir()
    allowed_md = allowed_dir / "safe.md"
    allowed_md.write_text("# 授权笔记\n\n正文", encoding="utf-8")

    # Remote HTTP MCP server (allow_local_file_paths=False) blocks both .env and arbitrary .md
    remote_mcp = create_mcp_server(in_process_hub=WorkspaceHub(), allow_local_file_paths=False)
    for bad_path in (str(secret_env), str(outside_md)):
        res = _parse_tool_result(asyncio.run(remote_mcp.call_tool("publish_lecture", {
            "title": "泄露测试",
            "markdown_file_path": bad_path,
        })))
        assert res["ok"] is False and res["error_code"] == "FILE_ACCESS_DENIED"

    res_pdf = _parse_tool_result(asyncio.run(remote_mcp.call_tool("import_and_read_pdf", {
        "file_path": str(secret_env),
    })))
    assert res_pdf["ok"] is False and res_pdf["error_code"] == "FILE_ACCESS_DENIED"

    # Even local stdio MCP rejects non-markdown/txt extensions like .env
    local_mcp = create_mcp_server(in_process_hub=WorkspaceHub(), allow_local_file_paths=True)
    res_local_env = _parse_tool_result(asyncio.run(local_mcp.call_tool("validate_lecture_markdown", {
        "markdown_file_path": str(secret_env),
    })))
    assert res_local_env["ok"] is False and res_local_env["error_code"] == "FILE_ACCESS_DENIED"

    # Configuring MCP_ALLOWED_IMPORT_DIRS allows .md inside the allowlisted dir even on remote MCP
    monkeypatch.setattr(settings, "MCP_ALLOWED_IMPORT_DIRS", str(allowed_dir))
    res_allowed = _parse_tool_result(asyncio.run(remote_mcp.call_tool("publish_lecture", {
        "title": "授权导入课",
        "markdown_file_path": str(allowed_md),
    })))
    assert res_allowed["ok"] is True and res_allowed["published"] is True
    engine.dispose()


def test_issue_06_practice_external_grading_guards_and_rollback_preserves_pending_review(phase2_client, monkeypatch):
    from backend.database.models import Practice
    from backend.runtime.agent_manager import AgentManager

    client, sessions, _ = phase2_client
    hub = WorkspaceHub()
    mcp_server = create_mcp_server(in_process_hub=hub)

    pub = _parse_tool_result(asyncio.run(mcp_server.call_tool("publish_lecture", {
        "title": "并发测试课",
        "markdown": "# 并发测试课\n\n## 第一节\n\n内容",
    })))
    lecture_id = pub["lecture_id"]
    saved = _parse_tool_result(asyncio.run(mcp_server.call_tool("save_practice_set", {
        "lecture_id": lecture_id,
        "questions": _seven_questions(),
    })))
    practice_id = saved["practice_id"]
    q_ids = [q["id"] for q in saved["questions"]]
    grade_payload = {
        "practice_id": practice_id,
        "questions": [{"question_id": qid, "score": 88, "explanation": "ok", "improvement": ""} for qid in q_ids],
        "explanation": "良好",
    }

    # 1. Generated practice without any saved student answers must be rejected with 409
    r_unanswered = _parse_tool_result(asyncio.run(mcp_server.call_tool("submit_practice_grades", grade_payload)))
    assert r_unanswered["ok"] is False and r_unanswered["error_code"] == "HTTP_409"

    # 2. Save answers -> pending_review
    resp = client.post("/api/practice/save-answers", json={
        "practice_id": practice_id,
        "answers": [{"question_id": qid, "answer": "我的回答"} for qid in q_ids],
    })
    assert resp.status_code == 200 and resp.json()["status"] == "pending_review"

    # 3. If web submit fails mid-grading, status MUST roll back to pending_review (not generated)
    class FailingEvaluator:
        def kickoff(self, inputs):
            raise RuntimeError("simulated provider timeout")

    from backend.core.model_manager import ModelManager
    monkeypatch.setattr(ModelManager, "configure_saved", lambda db: None)
    monkeypatch.setattr(AgentManager, "evaluate", lambda: FailingEvaluator())
    with pytest.raises(RuntimeError, match="simulated provider timeout"):
        client.post("/api/practice/submit", json={
            "practice_id": practice_id,
            "answers": [{"question_id": qid, "answer": "我的回答"} for qid in q_ids],
        })
    with sessions() as db:
        assert db.get(Practice, practice_id).status == "pending_review"

    # 4. Practice currently in 'grading' state blocks external MCP overwrite with 409
    with sessions() as db:
        db.get(Practice, practice_id).status = "grading"
        db.commit()
    r_grading = _parse_tool_result(asyncio.run(mcp_server.call_tool("submit_practice_grades", grade_payload)))
    assert r_grading["ok"] is False and r_grading["error_code"] == "HTTP_409"

    # Restore to pending_review, grade once successfully, then reject duplicate submission
    with sessions() as db:
        db.get(Practice, practice_id).status = "pending_review"
        db.commit()
    r_ok = _parse_tool_result(asyncio.run(mcp_server.call_tool("submit_practice_grades", grade_payload)))
    assert r_ok["ok"] is True and r_ok["score"] == 88.0

    r_dup = _parse_tool_result(asyncio.run(mcp_server.call_tool("submit_practice_grades", {
        **grade_payload,
        "questions": [{"question_id": qid, "score": 10, "explanation": "tamper", "improvement": ""} for qid in q_ids],
    })))
    assert r_dup["ok"] is False and r_dup["error_code"] == "HTTP_409"
    with sessions() as db:
        assert db.get(Practice, practice_id).total_score == 88.0
