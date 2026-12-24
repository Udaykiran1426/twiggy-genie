"""Launcher for the Twiggy Genie Commerce API + MCP server.

Core implementation lives in `app/` so there is a single source of truth shared
by tests, evals, Docker, and this entrypoint.

Run from the project root:
    python backend/run.py
or:
    uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402
from app.main import app  # noqa: E402, F401

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
