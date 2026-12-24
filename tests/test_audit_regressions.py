from __future__ import annotations

import asyncio
import time
import pytest
from fastapi.testclient import TestClient

from app import agent, commerce, config, db
from app.main import app


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    test_db = tmp_path / "test_audit_reg.db"
    monkeypatch.setattr(config, "DB_PATH", test_db)
    monkeypatch.setattr(db, "DB_PATH", test_db)
    db._initialized_paths.clear()
    db.init_db(db_path=test_db, force_seed=True)
    return test_db


async def _chat(user_id: str, message: str, session_id: str = "aud") -> dict:
    done = None
    async for ev in agent.run_agent_stream(user_id, message, session_id=session_id, persist=True):
        if ev["type"] == "done":
            done = ev
    assert done is not None
    return done


def _tools(res: dict) -> list[str]:
    return [t["name"] for t in res["tool_calls"]]


def test_discovery_queries_never_auto_add_to_cart(isolated_db):
    user = db.create_user(
        email="disc@test.com", name="Disc", password="secret",
        city="Bengaluru", diet="veg", allergens=["peanut"], default_budget=500,
    )
    for q in (
        "Find vegetarian restaurants.",
        "Find restaurants under ₹300.",
        "Find South Indian food.",
        "Find restaurants delivering quickly.",
        "Find highly rated restaurants.",
    ):
        r = asyncio.run(_chat(user["id"], q, session_id=f"d_{q}"))
        assert "search_restaurants" in _tools(r), f"{q} did not search!"
        assert "add_to_cart" not in _tools(r), f"{q} auto-added to cart!"
        assert "preview_order" not in _tools(r), f"{q} created preview!"
        assert r["cart"]["item_count"] == 0


def test_menu_filter_queries_are_read_only_and_accurate(isolated_db):
    user = db.create_user(
        email="mflt@test.com", name="MenuFilter", password="secret",
        city="Bengaluru", diet="veg", allergens=["peanut"], default_budget=500,
    )

    async def scenario():
        await _chat(user["id"], "show me the menu for R001", session_id="mf")
        for q in (
            "Show vegetarian dishes.",
            "Show dishes without peanuts.",
            "What is the cheapest dish?",
            "Show spicy dishes.",
        ):
            r = await _chat(user["id"], q, session_id="mf")
            assert "get_menu" in _tools(r), f"{q} did not call get_menu!"
            assert "add_to_cart" not in _tools(r), f"{q} auto-added!"
            assert r["cart"]["item_count"] == 0
            assert "delivery address" not in r["reply"].lower(), f"{q} wrongly asked about address!"
            if "cheapest" in q.lower():
                assert "₹" in r["reply"] and "cheapest" in r["reply"].lower()

    asyncio.run(scenario())


def test_ambiguous_malai_biryani_does_not_add_rasmalai(isolated_db):
    user = db.create_user(
        email="malai@test.com", name="Malai", password="secret",
        city="Bengaluru", diet="veg", allergens=["peanut"], default_budget=500,
    )
    for msg in ("Malai biryani.", "Address Malai and biryani.", "Add something.", "Make it better."):
        r = asyncio.run(_chat(user["id"], msg, session_id=f"mb_{msg}"))
        assert "add_to_cart" not in _tools(r), f"{msg} called add_to_cart!"
        assert r["cart"]["item_count"] == 0
        assert r["preview"] is None


def test_change_quantity_to_three_and_confirm_the_order(isolated_db):
    user = db.create_user(
        email="qty3@test.com", name="Qty3", password="secret",
        city="Bengaluru", diet="veg", allergens=["peanut"], default_budget=500,
    )

    async def scenario():
        await _chat(user["id"], "show me the menu for R031", session_id="q3")
        r1 = await _chat(user["id"], "Add Rasmalai.", session_id="q3")
        assert r1["cart"]["item_count"] == 1
        r2 = await _chat(user["id"], "Change the quantity to three.", session_id="q3")
        assert r2["cart"]["item_count"] == 3, f"Expected 3, got {r2['cart']['item_count']} | reply={r2['reply']}"
        assert r2["preview"] is not None
        r3 = await _chat(user["id"], "Thanks.", session_id="q3")
        assert r3["tool_calls"] == []
        assert r3["cart"]["item_count"] == 3
        r4 = await _chat(user["id"], "Confirm the order.", session_id="q3")
        assert r4["order"] is not None and r4["order"]["status"] == "PLACED"
        assert r4["cart"]["item_count"] == 0

    asyncio.run(scenario())


def test_bearer_token_expiry_enforced(isolated_db):
    user = db.create_user(
        email="tokexp@test.com", name="TokExp", password="secret",
        city="Bengaluru", diet="veg", allergens=[], default_budget=500,
    )
    tok = db.issue_token(user["id"], label="short-lived", ttl_seconds=10)
    assert db.get_user_by_token(tok) is not None
    # Force token expiry in DB
    with db.get_conn() as conn:
        conn.execute("UPDATE auth_tokens SET expires_at = ? WHERE user_id = ?", (time.time() - 5, user["id"]))
    assert db.get_user_by_token(tok) is None

    # Use non-context TestClient so test_mcp_and_auth.py owns the single mcp.session_manager.run() lifespan
    tc = TestClient(app)
    assert tc.get("/api/profile", headers={"Authorization": f"Bearer {tok}"}).status_code == 401
    mcp_resp = tc.post(
        "/mcp",
        headers={"Authorization": f"Bearer {tok}", "Accept": "application/json, text/event-stream"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert mcp_resp.status_code == 401


def test_cors_does_not_allow_arbitrary_origin_with_credentials(isolated_db):
    tc = TestClient(app)
    opt = tc.options(
        "/api/health",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    acao = opt.headers.get("access-control-allow-origin")
    assert acao not in ("*", "https://evil.example")


def test_all_seven_allergens_blocked_in_code(isolated_db):
    for alg in ("peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish"):
        u = db.create_user(
            email=f"alg_{alg}@test.com", name=alg, password="secret",
            city="Bengaluru", diet="nonveg", allergens=[alg], default_budget=500,
        )
        with db.get_conn() as conn:
            row = conn.execute(
                "SELECT d.id FROM dishes d JOIN restaurants r ON r.id=d.restaurant_id WHERE r.is_open=1 AND d.allergens_json LIKE ? LIMIT 1",
                (f'%"{alg}"%',),
            ).fetchone()
        assert row is not None
        with pytest.raises(Exception) as exc:
            commerce.add_to_cart(u["id"], row["id"])
        assert getattr(exc.value, "code", None) == "ALLERGEN_VIOLATION"
