from backend.database.db import engine
from backend.database.models import Base
from contextlib import asynccontextmanager, AsyncExitStack
import asyncio
import hmac
import logging
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.routing import Route
from backend.api.profile import router as profile_router
from backend.api.lecture import router as lecture_router
from backend.api.settings import router as settings_router
from backend.api.history import router as history_router
from backend.api.chat import router as chat_router
from backend.api.practice import router as practice_router
from backend.api.lecture_library import router as lecture_library_router
from backend.api.workspace import router as workspace_router

logger = logging.getLogger(__name__)


def _prune_task_logs():
    from backend.config import settings
    from backend.core.progress_store import ProgressStore
    from backend.database.db import SessionLocal
    from backend.runtime.task_store import TaskStore

    limit = max(1, settings.TASK_CLEANUP_BATCH_SIZE)
    journal = TaskStore.for_sessions(SessionLocal)
    deleted = journal.prune(limit=limit)
    ProgressStore.prune_expired(limit=limit)
    return deleted


async def _maintain_task_logs():
    from backend.config import settings

    interval = max(1, settings.TASK_CLEANUP_INTERVAL_SECONDS)
    while True:
        try:
            await asyncio.to_thread(_prune_task_logs)
        except Exception as exc:
            logger.warning("Task journal cleanup failed (%s)", type(exc).__name__)
        await asyncio.sleep(interval)


class _BearerTokenMCPApp:
    """ASGI wrapper requiring a static Bearer token before forwarding to FastMCP."""

    def __init__(self, inner_app, expected_token: str):
        self._inner = inner_app
        self._expected = f"Bearer {expected_token}"

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self._inner(scope, receive, send)
            return
        headers = {k.lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        auth = headers.get(b"authorization", "")
        if not auth or not hmac.compare_digest(auth, self._expected):
            response = JSONResponse(
                status_code=401,
                content={"detail": "MCP Bearer Token 无效或缺失"},
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        normalized_scope = dict(scope)
        normalized_scope["path"] = "/mcp"
        await self._inner(normalized_scope, receive, send)


def attach_http_mcp(target_app: FastAPI, token: str):
    """Mount optional Streamable HTTP MCP server at /mcp with mandatory Bearer auth."""
    clean_token = (token or "").strip()
    if not clean_token:
        raise RuntimeError("MCP_HTTP_ENABLED=true 时必须设置非空 MCP_HTTP_TOKEN，拒绝无鉴权暴露 /mcp")
    from mcp.server.transport_security import TransportSecuritySettings
    from backend.mcp.server import create_mcp_server
    from backend.services.workspace_hub import workspace_hub

    # Mandatory Bearer token protects remote custom domains; disable localhost-only Host restriction.
    # Remote HTTP MCP defaults allow_local_file_paths=False to prevent arbitrary server file reads.
    http_mcp = create_mcp_server(
        in_process_hub=workspace_hub,
        streamable_http_path="/mcp",
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        allow_local_file_paths=False,
    )
    starlette_mcp = http_mcp.streamable_http_app()
    wrapped = _BearerTokenMCPApp(starlette_mcp, clean_token)
    for path in ("/mcp", "/mcp/"):
        target_app.router.routes.append(
            Route(path, endpoint=wrapped, methods=["GET", "POST", "DELETE", "OPTIONS"])
        )
    target_app.state.http_mcp = http_mcp
    return http_mcp


@asynccontextmanager
async def lifespan(app: FastAPI):
    from backend.database.init_db import init_database
    from backend.services.lecture_service import LectureService
    init_database()
    await LectureService.recover()
    maintenance = asyncio.create_task(_maintain_task_logs(), name="task-journal-maintenance")
    async with AsyncExitStack() as stack:
        http_mcp = getattr(app.state, "http_mcp", None)
        if http_mcp is not None:
            await stack.enter_async_context(http_mcp.session_manager.run())
        try:
            yield
        finally:
            maintenance.cancel()
            try:
                await maintenance
            except asyncio.CancelledError:
                pass
            await LectureService.drain()

app = FastAPI(
    title="ProfessorAI",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(settings_router, prefix="/api")
app.include_router(lecture_router, prefix="/api")
app.include_router(profile_router,prefix="/api")
app.include_router(history_router,prefix="/api")
app.include_router(chat_router, prefix="/api")
app.include_router(practice_router, prefix="/api")
app.include_router(lecture_library_router, prefix="/api")
app.include_router(workspace_router, prefix="/api")

from backend.config import settings as _app_settings
if _app_settings.MCP_HTTP_ENABLED:
    attach_http_mcp(app, _app_settings.MCP_HTTP_TOKEN)

@app.get("/")
async def root():
    return {
        "name": "ProfessorAI Backend",
        "status": "running"
    }

@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    if any(error["loc"][:2] == ("body", "visual_context") for error in exc.errors()):
        # Some invalid readings (e.g. infinity) cannot be echoed in a JSON error response.
        return JSONResponse(status_code=422, content={"detail": "图解读数无效，请移除引用或重新选择当前结果"})
    return await request_validation_exception_handler(request, exc)


@app.exception_handler(Exception)
async def unexpected_error(request, exc):
    return JSONResponse(status_code=500, content={"detail": "服务执行失败，请检查配置或稍后重试"})
