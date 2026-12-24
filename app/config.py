from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = Path(os.getenv("TWIGGY_DATA_DIR", str(BASE_DIR / "data" / "twiggy_genie_v1")))
DB_PATH = Path(os.getenv("TWIGGY_DB_PATH", str(BASE_DIR / "twiggy.db")))

# Optional Turso (libSQL) HTTP configuration for stateless hosting (e.g. Vercel).
# When TURSO_DATABASE_URL is unset, Twiggy Genie uses local SQLite at TWIGGY_DB_PATH.
TURSO_DATABASE_URL = os.getenv("TURSO_DATABASE_URL", "").strip()
TURSO_AUTH_TOKEN = os.getenv("TURSO_AUTH_TOKEN", "").strip()
TURSO_TIMEOUT_SECONDS = float(os.getenv("TURSO_TIMEOUT_SECONDS", "20"))

HIGH_VALUE_THRESHOLD_INR = int(os.getenv("HIGH_VALUE_THRESHOLD_INR", "2000"))
CONFIRMATION_TTL_SECONDS = int(os.getenv("CONFIRMATION_TTL_SECONDS", "300"))
ORDER_STEP_SECONDS = float(os.getenv("ORDER_STEP_SECONDS", "8"))
TOKEN_TTL_SECONDS = int(os.getenv("TOKEN_TTL_SECONDS", str(7 * 86400)))
MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "").strip()
MCP_TRANSPORT = os.getenv("MCP_TRANSPORT", "auto").strip().lower()
CORS_ORIGINS: list[str] = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000",
    ).split(",")
    if o.strip()
]

CITY_COORDS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}

DEFAULT_CITY = "Bengaluru"
DEFAULT_BUDGET = 500
MAX_ITEM_QTY = 50

ORDER_LIFECYCLE = [
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
]

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "").strip()
GEMINI_TIMEOUT_SECONDS = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "30"))
GEMINI_MAX_RETRIES = int(os.getenv("GEMINI_MAX_RETRIES", "2"))
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "auto").strip().lower()
LLM_MODEL = os.getenv("LLM_MODEL", "").strip()

MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.0-flash": (0.10, 0.40),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1-mini": (0.40, 1.60),
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "default": (0.15, 0.60),
}
