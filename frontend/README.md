# Frontend (`frontend/`)

Modern **React + Vite** web interface for **Twiggy Genie**.

## Features Included

- Login, Sign Up (with city, diet, allergens, budget), and 1-click Demo login
- Profile & safety settings modal + copyable MCP Bearer token
- AI Genie Chat with streaming replies, **visible expandable MCP tool-call trace**, voice input, suggestion chips, and inline order preview confirmation cards
- Explore tab with restaurant filters (query, city, cuisine, max price, max ETA, open only), menu safety flags, and prompt-injection warning badges
- Live Cart panel (`+`/`-`, clear, budget & >₹2,000 warnings, preview → confirmation ID → place order)
- Orders tab with live status stepper (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`), Advance Status simulator button, and Cancel button

## Run (requires Node.js)

From inside `frontend/`:

```powershell
npm install
npm run dev
```

Vite runs at `http://localhost:5173` and automatically proxies `/api` and `/mcp` to the FastAPI backend on `http://localhost:8000`.
