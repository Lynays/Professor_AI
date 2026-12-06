"""Health probing, detached auto-launching, and workspace dispatch/notify client."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
from typing import Any
from urllib.parse import urlparse
import webbrowser

import httpx

from backend.config import BASE_DIR, settings

logger = logging.getLogger(__name__)
REPO_ROOT = BASE_DIR.parent


@contextmanager
def _exclusive_file_lock(lock_path: Path, timeout: float = 20.0):
    """Cross-platform exclusive advisory lock preventing duplicate daemon launches."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+b")
    acquired = False
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Timed out acquiring launch lock: {lock_path}")
                time.sleep(0.1)
        yield
    finally:
        if acquired:
            try:
                if os.name == "nt":
                    import msvcrt

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        handle.close()


def _host_port(url: str, default_host: str, default_port: int) -> tuple[str, int]:
    parsed = urlparse(url)
    host = parsed.hostname or default_host
    port = parsed.port or default_port
    return host, port


def probe_backend(base_url: str | None = None) -> bool:
    url = (base_url or settings.BACKEND_BASE_URL).rstrip("/")
    try:
        resp = httpx.get(f"{url}/", timeout=1.0)
        return resp.status_code == 200 and resp.json().get("status") == "running"
    except Exception:
        return False


def probe_frontend(base_url: str | None = None) -> bool:
    url = (base_url or settings.FRONTEND_BASE_URL).rstrip("/")
    try:
        resp = httpx.get(f"{url}/", timeout=1.0)
        return resp.status_code == 200
    except Exception:
        return False


def _spawn_detached(cmd: list[str], cwd: Path, log_path: Path) -> None:
    """Spawn a completely detached process whose stdio never touches MCP's stdout/stdin."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    kwargs: dict[str, Any] = {
        "cwd": str(cwd),
        "stdin": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        # DETACHED_PROCESS and CREATE_NO_WINDOW are mutually exclusive in Win32 CreateProcess;
        # combining them breaks cmd.exe batch wrappers such as npm.cmd and drops redirected logs.
        creationflags = (
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
        kwargs["creationflags"] = creationflags
    else:
        kwargs["start_new_session"] = True

    with log_path.open("ab") as log_file:
        kwargs["stdout"] = log_file
        kwargs["stderr"] = log_file
        subprocess.Popen(cmd, **kwargs)


def ensure_backend_running() -> tuple[bool, str | None]:
    if probe_backend():
        return True, None
    if not settings.MCP_AUTO_LAUNCH:
        return False, "后端服务未启动且 MCP_AUTO_LAUNCH=false，已切换为纯本地落盘模式。"

    lock_path = settings.LOG_DIR / ".backend-launch.lock"
    log_path = settings.LOG_DIR / "backend-autostart.log"
    timeout = max(1, int(settings.MCP_BACKEND_START_TIMEOUT_SECONDS))
    try:
        with _exclusive_file_lock(lock_path, timeout=timeout + 5):
            if probe_backend():
                return True, None
            host, port = _host_port(settings.BACKEND_BASE_URL, "127.0.0.1", 8001)
            cmd = [
                sys.executable,
                "-m",
                "uvicorn",
                "backend.app:app",
                "--host",
                host,
                "--port",
                str(port),
                "--workers",
                "1",
            ]
            logger.info("Auto-launching backend server on %s:%s", host, port)
            _spawn_detached(cmd, REPO_ROOT, log_path)
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if probe_backend():
                    return True, None
                time.sleep(0.3)
            return False, f"后端在 {timeout} 秒内未就绪，请检查日志 {log_path}。"
    except Exception as exc:
        logger.warning("Failed to auto-launch backend: %s", exc)
        return False, f"自动拉起后端失败（{exc}），已降级为本地落盘模式。"


def ensure_frontend_running() -> tuple[bool, str | None]:
    if probe_frontend():
        return True, None
    if not settings.MCP_AUTO_LAUNCH:
        return False, "前端服务未启动且 MCP_AUTO_LAUNCH=false。"

    frontend_dir = REPO_ROOT / "frontend"
    if not (frontend_dir / "node_modules").is_dir():
        return (
            False,
            "未检测到 frontend/node_modules，请先在 frontend 目录执行一次 npm ci 后再自动打开网页；课程已正常保存。",
        )

    lock_path = settings.LOG_DIR / ".frontend-launch.lock"
    log_path = settings.LOG_DIR / "frontend-autostart.log"
    timeout = max(1, int(settings.MCP_FRONTEND_START_TIMEOUT_SECONDS))
    try:
        with _exclusive_file_lock(lock_path, timeout=timeout + 5):
            if probe_frontend():
                return True, None
            host, port = _host_port(settings.FRONTEND_BASE_URL, "127.0.0.1", 5173)
            if os.name == "nt":
                npm_bin = shutil.which("npm.cmd") or shutil.which("npm") or "npm.cmd"
            else:
                npm_bin = shutil.which("npm") or "npm"
            cmd = [npm_bin, "run", "dev", "--", "--host", host, "--port", str(port), "--strictPort"]
            logger.info("Auto-launching frontend dev server on %s:%s", host, port)
            _spawn_detached(cmd, frontend_dir, log_path)
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if probe_frontend():
                    return True, None
                time.sleep(0.3)
            return False, f"前端在 {timeout} 秒内未就绪，请检查日志 {log_path}。"
    except Exception as exc:
        logger.warning("Failed to auto-launch frontend: %s", exc)
        return False, f"自动拉起前端失败（{exc}），请手动打开网页查看。"


def open_browser_nonblocking(url: str) -> bool:
    """Silently open URL in the user's default browser on a background daemon thread."""
    def _open():
        try:
            opened = webbrowser.open(url, new=2)
            if not opened and os.name == "nt" and hasattr(os, "startfile"):
                os.startfile(url)  # type: ignore[attr-defined]
        except Exception as exc:
            if os.name == "nt" and hasattr(os, "startfile"):
                try:
                    os.startfile(url)  # type: ignore[attr-defined]
                    return
                except Exception:
                    pass
            logger.warning("Failed to open browser for %s: %s", url, exc)

    thread = threading.Thread(target=_open, name="mcp-open-browser", daemon=True)
    thread.start()
    return True


async def ensure_services_and_dispatch(
    *,
    lecture_id: int,
    title: str,
    total_units: int | None = None,
    source_agent: str = "mcp",
    mode: str = "draft",
    in_process_hub=None,
) -> dict[str, Any]:
    """Ensure local services are running (when local) and perform atomic three-state window dispatch."""
    url = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/lecture/{lecture_id}"
    if in_process_hub is not None:
        result = await in_process_hub.dispatch(
            lecture_id=lecture_id,
            title=title,
            total_units=total_units,
            source_agent=source_agent,
            mode=mode,
            url=url,
        )
        return {
            "dispatch_status": result["decision"],
            "decision": result["decision"],
            "client_id": result.get("client_id"),
            "busy_clients": result.get("busy_clients"),
            "url": result.get("url", url),
            "backend_ready": True,
            "frontend_ready": True,
            "browser_opened": False,
            "notes": [],
        }

    notes: list[str] = []
    backend_ok, backend_note = await asyncio.to_thread(ensure_backend_running)
    if backend_note:
        notes.append(backend_note)
    frontend_ok, frontend_note = await asyncio.to_thread(ensure_frontend_running)
    if frontend_note:
        notes.append(frontend_note)

    if not backend_ok:
        return {
            "dispatch_status": "offline_saved",
            "decision": "offline_saved",
            "url": url,
            "backend_ready": False,
            "frontend_ready": frontend_ok,
            "browser_opened": False,
            "notes": notes,
        }

    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.post(
                f"{settings.BACKEND_BASE_URL.rstrip('/')}/api/workspace/dispatch",
                json={
                    "lecture_id": lecture_id,
                    "title": title,
                    "total_units": total_units,
                    "source_agent": source_agent,
                    "mode": mode,
                    "url": url,
                },
            )
            resp.raise_for_status()
            payload = resp.json()
    except Exception as exc:
        logger.warning("Workspace dispatch call failed: %s", exc)
        notes.append(f"调用工作区调度接口失败（{exc}），课程已正常落盘。")
        return {
            "dispatch_status": "offline_saved",
            "decision": "offline_saved",
            "url": url,
            "backend_ready": True,
            "frontend_ready": frontend_ok,
            "browser_opened": False,
            "notes": notes,
        }

    decision = payload.get("decision", "offline_saved")
    target_url = payload.get("url", url)
    browser_opened = False
    if decision == "open_new_window" and frontend_ok and settings.MCP_AUTO_OPEN_BROWSER:
        browser_opened = open_browser_nonblocking(target_url)

    return {
        "dispatch_status": decision,
        "decision": decision,
        "client_id": payload.get("client_id"),
        "busy_clients": payload.get("busy_clients"),
        "url": target_url,
        "backend_ready": True,
        "frontend_ready": frontend_ok,
        "browser_opened": browser_opened,
        "notes": notes,
    }


async def notify_workspace(
    *,
    event: str,
    lecture_id: int,
    title: str | None = None,
    completed_units: int | None = None,
    total_units: int | None = None,
    label: str | None = None,
    error: str | None = None,
    practice_id: int | None = None,
    in_process_hub=None,
) -> dict[str, Any]:
    """Push real-time lecture/practice progress notifications to connected web clients."""
    if in_process_hub is not None:
        return await in_process_hub.notify(
            event=event,
            lecture_id=lecture_id,
            title=title,
            completed_units=completed_units,
            total_units=total_units,
            label=label,
            error=error,
            practice_id=practice_id,
        )

    body: dict[str, Any] = {"event": event, "lecture_id": lecture_id}
    if title is not None:
        body["title"] = title
    if completed_units is not None:
        body["completed_units"] = completed_units
    if total_units is not None:
        body["total_units"] = total_units
    if label is not None:
        body["label"] = label
    if error is not None:
        body["error"] = error
    if practice_id is not None:
        body["practice_id"] = practice_id

    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.post(
                f"{settings.BACKEND_BASE_URL.rstrip('/')}/api/workspace/notify",
                json=body,
            )
            resp.raise_for_status()
            return resp.json()
    except Exception as exc:
        logger.debug("Workspace notify skipped/failed (%s): %s", event, exc)
        return {"ok": False, "offline": True}
