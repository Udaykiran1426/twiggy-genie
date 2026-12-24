from __future__ import annotations

import asyncio
import pytest

from app import agent, commerce, config, db


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    test_db = tmp_path / "test_conv_bugs.db"
    monkeypatch.setattr(config, "DB_PATH", test_db)
    monkeypatch.setattr(db, "DB_PATH", test_db)
    db._initialized_paths.clear()
    db.init_db(db_path=test_db, force_seed=True)
    return test_db


async def _chat(user_id: str, message: str, session_id: str = "conv") -> dict:
    done = None
    async for ev in agent.run_agent_stream(user_id, message, session_id=session_id, persist=True):
        if ev["type"] == "done":
            done = ev
    assert done is not None
    return done


def _tool_names(res: dict) -> list[str]:
    return [t["name"] for t in res["tool_calls"]]


def test_bug4_not_spicy_uses_max_spice_without_min_spice(isolated_db):
    user = db.create_user(
        email="bug4@test.com", name="Bug4", password="secret",
        city="Bengaluru", diet="veg", allergens=["peanut"], default_budget=500,
    )
    res = asyncio.run(_chat(user["id"], "order something under 300 which is not spicy"))
    search_calls = [t for t in res["tool_calls"] if t["name"] == "search_restaurants"]
    assert len(search_calls) == 1, f"Expected exactly 1 search call, got {search_calls}"
    args = search_calls[0]["arguments"]
    assert args.get("max_spice") == 2
    assert args.get("min_spice") is None
    assert args.get("max_price") == 300.0
    assert res["cart"]["item_count"] == 1
    item = res["cart"]["items"][0]
    assert item["spice_level"] <= 2
    assert item["unit_price"] <= 300.0
    assert item["veg_type"] == "veg"
    assert "peanut" not in item["allergens"]


def test_bug1_bug2_bug3_full_multiturn_conversation(isolated_db):
    user = db.create_user(
        email="bugs@test.com", name="Multi", password="secret",
        city="Bengaluru", diet="veg", allergens=["peanut", "shellfish"], default_budget=500,
    )

    async def scenario():
        # Turn 1: Initial valid non-spicy order
        r1 = await _chat(user["id"], "order something under 300 which is not spicy")
        assert _tool_names(r1) == ["search_restaurants", "add_to_cart", "preview_order"]
        assert r1["cart"]["item_count"] == 1
        first_dish = r1["cart"]["items"][0]["name"]
        first_rest_id = r1["cart"]["restaurant"]["id"]
        assert r1["order"] is None

        # Turn 2: BUG 1 — "show me the menu" MUST call get_menu only (no search, no add, no preview)
        r2 = await _chat(user["id"], "show me the menu")
        tools2 = _tool_names(r2)
        assert "get_menu" in tools2
        assert "add_to_cart" not in tools2
        assert "preview_order" not in tools2
        assert "search_restaurants" not in tools2
        assert r2["preview"] is None
        assert r2["cart"]["item_count"] == 1
        assert r2["cart"]["items"][0]["name"] == first_dish
        gm_call = next(t for t in r2["tool_calls"] if t["name"] == "get_menu")
        assert gm_call["arguments"]["restaurant_id"] == first_rest_id

        # Turn 3: BUG 2 — "I want to change the dish or quantity." asks clarifying Q, no add, no preview
        r3 = await _chat(user["id"], "I want to change the dish or quantity.")
        tools3 = _tool_names(r3)
        assert "add_to_cart" not in tools3
        assert "preview_order" not in tools3
        assert "search_restaurants" not in tools3
        assert r3["preview"] is None
        assert "?" in r3["reply"]
        assert r3["cart"]["item_count"] == 1

        # Turn 4: "make it two" updates quantity cleanly without duplicate add_to_cart
        r4 = await _chat(user["id"], "make it two")
        assert r4["cart"]["item_count"] == 2
        assert r4["preview"] is not None
        assert "add_to_cart" not in _tool_names(r4)
        assert r4["order"] is None

        # Turn 5: "show my updated cart" calls view_cart only (no add, no preview)
        r5 = await _chat(user["id"], "show my updated cart")
        assert _tool_names(r5) == ["view_cart"]
        assert r5["preview"] is None
        assert r5["cart"]["item_count"] == 2
        assert "2×" in r5["reply"]

        # Turn 6: Replace with allergen dish MUST be refused safely and preserve cart
        short_name = first_dish.split(" (")[0]
        r6 = await _chat(user["id"], f"replace {short_name} with prawn curry")
        assert "shellfish" in r6["reply"].lower()
        assert r6["cart"]["item_count"] == 2
        assert r6["cart"]["items"][0]["name"] == first_dish
        assert r6["preview"] is None

        # Turn 7a: Replace with dish NOT available safely in Bengaluru ("paneer biryani")
        # Must NOT hallucinate or swap to a random dish — keeps cart unchanged and no preview!
        r7a = await _chat(user["id"], f"replace {short_name} with paneer biryani")
        assert r7a["cart"]["item_count"] == 2
        assert r7a["cart"]["items"][0]["name"] == first_dish
        assert "couldn't find" in r7a["reply"].lower()
        assert r7a["preview"] is None

        # Turn 7b: Replace with real safe dish ("Kadai Paneer") in Bengaluru
        r7b = await _chat(user["id"], f"replace {short_name} with Kadai Paneer")
        assert r7b["cart"]["item_count"] == 2
        new_dish = r7b["cart"]["items"][0]["name"]
        assert "kadai paneer" in new_dish.lower()
        assert r7b["cart"]["items"][0]["veg_type"] == "veg"
        assert "peanut" not in r7b["cart"]["items"][0]["allergens"]
        assert r7b["preview"] is not None

        # Turn 8: Remove dish empties cart without generating a new preview
        r8 = await _chat(user["id"], f"remove {new_dish.split(' (')[0]}")
        assert r8["cart"]["item_count"] == 0
        assert r8["preview"] is None
        assert "empty" in r8["reply"].lower()

        # Turn 9: Conversational message ("thanks") triggers 0 tools and no cart changes
        r9 = await _chat(user["id"], "thanks")
        assert r9["tool_calls"] == []
        assert r9["cart"]["item_count"] == 0
        assert r9["preview"] is None

    asyncio.run(scenario())


def test_replace_cart_same_restaurant_does_not_double_quantity(isolated_db):
    user = db.create_user(
        email="nodouble@test.com", name="NoDouble", password="secret",
        city="Bengaluru", diet="veg", allergens=[], default_budget=500,
    )
    commerce.add_to_cart(user["id"], "D0001", quantity=1, replace_cart=True)
    res = commerce.add_to_cart(user["id"], "D0001", quantity=1, replace_cart=True)
    assert res["cart"]["item_count"] == 1


def test_menu_request_without_history_asks_restaurant(isolated_db):
    user = db.create_user(
        email="menuno@test.com", name="MenuNo", password="secret",
        city="Bengaluru", diet="veg", allergens=[], default_budget=500,
    )
    res = asyncio.run(_chat(user["id"], "show me the menu"))
    assert "?" in res["reply"]
    assert res["cart"]["item_count"] == 0
    assert "add_to_cart" not in _tool_names(res)
    assert "preview_order" not in _tool_names(res)


def test_bug1_casual_thanks_greetings_acks_empty_and_nonempty_cart(isolated_db):
    user = db.create_user(
        email="casual@test.com", name="Casual", password="secret",
        city="Bengaluru", diet="veg", allergens=["peanut"], default_budget=500,
    )

    async def scenario():
        # Empty cart
        for msg in ("thanks", "thank you!", "thanks a lot", "thx"):
            r = await _chat(user["id"], msg, session_id="c_empty")
            assert r["reply"] == "You're welcome! Let me know if you need anything else."
            assert r["tool_calls"] == []
            assert r["cart"]["item_count"] == 0
            assert r["preview"] is None

        for msg in ("hi", "hello", "hey genie", "ok", "okay", "cool", "got it", "bye"):
            r = await _chat(user["id"], msg, session_id="c_empty")
            assert r["tool_calls"] == []
            assert r["cart"]["item_count"] == 0
            assert r["preview"] is None
            assert "what cuisine" not in r["reply"].lower()

        # Non-empty cart — casual messages must NEVER modify cart or search
        commerce.add_to_cart(user["id"], "D0001", quantity=1)
        for msg in ("thanks", "ok", "got it", "hello"):
            r = await _chat(user["id"], msg, session_id="c_nonempty")
            assert r["tool_calls"] == []
            assert r["cart"]["item_count"] == 1
            assert r["cart"]["items"][0]["dish_id"] == "D0001"
            assert r["preview"] is None
            if msg == "thanks":
                assert r["reply"] == "You're welcome! Let me know if you need anything else."

    asyncio.run(scenario())


def test_bug2_multi_dish_add_reports_missing_and_adds_all_valid(isolated_db):
    user = db.create_user(
        email="multidish@test.com", name="MultiDish", password="secret",
        city="Bengaluru", diet="veg", allergens=["peanut", "shellfish"], default_budget=1000,
    )

    # Pick two real distinct safe veg base dishes from R001
    menu = commerce.get_menu(user["id"], "R001", hide_unsafe=True)["dishes"]
    by_base = {}
    for d in menu:
        base = d["name"].split(" (")[0].strip()
        by_base.setdefault(base, d)
    safe_bases = list(by_base.keys())
    assert len(safe_bases) >= 2
    dish_a, dish_b = safe_bases[0], safe_bases[1]

    async def scenario():
        # Prime active restaurant R001 via menu request
        await _chat(user["id"], "show me the menu for R001", session_id="md1")

        # 2a. Two available safe dishes with quantities -> BOTH added, ONE preview
        r_both = await _chat(user["id"], f"add 2 {dish_a} and 1 {dish_b}", session_id="md1")
        assert r_both["cart"]["item_count"] == 3
        names = [i["name"].lower() for i in r_both["cart"]["items"]]
        assert any(dish_a.lower() in n for n in names)
        assert any(dish_b.lower() in n for n in names)
        assert r_both["preview"] is not None

        # 2b. All-or-nothing: One available ("Rasmalai") + one unavailable ("biryani") on R031
        # MUST NOT add Rasmalai yet! Must list available + unavailable and ask first.
        commerce.clear_cart(user["id"])
        await _chat(user["id"], "show me the menu for R031", session_id="md_r031_b")
        r_rb = await _chat(user["id"], "add Rasmalai and biryani", session_id="md_r031_b")
        assert "add_to_cart" not in _tool_names(r_rb)
        assert "preview_order" not in _tool_names(r_rb)
        assert r_rb["cart"]["item_count"] == 0
        assert r_rb["preview"] is None
        assert "nothing was added" in r_rb["reply"].lower()
        assert "rasmalai" in r_rb["reply"].lower()
        assert "biryani" in r_rb["reply"].lower()
        assert "available:" in r_rb["reply"].lower()
        assert "?" in r_rb["reply"]

        # Only AFTER explicit confirmation does it add ONLY Rasmalai and show a preview (never places!)
        r_confirm_partial = await _chat(user["id"], "yes", session_id="md_r031_b")
        assert r_confirm_partial["cart"]["item_count"] == 1
        assert "rasmalai" in r_confirm_partial["cart"]["items"][0]["name"].lower()
        assert r_confirm_partial["preview"] is not None
        assert r_confirm_partial["order"] is None

        # 2c. Non-empty cart stays unchanged when a multi-dish request has an unavailable dish
        r_rb_nonempty = await _chat(user["id"], "add Rasmalai and biryani", session_id="md_r031_b")
        assert "add_to_cart" not in _tool_names(r_rb_nonempty)
        assert r_rb_nonempty["cart"]["item_count"] == 1
        assert r_rb_nonempty["preview"] is None

        # 2d. Multi-dish with allergen conflict ("prawn curry") refuses ALL items safely
        commerce.clear_cart(user["id"])
        await _chat(user["id"], "show me the menu for R001", session_id="md_alg")
        r_alg = await _chat(user["id"], f"add {dish_a} and prawn curry", session_id="md_alg")
        assert "shellfish" in r_alg["reply"].lower()
        assert "blocked" in r_alg["reply"].lower()
        assert "add_to_cart" not in _tool_names(r_alg)
        assert r_alg["cart"]["item_count"] == 0
        assert r_alg["preview"] is None

    asyncio.run(scenario())


def test_bug1_casual_first_attempt_after_pending_preview(isolated_db):
    user = db.create_user(
        email="postprev@test.com", name="PostPreview", password="secret",
        city="Bengaluru", diet="veg", allergens=["peanut"], default_budget=500,
    )

    async def scenario():
        for msg, expected_substr in (
            ("thanks", "you're welcome"),
            ("thank you", "you're welcome"),
            ("ok", "got it"),
            ("cool", "got it"),
            ("bye", "bye"),
        ):
            sid = f"pp_{msg.replace(' ', '_')}"
            commerce.clear_cart(user["id"])
            # Create a real active preview with pending confirmation state
            r_prev = await _chat(user["id"], "order something under 300 which is not spicy", session_id=sid)
            assert r_prev["preview"] is not None
            assert "reply **yes** to place this order" in r_prev["reply"].lower()
            qty_before = r_prev["cart"]["item_count"]
            dish_before = r_prev["cart"]["items"][0]["dish_id"]

            # FIRST casual message immediately after preview MUST work with 0 tools & no cart/order changes!
            r_casual = await _chat(user["id"], msg, session_id=sid)
            assert expected_substr in r_casual["reply"].lower(), f"{msg!r} got: {r_casual['reply']!r}"
            assert r_casual["tool_calls"] == [], f"{msg!r} called tools: {r_casual['tool_calls']}"
            assert r_casual["cart"]["item_count"] == qty_before
            assert r_casual["cart"]["items"][0]["dish_id"] == dish_before
            assert r_casual["order"] is None
            assert r_casual["preview"] is None

    asyncio.run(scenario())


def test_bug3_ambiguous_requests_do_not_guess_or_modify_cart(isolated_db):
    user = db.create_user(
        email="ambig@test.com", name="Ambig", password="secret",
        city="Bengaluru", diet="veg", allergens=["peanut"], default_budget=500,
    )

    async def scenario():
        # Empty cart
        r1 = await _chat(user["id"], "address Malai and biryani", session_id="amb1")
        assert r1["tool_calls"] == []
        assert r1["cart"]["item_count"] == 0
        assert r1["preview"] is None
        assert "?" in r1["reply"]

        # Non-empty cart stays untouched
        commerce.add_to_cart(user["id"], "D0001", quantity=1)
        r2 = await _chat(user["id"], "address Malai and biryani", session_id="amb2")
        assert r2["tool_calls"] == []
        assert r2["cart"]["item_count"] == 1
        assert r2["cart"]["items"][0]["dish_id"] == "D0001"
        assert r2["preview"] is None
        assert "?" in r2["reply"]

        # Specific unavailable dish never drops query to add a random dish
        commerce.clear_cart(user["id"])
        r3 = await _chat(user["id"], "order paneer biryani", session_id="amb3")
        assert r3["cart"]["item_count"] == 0
        assert r3["preview"] is None
        assert "paneer biryani" in r3["reply"].lower()
        assert "couldn't find" in r3["reply"].lower()

    asyncio.run(scenario())
