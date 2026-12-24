# Backend (`backend/`)

This folder provides the clean launcher ([run.py](run.py)) for the **Twiggy Genie FastAPI Commerce API**.

To keep a single source of truth (no duplicated code), the core Python modules live in `../app/`:

- `app/main.py` — FastAPI routes, SSE chat/order streams, `/mcp` mount
- `app/db.py` — SQLite schema and real dataset seeding from `data/twiggy_genie_v1/`
- `app/commerce.py` — search filters, ETA math, carts, confirmation IDs, order lifecycle simulator
- `app/guardrails.py` — diet, allergen, closed-restaurant, high-value (>₹2,000), and prompt-injection checks
- `app/security.py` — scrypt password hashing and SHA-256 bearer token storage
- `app/agent.py` — streaming AI agent (supports Gemini/OpenAI/Groq/OpenRouter + local deterministic fallback)

## Run

From the project root:

```powershell
.\.venv\Scripts\python.exe backend\run.py
```

The API docs will be available at `http://localhost:8000/docs`.
