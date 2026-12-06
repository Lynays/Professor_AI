"""CLI entrypoint for ProfessorAI MCP server (default: stdio, zero stdout pollution)."""
from __future__ import annotations

import argparse
import logging
import sys


_LOOPBACK_BIND_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def build_cli_server(args: argparse.Namespace):
    from backend.mcp.server import create_mcp_server

    if args.transport == "streamable-http":
        host = (args.host or "").strip().lower()
        if host not in _LOOPBACK_BIND_HOSTS:
            raise ValueError(
                "独立 CLI --transport streamable-http 不包含鉴权，仅限绑定本机回环地址"
                "（127.0.0.1 / localhost / ::1）；远程访问请通过 FastAPI 配置 "
                "MCP_HTTP_ENABLED=true 与 MCP_HTTP_TOKEN 挂载 /mcp。"
            )
    else:
        host = args.host

    # Match FastAPI attach_http_mcp security posture: disable arbitrary local file path reads
    # for all streamable-http servers (including localhost behind a reverse proxy).
    allow_local_file_paths = args.transport != "streamable-http"
    server = create_mcp_server(allow_local_file_paths=allow_local_file_paths)
    if args.transport == "streamable-http":
        server.settings.host = host
        server.settings.port = args.port
    return server


def main(argv: list[str] | None = None) -> None:
    # Strictly route all logging to stderr so stdout remains reserved for JSON-RPC frames.
    logging.basicConfig(
        level=logging.WARNING,
        stream=sys.stderr,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        force=True,
    )

    parser = argparse.ArgumentParser(description="ProfessorAI MCP Server")
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http"),
        default="stdio",
        help="MCP transport protocol (default: stdio)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Host when using streamable-http")
    parser.add_argument("--port", type=int, default=8002, help="Port when using streamable-http")
    args = parser.parse_args(argv)

    try:
        server = build_cli_server(args)
    except ValueError as exc:
        parser.error(str(exc))
    if args.transport == "streamable-http":
        server.run(transport="streamable-http")
    else:
        server.run(transport="stdio")


if __name__ == "__main__":
    main()
