"""Stream A routes (v1.2): partner intelligence (MCP + REST mirror), knowledge assets, ingest lineage.

Mounted from main.py with `app.include_router(routes_data.router)`. DDL in schema_v12_data.sql is
applied idempotently when this module is imported (API start-up / reload).
"""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from . import auth, ingest, knowledge
from .partners import mcp_server, tools as partner_tools

router = APIRouter()

try:
    knowledge.ensure_schema()
except Exception as exc:  # noqa: BLE001 - never block API start-up on optional DDL
    print(f"[routes_data] schema_v12_data not applied: {exc}")

INGEST_ROLES = {"admin", "returns_operations"}


def _user(request: Request) -> dict | None:
    return auth.current_user(request)


def _require(request: Request, roles: set[str], action: str) -> dict | None:
    """No token is allowed (scripts, smoke test); with a token the role must match."""
    user = _user(request)
    if user and user["role"] not in roles:
        raise HTTPException(403, f"{user['name']} ({user['stakeholder']}) cannot {action}")
    return user


def _audience(user: dict | None, override: str | None) -> str | None:
    if user is None:
        return None
    if override and user["role"] == "admin":
        if override not in partner_tools.AUDIENCES:
            raise HTTPException(400, f"audience must be one of {', '.join(partner_tools.AUDIENCES)}")
        return override
    return partner_tools.ROLE_AUDIENCE.get(user["role"])


# ------------------------------------------------------------------ G1 MCP over HTTP

@router.get("/mcp/health")
def mcp_health():
    return {"ok": True, "server": mcp_server.SERVER_INFO, "protocolVersion": mcp_server.PROTOCOL_VERSION,
            "transport": ["http POST /mcp", "stdio: python -m app.partners.mcp_server --audience <a>"],
            "tools": len(partner_tools.TOOLS), "audiences": list(partner_tools.AUDIENCES)}


@router.post("/mcp")
async def mcp(request: Request, audience: str | None = None):
    raw = await request.body()
    try:
        payload = json.loads(raw or b"null")
    except json.JSONDecodeError:
        return JSONResponse(mcp_server.error(None, mcp_server.PARSE_ERROR, "Parse error"), status_code=400)
    req_id = payload.get("id") if isinstance(payload, dict) else None
    header = request.headers.get("authorization", "")
    token = header[7:].strip() if header.lower().startswith("bearer ") else ""
    if not token:
        return JSONResponse(mcp_server.error(req_id, mcp_server.UNAUTHORIZED, "Unauthorized: bearer token required"), status_code=401,
                            headers={"WWW-Authenticate": "Bearer"})
    user = auth.verify_token(token)
    if user is None:
        return JSONResponse(mcp_server.error(req_id, mcp_server.UNAUTHORIZED, "Unauthorized: token invalid or expired"), status_code=401,
                            headers={"WWW-Authenticate": "Bearer"})
    aud = _audience(user, audience)
    if aud is None:
        return JSONResponse(mcp_server.error(req_id, mcp_server.NO_AUDIENCE, f"Role {user['role']} has no partner-intelligence audience"),
                            status_code=403)
    resp = mcp_server.handle_payload(payload, aud)
    if resp is None:
        return Response(status_code=202)
    return JSONResponse(resp, headers={"MCP-Audience": aud})


# ------------------------------------------------------------------ G1 REST mirror

def _rest_audience(request: Request, audience: str | None) -> str:
    user = _user(request)
    if user is None:
        if audience and audience in partner_tools.AUDIENCES:
            return audience  # unauthenticated scripts may preview (POC parity with other endpoints)
        return "retailer"
    aud = _audience(user, audience)
    if aud is None:
        raise HTTPException(403, f"{user['name']} ({user['stakeholder']}) has no partner-intelligence audience")
    return aud


@router.get("/api/partners/tools")
def partner_tools_list(request: Request, audience: str | None = None):
    aud = _rest_audience(request, audience)
    return {"audience": aud, "tools": partner_tools.list_tools(aud)}


class ToolCallIn(BaseModel):
    tool: str
    arguments: dict = {}


@router.post("/api/partners/call")
def partner_call(body: ToolCallIn, request: Request, audience: str | None = None):
    aud = _rest_audience(request, audience)
    try:
        res = partner_tools.call(body.tool, body.arguments, aud)
    except KeyError:
        raise HTTPException(404, f"Unknown tool {body.tool}") from None
    except partner_tools.ToolRefused as exc:
        return JSONResponse({"detail": str(exc), "code": mcp_server.REFUSED, "audience": aud, "tool": body.tool}, status_code=403)
    except partner_tools.ToolArgError as exc:
        raise HTTPException(400, f"Invalid arguments: {exc}") from None
    return {"audience": aud, "tool": body.tool, "result": res}


# ------------------------------------------------------------------ G2 knowledge

@router.get("/api/knowledge/assets")
def knowledge_assets():
    return knowledge.list_assets()


@router.get("/api/knowledge/assets/{asset_id}")
def knowledge_asset(asset_id: str):
    a = knowledge.get_asset(asset_id)
    if not a:
        raise HTTPException(404, "Knowledge asset not found")
    return a


@router.post("/api/knowledge/assets/{asset_id}/vectorise")
def knowledge_vectorise(asset_id: str, request: Request):
    _require(request, {"admin"}, "vectorise knowledge assets")
    if asset_id not in knowledge.ASSETS:
        raise HTTPException(404, "Knowledge asset not found")
    row = knowledge.get_asset(asset_id, with_chunks=False)
    if row is None or row["chunk_count"] == 0:
        knowledge.queue(asset_id)
        knowledge.generate(asset_id)
    return knowledge.vectorise(asset_id)


@router.get("/api/knowledge/search")
def knowledge_search(q: str, type: str | None = None, category: str | None = None):  # noqa: A002
    types = [t for t in (type or "").split(",") if t] or None
    hits = knowledge.search(q, category, types, k=8, weighted=False)
    return [{"id": h["id"], "chunk_id": h["chunk_id"], "asset_id": h["asset_id"], "asset_type": h["asset_type"], "seq": h["seq"],
             "title": h["title"], "text": h["text"], "category": h["category"], "score": h["score"]} for h in hits]


# ------------------------------------------------------------------ G3 ingest

@router.get("/api/data/batches")
def data_batches(limit: int = 200):
    return ingest.list_batches(limit)


@router.get("/api/data/batches/{batch_id}")
def data_batch(batch_id: str):
    b = ingest.get_batch(batch_id)
    if not b:
        raise HTTPException(404, "Batch not found")
    return b


class IngestIn(BaseModel):
    mode: str


@router.post("/api/data/ingest")
def data_ingest(body: IngestIn, request: Request):
    user = _require(request, INGEST_ROLES, "run data ingest")
    if body.mode not in ingest.MODES:
        raise HTTPException(400, f"mode must be one of {', '.join(ingest.MODES)}")
    return {"mode": body.mode, "batches": ingest.run(body.mode, user["username"] if user else "api")}


@router.get("/api/data/lineage")
def data_lineage(return_id: str):
    return ingest.lineage(return_id)
