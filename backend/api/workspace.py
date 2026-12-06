"""Workspace SSE presence and loopback dispatch/notify endpoints."""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.services.workspace_hub import (
    BusyReason,
    DispatchMode,
    WorkspaceEventName,
    workspace_hub,
)

router = APIRouter(prefix="/workspace", tags=["Workspace"])

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "testclient"})


def require_loopback(request: Request) -> None:
    host = request.client.host if request.client else ""
    if host not in _LOOPBACK_HOSTS:
        raise HTTPException(403, "工作区调度接口仅限本机回环访问")


class ClientStateRequest(BaseModel):
    busy: bool = False
    busy_reason: BusyReason = "none"
    lecture_id: int | None = Field(default=None, gt=0)
    visible: bool | None = None
    release_draft: bool = False
    release_lecture_id: int | None = Field(default=None, gt=0)


class DispatchRequest(BaseModel):
    lecture_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=255)
    total_units: int | None = Field(default=None, gt=0)
    source_agent: str = Field(default="mcp", max_length=64)
    mode: DispatchMode = "draft"
    url: str | None = None


class NotifyRequest(BaseModel):
    event: WorkspaceEventName
    lecture_id: int = Field(gt=0)
    title: str | None = Field(default=None, max_length=255)
    completed_units: int | None = Field(default=None, ge=0)
    total_units: int | None = Field(default=None, gt=0)
    label: str | None = Field(default=None, max_length=255)
    error: str | None = Field(default=None, max_length=2000)
    practice_id: int | None = Field(default=None, gt=0)


@router.get("/events")
async def workspace_events(
    request: Request,
    client_id: str = Query(..., min_length=1, max_length=128),
    lecture_id: int | None = Query(default=None, gt=0),
    visible: bool = Query(default=True),
):
    session = await workspace_hub.register_client(
        client_id,
        lecture_id=lecture_id,
        visible=visible,
    )

    async def stream():
        try:
            ready_payload = {
                "type": "session_ready",
                "client_id": client_id,
                "session_token": session.session_token,
            }
            yield f": connected\n\ndata: {json.dumps(ready_payload, ensure_ascii=False)}\n\n"
            while not await request.is_disconnected():
                try:
                    payload = await asyncio.wait_for(session.queue.get(), timeout=15.0)
                    if payload.get("type") == "session_superseded":
                        yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                        break
                    await workspace_hub.touch_client(client_id)
                    yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                except TimeoutError:
                    await workspace_hub.touch_client(client_id)
                    yield ": heartbeat\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            await workspace_hub.unregister_client(client_id, session)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/clients/{client_id}/state")
async def update_client_state(client_id: str, req: ClientStateRequest, request: Request):
    result = await workspace_hub.update_client_state(
        client_id,
        busy=req.busy,
        busy_reason=req.busy_reason,
        lecture_id=req.lecture_id,
        visible=req.visible,
        release_draft=req.release_draft,
        release_lecture_id=req.release_lecture_id,
        session_token=request.headers.get("x-workspace-token") or "",
        require_token=True,
    )
    if result.get("unauthorized"):
        raise HTTPException(403, "工作区会话令牌无效或缺失")
    return result


@router.post("/dispatch", dependencies=[Depends(require_loopback)])
async def dispatch_lecture(req: DispatchRequest):
    return await workspace_hub.dispatch(
        lecture_id=req.lecture_id,
        title=req.title,
        total_units=req.total_units,
        source_agent=req.source_agent,
        mode=req.mode,
        url=req.url,
    )


@router.post("/notify", dependencies=[Depends(require_loopback)])
async def notify_workspace(req: NotifyRequest):
    return await workspace_hub.notify(
        event=req.event,
        lecture_id=req.lecture_id,
        title=req.title,
        completed_units=req.completed_units,
        total_units=req.total_units,
        label=req.label,
        error=req.error,
        practice_id=req.practice_id,
    )


@router.get("/status", dependencies=[Depends(require_loopback)])
async def workspace_status():
    return await workspace_hub.status()
