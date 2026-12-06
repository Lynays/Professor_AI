"""In-memory workspace presence registry and atomic three-state window dispatch hub."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
import json
import secrets
import time
from typing import Any, Callable, Literal

from backend.config import settings

CLIENT_STALE_SECONDS = 60.0
PENDING_AUTO_OPEN_SECONDS = 60.0
QUEUE_MAXSIZE = 64

BusyReason = Literal["none", "web_task", "mcp_draft"]
DispatchMode = Literal["draft", "published"]
WorkspaceEventName = Literal[
    "lecture_updated",
    "lecture_completed",
    "lecture_failed",
    "library_updated",
    "practice_ready",
    "practice_graded",
]


@dataclass
class ClientSession:
    client_id: str
    queue: asyncio.Queue[dict[str, Any]]
    busy: bool = False
    busy_reason: BusyReason = "none"
    attached_lecture_id: int | None = None
    viewing_lecture_id: int | None = None
    visible: bool = True
    last_seen: float = field(default_factory=time.monotonic)
    session_token: str = field(default_factory=lambda: secrets.token_urlsafe(24))


@dataclass
class DraftLease:
    lecture_id: int
    client_id: str | None
    title: str
    completed_units: int = 0
    total_units: int | None = None
    label: str = "正在准备编写课程…"
    source_agent: str = "mcp"
    expires_at: float = 0.0

    def to_payload(self) -> dict[str, Any]:
        return {
            "lecture_id": self.lecture_id,
            "title": self.title,
            "completed_units": self.completed_units,
            "total_units": self.total_units,
            "label": self.label,
            "source_agent": self.source_agent,
        }


@dataclass
class PendingDraft:
    lecture_id: int
    title: str
    total_units: int | None
    source_agent: str
    mode: DispatchMode
    expires_at: float


def _enqueue(session: ClientSession, event: dict[str, Any]) -> None:
    """Push event into bounded queue, evicting oldest event if a slow client lags behind."""
    if session.queue.full():
        try:
            session.queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
    try:
        session.queue.put_nowait(event)
    except asyncio.QueueFull:
        pass


def _utc_timestamp(value: datetime | str | None) -> float | None:
    try:
        if isinstance(value, str):
            value = datetime.fromisoformat(value)
        if not isinstance(value, datetime):
            return None
        # SQLite drops the offset from the UTC creation time written by Lecture.
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def _load_persisted_draft(lecture_id: int) -> dict[str, Any] | None:
    """Recover active MCP draft metadata from SQLite and sidecar JSON after backend restart."""
    from backend.database import db as database
    from backend.database.models import Lecture

    try:
        with database.SessionLocal() as db:
            lecture = db.get(Lecture, lecture_id)
            if lecture is None or lecture.deleted_at is not None or lecture.status != "draft":
                return None
            title = (lecture.title or "未命名课程").strip() or "未命名课程"
            created_at = _utc_timestamp(lecture.created_at)
            source_agent = (getattr(lecture, "source_agent", None) or "mcp").strip() or "mcp"
    except Exception:
        return None

    completed_units = 0
    total_units: int | None = None
    draft_path = settings.MARKDOWN_DIR / f"{lecture_id}.draft.json"
    updated_at = modified_at = None
    try:
        modified_at = draft_path.stat().st_mtime
        meta = json.loads(draft_path.read_text(encoding="utf-8"))
        if isinstance(meta, dict):
            updated_at = _utc_timestamp(meta.get("updated_at"))
            raw_units = meta.get("units")
            if isinstance(raw_units, dict):
                completed_units = len(raw_units)
            raw_total = meta.get("total_units")
            if isinstance(raw_total, int) and raw_total > 0:
                total_units = raw_total
            raw_agent = meta.get("source_agent")
            if isinstance(raw_agent, str) and raw_agent.strip():
                source_agent = raw_agent.strip()
    except (OSError, ValueError):
        pass

    now = time.time()
    last_active = next(
        (stamp for stamp in (updated_at, modified_at, created_at) if stamp is not None and stamp <= now),
        None,
    )
    if last_active is None:
        return None
    remaining_seconds = settings.MCP_DRAFT_LEASE_SECONDS - (now - last_active)
    if remaining_seconds <= 0:
        return None

    return {
        "remaining_seconds": remaining_seconds,
        "title": title,
        "completed_units": completed_units,
        "total_units": total_units,
        "source_agent": source_agent,
        "label": (
            f"已恢复草稿连接（第 {completed_units} 单元）"
            if completed_units > 0
            else "已恢复草稿连接…"
        ),
    }


class WorkspaceHub:
    """Coordinates live browser windows and external MCP authoring sessions."""

    def __init__(
        self,
        *,
        draft_loader: Callable[[int], dict[str, Any] | None] | None = None,
    ) -> None:
        self._lock = asyncio.Lock()
        self._draft_loader = _load_persisted_draft if draft_loader is None else draft_loader
        self.clients: dict[str, ClientSession] = {}
        self.draft_leases: dict[int, DraftLease] = {}
        self.pending_auto_open: dict[int, PendingDraft] = {}

    def _restore_persisted_draft_lease_locked(
        self,
        lecture_id: int,
        client_id: str,
        now: float,
    ) -> DraftLease | None:
        meta = self._draft_loader(lecture_id)
        if not meta:
            return None
        lease = DraftLease(
            lecture_id=lecture_id,
            client_id=client_id,
            title=str(meta.get("title") or "未命名课程"),
            completed_units=int(meta.get("completed_units") or 0),
            total_units=meta.get("total_units"),
            label=str(meta.get("label") or "已恢复草稿连接…"),
            source_agent=str(meta.get("source_agent") or "mcp"),
            expires_at=now + meta["remaining_seconds"],
        )
        self.draft_leases[lecture_id] = lease
        return lease

    def reset(self) -> None:
        """Reset all in-memory state (used by automated tests)."""
        self._lock = asyncio.Lock()
        self.clients.clear()
        self.draft_leases.clear()
        self.pending_auto_open.clear()

    def _prune_expired_locked(self, now: float) -> None:
        expired_pending = [lid for lid, item in self.pending_auto_open.items() if item.expires_at <= now]
        for lid in expired_pending:
            self.pending_auto_open.pop(lid, None)

        expired_leases = [lid for lid, lease in self.draft_leases.items() if lease.expires_at <= now]
        for lid in expired_leases:
            lease = self.draft_leases.pop(lid, None)
            if lease and lease.client_id:
                client = self.clients.get(lease.client_id)
                if client and client.attached_lecture_id == lid:
                    client.attached_lecture_id = None
                    if client.busy_reason == "mcp_draft":
                        client.busy = False
                        client.busy_reason = "none"

    def _live_clients_locked(self, now: float) -> list[ClientSession]:
        return [c for c in self.clients.values() if now - c.last_seen < CLIENT_STALE_SECONDS]

    def _url_for(self, lecture_id: int) -> str:
        return f"{settings.FRONTEND_BASE_URL.rstrip('/')}/lecture/{lecture_id}"

    async def register_client(
        self,
        client_id: str,
        *,
        lecture_id: int | None = None,
        visible: bool = True,
    ) -> ClientSession:
        now = time.monotonic()
        async with self._lock:
            self._prune_expired_locked(now)
            previous = self.clients.get(client_id)
            if previous is not None:
                if (
                    previous.attached_lecture_id is not None
                    and previous.attached_lecture_id != lecture_id
                ):
                    old_lease = self.draft_leases.get(previous.attached_lecture_id)
                    if old_lease and old_lease.client_id == client_id:
                        old_lease.client_id = None
                _enqueue(previous, {"type": "session_superseded"})

            inherit_web_task = bool(previous and previous.busy and previous.busy_reason == "web_task")
            session = ClientSession(
                client_id=client_id,
                queue=asyncio.Queue(maxsize=QUEUE_MAXSIZE),
                busy=inherit_web_task,
                busy_reason="web_task" if inherit_web_task else "none",
                attached_lecture_id=None,
                viewing_lecture_id=lecture_id,
                visible=visible,
                last_seen=now,
            )
            self.clients[client_id] = session

            if lecture_id is not None:
                pending = self.pending_auto_open.pop(lecture_id, None)
                if pending and (pending.mode == "published" or inherit_web_task):
                    _enqueue(session, {"type": "library_updated", "lecture_id": lecture_id})
                elif not inherit_web_task:
                    lease = self.draft_leases.get(lecture_id)
                    if lease is None:
                        lease = self._restore_persisted_draft_lease_locked(lecture_id, client_id, now)
                    if lease is not None and lease.client_id in (None, client_id):
                        # Opening a browser window claims the remaining lease without renewing it.
                        lease.client_id = client_id
                        session.busy = True
                        session.busy_reason = "mcp_draft"
                        session.attached_lecture_id = lecture_id
                        _enqueue(session, {"type": "draft_attached", "status": "draft", **lease.to_payload()})
            return session

    async def unregister_client(self, client_id: str, session: ClientSession) -> None:
        async with self._lock:
            if self.clients.get(client_id) is not session:
                return
            self.clients.pop(client_id, None)
            if session.attached_lecture_id is not None:
                lease = self.draft_leases.get(session.attached_lecture_id)
                if lease and lease.client_id == client_id:
                    lease.client_id = None

    async def touch_client(self, client_id: str) -> None:
        now = time.monotonic()
        async with self._lock:
            session = self.clients.get(client_id)
            if session is not None:
                session.last_seen = now

    def _client_state_result_locked(self, session: ClientSession) -> dict[str, Any]:
        attached = session.attached_lecture_id
        lease = self.draft_leases.get(attached) if attached is not None else None
        return {"ok": True, "registered": True, "active_draft": lease.to_payload() if lease else None}

    async def update_client_state(
        self,
        client_id: str,
        *,
        busy: bool,
        busy_reason: BusyReason = "none",
        lecture_id: int | None = None,
        visible: bool | None = None,
        release_draft: bool = False,
        release_lecture_id: int | None = None,
        session_token: str | None = None,
        require_token: bool = False,
    ) -> dict[str, Any]:
        now = time.monotonic()
        async with self._lock:
            self._prune_expired_locked(now)
            session = self.clients.get(client_id)
            if require_token:
                if (
                    session is None
                    or not session_token
                    or not secrets.compare_digest(session_token, session.session_token)
                ):
                    return {
                        "ok": False,
                        "registered": False,
                        "unauthorized": True,
                        "active_draft": None,
                    }
            if session is None:
                return {"ok": False, "registered": False, "active_draft": None}
            session.last_seen = now
            attached = session.attached_lecture_id
            if release_draft and attached is not None and release_lecture_id not in (None, attached):
                # A delayed release for the previous assignment must leave the newer assignment intact.
                return self._client_state_result_locked(session)
            session.viewing_lecture_id = lecture_id
            if visible is not None:
                session.visible = visible

            web_busy = busy and busy_reason == "web_task"
            if release_draft or web_busy:
                if attached is not None:
                    lease = self.draft_leases.get(attached)
                    if lease and lease.client_id == client_id:
                        lease.client_id = None
                    session.attached_lecture_id = None
                if web_busy:
                    session.busy = True
                    session.busy_reason = "web_task"
                elif session.busy_reason == "mcp_draft":
                    session.busy = False
                    session.busy_reason = "none"
            elif busy and busy_reason == "mcp_draft":
                # Only honor mcp_draft busy reports when this session owns a live or persisted draft lease.
                has_live_lease = (
                    session.attached_lecture_id is not None
                    and session.attached_lecture_id in self.draft_leases
                    and self.draft_leases[session.attached_lecture_id].client_id == client_id
                )
                if not has_live_lease and lecture_id is not None and lecture_id not in self.draft_leases:
                    lease = self._restore_persisted_draft_lease_locked(lecture_id, client_id, now)
                    if lease is not None:
                        session.attached_lecture_id = lecture_id
                        has_live_lease = True
                if has_live_lease:
                    session.busy = True
                    session.busy_reason = "mcp_draft"
                else:
                    session.busy = False
                    session.busy_reason = "none"
                    session.attached_lecture_id = None
            else:
                # Preserve an active server-assigned MCP draft lease until explicitly released or finished.
                has_live_lease = (
                    session.busy_reason == "mcp_draft"
                    and session.attached_lecture_id is not None
                    and session.attached_lecture_id in self.draft_leases
                    and self.draft_leases[session.attached_lecture_id].client_id == client_id
                )
                if not has_live_lease:
                    session.busy = False
                    session.busy_reason = "none"
                    session.attached_lecture_id = None

            return self._client_state_result_locked(session)

    async def dispatch(
        self,
        *,
        lecture_id: int,
        title: str,
        total_units: int | None = None,
        source_agent: str = "mcp",
        mode: DispatchMode = "draft",
        url: str | None = None,
    ) -> dict[str, Any]:
        now = time.monotonic()
        target_url = url or self._url_for(lecture_id)
        agent_name = (source_agent or "mcp").strip() or "mcp"
        async with self._lock:
            self._prune_expired_locked(now)
            live_clients = self._live_clients_locked(now)
            leased_client_ids = {
                lease.client_id
                for lease in self.draft_leases.values()
                if lease.client_id is not None
            }
            idle_clients = [
                client
                for client in live_clients
                if not client.busy and client.client_id not in leased_client_ids
            ]

            if idle_clients:
                # Prefer foreground visible tab, then most recently active tab.
                idle_clients.sort(key=lambda c: (c.visible, c.last_seen), reverse=True)
                chosen = idle_clients[0]
                label = "正在准备编写课程…" if mode == "draft" else "课程已发布"
                if mode == "draft":
                    chosen.busy = True
                    chosen.busy_reason = "mcp_draft"
                    chosen.attached_lecture_id = lecture_id
                    chosen.viewing_lecture_id = lecture_id
                    self.draft_leases[lecture_id] = DraftLease(
                        lecture_id=lecture_id,
                        client_id=chosen.client_id,
                        title=title,
                        completed_units=0,
                        total_units=total_units,
                        label=label,
                        source_agent=agent_name,
                        expires_at=now + settings.MCP_DRAFT_LEASE_SECONDS,
                    )
                else:
                    chosen.viewing_lecture_id = lecture_id

                _enqueue(chosen, {
                    "type": "open_lecture",
                    "lecture_id": lecture_id,
                    "title": title,
                    "status": "draft" if mode == "draft" else "completed",
                    "completed_units": 0,
                    "total_units": total_units,
                    "label": label,
                    "source_agent": agent_name,
                    "url": target_url,
                })
                for other in live_clients:
                    if other.client_id != chosen.client_id:
                        _enqueue(other, {"type": "library_updated", "lecture_id": lecture_id})
                return {
                    "decision": "reused_window",
                    "client_id": chosen.client_id,
                    "url": target_url,
                }

            if live_clients:
                if mode == "draft":
                    self.draft_leases[lecture_id] = DraftLease(
                        lecture_id=lecture_id,
                        client_id=None,
                        title=title,
                        completed_units=0,
                        total_units=total_units,
                        label="后台编写中…",
                        source_agent=agent_name,
                        expires_at=now + settings.MCP_DRAFT_LEASE_SECONDS,
                    )
                for client in live_clients:
                    _enqueue(client, {"type": "library_updated", "lecture_id": lecture_id})
                return {
                    "decision": "background_only",
                    "busy_clients": len(live_clients),
                    "url": target_url,
                }

            # Case C: zero live browser windows connected.
            self.pending_auto_open[lecture_id] = PendingDraft(
                lecture_id=lecture_id,
                title=title,
                total_units=total_units,
                source_agent=agent_name,
                mode=mode,
                expires_at=now + PENDING_AUTO_OPEN_SECONDS,
            )
            if mode == "draft":
                self.draft_leases[lecture_id] = DraftLease(
                    lecture_id=lecture_id,
                    client_id=None,
                    title=title,
                    completed_units=0,
                    total_units=total_units,
                    label="正在等待课堂窗口连接…",
                    source_agent=agent_name,
                    expires_at=now + settings.MCP_DRAFT_LEASE_SECONDS,
                )
            return {
                "decision": "open_new_window",
                "url": target_url,
            }

    async def notify(
        self,
        *,
        event: WorkspaceEventName,
        lecture_id: int,
        title: str | None = None,
        completed_units: int | None = None,
        total_units: int | None = None,
        label: str | None = None,
        error: str | None = None,
        practice_id: int | None = None,
    ) -> dict[str, Any]:
        now = time.monotonic()
        notified = 0
        async with self._lock:
            self._prune_expired_locked(now)
            live_clients = self._live_clients_locked(now)

            if event == "lecture_updated":
                lease = self.draft_leases.get(lecture_id)
                if lease is not None:
                    lease.expires_at = now + settings.MCP_DRAFT_LEASE_SECONDS
                    if title:
                        lease.title = title
                    if completed_units is not None:
                        lease.completed_units = completed_units
                    if total_units is not None:
                        lease.total_units = total_units
                    if label:
                        lease.label = label
                payload = {
                    "type": "lecture_updated",
                    "lecture_id": lecture_id,
                    "title": title or (lease.title if lease else ""),
                    "completed_units": completed_units if completed_units is not None else (lease.completed_units if lease else 0),
                    "total_units": total_units if total_units is not None else (lease.total_units if lease else None),
                    "label": label or (lease.label if lease else "讲义已更新"),
                }
                for client in live_clients:
                    if client.attached_lecture_id == lecture_id or client.viewing_lecture_id == lecture_id:
                        _enqueue(client, payload)
                        notified += 1
                    if completed_units == 1:
                        _enqueue(client, {"type": "library_updated", "lecture_id": lecture_id})
                return {"ok": True, "notified_clients": notified}

            if event in ("lecture_completed", "lecture_failed"):
                lease = self.draft_leases.pop(lecture_id, None)
                self.pending_auto_open.pop(lecture_id, None)
                payload: dict[str, Any] = {
                    "type": event,
                    "lecture_id": lecture_id,
                    "title": title or (lease.title if lease else ""),
                }
                if error:
                    payload["error"] = error
                for client in live_clients:
                    was_attached = client.attached_lecture_id == lecture_id
                    if was_attached:
                        client.attached_lecture_id = None
                        if client.busy_reason == "mcp_draft":
                            client.busy = False
                            client.busy_reason = "none"
                    if was_attached or client.viewing_lecture_id == lecture_id:
                        _enqueue(client, payload)
                        notified += 1
                    _enqueue(client, {"type": "library_updated", "lecture_id": lecture_id})
                return {"ok": True, "notified_clients": notified}

            if event in ("practice_ready", "practice_graded"):
                payload = {
                    "type": event,
                    "lecture_id": lecture_id,
                    "practice_id": practice_id,
                    "title": title or "",
                }
                for client in live_clients:
                    _enqueue(client, payload)
                    notified += 1
                return {"ok": True, "notified_clients": notified}

            # library_updated
            for client in live_clients:
                _enqueue(client, {"type": "library_updated", "lecture_id": lecture_id})
                notified += 1
            return {"ok": True, "notified_clients": notified}

    async def status(self) -> dict[str, Any]:
        now = time.monotonic()
        async with self._lock:
            self._prune_expired_locked(now)
            live_clients = self._live_clients_locked(now)
            return {
                "clients": [
                    {
                        "client_id": c.client_id,
                        "busy": c.busy,
                        "busy_reason": c.busy_reason,
                        "attached_lecture_id": c.attached_lecture_id,
                        "viewing_lecture_id": c.viewing_lecture_id,
                        "visible": c.visible,
                        "idle_seconds": round(max(0.0, now - c.last_seen), 2),
                    }
                    for c in live_clients
                ],
                "draft_leases": [
                    {
                        **lease.to_payload(),
                        "client_id": lease.client_id,
                        "remaining_seconds": round(max(0.0, lease.expires_at - now), 2),
                    }
                    for lease in self.draft_leases.values()
                ],
                "pending_auto_open": [
                    {
                        "lecture_id": item.lecture_id,
                        "title": item.title,
                        "mode": item.mode,
                        "source_agent": item.source_agent,
                        "remaining_seconds": round(max(0.0, item.expires_at - now), 2),
                    }
                    for item in self.pending_auto_open.values()
                ],
            }


workspace_hub = WorkspaceHub()
