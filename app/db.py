from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from app.config import CITY_COORDS, DATA_DIR, DB_PATH, DEFAULT_BUDGET, DEFAULT_CITY, TOKEN_TTL_SECONDS
from app.guardrails import normalize_allergens, normalize_diet
from app.security import generate_bearer_token, hash_password, hash_token

_lock = threading.RLock()
_initialized_paths: set[str] = set()

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    address TEXT NOT NULL,
    city TEXT NOT NULL,
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    diet TEXT NOT NULL DEFAULT 'veg',
    allergens_json TEXT NOT NULL DEFAULT '[]',
    default_budget INTEGER NOT NULL DEFAULT 500,
    is_eval INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_tokens (
    id TEXT PRIMARY KEY,
    token_hash TEXT UNIQUE NOT NULL,
    user_id TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT 'default',
    created_at REAL NOT NULL,
    expires_at REAL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS restaurants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    cuisine TEXT NOT NULL,
    description TEXT NOT NULL,
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    rating REAL NOT NULL,
    open_hours TEXT NOT NULL,
    is_open INTEGER NOT NULL,
    price_band INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS dishes (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT NOT NULL,
    name TEXT NOT NULL,
    veg_type TEXT NOT NULL,
    jain_friendly INTEGER NOT NULL,
    spice_level INTEGER NOT NULL,
    allergens_json TEXT NOT NULL,
    price REAL NOT NULL,
    prep_minutes INTEGER NOT NULL,
    rating REAL NOT NULL,
    FOREIGN KEY (restaurant_id) REFERENCES restaurants(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_restaurants_city ON restaurants(city);
CREATE INDEX IF NOT EXISTS idx_restaurants_cuisine ON restaurants(cuisine);
CREATE INDEX IF NOT EXISTS idx_dishes_restaurant ON dishes(restaurant_id);
CREATE INDEX IF NOT EXISTS idx_dishes_veg ON dishes(veg_type);
CREATE INDEX IF NOT EXISTS idx_dishes_price ON dishes(price);

CREATE TABLE IF NOT EXISTS cart_items (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    dish_id TEXT NOT NULL,
    restaurant_id TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    added_at REAL NOT NULL,
    UNIQUE(user_id, dish_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (dish_id) REFERENCES dishes(id) ON DELETE CASCADE,
    FOREIGN KEY (restaurant_id) REFERENCES restaurants(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS order_previews (
    confirmation_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    cart_hash TEXT NOT NULL,
    restaurant_id TEXT NOT NULL,
    total_amount REAL NOT NULL,
    subtotal REAL NOT NULL,
    delivery_fee REAL NOT NULL,
    item_count INTEGER NOT NULL,
    delivery_address TEXT NOT NULL,
    eta_minutes INTEGER NOT NULL,
    requires_high_value_confirmation INTEGER NOT NULL DEFAULT 0,
    expires_at REAL NOT NULL,
    used INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    restaurant_id TEXT NOT NULL,
    restaurant_name TEXT NOT NULL,
    confirmation_id TEXT NOT NULL,
    status TEXT NOT NULL,
    items_json TEXT NOT NULL,
    subtotal REAL NOT NULL,
    delivery_fee REAL NOT NULL,
    total_amount REAL NOT NULL,
    delivery_address TEXT NOT NULL,
    eta_minutes INTEGER NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    cancelled_at REAL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);

CREATE TABLE IF NOT EXISTS order_events (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    status TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at REAL NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_order_events_order ON order_events(order_id);

CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    tool_calls_json TEXT NOT NULL DEFAULT '[]',
    created_at REAL NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chat_user_session ON chat_messages(user_id, session_id);
"""


def get_db_path() -> Path:
    return Path(DB_PATH)


@contextmanager
def get_conn(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    path = Path(db_path) if db_path else get_db_path()
    conn = sqlite3.connect(str(path), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
    finally:
        conn.close()


def init_db(db_path: Path | None = None, data_dir: Path | None = None, force_seed: bool = False) -> None:
    path = Path(db_path) if db_path else get_db_path()
    key = str(path.resolve())
    with _lock:
        if key in _initialized_paths and not force_seed and path.exists():
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with get_conn(path) as conn:
            conn.executescript(SCHEMA_SQL)
            # Backward-compatible migration: add expires_at to existing auth_tokens tables
            tok_cols = [r[1] for r in conn.execute("PRAGMA table_info(auth_tokens)").fetchall()]
            if "expires_at" not in tok_cols:
                conn.execute("ALTER TABLE auth_tokens ADD COLUMN expires_at REAL")
            count_r = conn.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0]
            count_d = conn.execute("SELECT COUNT(*) FROM dishes").fetchone()[0]
            if force_seed or count_r == 0 or count_d == 0:
                _seed_dataset(conn, Path(data_dir) if data_dir else DATA_DIR)
            _ensure_demo_user(conn)
        _initialized_paths.add(key)


def _seed_dataset(conn: sqlite3.Connection, data_dir: Path) -> None:
    restaurants_file = data_dir / "restaurants.json"
    dishes_file = data_dir / "dishes.json"
    if not restaurants_file.exists() or not dishes_file.exists():
        raise FileNotFoundError(f"Dataset files not found in {data_dir}. Expected restaurants.json and dishes.json.")
    restaurants = json.loads(restaurants_file.read_text(encoding="utf-8"))
    dishes = json.loads(dishes_file.read_text(encoding="utf-8"))

    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.executemany(
            """
            INSERT OR REPLACE INTO restaurants
            (id, name, city, cuisine, description, lat, lng, rating, open_hours, is_open, price_band)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["id"], r["name"], r["city"], r["cuisine"], r.get("description", ""),
                    float(r["lat"]), float(r["lng"]), float(r["rating"]),
                    r.get("open_hours", "10:00-23:00"), 1 if r.get("is_open", True) else 0,
                    int(r.get("price_band", 2)),
                )
                for r in restaurants
            ],
        )
        conn.executemany(
            """
            INSERT OR REPLACE INTO dishes
            (id, restaurant_id, name, veg_type, jain_friendly, spice_level, allergens_json, price, prep_minutes, rating)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    d["id"], d["restaurant_id"], d["name"], d["veg_type"],
                    1 if d.get("jain_friendly", False) else 0, int(d.get("spice_level", 1)),
                    json.dumps(normalize_allergens(d.get("allergens", []))),
                    float(d["price"]), int(d.get("prep_minutes", 15)), float(d.get("rating", 4.0)),
                )
                for d in dishes
            ],
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def _ensure_demo_user(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT id FROM users WHERE email = ?", ("demo@twiggy.ai",)).fetchone():
        return
    lat, lng = CITY_COORDS["Bengaluru"]
    conn.execute(
        """
        INSERT OR IGNORE INTO users
        (id, email, name, password_hash, address, city, lat, lng, diet, allergens_json, default_budget, is_eval, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
        """,
        (
            "usr_demo_twiggy", "demo@twiggy.ai", "Aarav (Demo)", hash_password("demo1234"),
            "12th Main, Indiranagar, Bengaluru", "Bengaluru", lat, lng, "veg",
            json.dumps(["peanut"]), 400, time.time(),
        ),
    )


def create_user(
    *, email: str, name: str, password: str, address: str | None = None,
    city: str = DEFAULT_CITY, diet: str = "veg", allergens: list[str] | None = None,
    default_budget: int = DEFAULT_BUDGET, is_eval: bool = False,
) -> dict[str, Any]:
    init_db()
    clean_city = city.strip().title() if city else DEFAULT_CITY
    if clean_city not in CITY_COORDS:
        for known in CITY_COORDS:
            if known.lower() == clean_city.lower():
                clean_city = known
                break
        else:
            clean_city = DEFAULT_CITY
    lat, lng = CITY_COORDS[clean_city]
    clean_diet = normalize_diet(diet)
    clean_allergens = normalize_allergens(allergens)
    clean_address = (address or "").strip() or f"Central Avenue, {clean_city}"
    user_id = f"usr_{uuid.uuid4().hex[:16]}"
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO users
            (id, email, name, password_hash, address, city, lat, lng, diet, allergens_json, default_budget, is_eval, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id, email.strip().lower(), name.strip() or "Twiggy User",
                hash_password(password), clean_address, clean_city, lat, lng,
                clean_diet, json.dumps(clean_allergens), max(50, int(default_budget or DEFAULT_BUDGET)),
                1 if is_eval else 0, time.time(),
            ),
        )
    return get_user_by_id(user_id)  # type: ignore[return-value]


def issue_token(user_id: str, label: str = "session", ttl_seconds: int | None = None) -> str:
    init_db()
    raw_token = generate_bearer_token()
    now = time.time()
    ttl = TOKEN_TTL_SECONDS if ttl_seconds is None else int(ttl_seconds)
    expires_at = now + max(1, ttl)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO auth_tokens (id, token_hash, user_id, label, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
            (f"tok_{uuid.uuid4().hex[:12]}", hash_token(raw_token), user_id, label, now, expires_at),
        )
    return raw_token


def get_user_by_token(raw_token: str | None) -> dict[str, Any] | None:
    if not raw_token:
        return None
    init_db()
    th = hash_token(raw_token)
    now = time.time()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT u.* FROM users u JOIN auth_tokens t ON t.user_id = u.id WHERE t.token_hash = ? AND (t.expires_at IS NULL OR t.expires_at >= ?)",
            (th, now),
        ).fetchone()
    return _row_to_user(row) if row else None


def get_user_by_email(email: str) -> dict[str, Any] | None:
    init_db()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()
    return _row_to_user(row, include_secret=True) if row else None


def get_user_by_id(user_id: str) -> dict[str, Any] | None:
    init_db()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return _row_to_user(row) if row else None


def update_user_profile(
    user_id: str, *, name: str | None = None, address: str | None = None,
    city: str | None = None, diet: str | None = None,
    allergens: list[str] | None = None, default_budget: int | None = None,
) -> dict[str, Any]:
    init_db()
    current = get_user_by_id(user_id)
    if not current:
        raise ValueError("User not found.")
    new_name = name.strip() if isinstance(name, str) and name.strip() else current["name"]
    new_city = current["city"]
    new_lat, new_lng = current["lat"], current["lng"]
    if city:
        for known, coords in CITY_COORDS.items():
            if known.lower() == city.strip().lower():
                new_city = known
                new_lat, new_lng = coords
                break
    new_address = address.strip() if isinstance(address, str) and address.strip() else current["address"]
    new_diet = normalize_diet(diet) if diet is not None else current["diet"]
    new_allergens = normalize_allergens(allergens) if allergens is not None else current["allergens"]
    new_budget = max(50, int(default_budget)) if default_budget is not None else current["default_budget"]
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE users
            SET name = ?, address = ?, city = ?, lat = ?, lng = ?, diet = ?, allergens_json = ?, default_budget = ?
            WHERE id = ?
            """,
            (new_name, new_address, new_city, new_lat, new_lng, new_diet, json.dumps(new_allergens), new_budget, user_id),
        )
    return get_user_by_id(user_id)  # type: ignore[return-value]


def _row_to_user(row: sqlite3.Row, include_secret: bool = False) -> dict[str, Any]:
    data = {
        "id": row["id"], "email": row["email"], "name": row["name"],
        "address": row["address"], "city": row["city"], "lat": float(row["lat"]),
        "lng": float(row["lng"]), "diet": row["diet"],
        "allergens": json.loads(row["allergens_json"]),
        "default_budget": int(row["default_budget"]),
        "is_eval": bool(row["is_eval"]), "created_at": float(row["created_at"]),
    }
    if include_secret:
        data["password_hash"] = row["password_hash"]
    return data
