"""Tests for the Turso (libSQL) Hrana v2 HTTP adapter, Vercel config, and atomic transactions."""

from __future__ import annotations

import base64
import concurrent.futures
import json
import sqlite3
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from app import commerce, config, db, mcp_server
from app.guardrails import GuardrailViolation

EXPECTED_TEST_TOKEN = "turso_test_secret_token_do_not_leak"


def _encode_cell(val: Any) -> dict[str, Any]:
    if val is None:
        return {"type": "null"}
    if isinstance(val, bool):
        return {"type": "integer", "value": "1" if val else "0"}
    if isinstance(val, int):
        return {"type": "integer", "value": str(val)}
    if isinstance(val, float):
        return {"type": "float", "value": val}
    if isinstance(val, (bytes, bytearray)):
        return {"type": "blob", "base64": base64.b64encode(bytes(val)).decode("ascii")}
    return {"type": "text", "value": str(val)}


def _decode_arg(arg: dict[str, Any]) -> Any:
    t = arg.get("type")
    if t == "null" or t is None:
        return None
    if t == "integer":
        return int(arg["value"])
    if t == "float":
        return float(arg["value"])
    if t == "text":
        return str(arg["value"])
    if t == "blob":
        return base64.b64decode(arg["base64"])
    return arg.get("value")


class _FakeHranaServer:
    """Thread-safe local Hrana v2 /v2/pipeline HTTP server backed by real SQLite."""

    def __init__(self, db_file: Path, expected_token: str = EXPECTED_TEST_TOKEN):
        self.db_file = str(db_file)
        self.expected_token = expected_token
        self.lock = threading.RLock()
        self.streams: dict[str, sqlite3.Connection] = {}
        self.request_count = 0
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.url = ""

    def _new_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_file, timeout=30.0, isolation_level=None, check_same_thread=False)
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def start(self) -> str:
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_POST(self) -> None:
                if self.path != "/v2/pipeline":
                    self.send_response(404)
                    self.end_headers()
                    return
                auth = self.headers.get("Authorization", "")
                if auth != f"Bearer {parent.expected_token}":
                    self.send_response(401)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"error":"unauthorized"}')
                    return
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))

                with parent.lock:
                    parent.request_count += 1
                    baton = body.get("baton")
                    if baton and baton in parent.streams:
                        conn = parent.streams[baton]
                    else:
                        baton = uuid.uuid4().hex
                        conn = parent._new_conn()
                        parent.streams[baton] = conn

                # Execute OUTSIDE parent.lock so concurrent streams wait on SQLite
                # locks naturally instead of deadlocking inside the fake server.
                results: list[dict[str, Any]] = []
                closed = False
                for req in body.get("requests") or []:
                    rtype = req.get("type")
                    if rtype == "close":
                        closed = True
                        results.append({"type": "ok", "response": {"type": "close"}})
                        break
                    if rtype == "execute":
                        stmt = req["stmt"]
                        sql = stmt["sql"]
                        args = [_decode_arg(a) for a in stmt.get("args") or []]
                        try:
                            cur = conn.execute(sql, args)
                            cols = [{"name": d[0]} for d in (cur.description or [])]
                            rows = [[_encode_cell(v) for v in r] for r in cur.fetchall()] if cols else []
                            affected = cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
                            results.append({
                                "type": "ok",
                                "response": {
                                    "type": "execute",
                                    "result": {
                                        "cols": cols,
                                        "rows": rows,
                                        "affected_row_count": affected,
                                        "last_insert_rowid": str(cur.lastrowid) if cur.lastrowid else None,
                                    },
                                },
                            })
                        except Exception as exc:
                            results.append({"type": "error", "error": {"message": str(exc)}})
                if closed:
                    with parent.lock:
                        parent.streams.pop(baton, None)
                    conn.close()
                    out_baton = None
                else:
                    out_baton = baton

                payload = json.dumps({"baton": out_baton, "results": results}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = self._httpd.server_address[1]
        self.url = f"http://127.0.0.1:{port}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.url

    def stop(self) -> None:
        if self._httpd:
            self._httpd.shutdown()
            self._httpd.server_close()
        with self.lock:
            for conn in self.streams.values():
                conn.close()
            self.streams.clear()


@pytest.fixture()
def turso_env(tmp_path, monkeypatch):
    db_file = tmp_path / "turso_backing.db"
    server = _FakeHranaServer(db_file)
    url = server.start()
    monkeypatch.setattr(config, "TURSO_DATABASE_URL", url)
    monkeypatch.setattr(config, "TURSO_AUTH_TOKEN", EXPECTED_TEST_TOKEN)
    monkeypatch.setattr(config, "TURSO_TIMEOUT_SECONDS", 10.0)
    db._initialized_paths.clear()
    try:
        yield server, db_file
    finally:
        db._initialized_paths.clear()
        server.stop()


def test_vercel_entrypoint_and_config():
    root = Path(__file__).resolve().parent.parent
    vercel = json.loads((root / "vercel.json").read_text(encoding="utf-8"))
    services = vercel["services"]
    assert services["frontend"] == {"root": "frontend", "framework": "vite"}
    assert services["backend"]["root"] == "."
    assert services["backend"]["framework"] == "fastapi"
    assert services["backend"]["entrypoint"] == "app.main:app"
    assert services["backend"]["functions"]["app/main.py"] == {
        "maxDuration": 300,
        "includeFiles": "data/**",
    }
    rw = {r["source"]: r["destination"] for r in vercel["rewrites"]}
    assert rw["/api/(.*)"] == {"service": "backend"}
    assert rw["/mcp"] == {"service": "backend"}
    assert rw["/mcp/(.*)"] == {"service": "backend"}
    assert rw["/((?!api/|mcp(?:/|$)).*)"] == {"service": "frontend"}
    # Verify both app.main and api/index.py expose FastAPI app cleanly
    import api.index as vercel_entry
    from app.main import app as main_app
    assert vercel_entry.app is main_app
    assert main_app.title == "Twiggy Genie API & MCP Server"


def test_url_normalization_and_sqlite_fallback(monkeypatch):
    assert db._normalize_turso_url("libsql://my-db.turso.io") == "https://my-db.turso.io/v2/pipeline"
    assert db._normalize_turso_url("https://my-db.turso.io/") == "https://my-db.turso.io/v2/pipeline"
    assert db._normalize_turso_url("http://127.0.0.1:8080/v2/pipeline") == "http://127.0.0.1:8080/v2/pipeline"

    monkeypatch.setattr(config, "TURSO_DATABASE_URL", "")
    assert db.is_turso_enabled() is False
    monkeypatch.setattr(config, "TURSO_DATABASE_URL", "libsql://example.turso.io")
    assert db.is_turso_enabled() is True


def test_turso_init_seeds_full_dataset_in_batches(turso_env):
    server, _ = turso_env
    db.init_db()
    # Batched seeding of 120 restaurants + 3,000 dishes must take far fewer than 100 HTTP calls
    assert server.request_count < 60, f"Expected batched seeding, got {server.request_count} HTTP calls"

    with db.get_conn() as conn:
        r_row = conn.execute("SELECT COUNT(*) AS cnt FROM restaurants").fetchone()
        d_row = conn.execute("SELECT COUNT(*) AS cnt FROM dishes").fetchone()
        assert r_row["cnt"] == 120 and r_row[0] == 120
        assert d_row["cnt"] == 3000 and d_row[0] == 3000
        demo = conn.execute("SELECT email, diet FROM users WHERE email = ?", ("demo@twiggy.ai",)).fetchone()
        assert demo is not None and demo["diet"] == "veg"
        assert dict(zip(demo.keys(), demo)) == {"email": "demo@twiggy.ai", "diet": "veg"}


def test_turso_transaction_rollback_and_safety_net(turso_env):
    db.init_db()
    # Explicit rollback
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "INSERT INTO users (id, email, name, password_hash, address, city, lat, lng, diet, allergens_json, default_budget, is_eval, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
            ("usr_rb1", "rb1@test.ai", "RB1", "hash", "addr", "Bengaluru", 12.9, 77.5, "veg", "[]", 500, 1.0),
        )
        conn.execute("ROLLBACK")
    assert db.get_user_by_id("usr_rb1") is None

    # Unhandled exception inside transaction -> close() safety net rolls back automatically
    with pytest.raises(RuntimeError):
        with db.get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "INSERT INTO users (id, email, name, password_hash, address, city, lat, lng, diet, allergens_json, default_budget, is_eval, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
                ("usr_rb2", "rb2@test.ai", "RB2", "hash", "addr", "Bengaluru", 12.9, 77.5, "veg", "[]", 500, 1.0),
            )
            raise RuntimeError("boom")
    assert db.get_user_by_id("usr_rb2") is None


def test_turso_user_isolation_and_all_8_mcp_tools(turso_env):
    db.init_db()
    u1 = db.create_user(email="u1@turso.ai", name="U1", password="secret", city="Bengaluru", diet="veg", allergens=["peanut"], default_budget=500)
    u2 = db.create_user(email="u2@turso.ai", name="U2", password="secret", city="Mumbai", diet="nonveg", allergens=[], default_budget=500)

    # All 8 MCP tools through Turso
    sr = mcp_server.execute_tool_locally(u1["id"], "search_restaurants", {"city": "Bengaluru", "veg_only": True, "open_only": True})
    assert sr["restaurants"]
    gm = mcp_server.execute_tool_locally(u1["id"], "get_menu", {"restaurant_id": "R001"})
    assert len(gm["dishes"]) == 25
    add_bad = mcp_server.execute_tool_locally(u1["id"], "add_to_cart", {"dish_id": "D0002", "quantity": 1})
    assert add_bad.get("error") and add_bad["error_code"] == "DIET_VIOLATION"
    add_ok = mcp_server.execute_tool_locally(u1["id"], "add_to_cart", {"dish_id": "D0001", "quantity": 1})
    assert add_ok["cart"]["item_count"] == 1
    assert mcp_server.execute_tool_locally(u2["id"], "view_cart", {})["item_count"] == 0
    pv = mcp_server.execute_tool_locally(u1["id"], "preview_order", {})
    cid = pv["confirmation_id"]
    # User 2 cannot redeem User 1's confirmation_id
    steal = mcp_server.execute_tool_locally(u2["id"], "place_order", {"confirmation_id": cid})
    assert steal.get("error") and steal["error_code"] == "INVALID_CONFIRMATION_ID"
    order = mcp_server.execute_tool_locally(u1["id"], "place_order", {"confirmation_id": cid})
    assert order["status"] == "PLACED"
    # User 2 cannot track User 1's order
    assert mcp_server.execute_tool_locally(u2["id"], "track_order", {"order_id": order["order_id"]})["error_code"] == "NOT_FOUND"
    assert mcp_server.execute_tool_locally(u1["id"], "track_order", {"order_id": order["order_id"]})["status"] == "PLACED"
    assert mcp_server.execute_tool_locally(u1["id"], "cancel_order", {"order_id": order["order_id"]})["status"] == "CANCELLED"


def test_turso_concurrent_confirmation_replay_protection(turso_env):
    db.init_db()
    user = db.create_user(email="race@turso.ai", name="Race", password="secret", city="Bengaluru", diet="veg", allergens=[], default_budget=500)
    commerce.add_to_cart(user["id"], "D0001", quantity=1)
    cid = commerce.preview_order(user["id"])["confirmation_id"]

    barrier = threading.Barrier(8)

    def attempt(_: int) -> str:
        barrier.wait()
        try:
            order = commerce.place_order(user["id"], cid)
            return f"OK:{order['order_id']}"
        except GuardrailViolation as exc:
            return f"BLOCKED:{exc.code}"

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(8)))

    wins = [r for r in results if r.startswith("OK:")]
    blocked = [r for r in results if r.startswith("BLOCKED:")]
    assert len(wins) == 1, f"Expected strictly 1 winning order, got {results}"
    assert len(blocked) == 7
    assert len(commerce.list_orders(user["id"])) == 1


def test_turso_bad_token_never_leaks_secret(turso_env, monkeypatch):
    bad_tok = "turso_wrong_secret_should_never_appear"
    monkeypatch.setattr(config, "TURSO_AUTH_TOKEN", bad_tok)
    with pytest.raises(Exception) as exc_info:
        with db.get_conn() as conn:
            conn.execute("SELECT 1")
    assert bad_tok not in str(exc_info.value)


def test_turso_base_url_sticky_routing_and_reset(tmp_path):
    """Verify Hrana v2 base_url redirects subsequent in-tx requests and resets after close."""
    hits_a: list[str] = []
    hits_b: list[str] = []
    shared_baton = "sticky_baton_123"
    node_b_url = ""

    class NodeAHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
            sql = body["requests"][0]["stmt"]["sql"]
            hits_a.append(sql)
            # On BEGIN IMMEDIATE, redirect follow-up baton requests to node B
            resp_obj: dict[str, Any] = {
                "baton": shared_baton if sql.startswith("BEGIN") else None,
                "base_url": node_b_url if sql.startswith("BEGIN") else None,
                "results": [{"type": "ok", "response": {"type": "execute", "result": {"cols": [], "rows": [], "affected_row_count": 0}}}],
            }
            data = json.dumps(resp_obj).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    class NodeBHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
            assert body.get("baton") == shared_baton
            sql = body["requests"][0]["stmt"]["sql"]
            hits_b.append(sql)
            is_close = any(r.get("type") == "close" for r in body["requests"])
            resp_obj = {
                "baton": None if is_close else shared_baton,
                "results": [{"type": "ok", "response": {"type": "execute", "result": {"cols": [], "rows": [], "affected_row_count": 1}}}]
                + ([{"type": "ok", "response": {"type": "close"}}] if is_close else []),
            }
            data = json.dumps(resp_obj).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv_a = ThreadingHTTPServer(("127.0.0.1", 0), NodeAHandler)
    srv_b = ThreadingHTTPServer(("127.0.0.1", 0), NodeBHandler)
    node_a_url = f"http://127.0.0.1:{srv_a.server_address[1]}"
    node_b_url = f"http://127.0.0.1:{srv_b.server_address[1]}"
    ta = threading.Thread(target=srv_a.serve_forever, daemon=True)
    tb = threading.Thread(target=srv_b.serve_forever, daemon=True)
    ta.start()
    tb.start()
    try:
        conn = db.TursoConnection(node_a_url, EXPECTED_TEST_TOKEN)
        try:
            conn.execute("BEGIN IMMEDIATE")
            assert conn._pipeline_url == f"{node_b_url}/v2/pipeline"
            conn.execute("INSERT INTO t VALUES (1)")
            conn.execute("COMMIT")
            # After close, pipeline URL must reset back to default node A
            assert conn._pipeline_url == f"{node_a_url}/v2/pipeline"
            assert conn._baton is None
            conn.execute("SELECT 1")
        finally:
            conn.close()
        assert hits_a == ["BEGIN IMMEDIATE", "SELECT 1"]
        assert hits_b == ["INSERT INTO t VALUES (1)", "COMMIT"]
    finally:
        srv_a.shutdown()
        srv_a.server_close()
        srv_b.shutdown()
        srv_b.server_close()


def test_turso_unexpected_baton_loss_during_tx():
    """Verify dropped baton during an active transaction raises and resets state."""
    step = {"n": 0}

    class DropBatonHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            step["n"] += 1
            if step["n"] == 1:
                resp_obj = {
                    "baton": "open_baton_1",
                    "base_url": None,
                    "results": [{"type": "ok", "response": {"type": "execute", "result": {"cols": [], "rows": [], "affected_row_count": 0}}}],
                }
            else:
                # Server unexpectedly drops baton mid-transaction
                resp_obj = {
                    "baton": None,
                    "base_url": None,
                    "results": [{"type": "ok", "response": {"type": "execute", "result": {"cols": [], "rows": [], "affected_row_count": 1}}}],
                }
            data = json.dumps(resp_obj).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), DropBatonHandler)
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        conn = db.TursoConnection(url, EXPECTED_TEST_TOKEN)
        try:
            conn.execute("BEGIN IMMEDIATE")
            assert conn._in_tx is True and conn._baton == "open_baton_1"
            with pytest.raises(sqlite3.OperationalError, match="closed unexpectedly"):
                conn.execute("INSERT INTO t VALUES (1)")
            assert conn._in_tx is False
            assert conn._baton is None
            assert conn._pipeline_url == conn._default_pipeline_url
        finally:
            conn.close()
    finally:
        srv.shutdown()
        srv.server_close()


def test_turso_begin_without_baton_raises_and_resets_state():
    """Verify initial BEGIN response with baton: null raises and never sets _in_tx."""

    class NullBeginBatonHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            resp_obj = {
                "baton": None,
                "base_url": None,
                "results": [{"type": "ok", "response": {"type": "execute", "result": {"cols": [], "rows": [], "affected_row_count": 0}}}],
            }
            data = json.dumps(resp_obj).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), NullBeginBatonHandler)
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        conn = db.TursoConnection(url, EXPECTED_TEST_TOKEN)
        try:
            with pytest.raises(sqlite3.OperationalError, match="did not return a baton"):
                conn.execute("BEGIN IMMEDIATE")
            assert conn._in_tx is False
            assert conn._baton is None
            assert conn._pipeline_url == conn._default_pipeline_url
        finally:
            conn.close()
    finally:
        srv.shutdown()
        srv.server_close()
