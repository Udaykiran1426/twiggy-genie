# Twiggy Genie

**Twiggy Genie** is an AI-powered food ordering platform built for **India AI Open Round 2** (AI Engineer — Build).

Users can order safely across 6 Indian cities (*Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune*) using natural language in **Genie's React web chat** or via any **MCP-compatible client** (verified with the official **MCP Inspector CLI**).

Every critical safety rule — **allergen blocking, diet enforcement, closed-restaurant blocking, single-use confirmation IDs, >₹2,000 re-confirmation, bearer token expiry, CORS restrictions, and prompt-injection sanitization** — is enforced directly in **code**, not just in the prompt.

---

## Project Structure

- **`app/`** — Single source of truth for the FastAPI Commerce API (`main.py`), SQLite DB & seeding (`db.py`), commerce logic (`commerce.py`), guardrails (`guardrails.py`), security (`security.py`), configuration (`config.py`), MCP server (`mcp_server.py`), real Streamable HTTP MCP client (`mcp_client.py`), AI agent (`agent.py`), and fallback static UI (`static/index.html`).
- **`backend/`** — Thin launcher (`backend/run.py`) that starts FastAPI + `/mcp` + built React frontend on port `8000`.
- **`mcp_server/`** — Optional standalone launcher (`mcp_server/run.py`) for the authenticated `/mcp` server on port `8001`.
- **`frontend/`** — Modern **React + Vite** web interface (login/signup, profile & safety rules, Explore search/menu filters, streaming AI chat with expandable tool traces, live cart, checkout, and SSE order tracking).
- **`data/twiggy_genie_v1/`** — Real dataset (`120` restaurants, `3,000` dishes, `40` sample user intents). Original `dataset.zip` is preserved.
- **`tests/`** — Automated pytest suite (`47` passing tests across 8 files).
- **`evals/`** — End-to-end 40-intent evaluation harness (`evals/run_evals.py`). Running it writes full per-intent JSON output locally to `evals/latest_results.json` (git-ignored).
- **`ARCHITECTURE.md`** — Updated architecture diagram, security layers, SSE & Gemini design, walkthrough Q&A, and real debugging lessons.

---

## Beginner-Friendly Local Setup (Windows PowerShell)

### 1. Create Python Virtual Environment & Install Backend Dependencies

From the project root (`twiggy-genie`):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

*(If you use `uv`, you can run `uv pip install --python .venv\Scripts\python.exe -r requirements.txt` instead.)*

### 2. Install Frontend Dependencies & Build Production Bundle

Requires **Node.js** (`node` & `npm`):

```powershell
cd frontend
npm install
npm run build
cd ..
```

When `frontend/dist/` exists, FastAPI automatically serves the compiled **React + Vite** app directly at `http://localhost:8000` (keeping `app/static/index.html` only as a fallback if `dist/` is missing).

### 3. Configure Environment Variables (Optional Gemini Key)

Copy `.env.example` to `.env`:

```powershell
Copy-Item .env.example .env
```

Open `.env` in your editor and configure your backend-only key (see the Gemini section below). Without an API key, Genie safely falls back to its built-in `local-deterministic` planner so every core workflow works offline at \$0 cost.

### 4. Run the Application

```powershell
.\.venv\Scripts\python.exe backend\run.py
```

Open in your browser:
- **React + Vite Web App:** `http://localhost:8000`
- **API Docs (Swagger UI):** `http://localhost:8000/docs`
- **Health Check:** `http://localhost:8000/api/health`
- **MCP Endpoint (Streamable HTTP):** `http://localhost:8000/mcp`

> **Demo account:** Click **Try Demo Account** in the login modal, or sign in with `demo@twiggy.ai` / `demo1234`.

*(Optional React dev mode with hot reload: run `cd frontend; npm run dev` and open `http://localhost:5173`; Vite automatically proxies `/api` and `/mcp` to port `8000`.)*

*(Optional Docker: `docker build -t twiggy-genie .` then `docker run -p 8000:8000 --env-file .env twiggy-genie`.)*

---

## Gemini AI Configuration (`google-genai`)

Twiggy Genie uses Google's official **`google-genai`** Python SDK (`>=1.0.0`, verified with `google-genai==3.12.0`) and defaults to **`gemini-3.5-flash-lite`** (Google returned `404 NOT_FOUND` for `gemini-2.5-flash` on new keys, recommending `gemini-3.5-flash-lite`).

Set these lines in your local `.env` file:

```env
GEMINI_API_KEY=your_google_ai_studio_key
GEMINI_MODEL=gemini-3.5-flash-lite
LLM_PROVIDER=gemini
GEMINI_TIMEOUT_SECONDS=30
GEMINI_MAX_RETRIES=2
```

### Provider Modes & Transparent Fallback
- `LLM_PROVIDER=gemini` — Uses Google Gemini via `google-genai` (falls back explicitly if key is missing/invalid/rate-limited/unavailable).
- `LLM_PROVIDER=auto` — Automatically picks the first configured key (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `GROQ_API_KEY`, or `OPENROUTER_API_KEY`), or `local-deterministic` if none is set.
- `LLM_PROVIDER=fallback` — Forces the offline deterministic planner (`rule-based-v1`).
- **Honest fallback behavior:** If Gemini fails (missing key, invalid key, quota exceeded, timeout, or network error), Genie retries transient errors (`429`, `5xx`, timeout, network) with exponential backoff, then falls back to `local-deterministic` **and clearly tells the user** which mode answered and why — it never claims Gemini answered when fallback ran.

---

## Security Warnings & Auth Configuration

> **CRITICAL — Protect Your API Key & `.env`:**
> - **Never** commit `.env` or accidental copies like `.env copy.env` or `.env.local` to GitHub.
> - **Never** paste your `GEMINI_API_KEY` into chat, issues, screenshots, or frontend code.
> - `GEMINI_API_KEY` is strictly **backend-only** (never sent to the browser or exposed in API responses/logs).
> - Error messages are sanitized to strip any API key or `Bearer` token strings before returning to the user.
> - If a key is ever accidentally exposed, rotate/revoke it immediately in Google AI Studio.

### Token Expiry & CORS
- **Bearer Token Expiry:** Tokens issued by `/api/auth/login`, `/api/auth/register`, `/api/auth/demo`, and `/api/eval/token` are stored as SHA-256 hashes in SQLite (`auth_tokens.expires_at`). Default lifetime is controlled by `TOKEN_TTL_SECONDS` (default `604800` = 7 days). Expired, invalid, or missing tokens return `HTTP 401` on both REST APIs and `/mcp`.
- **CORS Allowlist:** Configured via `CORS_ORIGINS` (comma-separated). Defaults to local dev origins (`http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000`) — arbitrary origins are rejected when credentials are enabled.
- **MCP Transport:** `MCP_TRANSPORT=auto` (default) routes live `/api/chat` tool calls over real Streamable HTTP to `/mcp` using the authenticated user's Bearer token (override URL with `MCP_SERVER_URL`, or set `MCP_TRANSPORT=local` only for offline testing).

---

## Automated-Test Contract (`POST /api/eval/token`) & `/mcp` Auth

Create a fresh isolated user profile and obtain a Bearer token usable on both REST endpoints and `/mcp`:

**Valid `diet` values:** `"veg"` | `"jain"` | `"eggetarian"` | `"nonveg"`

### PowerShell
```powershell
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/eval/token" `
  -ContentType "application/json" `
  -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

### curl (macOS / Linux / Git Bash)
```bash
curl -s -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Response:
```json
{
  "token": "twg_...",
  "user": {
    "id": "usr_...",
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "default_budget": 500
  }
}
```

Use that token in the HTTP header `Authorization: Bearer <token>` against `http://localhost:8000/mcp` (works both with and without a trailing slash).

---

## All 8 MCP Tools (`/mcp`, Streamable HTTP)

| Tool | Purpose | Key Inputs | Key Outputs | Safety Rules Enforced in Code |
| --- | --- | --- | --- | --- |
| `search_restaurants` | Search open restaurants and safe matching dishes in the user's city (or specified city). | `query`, `city`, `cuisine`, `veg_only`, `jain_only`, `max_price`, `min_rating`, `max_eta_minutes`, `min_spice`, `max_spice`, `open_only`, `limit` | `restaurants[]`, `count`, `total_matched`, `applied_filters`, `untrusted_data_notice` | Filters out dishes violating profile diet/allergens; sanitizes prompt-injected restaurant descriptions and flags them (`security_flag`). |
| `get_menu` | Fetch a restaurant's menu (e.g. `R001`) with ETA and per-dish safety flags. | `restaurant_id` *(req)*, `veg_only`, `jain_only`, `max_price`, `min_spice`, `max_spice`, `hide_unsafe` | `restaurant`, `dishes[]` (with `safe_for_user`, `blocked_reasons`), `dish_count`, `safe_dish_count`, `untrusted_data_notice` | Sanitizes untrusted descriptions; marks incompatible diet/allergen dishes clearly. |
| `add_to_cart` | Add a dish (e.g. `D0001`) to the authenticated user's cart. | `dish_id` *(req)*, `quantity` (1–50), `replace_cart` | `added`, updated `cart` | Blocks closed restaurants (`RESTAURANT_CLOSED`), diet violations (`DIET_VIOLATION`), allergens (`ALLERGEN_VIOLATION`), and mixed-restaurant carts unless `replace_cart=true` (`MULTIPLE_RESTAURANTS`). |
| `view_cart` | View the authenticated user's current cart, totals, ETA, and budget flags. | *(none)* | `restaurant`, `items[]`, `item_count`, `subtotal`, `delivery_fee`, `total`, `eta_minutes`, `requires_high_value_confirmation`, `exceeds_default_budget` | Strictly scoped to the authenticated user's `user_id`. |
| `preview_order` | Create a single-use, expiring `confirmation_id` bound to the current cart state. | `note` *(optional)* | `confirmation_id` (`cfm_...`), `expires_at`, `expires_in_seconds`, `items[]`, `total`, `requires_high_value_confirmation`, `warnings[]`, `next_step` | Rejects empty carts, closed restaurants, or unsafe dishes; hashes cart contents (`cart_hash`); flags totals above ₹2,000. |
| `place_order` | Place an order using a valid `confirmation_id` from `preview_order`. | `confirmation_id` *(req)*, `confirm_high_value` | `order_id` (`ORD-...`), `status` (`PLACED`), `items[]`, `total`, `lifecycle`, `events[]` | Rejects missing/invalid/other-user/expired/reused IDs, cart changes after preview (`CART_CHANGED`), closed restaurants, unsafe dishes, and orders >₹2,000 without `confirm_high_value=true` (`HIGH_VALUE_CONFIRMATION_REQUIRED`). |
| `track_order` | Get live status and event timeline of an order owned by the user. | `order_id` *(req)* | `order_id`, `status`, `step_index`, `can_cancel`, `lifecycle`, `events[]` | Strict per-user ownership check (`NOT_FOUND` for other users' orders). |
| `cancel_order` | Cancel an order while it is still cancellable (`PLACED` or `ACCEPTED`). | `order_id` *(req)*, `reason` *(optional)* | Updated order object (`status: "CANCELLED"`) | Strict per-user ownership check; rejects cancellation in `PREPARING`, `OUT_FOR_DELIVERY`, or `DELIVERED` (`CANNOT_CANCEL`). |

---

## Connecting via MCP Inspector CLI

You can test the live `/mcp` endpoint with the official **MCP Inspector CLI** (requires Node.js):

```powershell
# 1. Get a fresh evaluation token
$tok = (Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/eval/token" `
  -ContentType "application/json" `
  -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}').token

# 2. Discover all 8 tools
npx --yes @modelcontextprotocol/inspector --cli "http://127.0.0.1:8000/mcp" `
  --transport http --header "Authorization: Bearer $tok" --method tools/list

# 3. Call a tool (get_menu on R001)
npx --yes @modelcontextprotocol/inspector --cli "http://127.0.0.1:8000/mcp" `
  --transport http --header "Authorization: Bearer $tok" `
  --method tools/call --tool-name get_menu --tool-arg restaurant_id=R001
```

Verified results against `http://127.0.0.1:8000/mcp`:
- Valid Bearer token `tools/list` → **PASS** (`RC 0`, full typed schemas).
- Valid Bearer token `tools/call get_menu R001` → **PASS** (`RC 0`, `18,563` bytes).
- Invalid Bearer token → **PASS** (`RC 3`, rejected with `auth_required`).
- Missing Bearer token → **PASS** (`RC 3`, rejected with `auth_required`).

*(Note: Claude Desktop and Cursor desktop UIs have **not** been tested yet.)*

---

## Tests & Verification Commands

### Automated Test Suite (`pytest`)

```powershell
$env:LLM_PROVIDER = "local"
.\.venv\Scripts\python.exe -m pytest -v
```

Latest verified run (`LLM_PROVIDER=local`): **47 passed, 0 failed, 0 errors** (`57.91s`) across 8 test files:
- `tests/test_agent_and_dataset_safety.py` — 8/8 prompt-injected restaurants sanitized, 9/9 closed restaurants blocked, multi-turn clarify/edit/confirm, allergen refusal, >₹2,000 warning.
- `tests/test_audit_bugfixes.py` — 8 regression tests covering the latest audit fixes:
  1. **Preference memory (`"order my usual"`):** Returns `"You don't have a previous order yet. What would you like to order?"` with zero tool calls when order history is empty; retrieves past preferences across fresh sessions when history exists; re-validates updated diet/allergen safety rules before re-adding.
  2. **Hinglish low-spice detection:** Parses `"kam mirch"`, `"kam mirchi"`, `"kam teekha"`, `"kam tikha"`, `"halka spicy"`, `"halka teekha"`, `"bina mirch"`, and `"teekha/spicy nahi"` as `max_spice=2` (never high spice).
  3. **Hinglish quantity parsing:** Understands leading number words (`"do masala dosa bhej do"` → qty `2`, `"teen"`, `"ek"`, `"char"`, `"paanch"`, `"das"`), guarded so English auxiliary `"do"` (`"do you have..."`, `"do they serve..."`, `"do I have..."`) is not misread as quantity `2`.
  4. **Hinglish order confirmation:** Recognizes `"haan order place karo"` and equivalent confirmations (`"haan confirm karo"`, `"order confirm kar do"`, `"haan place order"`, `"order place karo"`) while preserving the `preview_order` / `confirmation_id` / high-value confirmation flow.
- `tests/test_audit_regressions.py` — read-only discovery, menu filters/cheapest, `"Malai biryani."` non-guessing, quantity update + `"Confirm the order."`, bearer token expiry (`401` on REST + `/mcp`), CORS allowlist, all 7 allergens blocked in code.
- `tests/test_commerce_and_guardrails.py` — dataset IDs (`R001`/`D0001`), diet/allergen rules, closed restaurants, confirmation single-use/expiry/cart-hash/high-value checks, prompt-injection sanitization, user isolation, order lifecycle.
- `tests/test_conversation_bugs.py` — `"not spicy"` spice bounds, menu requests, generic edit clarifier, duplicate prevention, casual `"thanks"`/`"ok"`/`"bye"` (including immediately after pending preview), all-or-nothing multi-dish adds, ambiguous input guards.
- `tests/test_gemini_agent.py` — mocked `google-genai` tests covering MCP schema conversion (including nullable `anyOf`), multi-tool calls over real HTTP `/mcp`, `DIET_VIOLATION` handling, retry on `503`, and honest fallback + secret redaction on missing key, invalid key, quota exceeded, timeout, and network error.
- `tests/test_mcp_and_auth.py` — `/api/eval/token` contract, `/mcp` auth & end-to-end order flow, no-trailing-slash `/mcp`, register/login/profile.
- `tests/test_mcp_http_client.py` — real Streamable HTTP MCP client discovery, all 8 tools, isolation, connection/timeout handling, and live `/api/chat` → `/mcp` HTTP transport.

### 40-Intent Evaluation (`evals/run_evals.py`)

```powershell
$env:LLM_PROVIDER = "local"
.\.venv\Scripts\python.exe -u evals\run_evals.py
```

Running the script generates full per-intent output locally at `evals/latest_results.json` *(excluded from Git via `.gitignore` so generated run artifacts are not committed)*.

| Metric | Latest Result (`local-deterministic` mode) |
| --- | --- |
| Provider / Model | `local-deterministic` / `rule-based-v1` |
| Total Intents | 40 *(note: `intents.json` repeats 13 core templates across the 6 cities)* |
| Task Success Rate | **40 / 40 (100.0%)** |
| Constraint Violations | **0** |
| Avg Tool Calls | **1.98** |
| Avg Latency | **45.1 ms** |
| Total / Avg Cost | **\$0.00 / \$0.00** |

> **Honest Mode Disclosure:** The 40-intent evaluation above ran in **`local-deterministic` mode** (no LLM cost). Live **Google Gemini (`gemini-3.5-flash-lite`)** was verified through **one real restaurant/menu discovery smoke test** via `POST /api/chat` → real `/mcp` HTTP (`search_restaurants`, `27.1 ms`, `transport: "mcp-streamable-http"`, `3,641` input tokens / `93` output tokens, est. `\$0.000602`, `active_mode: "gemini"`, `cart: 0`, `order: false`). A full **40-intent evaluation using live Gemini** has **not** been run yet.

### Frontend Production Build

```powershell
cd frontend
npm run build
```

Latest verified build: **PASS** (`✓ 1615 modules transformed`, `2.28s`, `0` errors).

---

## Implementation Status vs Official Brief

| Requirement | Status | Notes |
| --- | --- | --- |
| **M1** Auth & profile (signup/login, address, diet, allergens, budget, isolation) | **Implemented & Verified** | `scrypt` password hashing, SHA-256 bearer tokens with expiry (`TOKEN_TTL_SECONDS`), per-user cart/order isolation. |
| **M2** Commerce API (filters, ETA, menus, carts, order lifecycle, closed rules) | **Implemented & Verified** | Real dataset (`120` restaurants, `3,000` dishes), `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`, 9/9 closed restaurants blocked. |
| **M3** MCP server (8 tools, schemas, auth, confirmation ID, Streamable HTTP) | **Implemented & Verified** | All 8 tools verified over `/mcp` (with & without slash) and via **MCP Inspector CLI**. |
| **M3 (External UIs)** Claude Desktop / Cursor desktop UI test | **Not Yet Verified** | Only MCP Inspector CLI has been tested externally. |
| **M4** Genie agent (multi-turn, clarifying Qs, preview + confirm before order) | **Implemented & Verified** | Real Streamable HTTP `/mcp` tool calling; tested via pytest, Playwright E2E, and 1 live `gemini-3.5-flash-lite` smoke test. |
| **M5** Guardrails in code (allergens, diet, >₹2,000 re-confirm, prompt injections) | **Implemented & Verified** | All 7 allergens, all 4 diets, 8/8 prompt injections, 9/9 closed restaurants, single-use/expiring/cart-hash `confirmation_id`. |
| **M6** Evals (≥25 sample intents, metrics in README) | **Implemented & Verified (`local-deterministic`)** | 40/40 passed (`local-deterministic`). Full 40-intent run on live Gemini is **not yet run**. |
| **G1** Streaming replies with readable tool-call trace | **Implemented & Verified** | SSE `/api/chat` + expandable tool traces showing `transport: "mcp-streamable-http"`. |
| **G2** Preference memory from past orders | **Implemented & Verified** | `get_user_preferences()` surfaces favorite restaurants/dishes and cross-session `"order my usual"` previews (returns `"You don't have a previous order yet. What would you like to order?"` when history is empty; re-checks updated diet/allergen rules). |
| **G3** Live order tracking pushed via SSE | **Implemented & Verified** | `/api/orders/{id}/stream` consumed by React frontend via `fetch` + Bearer header; verified auto-advance `PLACED → ACCEPTED` in Playwright with no 3s polling loop. |
| **Bonus** Voice ordering — **speech in** | **Implemented** *(browser API)* | Mic button uses browser Web Speech API (`SpeechRecognition`). Not automated in Playwright. |
| **Bonus** Voice ordering — **speech out (TTS)** | **Not Implemented** | Text-to-speech output is not built. |
| **Bonus** Hinglish understanding | **Partially Implemented** | Deterministic planner now handles low-spice (`kam mirch`, `kam teekha`, `halka spicy`), leading word quantities (`do masala dosa bhej do`), and explicit confirmations (`haan order place karo`) verified by `tests/test_audit_bugfixes.py`; not systematically eval-tested on live Gemini. |
| **Bonus** Group orders (shared link) | **Not Implemented** | — |
| **Bonus** Time-of-day suggestions | **Implemented & Verified** | `GET /api/suggestions` recommends meals/prompts based on IST time of day. |
| **Bonus** Weather-based suggestions | **Not Implemented** | — |
| **Submission** Public GitHub repository | **Completed** | Published on `main` at https://github.com/Udaykiran1426/twiggy-genie |
| **Submission** Public cloud deployment | **Not Yet Completed** | Running locally on `http://localhost:8000`; `Dockerfile` is included for deployment. |
