"""Budget governor (G4). USD 50 is split into envelopes; the reserve is never spendable.

Before every live model call the governor estimates the worst-case cost:
    estimate = (prompt_chars / 4 x input price + max_output_tokens x output price) x 1.3
If spent + estimate would exceed the envelope, the call is not sent: the agent uses its
deterministic fallback with mode "budget_blocked" and the reason is written to the ledger.
Spend per envelope is the sum of `prompt_ledger.cost_usd` (actual cost, gateway header when present).
"""
from __future__ import annotations

from . import config
from .db import q, q1

ENVELOPES: dict[str, float] = {"explore": 10.0, "build": 20.0, "validate": 15.0, "reserve": 5.0}
NOT_SPENDABLE = {"reserve"}
SAFETY_FACTOR = 1.3
AGENT_ENVELOPE = {"policy_assistant": "validate", "decision_assurance": "validate", "gateway_doctor": "explore"}

# USD per 1M tokens (approximate list prices; budget meter and pre-flight only)
PRICES = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1-nano": (0.10, 0.40),
    "text-embedding-3-small": (0.02, 0.0),
    "deepseek-v4-flash": (0.30, 1.20),
}
DEFAULT_PRICE = (0.50, 1.50)


def price(model: str | None) -> tuple[float, float]:
    name = (model or "").split("/")[-1]
    return PRICES.get(name, DEFAULT_PRICE)


def envelope_for(agent: str | None) -> str:
    return AGENT_ENVELOPE.get(agent or "", "build")


def estimate(prompt_chars: int, max_tokens: int, model: str | None) -> float:
    p_in, p_out = price(model)
    return round((prompt_chars / 4 / 1e6 * p_in + max_tokens / 1e6 * p_out) * SAFETY_FACTOR, 6)


def spent_by_envelope() -> dict[str, float]:
    rows = q("SELECT envelope, coalesce(sum(cost_usd),0)::float AS s FROM prompt_ledger GROUP BY envelope")
    out = {name: 0.0 for name in ENVELOPES}
    for r in rows:
        out[r["envelope"]] = out.get(r["envelope"], 0.0) + float(r["s"])
    return out


def total_spent() -> float:
    return round(sum(spent_by_envelope().values()), 6)


def preflight(envelope: str, est: float) -> tuple[bool, str | None]:
    """Return (allowed, blocked_reason)."""
    if envelope in NOT_SPENDABLE:
        return False, f"Envelope '{envelope}' is a reserve and never spendable"
    limit = ENVELOPES.get(envelope)
    if limit is None:
        return False, f"Unknown budget envelope '{envelope}'"
    spent = spent_by_envelope().get(envelope, 0.0)
    if spent + est > limit:
        return False, (f"Pre-flight estimate USD {est:.6f} + spent USD {spent:.6f} exceeds '{envelope}' envelope USD {limit:.2f}")
    return True, None


def status() -> dict:
    spent = spent_by_envelope()
    envs = []
    for name, limit in ENVELOPES.items():
        s = round(spent.get(name, 0.0), 6)
        envs.append({"name": name, "limit_usd": limit, "spent_usd": s, "remaining_usd": round(max(0.0, limit - s), 6),
                     "spendable": name not in NOT_SPENDABLE})
    blocked = q1("SELECT count(*)::int AS n FROM prompt_ledger WHERE mode='budget_blocked'")["n"]
    recent = q("""SELECT id, ts, return_id, agent, envelope, model, blocked_reason FROM prompt_ledger
                  WHERE mode='budget_blocked' ORDER BY id DESC LIMIT 20""")
    return {"limit_usd": config.BUDGET_LIMIT_USD, "spent_usd": round(sum(spent.values()), 6), "safety_factor": SAFETY_FACTOR,
            "envelopes": envs, "blocked_calls": blocked, "recent_blocked": recent}
