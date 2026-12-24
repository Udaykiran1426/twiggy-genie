"""Standalone launcher for the authenticated Twiggy Genie MCP Server.

The MCP server exposes all 8 required tools over Streamable HTTP at `/mcp`
with per-user Bearer token authentication. Core tool definitions live in
`app/mcp_server.py`.

Run from the project root:
    python mcp_server/run.py
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from app import db  # noqa: E402
from app.mcp_server import create_mcp_asgi_app, mcp  # noqa: E402

mcp_auth_app, _ = create_mcp_asgi_app()


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    async with mcp.session_manager.run():
        yield


standalone_app = FastAPI(
    title="Twiggy Genie Standalone MCP Server",
    version="1.0.0",
    lifespan=lifespan,
)


class _NormalizeMCPPath:
    def __init__(self, asgi_app):
        self.asgi_app = asgi_app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("path") == "/mcp":
            scope = dict(scope)
            scope["path"] = "/mcp/"
            scope["raw_path"] = b"/mcp/"
        await self.asgi_app(scope, receive, send)


standalone_app.add_middleware(_NormalizeMCPPath)
standalone_app.mount("/mcp", mcp_auth_app)


@standalone_app.get("/health")
def health():
    return {"status": "ok", "mcp_endpoint": "/mcp"}


if __name__ == "__main__":
    uvicorn.run(standalone_app, host="127.0.0.1", port=8001)
