from __future__ import annotations

import json
import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.main import app


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    test_db = tmp_path_factory.mktemp("mcp_api") / "test_api.db"
    old_cfg, old_db = config.DB_PATH, db.DB_PATH
    config.DB_PATH = test_db
    db.DB_PATH = test_db
    db._initialized_paths.clear()
    db.init_db(db_path=test_db, force_seed=True)
    try:
        with TestClient(app) as tc:
            yield tc
    finally:
        config.DB_PATH = old_cfg
        db.DB_PATH = old_db


def _mcp_rpc(client: TestClient, token: str | None, method: str, params: dict | None = None, req_id: int = 1, path: str = "/mcp/"):
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        payload["params"] = params
    return client.post(path, headers=headers, json=payload, follow_redirects=False)


def test_eval_token_contract_and_mcp_auth(client):
    assert _mcp_rpc(client, None, "tools/list").status_code == 401
    tok_resp = client.post("/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500})
    assert tok_resp.status_code == 200
    token = tok_resp.json()["token"]
    assert token.startswith("twg_")
    tools_resp = _mcp_rpc(client, token, "tools/list")
    assert tools_resp.status_code == 200
    tool_names = {t["name"] for t in tools_resp.json()["result"]["tools"]}
    expected = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"}
    assert expected.issubset(tool_names)


def test_mcp_end_to_end_order_flow_and_guardrails(client):
    token = client.post("/api/eval/token", json={"diet": "veg", "allergens": ["shellfish"], "city": "Bengaluru", "budget": 500}).json()["token"]

    s_resp = _mcp_rpc(client, token, "tools/call", {"name": "search_restaurants", "arguments": {"limit": 5}}, 1)
    assert s_resp.status_code == 200 and s_resp.json()["result"]["isError"] is False

    m_resp = _mcp_rpc(client, token, "tools/call", {"name": "get_menu", "arguments": {"restaurant_id": "R001"}}, 2)
    m_payload = json.loads(m_resp.json()["result"]["content"][0]["text"])
    assert m_payload["restaurant"]["id"] == "R001" and len(m_payload["dishes"]) == 25

    bad_add = _mcp_rpc(client, token, "tools/call", {"name": "add_to_cart", "arguments": {"dish_id": "D0002"}}, 3)
    assert bad_add.json()["result"]["isError"] is True and "DIET_VIOLATION" in bad_add.json()["result"]["content"][0]["text"]

    good_add = _mcp_rpc(client, token, "tools/call", {"name": "add_to_cart", "arguments": {"dish_id": "D0001", "quantity": 1}}, 4)
    assert good_add.json()["result"]["isError"] is False

    bad_place = _mcp_rpc(client, token, "tools/call", {"name": "place_order", "arguments": {"confirmation_id": "bad"}}, 5)
    assert bad_place.json()["result"]["isError"] is True

    prev_payload = json.loads(_mcp_rpc(client, token, "tools/call", {"name": "preview_order", "arguments": {}}, 6).json()["result"]["content"][0]["text"])
    order_payload = json.loads(_mcp_rpc(client, token, "tools/call", {"name": "place_order", "arguments": {"confirmation_id": prev_payload["confirmation_id"]}}, 7).json()["result"]["content"][0]["text"])
    assert order_payload["status"] == "PLACED"
    oid = order_payload["order_id"]

    assert json.loads(_mcp_rpc(client, token, "tools/call", {"name": "track_order", "arguments": {"order_id": oid}}, 8).json()["result"]["content"][0]["text"])["order_id"] == oid
    assert json.loads(_mcp_rpc(client, token, "tools/call", {"name": "cancel_order", "arguments": {"order_id": oid}}, 9).json()["result"]["content"][0]["text"])["status"] == "CANCELLED"


def test_mcp_no_trailing_slash(client):
    tok = client.post("/api/eval/token", json={"diet": "veg", "city": "Mumbai"}).json()["token"]
    resp = _mcp_rpc(client, tok, "tools/list", path="/mcp")
    assert resp.status_code == 200, f"Expected 200 without redirect, got {resp.status_code}"


def test_auth_register_login_and_profile(client):
    reg = client.post("/api/auth/register", json={"email": "new@twiggy.ai", "password": "password123", "name": "Priya", "city": "Mumbai", "diet": "jain", "allergens": ["nuts"]})
    assert reg.status_code == 200 and reg.json()["user"]["allergens"] == ["tree_nut"]
    token = reg.json()["token"]
    assert client.post("/api/auth/login", json={"email": "new@twiggy.ai", "password": "password123"}).status_code == 200
    prof = client.patch("/api/profile", headers={"Authorization": f"Bearer {token}"}, json={"default_budget": 750, "address": "Bandra West, Mumbai"})
    assert prof.status_code == 200 and prof.json()["user"]["default_budget"] == 750
