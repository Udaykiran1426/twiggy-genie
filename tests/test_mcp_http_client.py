from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from app import agent, config, db
from app.mcp_client import call_mcp_tool_http, list_mcp_tools_http


@pytest.fixture(scope="module")
def live_mcp_server(tmp_path_factory):
    """Spawn a real uvicorn HTTP server exposing /api and /mcp on a free local port."""
    test_db = tmp_path_factory.mktemp("mcp_http") / "http_mcp.db"
    env = os.environ.copy()
    env["TWIGGY_DB_PATH"] = str(test_db)
    env["MCP_TRANSPORT"] = "http"
    port = 8039
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    try:
        ready = False
        for _ in range(50):
            try:
                if httpx.get(f"{base}/api/health", timeout=2.0).status_code == 200:
                    ready = True
                    break
            except Exception:
                time.sleep(0.25)
        assert ready, "Live MCP HTTP server failed to start"
        yield {"base": base, "mcp_url": f"{base}/mcp", "db_path": test_db}
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def _eval_token(base: str, diet: str = "veg", allergens: list[str] | None = None, city: str = "Bengaluru") -> str:
    resp = httpx.post(
        f"{base}/api/eval/token",
        json={"diet": diet, "allergens": allergens or ["peanut"], "city": city, "budget": 500},
        timeout=5.0,
    )
    assert resp.status_code == 200
    return resp.json()["token"]


def test_mcp_http_client_discovery_and_all_8_tools(live_mcp_server):
    base, mcp_url = live_mcp_server["base"], live_mcp_server["mcp_url"]
    tok_a = _eval_token(base, diet="veg", allergens=["peanut"])
    tok_b = _eval_token(base, diet="veg", allergens=[])

    async def scenario():
        # Missing & invalid token rejected
        unauth = await list_mcp_tools_http(mcp_url, None)
        assert unauth["error"] is True and unauth["error_code"] == "UNAUTHORIZED"
        bad = await list_mcp_tools_http(mcp_url, "twg_invalid_token")
        assert bad["error"] is True and bad["error_code"] == "UNAUTHORIZED"

        # Tool discovery returns all 8 tools
        disc = await list_mcp_tools_http(mcp_url, tok_a)
        assert "tools" in disc and disc["count"] == 8
        names = {t["name"] for t in disc["tools"]}
        assert names == {
            "search_restaurants", "get_menu", "add_to_cart", "view_cart",
            "preview_order", "place_order", "track_order", "cancel_order",
        }

        # 1. search_restaurants
        sr = await call_mcp_tool_http(mcp_url, tok_a, "search_restaurants", {"limit": 3})
        assert not sr.get("error") and sr["count"] >= 1

        # 2. get_menu
        gm = await call_mcp_tool_http(mcp_url, tok_a, "get_menu", {"restaurant_id": "R001"})
        assert not gm.get("error") and len(gm["dishes"]) == 25

        # Guardrail: diet violation over HTTP
        dv = await call_mcp_tool_http(mcp_url, tok_a, "add_to_cart", {"dish_id": "D0002"})
        assert dv.get("error") is True and dv["error_code"] == "DIET_VIOLATION"

        # 3. add_to_cart
        ac = await call_mcp_tool_http(mcp_url, tok_a, "add_to_cart", {"dish_id": "D0001", "quantity": 1})
        assert not ac.get("error") and ac["cart"]["item_count"] == 1

        # Per-user isolation: User B's cart is empty
        vb = await call_mcp_tool_http(mcp_url, tok_b, "view_cart", {})
        assert vb["item_count"] == 0

        # 4. view_cart
        va = await call_mcp_tool_http(mcp_url, tok_a, "view_cart", {})
        assert va["item_count"] == 1

        # 5. preview_order
        pv = await call_mcp_tool_http(mcp_url, tok_a, "preview_order", {})
        cid = pv["confirmation_id"]
        assert cid.startswith("cfm_")

        # User B cannot redeem User A's confirmation ID
        bad_place = await call_mcp_tool_http(mcp_url, tok_b, "place_order", {"confirmation_id": cid})
        assert bad_place.get("error") is True

        # 6. place_order
        po = await call_mcp_tool_http(mcp_url, tok_a, "place_order", {"confirmation_id": cid})
        assert not po.get("error") and po["status"] == "PLACED"
        oid = po["order_id"]

        # 7. track_order (+ isolation check)
        tr = await call_mcp_tool_http(mcp_url, tok_a, "track_order", {"order_id": oid})
        assert tr["order_id"] == oid
        tr_b = await call_mcp_tool_http(mcp_url, tok_b, "track_order", {"order_id": oid})
        assert tr_b.get("error") is True

        # 8. cancel_order
        co = await call_mcp_tool_http(mcp_url, tok_a, "cancel_order", {"order_id": oid})
        assert co["status"] == "CANCELLED"

    asyncio.run(scenario())


def test_mcp_http_client_handles_connection_error_and_timeout(live_mcp_server):
    base = live_mcp_server["base"]
    tok = _eval_token(base)

    async def scenario():
        # Unreachable port -> MCP_CONNECTION_ERROR or MCP_TIMEOUT (OS-dependent connect refusal timing)
        conn_err = await call_mcp_tool_http("http://127.0.0.1:1/mcp", tok, "view_cart", {}, timeout=1.5)
        assert conn_err["error"] is True and conn_err["error_code"] in ("MCP_CONNECTION_ERROR", "MCP_TIMEOUT")

        # Tiny timeout against live endpoint -> handled cleanly (never crashes)
        to_res = await call_mcp_tool_http(f"{base}/mcp", tok, "search_restaurants", {"limit": 10}, timeout=0.0001)
        assert to_res["error"] is True and to_res["error_code"] in ("MCP_TIMEOUT", "MCP_CONNECTION_ERROR")

    asyncio.run(scenario())


def test_agent_uses_real_mcp_http_transport_via_api_chat(live_mcp_server):
    base = live_mcp_server["base"]
    tok = _eval_token(base, diet="veg", allergens=["peanut"], city="Bengaluru")
    hdr = {"Authorization": f"Bearer {tok}"}

    import json
    with httpx.stream(
        "POST", f"{base}/api/chat", headers=hdr,
        json={"message": "order something mild under 300", "session_id": "mcp_http_chat"},
        timeout=20.0,
    ) as resp:
        assert resp.status_code == 200
        raw = resp.read().decode("utf-8")

    done = None
    for chunk in raw.split("\n\n"):
        if chunk.startswith("event: done"):
            dl = next(l for l in chunk.split("\n") if l.startswith("data:"))
            done = json.loads(dl[5:].strip())
    assert done is not None
    assert done["metrics"]["mcp_transport"] == "mcp-streamable-http"
    assert len(done["tool_calls"]) >= 2
    assert all(tc.get("transport") == "mcp-streamable-http" for tc in done["tool_calls"])
    assert done["preview"] is not None
    assert done["order"] is None
