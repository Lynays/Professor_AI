"""Opt-in end-to-end test: python -m pytest tests/part11_browser.py (frontend deps + Playwright)."""
import asyncio
import json
from pathlib import Path
import socket
import subprocess
from threading import Thread

import pytest
import uvicorn

from backend.database.models import ChatHistory
from backend.mcp.server import create_mcp_server
from test_gemini_integration import GEMINI_HOST, GEMINI_MODEL, gemini_system
from test_part11_after_class import BUBBLE, INTRO, MERGE, generated_course, rollback_example
from test_phase1 import system
from test_phase2_mcp import _parse_tool_result


@pytest.fixture
def browser(gemini_system):
    client, _, _ = gemini_system

    def reopen(course, reply, expected):
        subprocess.run(["node", "e2e/fixtures/part11-reopen.mjs", str(port), str(course),
                        str(reply["chat_id"]), str(expected)], check=True, timeout=60,
                       cwd=Path(__file__).resolve().parents[1] / "frontend")

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(client.app, lifespan="off", log_level="warning"))
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            yield reopen
        finally:
            server.should_exit = True
            worker.join(timeout=10)


def test_reopen_after_mcp_rollback(gemini_system, monkeypatch, browser):
    client, sessions, _ = gemini_system
    course, prompts = generated_course(client, monkeypatch, "gemini", GEMINI_MODEL, GEMINI_HOST,
                                       INTRO + BUBBLE + MERGE.rstrip())
    reply = rollback_example(client, course)
    browser(course, reply, 7)
    assert len(prompts) == 2 and "演示冒泡" in prompts[-1] and "[2, 4, 5]" in prompts[-1]
    assert "相邻比较并交换" in prompts[-1] and "合并两个有序子列" not in prompts[-1]
    with sessions() as db:
        rows = db.query(ChatHistory).filter_by(lecture_id=course).order_by(ChatHistory.id).all()
        assert [r.section_id for r in rows] == [9, 7]
        assert json.loads(rows[-1].visual_context)["state"]["params"]["array"] == [2, 4, 5]


def test_reopen_after_mcp_revision(gemini_system, monkeypatch, browser):
    client, sessions, _ = gemini_system
    sort = "## 冒泡排序\n相邻比较并交换。"
    cost = "## 复杂度\n这里只讨论增长率。"
    course, prompts = generated_course(client, monkeypatch, "gemini", GEMINI_MODEL, GEMINI_HOST,
                                       "# 算法\n" + sort + "\n## 小结\n总结。")
    initial = client.get(f"/api/lecture/{course}").json()["sections"][1]["id"]
    reply = client.post("/api/chat", json=dict(lecture_id=course, section_id=initial, question="演示冒泡")).json()
    mcp = create_mcp_server()

    def reopen(body, expected):
        result = _parse_tool_result(asyncio.run(mcp.call_tool(
            "revise_lecture", dict(lecture_id=course, markdown="# 算法\n" + body))))
        assert result["ok"] and result["revised"]
        browser(course, reply, expected)

    reopen(cost + "\n" + sort + "\n## 小结\n总结。", initial + 1)
    reopen(sort + "\n" + cost, initial)
    reopen(sort + "\n" + cost + "\n" + sort, 0)

    assert len(prompts) == 3
    for prompt in prompts[1:]:
        assert "相邻比较并交换" in prompt and "增长率" not in prompt and "[2, 4, 5]" in prompt
    with sessions() as db:
        rows = db.query(ChatHistory).filter_by(lecture_id=course).order_by(ChatHistory.id).all()
        assert [r.section_id for r in rows] == [initial, initial + 1, initial]
        assert all(r.section == "冒泡排序" for r in rows)
        for row in rows[1:]:
            assert json.loads(row.visual_context)["state"]["params"]["array"] == [2, 4, 5]
