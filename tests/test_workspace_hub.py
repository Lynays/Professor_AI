"""Unit tests for WorkspaceHub three-state dispatch, atomic races, lease expiry, and loopback guard."""
import asyncio
from datetime import UTC, datetime
import json
import os
import time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.workspace import router as workspace_router
from backend.config import settings
from backend.database.models import Lecture
from backend.services.workspace_hub import WorkspaceHub, workspace_hub


@pytest.fixture
def hub():
    instance = WorkspaceHub(draft_loader=lambda _lecture_id: None)
    return instance


def test_three_state_dispatch_and_atomic_dual_agent_claim(hub):
    async def scenario():
        # Case C: no online windows -> open_new_window + pending_auto_open
        res_c = await hub.dispatch(lecture_id=10, title="新课 C", total_units=6, source_agent="codex")
        assert res_c["decision"] == "open_new_window"
        assert res_c["url"].endswith("/lecture/10")

        # New browser opens /lecture/10 -> automatically binds draft lease and receives draft_attached
        tab_c = await hub.register_client("tab-c", lecture_id=10, visible=True)
        attached = tab_c.queue.get_nowait()
        assert attached["type"] == "draft_attached"
        assert attached["lecture_id"] == 10
        assert tab_c.busy is True and tab_c.busy_reason == "mcp_draft"

        # Case B: only tab_c is online and it's busy -> background_only, no hijack
        res_b = await hub.dispatch(lecture_id=11, title="后台课 B", total_units=4, source_agent="agy")
        assert res_b["decision"] == "background_only"
        assert res_b["busy_clients"] == 1
        lib_evt = tab_c.queue.get_nowait()
        assert lib_evt["type"] == "library_updated" and lib_evt["lecture_id"] == 11

        # Add two idle tabs (one hidden, one visible) and race two concurrent agents!
        tab_bg = await hub.register_client("tab-bg", visible=False)
        tab_fg = await hub.register_client("tab-fg", visible=True)
        d1, d2 = await asyncio.gather(
            hub.dispatch(lecture_id=20, title="并发课 1", total_units=3, source_agent="codex"),
            hub.dispatch(lecture_id=21, title="并发课 2", total_units=3, source_agent="agy"),
        )
        assert d1["decision"] == "reused_window"
        assert d2["decision"] == "reused_window"
        # Atomic lock guarantees distinct tabs!
        assert d1["client_id"] != d2["client_id"]
        assert {d1["client_id"], d2["client_id"]} == {"tab-fg", "tab-bg"}

        # First claimed tab must be the foreground visible tab
        assert d1["client_id"] == "tab-fg"
        evt_fg = tab_fg.queue.get_nowait()
        assert evt_fg["type"] == "open_lecture" and evt_fg["lecture_id"] == 20
        # Second concurrent dispatch broadcasts library_updated to sibling tabs
        sib_evt = tab_fg.queue.get_nowait()
        assert sib_evt["type"] == "library_updated" and sib_evt["lecture_id"] == 21

        # Notify unit update + completion releases the window back to idle
        await hub.notify(event="lecture_updated", lecture_id=20, completed_units=1, total_units=3, label="第 1 单元")
        upd = tab_fg.queue.get_nowait()
        assert upd["type"] == "lecture_updated" and upd["completed_units"] == 1

        await hub.notify(event="lecture_completed", lecture_id=20, title="并发课 1")
        assert tab_fg.busy is False
        assert tab_fg.attached_lecture_id is None
        assert 20 not in hub.draft_leases

    asyncio.run(scenario())


def test_lease_expiration_and_manual_release_restore_idle(hub, monkeypatch):
    monkeypatch.setattr(settings, "MCP_DRAFT_LEASE_SECONDS", 1)

    async def scenario():
        tab = await hub.register_client("tab-1", visible=True)
        res = await hub.dispatch(lecture_id=30, title="超时课", source_agent="codex")
        assert res["decision"] == "reused_window"
        assert tab.busy is True

        # Non-release state heartbeat from frontend must NOT drop an active server MCP lease
        await hub.update_client_state("tab-1", busy=False, busy_reason="none", lecture_id=30, visible=True)
        assert tab.busy is True and tab.busy_reason == "mcp_draft"

        # Explicit release_draft frees window immediately
        await hub.update_client_state("tab-1", busy=False, busy_reason="none", lecture_id=None, release_draft=True)
        assert tab.busy is False and tab.attached_lecture_id is None

        # Re-dispatch and simulate lease expiry
        res2 = await hub.dispatch(lecture_id=31, title="过期课", source_agent="codex")
        assert res2["decision"] == "reused_window"
        hub.draft_leases[31].expires_at = time.monotonic() - 1.0
        res3 = await hub.dispatch(lecture_id=32, title="接替课", source_agent="agy")
        assert res3["decision"] == "reused_window"
        assert res3["client_id"] == "tab-1"
        assert 31 not in hub.draft_leases

    asyncio.run(scenario())


def test_workspace_api_loopback_guard_and_status():
    workspace_hub.reset()
    test_app = FastAPI()
    test_app.include_router(workspace_router, prefix="/api")

    # TestClient default client host is "testclient" (allowed)
    with TestClient(test_app) as client:
        resp = client.post("/api/workspace/dispatch", json={"lecture_id": 1, "title": "测试"})
        assert resp.status_code == 200
        assert resp.json()["decision"] == "open_new_window"
        status = client.get("/api/workspace/status").json()
        assert len(status["pending_auto_open"]) == 1

        # Register a live session and verify per-session X-Workspace-Token enforcement on /state
        session = asyncio.run(workspace_hub.register_client("auth-tab-1", visible=True))
        missing_tok = client.post(
            "/api/workspace/clients/auth-tab-1/state",
            json={"busy": False, "busy_reason": "none", "release_draft": True},
        )
        assert missing_tok.status_code == 403
        wrong_tok = client.post(
            "/api/workspace/clients/auth-tab-1/state",
            json={"busy": False, "busy_reason": "none", "release_draft": True},
            headers={"X-Workspace-Token": "wrong-token"},
        )
        assert wrong_tok.status_code == 403
        unknown_client = client.post(
            "/api/workspace/clients/does-not-exist/state",
            json={"busy": False, "busy_reason": "none"},
            headers={"X-Workspace-Token": "wrong-token"},
        )
        assert unknown_client.status_code == 403
        valid_tok = client.post(
            "/api/workspace/clients/auth-tab-1/state",
            json={"busy": False, "busy_reason": "none", "visible": False},
            headers={"X-Workspace-Token": session.session_token},
        )
        assert valid_tok.status_code == 200
        assert valid_tok.json()["ok"] is True

    # Non-loopback client must get 403 for dispatch, notify, and status
    with TestClient(test_app, client=("192.168.1.50", 54321)) as remote_client:
        denied_dispatch = remote_client.post("/api/workspace/dispatch", json={"lecture_id": 2, "title": "非法"})
        assert denied_dispatch.status_code == 403
        denied_notify = remote_client.post("/api/workspace/notify", json={"event": "library_updated", "lecture_id": 2})
        assert denied_notify.status_code == 403
        denied_status = remote_client.get("/api/workspace/status")
        assert denied_status.status_code == 403
    workspace_hub.reset()


def test_sse_active_event_stream_renews_last_seen_past_stale_window(monkeypatch):
    import backend.services.workspace_hub as hub_mod

    clock = [1000.0]
    monkeypatch.setattr(hub_mod.time, "monotonic", lambda: clock[0])
    workspace_hub.reset()

    test_app = FastAPI()
    test_app.include_router(workspace_router, prefix="/api")

    async def scenario():
        session = await workspace_hub.register_client("busy-stream-tab", visible=True)
        # Simulate 7 consecutive events spaced 10s apart (total 70s > CLIENT_STALE_SECONDS=60s)
        # without ever hitting the 15s idle heartbeat timeout.
        for step in range(1, 8):
            clock[0] += 10.0
            await workspace_hub.notify(event="library_updated", lecture_id=step)
            _ = await session.queue.get()
            await workspace_hub.touch_client("busy-stream-tab")
            status = await workspace_hub.status()
            assert len(status["clients"]) == 1
            assert status["clients"][0]["client_id"] == "busy-stream-tab"
            assert status["clients"][0]["idle_seconds"] == 0.0

    asyncio.run(scenario())
    workspace_hub.reset()


def test_f5_refresh_rebinds_draft_lease_and_prevents_second_agent_hijack(hub):
    async def scenario():
        tab1 = await hub.register_client("tab-f5", visible=True)
        res = await hub.dispatch(lecture_id=50, title="刷新的草稿课", total_units=6, source_agent="codex")
        assert res["decision"] == "reused_window"
        _ = tab1.queue.get_nowait()

        # Simulate F5 unload -> SSE disconnects -> lease.client_id becomes None
        await hub.unregister_client("tab-f5", tab1)
        assert hub.draft_leases[50].client_id is None

        # Simulate F5 reload reconnecting to /lecture/50 with same client_id (sessionStorage)
        tab1_reloaded = await hub.register_client("tab-f5", lecture_id=50, visible=True)
        attached = tab1_reloaded.queue.get_nowait()
        assert attached["type"] == "draft_attached"
        assert attached["lecture_id"] == 50
        assert tab1_reloaded.busy is True and tab1_reloaded.busy_reason == "mcp_draft"
        assert hub.draft_leases[50].client_id == "tab-f5"

        # Second agent MUST NOT hijack this reloaded draft tab!
        res2 = await hub.dispatch(lecture_id=51, title="第二课程", source_agent="agy")
        assert res2["decision"] == "background_only"

        # Disconnect again and reconnect with a brand-new client_id (e.g. Case B user opens draft URL)
        await hub.unregister_client("tab-f5", tab1_reloaded)
        tab_new = await hub.register_client("tab-brand-new", lecture_id=50, visible=True)
        attached2 = tab_new.queue.get_nowait()
        assert attached2["type"] == "draft_attached"
        assert hub.draft_leases[50].client_id == "tab-brand-new"

        # A tab actively running a web_task must NOT be overwritten by an mcp_draft lease on reconnect
        web_tab = await hub.register_client("tab-web", visible=True)
        await hub.update_client_state("tab-web", busy=True, busy_reason="web_task", lecture_id=51)
        web_tab_re = await hub.register_client("tab-web", lecture_id=51, visible=True)
        assert web_tab_re.busy_reason == "web_task"
        assert web_tab_re.queue.empty()

    asyncio.run(scenario())


def test_same_tab_fast_navigation_releases_old_draft_lease_without_leak(hub):
    async def scenario():
        # Setup: tab-nav owns draft 50, while draft 60 runs in background
        old_s50 = await hub.register_client("tab-nav", visible=True)
        d50 = await hub.dispatch(lecture_id=50, title="草稿 50", total_units=3, source_agent="codex")
        assert d50["decision"] == "reused_window"
        _ = old_s50.queue.get_nowait()

        d60 = await hub.dispatch(lecture_id=60, title="草稿 60", total_units=2, source_agent="agy")
        assert d60["decision"] == "background_only"
        assert hub.draft_leases[50].client_id == "tab-nav"
        assert hub.draft_leases[60].client_id is None

        # Subcase A: fast URL navigation /lecture/50 -> /lecture/60 BEFORE old SSE TCP closes
        s60 = await hub.register_client("tab-nav", lecture_id=60, visible=True)
        assert hub.draft_leases[50].client_id is None
        assert hub.draft_leases[60].client_id == "tab-nav"
        assert s60.busy is True and s60.attached_lecture_id == 60
        attached60 = s60.queue.get_nowait()
        assert attached60["type"] == "draft_attached" and attached60["lecture_id"] == 60

        # Late close of old SSE must NOT corrupt the new session or lease 60
        await hub.unregister_client("tab-nav", old_s50)
        assert hub.clients["tab-nav"] is s60
        assert hub.draft_leases[60].client_id == "tab-nav"

        # Completing draft 60 must fully free tab-nav (not left locked by leaked lease 50!)
        await hub.notify(event="lecture_completed", lecture_id=60, title="草稿 60")
        assert s60.busy is False and s60.attached_lecture_id is None
        assert 60 not in hub.draft_leases

        # Subcase B: tab-nav re-claims draft 50 via F5/visit, then fast-navigates to completed lecture 1
        s50_again = await hub.register_client("tab-nav", lecture_id=50, visible=True)
        assert hub.draft_leases[50].client_id == "tab-nav"
        assert s50_again.attached_lecture_id == 50

        s1 = await hub.register_client("tab-nav", lecture_id=1, visible=True)
        await hub.unregister_client("tab-nav", s50_again)
        assert hub.draft_leases[50].client_id is None
        assert s1.busy is False and s1.busy_reason == "none"
        assert s1.attached_lecture_id is None and s1.viewing_lecture_id == 1

        # Window is truly idle now and can be reused for a fresh dispatch 70
        d70 = await hub.dispatch(lecture_id=70, title="新课 70", total_units=2, source_agent="codex")
        assert d70["decision"] == "reused_window" and d70["client_id"] == "tab-nav"
        assert hub.draft_leases[50].client_id is None

        # Subcase C: fast F5 on SAME draft 70 BEFORE old SSE closes preserves lease 70 cleanly
        s70_reloaded = await hub.register_client("tab-nav", lecture_id=70, visible=True)
        await hub.unregister_client("tab-nav", s1)
        assert hub.draft_leases[70].client_id == "tab-nav"
        assert s70_reloaded.busy is True and s70_reloaded.attached_lecture_id == 70
        attached70 = s70_reloaded.queue.get_nowait()
        assert attached70["type"] == "draft_attached" and attached70["lecture_id"] == 70

    asyncio.run(scenario())


def test_stale_mcp_draft_heartbeat_without_lease_does_not_mark_window_busy(hub):
    async def scenario():
        tab = await hub.register_client("tab-reconnect", visible=True)
        dispatched = await hub.dispatch(lecture_id=80, title="断线期间完成的课", total_units=2, source_agent="codex")
        assert dispatched["decision"] == "reused_window"
        _ = tab.queue.get_nowait()

        # Browser SSE disconnects while MCP finishes the lecture and removes the lease
        await hub.unregister_client("tab-reconnect", tab)
        await hub.notify(event="lecture_completed", lecture_id=80, title="断线期间完成的课")
        assert 80 not in hub.draft_leases

        # Reconnected session has no live lease; even a stale mcp_draft busy report must NOT lock it busy
        reconnected = await hub.register_client("tab-reconnect", lecture_id=80, visible=True)
        assert reconnected.busy is False and reconnected.attached_lecture_id is None

        state_resp = await hub.update_client_state(
            "tab-reconnect",
            busy=True,
            busy_reason="mcp_draft",
            lecture_id=80,
            visible=True,
        )
        assert state_resp == {"ok": True, "registered": True, "active_draft": None}
        assert reconnected.busy is False
        assert reconnected.busy_reason == "none"
        assert reconnected.attached_lecture_id is None

        # Subsequent course must still reuse this idle window instead of falling back to background_only
        next_dispatch = await hub.dispatch(lecture_id=81, title="后续新课", total_units=2, source_agent="agy")
        assert next_dispatch["decision"] == "reused_window"
        assert next_dispatch["client_id"] == "tab-reconnect"

    asyncio.run(scenario())


@pytest.fixture
def draft_database(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from backend.database import db as database
    from backend.database.db import Base, configure_sqlite_engine

    md_dir = tmp_path / "markdown"
    md_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "MARKDOWN_DIR", md_dir)

    engine = create_engine(f"sqlite:///{tmp_path / 'restart.db'}", connect_args={"check_same_thread": False})
    configure_sqlite_engine(engine)
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr(database, "SessionLocal", sessions)
    try:
        yield sessions
    finally:
        engine.dispose()


def test_persisted_draft_recovers_lease_after_backend_restart_while_finalized_clears_busy(draft_database):
    from backend.services.course_publish_service import CoursePublishService

    with draft_database() as db:
        draft = CoursePublishService.create_draft(
            db,
            title="重启恢复草稿课",
            topic_request="动态规划",
            mode="custom",
            total_units=4,
            source_agent="codex",
        )
        draft_id = draft["lecture_id"]
        CoursePublishService.upsert_unit(
            db,
            draft_id,
            1,
            markdown="# 重启恢复草稿课\n\n## 第一单元\n\n状态转移。",
        )

        done_draft = CoursePublishService.create_draft(
            db,
            title="断线定稿课",
            topic_request="贪心",
            mode="custom",
            total_units=1,
            source_agent="agy",
        )
        done_id = done_draft["lecture_id"]
        CoursePublishService.upsert_unit(
            db,
            done_id,
            1,
            markdown="# 断线定稿课\n\n## 第一单元\n\n局部最优。",
        )
        CoursePublishService.finalize_lecture(db, done_id)

    async def scenario():
        # Fresh WorkspaceHub simulates empty in-memory state immediately after backend restart.
        restarted_hub = WorkspaceHub()

        # Subcase A: Tab reconnects on active persisted draft -> recovers lease & blocks hijack!
        tab_a = await restarted_hub.register_client("tab-restart-a", lecture_id=draft_id, visible=True)
        assert tab_a.busy is True and tab_a.busy_reason == "mcp_draft"
        assert tab_a.attached_lecture_id == draft_id
        attached = tab_a.queue.get_nowait()
        assert attached["type"] == "draft_attached"
        assert attached["completed_units"] == 1
        assert attached["total_units"] == 4
        assert attached["source_agent"] == "codex"

        hijack_attempt = await restarted_hub.dispatch(lecture_id=999, title="并发新课", source_agent="agy")
        assert hijack_attempt["decision"] == "background_only"

        # Subcase B: Tab on non-draft URL recovers via mcp_draft heartbeat after restart
        restarted_hub_b = WorkspaceHub()
        tab_b = await restarted_hub_b.register_client("tab-restart-b", lecture_id=None, visible=True)
        assert tab_b.busy is False
        resp_b = await restarted_hub_b.update_client_state(
            "tab-restart-b",
            busy=True,
            busy_reason="mcp_draft",
            lecture_id=draft_id,
            visible=True,
        )
        assert resp_b["active_draft"] is not None
        assert resp_b["active_draft"]["lecture_id"] == draft_id
        assert tab_b.busy is True and tab_b.attached_lecture_id == draft_id

        # Subcase C: Already finalized lecture MUST NOT restore a lease or lock window busy
        tab_done = await restarted_hub_b.register_client("tab-done", lecture_id=done_id, visible=True)
        assert tab_done.busy is False and tab_done.attached_lecture_id is None
        resp_done = await restarted_hub_b.update_client_state(
            "tab-done",
            busy=True,
            busy_reason="mcp_draft",
            lecture_id=done_id,
            visible=True,
        )
        assert resp_done["active_draft"] is None
        assert tab_done.busy is False and tab_done.busy_reason == "none"

        # Double-check DB row stayed intact
        with draft_database() as db:
            assert db.get(Lecture, draft_id).status == "draft"
            assert db.get(Lecture, done_id).status == "completed"

    asyncio.run(scenario())


@pytest.mark.parametrize(("updated_at", "mtime_age", "creation_age", "remaining"), [
    ("2025-01-01T08:59:05+09:00", 3, 100, 5),  # Sidecar timestamp takes precedence.
    ("2024-12-31T23:59:00Z", 1, 1, 0),         # Exact TTL boundary, even with fresh mtime.
    ("invalid", 50, 100, 10),                   # Legacy or damaged timestamp.
    ("2099-01-01T00:00:00Z", 60, 1, 0),         # Clock skew cannot keep a draft alive.
    (None, 65, 1, 0),                            # Old sidecar, newer database row.
    (None, None, 57, 3),                         # No sidecar, SQLite stores naive UTC.
    (None, None, 86400, 0),
])
def test_persisted_draft_activity_deadline(draft_database, monkeypatch, updated_at, mtime_age, creation_age, remaining):
    import backend.services.workspace_hub as hub_mod

    start = datetime(2025, 1, 1, tzinfo=UTC).timestamp()
    elapsed = 0
    monkeypatch.setattr(settings, "MCP_DRAFT_LEASE_SECONDS", 60)
    monkeypatch.setattr(hub_mod, "time", SimpleNamespace(
        time=lambda: start + elapsed, monotonic=lambda: 1000 + elapsed,
    ))
    with draft_database() as db:
        db.add(Lecture(id=1, status="draft", created_at=datetime.fromtimestamp(start - creation_age, UTC)))
        db.commit()
    if mtime_age is not None:
        path = settings.MARKDOWN_DIR / "1.draft.json"
        path.write_text(json.dumps({"updated_at": updated_at}), encoding="utf-8")
        os.utime(path, (start - mtime_age, start - mtime_age))

    async def scenario():
        nonlocal elapsed
        hub = WorkspaceHub()
        tab = await hub.register_client("tab")

        async def heartbeat():
            return await hub.update_client_state("tab", busy=True, busy_reason="mcp_draft", lecture_id=1)

        state = await heartbeat()
        assert (state["active_draft"] is not None) == bool(remaining)
        assert tab.busy == bool(remaining)
        if remaining:
            assert hub.draft_leases[1].expires_at == 1000 + remaining
            elapsed = remaining - 1
            # F5 and repeated heartbeats must preserve the original deadline.
            tab = await hub.register_client("tab", lecture_id=1)
            assert tab.queue.get_nowait()["type"] == "draft_attached"
            await heartbeat()
            assert hub.draft_leases[1].expires_at == 1000 + remaining
            elapsed = remaining

        assert (await heartbeat())["active_draft"] is None
        reloaded = await hub.register_client("tab", lecture_id=1)
        assert reloaded.queue.empty() and not reloaded.busy
        assert (await hub.dispatch(lecture_id=2, title="下一课"))["client_id"] == "tab"

    asyncio.run(scenario())


def test_auto_open_respects_dispatch_deadline_and_mcp_updates_renew_it(hub, monkeypatch):
    import backend.services.workspace_hub as hub_mod

    now = 1000
    monkeypatch.setattr(settings, "MCP_DRAFT_LEASE_SECONDS", 10)
    monkeypatch.setattr(hub_mod, "time", SimpleNamespace(monotonic=lambda: now))

    async def scenario():
        nonlocal now
        await hub.dispatch(lecture_id=1, title="活跃草稿")
        await hub.dispatch(lecture_id=2, title="废弃草稿")
        now += 8
        tab = await hub.register_client("first", lecture_id=1)
        assert tab.busy and hub.draft_leases[1].expires_at == 1010
        await hub.notify(event="lecture_updated", lecture_id=1, completed_units=1)
        assert hub.draft_leases[1].expires_at == 1018
        now += 2
        late = await hub.register_client("second", lecture_id=2)
        assert late.queue.empty() and not late.busy
        assert 2 not in hub.draft_leases

    asyncio.run(scenario())


def test_delayed_release_only_releases_the_requested_draft(hub):
    async def scenario():
        tab = await hub.register_client("tab")
        await hub.dispatch(lecture_id=2, title="新分配的课")
        stale = await hub.update_client_state(
            "tab", busy=False, lecture_id=1, release_draft=True, release_lecture_id=1,
        )
        assert stale["active_draft"]["lecture_id"] == tab.viewing_lecture_id == 2
        assert tab.busy and hub.draft_leases[2].client_id == "tab"
        released = await hub.update_client_state(
            "tab", busy=False, lecture_id=2, release_draft=True, release_lecture_id=2,
        )
        assert released["active_draft"] is None and not tab.busy
        assert hub.draft_leases[2].client_id is None

    asyncio.run(scenario())
