"""Prompt ledger (G6): one row per agent call (live, fallback or budget_blocked) with the
prompt id, version, template SHA-256, git commit, model, schema result and retries.

Prompts live in app/agents/prompts/*.md with YAML-style front matter (id, version, agent).
The SHA-256 is computed over the template body actually sent to the model (front matter
excluded), so a system prompt can be traced back to its catalogue entry by hash.
"""
from __future__ import annotations

import contextvars
import csv
import hashlib
import io
import json
import subprocess
from functools import lru_cache
from pathlib import Path

from . import config
from .db import q

PROMPTS_DIR = Path(__file__).parent / "agents" / "prompts"
_current_return: contextvars.ContextVar[str | None] = contextvars.ContextVar("ledger_return_id", default=None)

COLUMNS = ["id", "ts", "return_id", "agent", "prompt_id", "prompt_version", "template_sha256", "git_commit", "model",
           "model_family", "mode", "tokens_in", "tokens_out", "cost_usd", "latency_ms", "retries", "schema_ok", "repaired",
           "envelope", "blocked_reason", "error"]


# ------------------------------------------------------------------ DDL (idempotent, applied at startup and after seeding)

def ensure_schema() -> None:
    from .db import pool
    with pool.connection() as conn:
        conn.execute((Path(__file__).parent / "schema_v12_ops.sql").read_text())


# ------------------------------------------------------------------ git commit (cached once per process)

def _git_commit() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=config.BASE_DIR, capture_output=True, text=True, timeout=3)
        return out.stdout.strip() if out.returncode == 0 and out.stdout.strip() else "unknown"
    except Exception:  # noqa: BLE001 - git missing or not a repository
        return "unknown"


GIT_COMMIT = _git_commit()


# ------------------------------------------------------------------ prompt catalogue

def parse_prompt(text: str) -> tuple[dict, str]:
    """Split front matter (--- key: value ---) from the template body."""
    meta: dict = {}
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            for line in text[4:end].splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip().strip('"').strip("'")
            text = text[end + 5:]
    return meta, text


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@lru_cache(maxsize=None)
def catalogue() -> tuple[dict, ...]:
    items = []
    for p in sorted(PROMPTS_DIR.glob("*.md")):
        meta, body = parse_prompt(p.read_text())
        items.append({"id": meta.get("id", f"PRM-{p.stem.upper().replace('_', '-')}"), "version": meta.get("version", "0.0"),
                      "sha256": sha256(body), "agent": meta.get("agent", p.stem),
                      "path": str(p.relative_to(config.BASE_DIR)), "text": body})
    return tuple(items)


def by_agent(agent: str) -> dict | None:
    return next((c for c in catalogue() if c["agent"] == agent), None)


def by_text(system_prompt: str) -> dict | None:
    h = sha256(system_prompt)
    return next((c for c in catalogue() if c["sha256"] == h), None)


def prompt_info(system_prompt: str, agent: str | None) -> dict:
    """Ledger identity of a system prompt: catalogue entry if known, else an inline prompt."""
    c = by_text(system_prompt) or (by_agent(agent) if agent else None)
    if c and c["sha256"] == sha256(system_prompt):
        return {"agent": agent or c["agent"], "prompt_id": c["id"], "prompt_version": c["version"], "template_sha256": c["sha256"]}
    return {"agent": agent or "unknown", "prompt_id": f"inline:{agent or 'unknown'}", "prompt_version": "1.0",
            "template_sha256": sha256(system_prompt)}


# ------------------------------------------------------------------ case binding

def current_return() -> str | None:
    return _current_return.get()


def bound(return_id: str, gen):
    """Wrap a generator so every step runs with `return_id` bound for ledger rows.
    Rebinds on each next(), which survives Starlette iterating the SSE stream in a threadpool."""
    while True:
        token = _current_return.set(return_id)
        try:
            ev = next(gen)
        except StopIteration:
            return
        finally:
            _current_return.reset(token)
        yield ev


# ------------------------------------------------------------------ write / read

def record(*, agent: str, prompt: dict, meta, envelope: str, model_family: str | None) -> None:
    """Write one ledger row. Never raises: the ledger must not break a case run."""
    try:
        q("""INSERT INTO prompt_ledger(return_id, agent, prompt_id, prompt_version, template_sha256, git_commit, model, model_family,
                 mode, tokens_in, tokens_out, cost_usd, latency_ms, retries, schema_ok, repaired, envelope, blocked_reason, error)
             VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
          (current_return(), agent, prompt["prompt_id"], prompt["prompt_version"], prompt["template_sha256"], GIT_COMMIT,
           meta.model, model_family, meta.mode, meta.tokens_in, meta.tokens_out, meta.cost_usd, meta.latency_ms,
           meta.retries, meta.schema_ok, meta.repaired, envelope, meta.blocked_reason, meta.error))
    except Exception:  # noqa: BLE001
        pass


def rows(agent: str | None = None, mode: str | None = None, return_id: str | None = None, limit: int = 200) -> list[dict]:
    return q(f"""SELECT {', '.join(COLUMNS)} FROM prompt_ledger
                 WHERE (%s::text IS NULL OR agent=%s) AND (%s::text IS NULL OR mode=%s) AND (%s::text IS NULL OR return_id=%s)
                 ORDER BY id DESC LIMIT %s""", (agent, agent, mode, mode, return_id, return_id, max(1, min(limit, 100000))))


def export(fmt: str, agent: str | None = None, mode: str | None = None) -> str:
    data = rows(agent, mode, limit=100000)
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=COLUMNS)
        w.writeheader()
        for r in data:
            w.writerow({k: (r[k].isoformat() if hasattr(r[k], "isoformat") else r[k]) for k in COLUMNS})
        return buf.getvalue()
    return "".join(json.dumps(r, default=str) + "\n" for r in data)
