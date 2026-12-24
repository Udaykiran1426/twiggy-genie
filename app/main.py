from __future__ import annotations

import asyncio
import json
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import agent, commerce, db
from app.config import CITY_COORDS, CORS_ORIGINS, DEFAULT_BUDGET, DEFAULT_CITY, HIGH_VALUE_THRESHOLD_INR, MCP_SERVER_URL, MCP_TRANSPORT, ORDER_LIFECYCLE
from app.guardrails import GuardrailViolation, normalize_allergens, normalize_diet
from app.mcp_server import create_mcp_asgi_app, mcp
from app.security import extract_bearer_token, verify_password

STATIC_DIR = Path(__file__).resolve().parent / "static"
FRONTEND_DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"
mcp_auth_app, mcp_starlette_app = create_mcp_asgi_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Genie API & MCP Server", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(GuardrailViolation)
async def guardrail_exception_handler(request: Request, exc: GuardrailViolation):
    status_map = {
        "UNAUTHORIZED": 401, "NOT_FOUND": 404, "EMPTY_CART": 400, "INVALID_QUANTITY": 400,
        "CANNOT_CANCEL": 409, "MULTIPLE_RESTAURANTS": 409, "RESTAURANT_CLOSED": 409,
        "DIET_VIOLATION": 422, "ALLERGEN_VIOLATION": 422, "MISSING_CONFIRMATION_ID": 400,
        "INVALID_CONFIRMATION_ID": 400, "CONFIRMATION_EXPIRED": 409,
        "CONFIRMATION_ALREADY_USED": 409, "CART_CHANGED": 409,
        "HIGH_VALUE_CONFIRMATION_REQUIRED": 409,
    }
    return JSONResponse(status_code=status_map.get(exc.code, 400), content={"error_code": exc.code, "message": exc.message, "details": exc.details})


def get_current_user(authorization: str | None = Header(default=None), token: str | None = Query(default=None)) -> dict[str, Any]:
    raw = extract_bearer_token(authorization) or token
    user = db.get_user_by_token(raw)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or missing bearer token.")
    return user


class EvalTokenRequest(BaseModel):
    diet: str = Field(default="veg")
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(default=DEFAULT_CITY)
    budget: int = Field(default=DEFAULT_BUDGET)
    name: str | None = None
    address: str | None = None


class RegisterRequest(BaseModel):
    email: str
    password: str
    name: str = "Twiggy User"
    address: str | None = None
    city: str = DEFAULT_CITY
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list)
    default_budget: int = DEFAULT_BUDGET


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    name: str | None = None
    address: str | None = None
    city: str | None = None
    diet: str | None = None
    allergens: list[str] | None = None
    default_budget: int | None = None


class CartAddRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart: bool = False


class CartUpdateRequest(BaseModel):
    quantity: int = Field(ge=0, le=50)


class PreviewOrderRequest(BaseModel):
    note: str | None = None


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


class CancelOrderRequest(BaseModel):
    reason: str | None = None


class ChatRequest(BaseModel):
    message: str
    session_id: str = "default"


@app.get("/api/health")
def health():
    db.init_db()
    with db.get_conn() as conn:
        r_count = conn.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0]
        d_count = conn.execute("SELECT COUNT(*) FROM dishes").fetchone()[0]
    return {"status": "ok", "restaurants": r_count, "dishes": d_count, "agent": agent.get_agent_info(), "mcp_endpoint": "/mcp", "high_value_threshold_inr": HIGH_VALUE_THRESHOLD_INR}


@app.get("/api/meta")
def meta():
    db.init_db()
    with db.get_conn() as conn:
        cuisines = [r[0] for r in conn.execute("SELECT DISTINCT cuisine FROM restaurants ORDER BY cuisine").fetchall()]
    return {"cities": list(CITY_COORDS.keys()), "cuisines": cuisines, "diets": ["veg", "jain", "eggetarian", "nonveg"], "allergens": ["peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish"], "order_lifecycle": ORDER_LIFECYCLE, "high_value_threshold_inr": HIGH_VALUE_THRESHOLD_INR, "agent": agent.get_agent_info()}


@app.post("/api/eval/token")
def create_eval_token(body: EvalTokenRequest):
    user = db.create_user(email=f"eval_{uuid.uuid4().hex[:12]}@eval.twiggy.ai", name=body.name or f"Eval User ({normalize_diet(body.diet)})", password=uuid.uuid4().hex, address=body.address, city=body.city or DEFAULT_CITY, diet=body.diet, allergens=normalize_allergens(body.allergens), default_budget=max(50, int(body.budget or DEFAULT_BUDGET)), is_eval=True)
    return {"token": db.issue_token(user["id"], label="eval"), "user": user}


@app.post("/api/auth/register")
def register(body: RegisterRequest):
    if db.get_user_by_email(body.email):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    if len(body.password) < 4:
        raise HTTPException(status_code=400, detail="Password must be at least 4 characters.")
    user = db.create_user(email=body.email, name=body.name, password=body.password, address=body.address, city=body.city, diet=body.diet, allergens=body.allergens, default_budget=body.default_budget)
    return {"token": db.issue_token(user["id"], label="web"), "user": user}


@app.post("/api/auth/login")
def login(body: LoginRequest):
    user = db.get_user_by_email(body.email)
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    user.pop("password_hash", None)
    return {"token": db.issue_token(user["id"], label="web"), "user": user}


@app.post("/api/auth/demo")
def demo_login():
    db.init_db()
    user = db.get_user_by_email("demo@twiggy.ai")
    if not user:
        raise HTTPException(status_code=500, detail="Demo user unavailable.")
    user.pop("password_hash", None)
    return {"token": db.issue_token(user["id"], label="demo-web"), "user": user}


@app.get("/api/profile")
def get_profile(user: dict[str, Any] = Depends(get_current_user)):
    return {"user": user, "preferences": commerce.get_user_preferences(user["id"])}


@app.patch("/api/profile")
def patch_profile(body: ProfileUpdateRequest, user: dict[str, Any] = Depends(get_current_user)):
    return {"user": db.update_user_profile(user["id"], name=body.name, address=body.address, city=body.city, diet=body.diet, allergens=body.allergens, default_budget=body.default_budget)}


@app.get("/api/restaurants")
def api_search_restaurants(query: str | None = None, city: str | None = None, cuisine: str | None = None, veg_only: bool = False, jain_only: bool = False, max_price: float | None = None, min_rating: float | None = None, max_eta_minutes: int | None = None, min_spice: int | None = None, max_spice: int | None = None, open_only: bool = True, limit: int = 20, user: dict[str, Any] = Depends(get_current_user)):
    return commerce.search_restaurants(user["id"], query=query, city=city, cuisine=cuisine, veg_only=veg_only, jain_only=jain_only, max_price=max_price, min_rating=min_rating, max_eta_minutes=max_eta_minutes, min_spice=min_spice, max_spice=max_spice, open_only=open_only, respect_profile=True, limit=limit)


@app.get("/api/restaurants/{restaurant_id}/menu")
def api_get_menu(restaurant_id: str, veg_only: bool = False, jain_only: bool = False, max_price: float | None = None, min_spice: int | None = None, max_spice: int | None = None, hide_unsafe: bool = False, user: dict[str, Any] = Depends(get_current_user)):
    return commerce.get_menu(user["id"], restaurant_id, veg_only=veg_only, jain_only=jain_only, max_price=max_price, min_spice=min_spice, max_spice=max_spice, hide_unsafe=hide_unsafe)


@app.get("/api/cart")
def api_view_cart(user: dict[str, Any] = Depends(get_current_user)):
    return commerce.view_cart(user["id"])


@app.post("/api/cart/items")
def api_add_to_cart(body: CartAddRequest, user: dict[str, Any] = Depends(get_current_user)):
    return commerce.add_to_cart(user["id"], body.dish_id, quantity=body.quantity, replace_cart=body.replace_cart)


@app.patch("/api/cart/items/{dish_id}")
def api_update_cart_item(dish_id: str, body: CartUpdateRequest, user: dict[str, Any] = Depends(get_current_user)):
    return commerce.update_cart_item(user["id"], dish_id, body.quantity)


@app.delete("/api/cart/items/{dish_id}")
def api_remove_cart_item(dish_id: str, user: dict[str, Any] = Depends(get_current_user)):
    return commerce.remove_from_cart(user["id"], dish_id)


@app.delete("/api/cart")
def api_clear_cart(user: dict[str, Any] = Depends(get_current_user)):
    return commerce.clear_cart(user["id"])


@app.post("/api/orders/preview")
def api_preview_order(body: PreviewOrderRequest | None = None, user: dict[str, Any] = Depends(get_current_user)):
    return commerce.preview_order(user["id"], note=body.note if body else None)


@app.post("/api/orders")
def api_place_order(body: PlaceOrderRequest, user: dict[str, Any] = Depends(get_current_user)):
    return commerce.place_order(user["id"], body.confirmation_id, confirm_high_value=body.confirm_high_value)


@app.get("/api/orders")
def api_list_orders(user: dict[str, Any] = Depends(get_current_user)):
    return {"orders": commerce.list_orders(user["id"])}


@app.get("/api/orders/{order_id}")
def api_track_order(order_id: str, user: dict[str, Any] = Depends(get_current_user)):
    return commerce.track_order(user["id"], order_id)


@app.post("/api/orders/{order_id}/advance")
def api_advance_order(order_id: str, user: dict[str, Any] = Depends(get_current_user)):
    return commerce.advance_order_status(user["id"], order_id)


@app.post("/api/orders/{order_id}/cancel")
def api_cancel_order(order_id: str, body: CancelOrderRequest | None = None, user: dict[str, Any] = Depends(get_current_user)):
    return commerce.cancel_order(user["id"], order_id, reason=body.reason if body else None)


@app.get("/api/orders/{order_id}/stream")
async def api_order_stream(order_id: str, request: Request, user: dict[str, Any] = Depends(get_current_user)):
    initial = commerce.track_order(user["id"], order_id)

    async def event_gen():
        last_status = None
        last_len = -1
        current = initial
        while True:
            if await request.is_disconnected():
                break
            if current["status"] != last_status or len(current["events"]) != last_len:
                last_status, last_len = current["status"], len(current["events"])
                yield f"data: {json.dumps(current)}\n\n"
            if current["status"] in ("DELIVERED", "CANCELLED"):
                yield f"event: end\ndata: {json.dumps({'status': current['status']})}\n\n"
                break
            await asyncio.sleep(2.0)
            current = commerce.track_order(user["id"], order_id)

    return StreamingResponse(event_gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"})


@app.get("/api/suggestions")
def api_suggestions(user: dict[str, Any] = Depends(get_current_user)):
    return commerce.get_time_of_day_suggestions(user["id"])


@app.get("/api/chat/history")
def api_chat_history(session_id: str = "default", user: dict[str, Any] = Depends(get_current_user)):
    return {"messages": agent.load_chat_history(user["id"], session_id, limit=50)}


@app.delete("/api/chat/history")
def api_clear_chat(session_id: str = "default", user: dict[str, Any] = Depends(get_current_user)):
    agent.clear_chat_history(user["id"], session_id)
    return {"ok": True}


@app.post("/api/chat")
async def api_chat(
    body: ChatRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    token: str | None = Query(default=None),
    user: dict[str, Any] = Depends(get_current_user),
):
    msg = body.message.strip()
    if not msg:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    raw_token = extract_bearer_token(authorization) or token
    use_mcp_http = MCP_TRANSPORT != "local" and bool(raw_token)
    mcp_url = MCP_SERVER_URL or f"{str(request.base_url).rstrip('/')}/mcp"

    async def stream():
        try:
            async for event in agent.run_agent_stream(
                user["id"],
                msg,
                session_id=body.session_id,
                persist=True,
                mcp_bearer_token=raw_token,
                mcp_server_url=mcp_url,
                use_mcp_http=use_mcp_http,
            ):
                yield f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"
        except Exception as e:
            yield f"event: error\ndata: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"})


class NormalizeMCPPathMiddleware:
    """Serve both /mcp and /mcp/ without a 307 redirect."""

    def __init__(self, asgi_app: Any):
        self.asgi_app = asgi_app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] == "http" and scope.get("path") == "/mcp":
            scope = dict(scope)
            scope["path"] = "/mcp/"
            scope["raw_path"] = b"/mcp/"
        await self.asgi_app(scope, receive, send)


app.add_middleware(NormalizeMCPPathMiddleware)
app.mount("/mcp", mcp_auth_app)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

if (FRONTEND_DIST_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST_DIR / "assets")), name="assets")


@app.get("/")
def index():
    react_index = FRONTEND_DIST_DIR / "index.html"
    if react_index.exists():
        return FileResponse(str(react_index))
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return JSONResponse({"message": "Twiggy Genie API running."})
