"""Real Streamable HTTP MCP client for Twiggy Genie.

Connects to the remote `/mcp` endpoint using JSON-RPC 2.0 over Streamable HTTP
with per-user Bearer token authentication. Reuses the exact MCP server tools
with zero duplicate commerce logic.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import httpx

DEFAULT_MCP_TIMEOUT_SECONDS = 15.0
MCP_ACCEPT_HEADER = "application/json, text/event-stream"


def _parse_mcp_response_body(resp: httpx.Response) -> dict[str, Any]:
    """Parse JSON or Streamable-HTTP SSE response bodies into a JSON-RPC dict."""
    ctype = (resp.headers.get("content-type") or "").lower()
    if "text/event-stream" in ctype:
        last_data: dict[str, Any] | None = None
        for line in resp.text.splitlines():
            if line.startswith("data:"):
                raw = line[5:].strip()
                if raw:
                    try:
                        last_data = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
        if last_data is not None:
            return last_data
        raise ValueError("Empty or invalid SSE payload from MCP server.")
    return resp.json()


def _extract_tool_result(rpc_payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize an MCP tools/call JSON-RPC result into a tool dict."""
    if "error" in rpc_payload and rpc_payload["error"]:
        err = rpc_payload["error"]
        return {
            "error": True,
            "error_code": "MCP_RPC_ERROR",
            "message": str(err.get("message") or err),
        }
    result = rpc_payload.get("result") or {}
    is_error = bool(result.get("isError"))
    content = result.get("content") or []
    text = ""
    for item in content:
        if isinstance(item, dict) and item.get("type") == "text":
            text = str(item.get("text") or "")
            break
    parsed: Any = None
    if text:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            # Official MCP SDK wraps ToolError text as "Error executing tool <name>: {...}"
            brace_idx = text.find("{")
            if is_error and brace_idx != -1:
                try:
                    parsed = json.loads(text[brace_idx:])
                except json.JSONDecodeError:
                    parsed = None

    if is_error:
        if isinstance(parsed, dict) and parsed.get("error_code"):
            return {
                "error": True,
                "error_code": parsed["error_code"],
                "message": parsed.get("message", text),
                "details": parsed.get("details", {}),
            }
        code = "MCP_TOOL_ERROR"
        if "UNAUTHORIZED" in text:
            code = "UNAUTHORIZED"
        return {"error": True, "error_code": code, "message": text or "MCP tool returned an error."}

    if isinstance(parsed, dict):
        return parsed
    return {"result": parsed if parsed is not None else text}


def _http_error_result(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, httpx.TimeoutException):
        return {
            "error": True,
            "error_code": "MCP_TIMEOUT",
            "message": "Timed out waiting for the MCP server response.",
        }
    if isinstance(exc, (httpx.ConnectError, httpx.NetworkError)):
        return {
            "error": True,
            "error_code": "MCP_CONNECTION_ERROR",
            "message": f"Could not connect to MCP server: {exc}",
        }
    return {
        "error": True,
        "error_code": "MCP_CLIENT_ERROR",
        "message": str(exc),
    }


def list_mcp_tools_sync(
    server_url: str,
    bearer_token: str | None,
    *,
    timeout: float = DEFAULT_MCP_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Discover MCP tools over Streamable HTTP (synchronous helper for worker threads)."""
    headers = {"Content-Type": "application/json", "Accept": MCP_ACCEPT_HEADER}
    if bearer_token:
        headers["Authorization"] = f"Bearer {bearer_token}"
    payload = {"jsonrpc": "2.0", "id": uuid.uuid4().hex[:8], "method": "tools/list"}
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(server_url, headers=headers, json=payload)
        if resp.status_code == 401:
            return {"error": True, "error_code": "UNAUTHORIZED", "message": "Invalid, missing, or expired Bearer token."}
        resp.raise_for_status()
        data = _parse_mcp_response_body(resp)
        tools = (data.get("result") or {}).get("tools") or []
        return {"tools": tools, "count": len(tools)}
    except Exception as exc:
        return _http_error_result(exc)


def call_mcp_tool_sync(
    server_url: str,
    bearer_token: str | None,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    *,
    timeout: float = DEFAULT_MCP_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Invoke a single MCP tool over Streamable HTTP (for worker-thread execution)."""
    headers = {"Content-Type": "application/json", "Accept": MCP_ACCEPT_HEADER}
    if bearer_token:
        headers["Authorization"] = f"Bearer {bearer_token}"
    payload = {
        "jsonrpc": "2.0",
        "id": uuid.uuid4().hex[:8],
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments or {}},
    }
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(server_url, headers=headers, json=payload)
        if resp.status_code == 401:
            return {"error": True, "error_code": "UNAUTHORIZED", "message": "Invalid, missing, or expired Bearer token."}
        resp.raise_for_status()
        return _extract_tool_result(_parse_mcp_response_body(resp))
    except Exception as exc:
        return _http_error_result(exc)


async def list_mcp_tools_http(
    server_url: str,
    bearer_token: str | None,
    *,
    timeout: float = DEFAULT_MCP_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Discover MCP tools asynchronously over Streamable HTTP."""
    headers = {"Content-Type": "application/json", "Accept": MCP_ACCEPT_HEADER}
    if bearer_token:
        headers["Authorization"] = f"Bearer {bearer_token}"
    payload = {"jsonrpc": "2.0", "id": uuid.uuid4().hex[:8], "method": "tools/list"}
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(server_url, headers=headers, json=payload)
        if resp.status_code == 401:
            return {"error": True, "error_code": "UNAUTHORIZED", "message": "Invalid, missing, or expired Bearer token."}
        resp.raise_for_status()
        data = _parse_mcp_response_body(resp)
        tools = (data.get("result") or {}).get("tools") or []
        return {"tools": tools, "count": len(tools)}
    except Exception as exc:
        return _http_error_result(exc)


async def call_mcp_tool_http(
    server_url: str,
    bearer_token: str | None,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    *,
    timeout: float = DEFAULT_MCP_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Invoke a single MCP tool asynchronously over Streamable HTTP."""
    headers = {"Content-Type": "application/json", "Accept": MCP_ACCEPT_HEADER}
    if bearer_token:
        headers["Authorization"] = f"Bearer {bearer_token}"
    payload = {
        "jsonrpc": "2.0",
        "id": uuid.uuid4().hex[:8],
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments or {}},
    }
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(server_url, headers=headers, json=payload)
        if resp.status_code == 401:
            return {"error": True, "error_code": "UNAUTHORIZED", "message": "Invalid, missing, or expired Bearer token."}
        resp.raise_for_status()
        return _extract_tool_result(_parse_mcp_response_body(resp))
    except Exception as exc:
        return _http_error_result(exc)
