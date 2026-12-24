# Stage 1: Build React + Vite production bundle
FROM node:22-slim AS frontend-builder

WORKDIR /build/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# Stage 2: Python FastAPI + MCP Streamable HTTP runtime
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TWIGGY_DB_PATH=/data/twiggy.db \
    TWIGGY_DATA_DIR=/app/data/twiggy_genie_v1 \
    MCP_TRANSPORT=auto \
    PORT=10000

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend code, seed dataset, eval scripts, and built frontend bundle
COPY app ./app
COPY data ./data
COPY evals ./evals
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist

# Ensure persistent SQLite mount point exists (Render mounts disk at /data)
RUN mkdir -p /data

EXPOSE 10000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import os, urllib.request; port = os.environ.get('PORT', '10000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health', timeout=4).read()" || exit 1

# Derive loopback MCP_SERVER_URL from Render's PORT if not explicitly overridden
CMD ["sh", "-c", "export MCP_SERVER_URL=\"${MCP_SERVER_URL:-http://127.0.0.1:${PORT:-10000}/mcp}\"; exec uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-10000}\" --proxy-headers --forwarded-allow-ips='*'"]
