# MCP Server (`mcp_server/`)

This folder provides a standalone launcher ([run.py](run.py)) for the **Twiggy Genie MCP Server** using the official Python MCP SDK (`mcp>=2.0.0`).

The canonical tool definitions and bearer-token auth middleware live in `../app/mcp_server.py` (which is also automatically mounted inside the main backend at `http://localhost:8000/mcp`).

## Exposed Tools (All 8 Required)

1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order` (returns single-use, expiring `confirmation_id`)
6. `place_order` (requires valid `confirmation_id`; >₹2,000 requires `confirm_high_value=true`)
7. `track_order`
8. `cancel_order`

## Run Standalone (Optional)

```powershell
.\.venv\Scripts\python.exe mcp_server\run.py
```

When run standalone, the Streamable HTTP endpoint is `http://localhost:8001/mcp`.
When run with the main backend (`backend/run.py`), it is at `http://localhost:8000/mcp`.
