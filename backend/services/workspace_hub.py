"""In-memory workspace presence registry and atomic three-state window dispatch hub."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import time
from typing import Any, Literal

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


class WorkspaceHub:
    """Coordinates live browser windows and external MCP authoring sessions."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self.clients: dict[str, ClientSession] = {}
        self.draft_leases: dict[int, DraftLease] = {}
        self.pending_auto_open: dict[int, PendingDraft] = {}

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
            if (
                previous is not None
                and previous.attached_lecture_id is not None
                and previous.attached_lecture_id != lecture_id
            ):
                old_lease = self.draft_leases.get(previous.attached_lecture_id)
                if old_lease and old_lease.client_id == client_id:
                    old_lease.client_id = None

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

            if lecture_id is not None and lecture_id in self.pending_auto_open:
                pending = self.pending_auto_open.pop(lecture_id)
                if pending.mode == "draft" and session.busy_reason != "web_task":
                    lease = self.draft_leases.get(lecture_id)
                    if lease is None:
                        lease = DraftLease(
                            lecture_id=lecture_id,
                            client_id=client_id,
                            title=pending.title,
                            total_units=pending.total_units,
                            source_agent=pending.source_agent,
                            expires_at=now + settings.MCP_DRAFT_LEASE_SECONDS,
                        )
                        self.draft_leases[lecture_id] = lease
                    else:
                        lease.client_id = client_id
                        lease.expires_at = now + settings.MCP_DRAFT_LEASE_SECONDS
                    session.busy = True
                    session.busy_reason = "mcp_draft"
                    session.attached_lecture_id = lecture_id
                    session.viewing_lecture_id = lecture_id
                    _enqueue(session, {"type": "draft_attached", "status": "draft", **lease.to_payload()})
                else:
                    _enqueue(session, {"type": "library_updated", "lecture_id": lecture_id})
            elif lecture_id is not None and lecture_id in self.draft_leases:
                lease = self.draft_leases[lecture_id]
                if lease.client_id in (None, client_id) and session.busy_reason != "web_task":
                    lease.client_id = client_id
                    lease.expires_at = now + settings.MCP_DRAFT_LEASE_SECONDS
                    session.busy = True
                    session.busy_reason = "mcp_draft"
                    session.attached_lecture_id = lecture_id
                    session.viewing_lecture_id = lecture_id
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

    async def update_client_state(
        self,
        client_id: str,
        *,
        busy: bool,
        busy_reason: BusyReason = "none",
        lecture_id: int | None = None,
        visible: bool | None = None,
        release_draft: bool = False,
    ) -> dict[str, Any]:
        now = time.monotonic()
        async with self._lock:
            self._prune_expired_locked(now)
            session = self.clients.get(client_id)
            if session is None:
                return {"ok": False, "registered": False, "active_draft": None}
            session.last_seen = now
            session.viewing_lecture_id = lecture_id
            if visible is not None:
                session.visible = visible

            if release_draft:
                if session.attached_lecture_id is not None:
                    lease = self.draft_leases.get(session.attached_lecture_id)
                    if lease and lease.client_id == client_id:
                        lease.client_id = None
                    session.attached_lecture_id = None
                if session.busy_reason == "mcp_draft":
                    session.busy = False
                    session.busy_reason = "none"
            elif busy and busy_reason == "web_task":
                if session.attached_lecture_id is not None:
                    lease = self.draft_leases.get(session.attached_lecture_id)
                    if lease and lease.client_id == client_id:
                        lease.client_id = None
                    session.attached_lecture_id = None
                session.busy = True
                session.busy_reason = "web_task"
            elif busy and busy_reason == "mcp_draft":
                # Only honor mcp_draft busy reports when this session actually owns a live draft lease.
                has_live_lease = (
                    session.attached_lecture_id is not None
                    and session.attached_lecture_id in self.draft_leases
                    and self.draft_leases[session.attached_lecture_id].client_id == client_id
                )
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

            active_draft = None
            if session.attached_lecture_id is not None and session.attached_lecture_id in self.draft_leases:
                active_draft = self.draft_leases[session.attached_lecture_id].to_payload()
            return {"ok": True, "registered": True, "active_draft": active_draft}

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
