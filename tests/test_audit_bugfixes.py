"""Regression tests for the 4 confirmed India AI Open audit bugs."""

from __future__ import annotations

import asyncio
import pytest

from app import agent, commerce, config, db


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "fallback")
    test_db = tmp_path / "test_audit_bugfixes.db"
    old_cfg, old_db = config.DB_PATH, db.DB_PATH
    config.DB_PATH = test_db
    db.DB_PATH = test_db
    db._initialized_paths.clear()
    db.init_db(db_path=test_db, force_seed=True)
    try:
        yield test_db
    finally:
        config.DB_PATH = old_cfg
        db.DB_PATH = old_db


async def _chat(user_id: str, text: str, session_id: str = "default") -> dict:
    events = [ev async for ev in agent.run_agent_stream(user_id, text, session_id=session_id, persist=True)]
    return next(e for e in events if e["type"] == "done")


def test_bug1_usual_without_order_history_never_adds_to_cart(isolated_db):
    user = db.create_user(
        email="new_no_hist@test.ai",
        name="New User",
        password="secret",
        city="Bengaluru",
        diet="veg",
        allergens=["peanut"],
        default_budget=500,
    )
    res = asyncio.run(_chat(user["id"], "order my usual", session_id="fresh_session"))
    assert res["reply"] == "You don't have a previous order yet. What would you like to order?"
    assert res["tool_calls"] == []
    assert res["cart"]["item_count"] == 0
    assert res["preview"] is None
    assert "rasmalai" not in res["reply"].lower()


def test_bug1_usual_with_order_history_works_across_fresh_session(isolated_db):
    user = db.create_user(
        email="returning@test.ai",
        name="Returning User",
        password="secret",
        city="Bengaluru",
        diet="veg",
        allergens=["peanut"],
        default_budget=500,
    )
    # Place a real order in session A
    commerce.add_to_cart(user["id"], "D0001", quantity=1)
    prev = commerce.preview_order(user["id"])
    order = commerce.place_order(user["id"], prev["confirmation_id"])
    assert order["status"] == "PLACED"

    # Brand-new conversation/session B asks for "order my usual"
    res = asyncio.run(_chat(user["id"], "order my usual", session_id="brand_new_session_b"))
    assert res["order"] is None  # must preview, never auto-place
    assert res["preview"] is not None
    assert res["cart"]["item_count"] == 1
    assert res["cart"]["items"][0]["dish_id"] == "D0001"
    assert "usual" in res["reply"].lower()
    assert order["items"][0]["name"].lower() in res["reply"].lower()


def test_bug1_usual_respects_updated_safety_profile(isolated_db):
    user = db.create_user(
        email="safety_change@test.ai",
        name="Safety User",
        password="secret",
        city="Bengaluru",
        diet="nonveg",
        allergens=[],
        default_budget=500,
    )
    # Order a non-veg dish (D0002) first, then switch profile to veg
    commerce.add_to_cart(user["id"], "D0002", quantity=1)
    prev = commerce.preview_order(user["id"])
    commerce.place_order(user["id"], prev["confirmation_id"])
    db.update_user_profile(user["id"], diet="veg")

    res = asyncio.run(_chat(user["id"], "order my usual", session_id="after_diet_change"))
    assert res["cart"]["item_count"] == 0
    assert res["order"] is None
    assert res["preview"] is None


def test_bug2_hinglish_low_spice_detection():
    for phrase in (
        "kam mirch",
        "kam mirch wala dish under 350",
        "kam mirchi",
        "kam teekha",
        "kam teekha khana under 300",
        "kam tikha",
        "halka spicy",
        "halka spicy dinner under 350",
        "halka teekha",
        "bina mirch",
        "teekha nahi",
        "spicy nahi",
    ):
        min_s, max_s = agent._extract_spice_bounds(phrase)
        assert (min_s, max_s) == (None, 2), f"Expected (None, 2) for {phrase!r}, got {(min_s, max_s)}"

    for spicy_phrase in ("teekha", "spicy", "mirchi", "extra spicy"):
        min_s, max_s = agent._extract_spice_bounds(spicy_phrase)
        assert (min_s, max_s) == (3, None), f"Expected (3, None) for {spicy_phrase!r}, got {(min_s, max_s)}"


def test_bug2_hinglish_low_spice_end_to_end(isolated_db):
    user = db.create_user(
        email="mild_hinglish@test.ai",
        name="Mild User",
        password="secret",
        city="Bengaluru",
        diet="veg",
        allergens=[],
        default_budget=500,
    )
    for phrase in (
        "kam mirch wala dish under 350",
        "kam teekha khana under 350",
        "halka spicy dinner under 350",
    ):
        commerce.clear_cart(user["id"])
        res = asyncio.run(_chat(user["id"], phrase, session_id=f"s_{phrase[:8]}"))
        search_calls = [t for t in res["tool_calls"] if t["name"] == "search_restaurants"]
        assert search_calls, f"Expected search_restaurants for {phrase!r}"
        args = search_calls[0]["arguments"]
        assert args.get("max_spice") == 2, f"Expected max_spice=2 for {phrase!r}, got {args}"
        assert "min_spice" not in args, f"Unexpected min_spice for {phrase!r}: {args}"
        for item in res["cart"]["items"]:
            assert item["spice_level"] <= 2, f"Dish too spicy for {phrase!r}: {item}"


def test_bug3_hinglish_quantity_extraction_and_false_positives():
    assert agent._extract_quantity("do masala dosa bhej do") == 2
    assert agent._extract_quantity("teen veg biryani chahiye") == 3
    assert agent._extract_quantity("ek idli sambar") == 1
    assert agent._extract_quantity("char paneer butter masala") == 4
    assert agent._extract_quantity("order do masala dosa") == 2
    assert agent._extract_quantity("two masala dosas") == 2
    # Guard against English auxiliary verb "do"
    assert agent._extract_quantity("do you have masala dosa") == 1
    assert agent._extract_quantity("do they serve paneer") == 1
    assert agent._extract_quantity("do I have anything in my cart") == 1


def test_bug3_do_masala_dosa_bhej_do_adds_qty_2(isolated_db):
    user = db.create_user(
        email="qty_hinglish@test.ai",
        name="Qty User",
        password="secret",
        city="Bengaluru",
        diet="veg",
        allergens=[],
        default_budget=1000,
    )
    res = asyncio.run(_chat(user["id"], "do masala dosa bhej do", session_id="qty_s1"))
    assert res["order"] is None  # must preview, never auto-place
    assert res["preview"] is not None
    assert res["cart"]["item_count"] == 2
    add_calls = [t for t in res["tool_calls"] if t["name"] == "add_to_cart"]
    assert add_calls and add_calls[0]["arguments"]["quantity"] == 2
    assert "dosa" in res["cart"]["items"][0]["name"].lower()


def test_bug4_hinglish_confirmation_respects_preview_and_confirmation_id(isolated_db):
    user = db.create_user(
        email="confirm_hinglish@test.ai",
        name="Confirm User",
        password="secret",
        city="Bengaluru",
        diet="veg",
        allergens=["peanut"],
        default_budget=500,
    )

    async def scenario():
        # 1. Empty cart — must NOT search or add anything
        r_empty = await _chat(user["id"], "haan order place karo", session_id="c_hinglish")
        assert r_empty["cart"]["item_count"] == 0
        assert r_empty["order"] is None
        assert [t["name"] for t in r_empty["tool_calls"]] == ["view_cart"]

        # 2. Item in cart, NO pending preview — must create preview, NEVER skip to place_order
        commerce.add_to_cart(user["id"], "D0001", quantity=1)
        r_prev = await _chat(user["id"], "haan order place karo", session_id="c_hinglish")
        assert r_prev["order"] is None
        assert r_prev["preview"] is not None
        assert r_prev["preview"]["confirmation_id"].startswith("cfm_")
        expected_cid = r_prev["preview"]["confirmation_id"]

        # 3. With valid pending preview — must call place_order with exact confirmation_id
        r_place = await _chat(user["id"], "haan order place karo", session_id="c_hinglish")
        assert r_place["order"] is not None
        assert r_place["order"]["status"] == "PLACED"
        place_calls = [t for t in r_place["tool_calls"] if t["name"] == "place_order"]
        assert place_calls and place_calls[0]["arguments"]["confirmation_id"] == expected_cid

        # 4. Equivalent Hinglish confirmation phrases
        for phrase in ("haan confirm karo", "order confirm kar do", "haan place order", "order place karo"):
            commerce.add_to_cart(user["id"], "D0001", quantity=1)
            pv = commerce.preview_order(user["id"])
            rp = await _chat(user["id"], phrase, session_id=f"c_{phrase[:6]}")
            assert rp["order"] is not None and rp["order"]["status"] == "PLACED", f"Failed for {phrase!r}: {rp}"
            pc = [t for t in rp["tool_calls"] if t["name"] == "place_order"]
            assert pc and pc[0]["arguments"]["confirmation_id"] == pv["confirmation_id"]

    asyncio.run(scenario())
