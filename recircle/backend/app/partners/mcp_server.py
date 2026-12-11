"""MCP server "recircle-returns-intelligence" (JSON-RPC 2.0, protocol 2024-11-05).

Transports:
- HTTP: POST /mcp on the API (audience from the bearer token's role), see routes_data.py.
- stdio: python -m app.partners.mcp_server --audience retailer   (newline-delimited JSON-RPC)

Methods: initialize, notifications/initialized, ping, tools/list, tools/call.
Every tool is listed for every audience with `available: bool`; calling a tool outside the
caller's audience is refused with error -32003 (not hidden).
"""
from __future__ import annotations

import argparse
import json
import sys

from ..db import dumps
from . import tools as T

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "recircle-returns-intelligence", "version": "1.2.0"}

PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL_ERROR = -32700, -32600, -32601, -32602, -32603
UNAUTHORIZED, NO_AUDIENCE, REFUSED = -32001, -32002, -32003


def error(id_, code: int, message: str, data=None) -> dict:
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": id_, "error": err}


def result(id_, res: dict) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "result": res}


def handle(msg, audience: str) -> dict | None:
    """Handle one JSON-RPC message. Returns the response, or None for a notification."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return error(msg.get("id") if isinstance(msg, dict) else None, INVALID_REQUEST, "Invalid Request")
    id_, method, params = msg.get("id"), msg["method"], msg.get("params") or {}
    is_notification = "id" not in msg
    if method.startswith("notifications/"):
        return None
    try:
        if method == "initialize":
            res = {"protocolVersion": PROTOCOL_VERSION, "serverInfo": SERVER_INFO,
                   "capabilities": {"tools": {"listChanged": False}},
                   "instructions": f"ReCircle returns intelligence for audience '{audience}'. Aggregates only: no names, contacts, "
                                   "payment details or free text. Tools outside your audience are listed with available=false and "
                                   "refused with error -32003."}
        elif method == "ping":
            res = {}
        elif method == "tools/list":
            res = {"tools": T.list_tools(audience), "audience": audience}
        elif method == "tools/call":
            if not isinstance(params, dict) or not isinstance(params.get("name"), str):
                return error(id_, INVALID_PARAMS, "params.name (tool name) is required")
            name = params["name"]
            try:
                out = T.call(name, params.get("arguments"), audience)
            except KeyError:
                return error(id_, INVALID_PARAMS, f"Unknown tool {name}")
            except T.ToolRefused as exc:
                return error(id_, REFUSED, str(exc), {"tool": name, "audience": audience,
                                                      "allowed_audiences": T.TOOLS[name]["audiences"]})
            except T.ToolArgError as exc:
                return error(id_, INVALID_PARAMS, f"Invalid arguments: {exc}")
            data = json.loads(dumps(out))
            res = {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}], "structuredContent": data, "isError": False}
        else:
            return None if is_notification else error(id_, METHOD_NOT_FOUND, f"Method not found: {method}")
    except Exception as exc:  # noqa: BLE001
        return error(id_, INTERNAL_ERROR, f"Internal error: {type(exc).__name__}: {exc}")
    return None if is_notification else result(id_, res)


def handle_payload(payload, audience: str):
    """Single message or batch (list). Returns a response, a list of responses, or None."""
    if isinstance(payload, list):
        if not payload:
            return error(None, INVALID_REQUEST, "Invalid Request: empty batch")
        out = [r for r in (handle(m, audience) for m in payload) if r is not None]
        return out or None
    return handle(payload, audience)


def main() -> None:
    ap = argparse.ArgumentParser(description="ReCircle returns-intelligence MCP server (stdio)")
    ap.add_argument("--audience", choices=T.AUDIENCES, default="retailer")
    a = ap.parse_args()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            resp = error(None, PARSE_ERROR, "Parse error")
        else:
            resp = handle_payload(payload, a.audience)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
