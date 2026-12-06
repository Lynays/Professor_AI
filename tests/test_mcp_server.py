"""Tests for MCP Server tools/resources/prompts, stdio zero-pollution, launcher degradation, and draft recovery."""
import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
import weakref

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.config import settings
from backend.database import db as database
from backend.database.db import configure_sqlite_engine
from backend.database.init_db import init_database
from backend.database.models import Lecture
from backend.mcp import launcher
from backend.mcp.server import create_mcp_server
from backend.services import lecture_service
from backend.services.lecture_service import LectureService
from backend.services.workspace_hub import WorkspaceHub


@pytest.fixture
def mcp_env(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path}/mcp_test.db",
        connect_args={"check_same_thread": False, "timeout": 5.0},
    )
    configure_sqlite_engine(engine)
    init_database(engine)
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessions)
    monkeypatch.setattr(lecture_service, "SessionLocal", sessions)
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(settings, "MARKDOWN_DIR", tmp_path / "markdown")
    monkeypatch.setattr(settings, "LOG_DIR", tmp_path / "logs")
    (tmp_path / "uploads").mkdir(parents=True, exist_ok=True)
    (tmp_path / "markdown").mkdir(parents=True, exist_ok=True)
    (tmp_path / "logs").mkdir(parents=True, exist_ok=True)
    hub = WorkspaceHub()
    server = create_mcp_server(in_process_hub=hub)
    yield server, hub, sessions, tmp_path
    engine.dispose()


def _parse_tool_result(raw):
    # FastMCP.call_tool returns (content_blocks, structured_dict) or list of TextContent blocks
    if isinstance(raw, tuple) and len(raw) == 2 and isinstance(raw[1], dict):
        return raw[1]
    if isinstance(raw, list) and raw:
        return json.loads(raw[0].text)
    if isinstance(raw, dict):
        return raw
    raise AssertionError(f"Unexpected tool return shape: {type(raw)} -> {raw!r}")


def test_mcp_catalog_resources_tools_and_prompt(mcp_env):
    server, _, _, _ = mcp_env

    async def scenario():
        tools = {t.name for t in await server.list_tools()}
        expected_tools = {
            "get_student_context",
            "get_teaching_specs",
            "import_and_read_pdf",
            "list_lectures",
            "get_lecture",
            "create_lecture_draft",
            "upsert_lecture_unit",
            "validate_lecture_markdown",
            "finalize_lecture",
            "publish_lecture",
            "save_practice_set",
            "list_pending_practices",
            "submit_practice_grades",
            "get_lecture_learning_feedback",
            "revise_lecture",
            "rollback_lecture_revision",
            "update_student_learning_profile",
        }
        assert expected_tools.issubset(tools)

        resources = {str(r.uri) for r in await server.list_resources()}
        assert "professor://specs/universal-teaching" in resources
        assert "professor://specs/templates" in resources
        assert "professor://specs/interactive-blocks" in resources
        assert "professor://profile/current" in resources

        templates = {t.uriTemplate for t in await server.list_resource_templates()}
        assert "professor://specs/skills/{skill_name}" in templates

        prompts = {p.name for p in await server.list_prompts()}
        assert "author_professor_course" in prompts

        # Read resources
        universal = await server.read_resource("professor://specs/universal-teaching")
        assert "universal-teaching" in universal[0].content

        interactive = await server.read_resource("professor://specs/interactive-blocks")
        assert "interactive-block" in interactive[0].content and "4096" in interactive[0].content

        skill_res = await server.read_resource("professor://specs/skills/write-lecture")
        assert "write-lecture" in skill_res[0].content

        prompt_res = await server.get_prompt("author_professor_course", {"topic": "微积分入门", "pdf_path": "calc.pdf"})
        assert "微积分入门" in prompt_res.messages[0].content.text
        assert "import_and_read_pdf" in prompt_res.messages[0].content.text

        custom_prompt = await server.get_prompt("author_professor_course", {"topic": "图论速成", "style": "custom"})
        custom_text = custom_prompt.messages[0].content.text
        assert "create_lecture_draft" in custom_text
        assert 'mode="custom"' in custom_text

    asyncio.run(scenario())


def test_mcp_draft_flow_window_reuse_and_recovery_safety(mcp_env):
    server, hub, sessions, _ = mcp_env

    async def scenario():
        # Idle browser tab connected -> should be reused atomically
        tab = await hub.register_client("browser-tab-1", visible=True)

        draft = _parse_tool_result(await server.call_tool("create_lecture_draft", {
            "title": "图论基础",
            "topic_request": "讲解最短路径算法",
            "mode": "custom",
            "total_units": 2,
            "source_agent": "codex",
        }))
        assert draft["ok"] is True
        assert draft["dispatch_decision"] == "reused_window"
        lecture_id = draft["lecture_id"]
        assert tab.busy is True and tab.attached_lecture_id == lecture_id
        evt_open = tab.queue.get_nowait()
        assert evt_open["type"] == "open_lecture" and evt_open["lecture_id"] == lecture_id

        # Upsert unit 1
        u1 = _parse_tool_result(await server.call_tool("upsert_lecture_unit", {
            "lecture_id": lecture_id,
            "unit_index": 1,
            "markdown": "# 图论基础\n\n## 第一单元\n\nDijkstra 算法直觉。",
            "label": "第一单元完成",
        }))
        assert u1["ok"] is True and u1["completed_units"] == 1
        evt_upd = tab.queue.get_nowait()
        assert evt_upd["type"] == "lecture_updated" and evt_upd["completed_units"] == 1

        # P1-E2E-7: Backend restart recovery MUST NOT mark MCP draft as failed!
        await LectureService.recover()
        with sessions() as db:
            row = db.get(Lecture, lecture_id)
            assert row.status == "draft"
            assert row.source_type == "mcp"
            assert row.source_agent == "codex"

        # Continue writing unit 2 and finalize
        u2 = _parse_tool_result(await server.call_tool("upsert_lecture_unit", {
            "lecture_id": lecture_id,
            "unit_index": 2,
            "markdown": "## 第二单元\n\n松弛操作证明。",
        }))
        assert u2["ok"] is True and u2["completed_units"] == 2

        done = _parse_tool_result(await server.call_tool("finalize_lecture", {"lecture_id": lecture_id}))
        assert done["ok"] is True and done["finalized"] is True and done["status"] == "completed"
        assert tab.busy is False
        assert tab.attached_lecture_id is None

    asyncio.run(scenario())


def test_launcher_graceful_offline_degradation(monkeypatch):
    monkeypatch.setattr(settings, "MCP_AUTO_LAUNCH", False)
    monkeypatch.setattr(launcher, "probe_backend", lambda base_url=None: False)
    monkeypatch.setattr(launcher, "probe_frontend", lambda base_url=None: False)

    result = asyncio.run(launcher.ensure_services_and_dispatch(
        lecture_id=99,
        title="离线测试课",
        source_agent="codex",
    ))
    assert result["dispatch_status"] == "offline_saved"
    assert result["backend_ready"] is False
    assert result["browser_opened"] is False
    assert result["url"].endswith("/lecture/99")


def test_stdio_entrypoint_has_zero_stdout_pollution():
    proc = subprocess.Popen(
        [sys.executable, "-m", "backend.mcp", "--transport", "stdio"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    try:
        init_req = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "pytest-client", "version": "1.0.0"},
            },
        }
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.write(json.dumps(init_req) + "\n")
        proc.stdin.flush()
        first_line = proc.stdout.readline()
        assert first_line.strip(), f"Empty stdout; stderr={proc.stderr.read() if proc.stderr else ''}"
        parsed = json.loads(first_line)
        assert parsed["jsonrpc"] == "2.0"
        assert parsed["id"] == 1
        assert "result" in parsed
        assert parsed["result"]["serverInfo"]["name"] == "professor-ai"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_spawn_detached_writes_logs_for_python_and_npm_on_windows(tmp_path):
    py_log = tmp_path / "py-autostart.log"
    launcher._spawn_detached(
        [sys.executable, "-c", "print('spawn-detached-ok')"],
        tmp_path,
        py_log,
    )
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if py_log.exists() and "spawn-detached-ok" in py_log.read_text(encoding="utf-8", errors="ignore"):
            break
        time.sleep(0.05)
    assert "spawn-detached-ok" in py_log.read_text(encoding="utf-8", errors="ignore")

    if os.name == "nt":
        npm_bin = shutil.which("npm.cmd")
        if npm_bin:
            npm_log = tmp_path / "npm-autostart.log"
            launcher._spawn_detached([npm_bin, "--version"], tmp_path, npm_log)
            deadline = time.monotonic() + 8.0
            content = ""
            while time.monotonic() < deadline:
                if npm_log.exists():
                    content = npm_log.read_text(encoding="utf-8", errors="ignore").strip()
                    if content:
                        break
                time.sleep(0.1)
            assert content and any(ch.isdigit() for ch in content), f"npm.cmd log unexpectedly empty: {content!r}"


def test_initialized_engines_cache_uses_weakref():
    from backend.mcp import server as mcp_server_mod

    assert isinstance(mcp_server_mod._INITIALIZED_ENGINES, weakref.WeakSet)


def test_cli_streamable_http_disables_local_file_paths(tmp_path, monkeypatch):
    import argparse
    from backend.mcp.__main__ import build_cli_server

    monkeypatch.setattr(settings, "MCP_ALLOWED_IMPORT_DIRS", "")
    sample_md = tmp_path / "note.md"
    sample_md.write_text("# 标题\n\n正文", encoding="utf-8")
    secret_env = tmp_path / ".env"
    secret_env.write_text("SECRET=1\n", encoding="utf-8")

    # Unauthenticated standalone CLI streamable-http MUST reject non-loopback hosts.
    for remote_host in ("0.0.0.0", "192.168.1.10", "::"):
        with pytest.raises(ValueError, match="回环地址"):
            build_cli_server(argparse.Namespace(transport="streamable-http", host=remote_host, port=8002))

    # Loopback streamable-http CLI servers are allowed and must still reject arbitrary local file reads.
    for host in ("127.0.0.1", "localhost", "::1"):
        http_server = build_cli_server(argparse.Namespace(transport="streamable-http", host=host, port=8002))
        assert http_server.settings.host == host
        res = _parse_tool_result(asyncio.run(http_server.call_tool("validate_lecture_markdown", {
            "markdown_file_path": str(sample_md),
        })))
        assert res["ok"] is False and res["error_code"] == "FILE_ACCESS_DENIED"

    # Default stdio CLI server still permits local .md while rejecting .env
    stdio_server = build_cli_server(argparse.Namespace(transport="stdio", host="127.0.0.1", port=8002))
    res_md = _parse_tool_result(asyncio.run(stdio_server.call_tool("validate_lecture_markdown", {
        "markdown_file_path": str(sample_md),
    })))
    assert res_md["ok"] is True

    res_env = _parse_tool_result(asyncio.run(stdio_server.call_tool("validate_lecture_markdown", {
        "markdown_file_path": str(secret_env),
    })))
    assert res_env["ok"] is False and res_env["error_code"] == "FILE_ACCESS_DENIED"
