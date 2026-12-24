from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from types import SimpleNamespace

import httpx
import pytest

from app import agent, config, db


def _fake_response(text: str | None = None, function_calls: list[tuple[str, dict]] | None = None, in_tok: int = 120, out_tok: int = 45):
    parts = []
    if function_calls:
        for name, args in function_calls:
            parts.append(SimpleNamespace(function_call=SimpleNamespace(name=name, args=args), text=None))
    elif text is not None:
        parts.append(SimpleNamespace(function_call=None, text=text))
    return SimpleNamespace(
        text=text or "",
        usage_metadata=SimpleNamespace(prompt_token_count=in_tok, candidates_token_count=out_tok),
        candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=parts))],
    )


class _FakeAPIError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


@pytest.fixture(scope="module")
def live_mcp_server(tmp_path_factory):
    test_db = tmp_path_factory.mktemp("gemini_mcp") / "gemini_mcp.db"
    env = os.environ.copy()
    env["TWIGGY_DB_PATH"] = str(test_db)
    env["MCP_TRANSPORT"] = "http"
    port = 8041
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
        assert ready, "Live server failed to start for Gemini tests"
        yield {"base": base, "mcp_url": f"{base}/mcp", "db_path": test_db}
    finally:
        proc.terminate()
        proc.wait(timeout=5)


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    test_db = tmp_path / "test_gemini.db"
    monkeypatch.setattr(config, "DB_PATH", test_db)
    monkeypatch.setattr(db, "DB_PATH", test_db)
    db._initialized_paths.clear()
    db.init_db(db_path=test_db, force_seed=True)
    return test_db


def test_gemini_tool_schema_conversion_handles_all_8_tools():
    tools = agent._gemini_tools_from_mcp(agent.MCP_TOOL_DEFINITIONS)
    assert len(tools) == 1
    decls = tools[0].function_declarations
    assert len(decls) == 8
    names = {d.name for d in decls}
    assert names == {
        "search_restaurants", "get_menu", "add_to_cart", "view_cart",
        "preview_order", "place_order", "track_order", "cancel_order",
    }

    # Verify nullable anyOf emitted by real Pydantic/MCP schemas converts cleanly
    sample_mcp_schema = [
        {
            "name": "search_restaurants",
            "description": "Search restaurants",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"anyOf": [{"type": "string"}, {"type": "null"}], "default": None},
                    "limit": {"type": "integer", "default": 10},
                },
            },
        }
    ]
    converted = agent._gemini_tools_from_mcp(sample_mcp_schema)
    assert converted[0].function_declarations[0].name == "search_restaurants"


def test_gemini_multi_tool_calls_go_through_real_mcp_http(live_mcp_server, monkeypatch):
    base, mcp_url = live_mcp_server["base"], live_mcp_server["mcp_url"]
    old_cfg_db, old_db = config.DB_PATH, db.DB_PATH
    config.DB_PATH = live_mcp_server["db_path"]
    db.DB_PATH = live_mcp_server["db_path"]
    db._initialized_paths.clear()

    try:
        tok_resp = httpx.post(
            f"{base}/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
            timeout=5.0,
        ).json()
        tok = tok_resp["token"]
        user_id = tok_resp["user"]["id"]

        seen_tool_responses = []
        step = {"n": 0}

        def fake_generate_content(model, contents, config):
            step["n"] += 1
            if step["n"] == 1:
                assert model == "gemini-2.5-flash"
                return _fake_response(function_calls=[("search_restaurants", {"limit": 2})])
            if step["n"] == 2:
                # Attempt unsafe nonveg D0002 to prove MCP guardrail blocks it even if Gemini asks!
                return _fake_response(function_calls=[("add_to_cart", {"dish_id": "D0002", "quantity": 1})])
            if step["n"] == 3:
                # Capture the real DIET_VIOLATION tool result returned to Gemini
                last_parts = contents[-1].parts
                seen_tool_responses.append(last_parts[0].function_response.response)
                return _fake_response(function_calls=[
                    ("add_to_cart", {"dish_id": "D0001", "quantity": 1}),
                    ("preview_order", {}),
                ])
            return _fake_response(text="I blocked the non-veg dish and prepared a safe Mysore Masala Dosa preview. Reply yes to place!")

        fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=fake_generate_content))
        monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
        monkeypatch.setattr(config, "GEMINI_API_KEY", "AIzaFAKEKEY_DO_NOT_LEAK_12345")
        monkeypatch.setattr(config, "GEMINI_MODEL", "gemini-2.5-flash")
        monkeypatch.setattr(agent, "_create_gemini_client", lambda api_key: fake_client)

        async def run():
            done = None
            async for ev in agent.run_agent_stream(
                user_id,
                "order Mysore Masala Dosa",
                session_id="gem_mcp_test",
                persist=False,
                mcp_bearer_token=tok,
                mcp_server_url=mcp_url,
                use_mcp_http=True,
            ):
                if ev["type"] == "done":
                    done = ev
            return done

        done = asyncio.run(run())
        assert done is not None
        assert done["metrics"]["provider"] == "gemini"
        assert done["metrics"]["active_mode"] == "gemini"
        assert done["metrics"]["mcp_transport"] == "mcp-streamable-http"
        assert done["metrics"]["input_tokens"] > 0
        assert done["order"] is None
        assert done["preview"] is not None
        assert done["cart"]["item_count"] == 1
        assert all(tc["transport"] == "mcp-streamable-http" for tc in done["tool_calls"])
        # Confirm real MCP guardrail returned DIET_VIOLATION back to Gemini
        assert seen_tool_responses[0]["result"]["error_code"] == "DIET_VIOLATION"
        assert "AIzaFAKEKEY_DO_NOT_LEAK_12345" not in done["reply"]
    finally:
        config.DB_PATH = old_cfg_db
        db.DB_PATH = old_db
        db._initialized_paths.clear()


def test_gemini_fallback_on_missing_invalid_quota_timeout_and_network(isolated_db, monkeypatch):
    user = db.create_user(
        email="fb@test.com", name="Fallback", password="secret",
        city="Bengaluru", diet="veg", allergens=["peanut"], default_budget=500,
    )
    fake_secret = "AIzaSECRET_TEST_KEY_987654"

    # 1. Missing key with LLM_PROVIDER=gemini
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")

    async def run_once(msg: str):
        done = None
        async for ev in agent.run_agent_stream(user["id"], msg, persist=False):
            if ev["type"] == "done":
                done = ev
        return done

    r_missing = asyncio.run(run_once("thanks"))
    assert r_missing["metrics"]["provider"] == "local-deterministic"
    assert r_missing["metrics"]["active_mode"] == "fallback"
    assert "fallback" in r_missing["reply"].lower()
    assert "you're welcome" in r_missing["reply"].lower()

    # 2. Invalid key, quota exceeded, timeout, network error
    monkeypatch.setattr(config, "GEMINI_API_KEY", fake_secret)
    monkeypatch.setattr(config, "GEMINI_MAX_RETRIES", 1)
    cases = [
        (_FakeAPIError(401, f"API_KEY_INVALID for {fake_secret}"), "invalid"),
        (_FakeAPIError(429, "RESOURCE_EXHAUSTED quota exceeded"), "quota"),
        (httpx.ReadTimeout("request timed out"), "timed out"),
        (httpx.ConnectError("network unreachable"), "network"),
    ]
    for exc, expected_word in cases:
        def _boom(*args, _e=exc, **kwargs):
            raise _e

        fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=_boom))
        monkeypatch.setattr(agent, "_create_gemini_client", lambda api_key, _c=fake_client: _c)
        res = asyncio.run(run_once("thanks"))
        assert res["metrics"]["provider"] == "local-deterministic"
        assert res["metrics"]["active_mode"] == "fallback"
        assert expected_word in res["metrics"]["fallback_reason"].lower()
        assert "fallback" in res["reply"].lower()
        assert fake_secret not in res["reply"]
        assert fake_secret not in str(res["metrics"])


def test_gemini_retries_transient_503_and_succeeds(isolated_db, monkeypatch):
    user = db.create_user(
        email="retry@test.com", name="Retry", password="secret",
        city="Bengaluru", diet="veg", allergens=[], default_budget=500,
    )
    calls = {"n": 0}

    def flaky_generate(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise _FakeAPIError(503, "Service temporarily unavailable")
        return _fake_response(text="Hello from Gemini after retry!")

    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=flaky_generate))
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "AIzaRETRY_KEY_TEST")
    monkeypatch.setattr(config, "GEMINI_MAX_RETRIES", 2)
    monkeypatch.setattr(agent, "_create_gemini_client", lambda api_key: fake_client)

    async def run():
        done = None
        async for ev in agent.run_agent_stream(user["id"], "hi", persist=False):
            if ev["type"] == "done":
                done = ev
        return done

    res = asyncio.run(run())
    assert calls["n"] == 2
    assert res["metrics"]["provider"] == "gemini"
    assert res["metrics"]["active_mode"] == "gemini"
    assert "Hello from Gemini after retry!" in res["reply"]
