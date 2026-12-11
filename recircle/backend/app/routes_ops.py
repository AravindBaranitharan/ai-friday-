"""Model operations API (v1.2, Stream B): budget governor, prompt ledger, prompt catalogue,
gateway doctor. Mounted in main.py with one include_router line."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from . import doctor, governor, ledger

router = APIRouter(prefix="/api/ops", tags=["ops"])
ledger.ensure_schema()  # idempotent DDL (prompt_ledger, returns.assurance) before the first request


@router.get("/budget")
def budget():
    return governor.status()


@router.get("/ledger")
def ledger_rows(agent: str | None = None, mode: str | None = None, return_id: str | None = None, limit: int = 200):
    return ledger.rows(agent or None, mode or None, return_id or None, limit)


@router.get("/ledger/export")
def ledger_export(format: str = "jsonl", agent: str | None = None, mode: str | None = None):  # noqa: A002
    if format not in ("jsonl", "csv"):
        raise HTTPException(400, "format must be jsonl or csv")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    media = "text/csv" if format == "csv" else "application/x-ndjson"
    return Response(ledger.export(format, agent or None, mode or None), media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="prompt_ledger_{stamp}.{format}"'})


@router.get("/prompts")
def prompts():
    return list(ledger.catalogue())


@router.get("/doctor")
def gateway_doctor(probe: int = 0):
    return doctor.run(bool(probe))
