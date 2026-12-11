"""Partner returns-intelligence tools (G1). Aggregates only: no names, contacts, payment
details or free text leave this module. All figures are computed from the live case tables
(orders, order_lines, returns, route_valuations, approvals, human_tasks, recalls) and
exclude validation-harness cases.
"""
from __future__ import annotations

import hashlib
import math

from ..db import q, q1

AUDIENCES = ("retailer", "3pl", "insurer", "regulator")

ROLE_AUDIENCE = {
    "leadership": "retailer", "returns_operations": "retailer", "merchandising": "retailer", "admin": "retailer",
    "logistics": "3pl", "insurer": "insurer", "regulator": "regulator",
}


class ToolRefused(Exception):
    def __init__(self, tool: str, audience: str):
        super().__init__(f"Tool not available to audience {audience}")
        self.tool, self.audience = tool, audience


class ToolArgError(Exception):
    pass


BASE = "NOT r.is_validation"

# Synthetic, deterministic insurance rules (documented in the tool description and in
# knowledge assets KA-RET-SHIP-INSURANCE / KA-RET-LOSS-INSURANCE).
TRANSIT_COVER, TRANSIT_DEDUCTIBLE = 0.90, 250
LOSS_COVER, LOSS_DEDUCTIBLE, LOSS_MIN_VALUE = 0.80, 500, 1000
# Linehaul SLA to RC-CHN by origin region (KA-RET-RL-CONTRACTS, SRL-MSA-2026-04).
TRANSIT_DAYS = {"South": 2.0, "West": 3.0, "North": 4.0, "East": 4.0}


def _rate(n: int, d: int) -> float:
    return round(n / d, 4) if d else 0.0


def _days(args: dict, default: int) -> int:
    try:
        d = int(args.get("days", default))
    except (TypeError, ValueError) as exc:
        raise ToolArgError("days must be an integer") from exc
    if not 1 <= d <= 730:
        raise ToolArgError("days must be between 1 and 730")
    return d


def _category(args: dict) -> str | None:
    c = args.get("category")
    if c is not None and c not in ("apparel", "small_electronics", "homeware", "personal_care"):
        raise ToolArgError("category must be apparel, small_electronics, homeware or personal_care")
    return c


# ------------------------------------------------------------------ tools

def returns_summary(args: dict) -> dict:
    weeks = int(args.get("weeks", 12))
    if not 1 <= weeks <= 52:
        raise ToolArgError("weeks must be between 1 and 52")
    window = f"now() - interval '{weeks * 7} days'"
    total = q1(f"SELECT count(*)::int AS n FROM returns r WHERE {BASE} AND r.created_at > {window}")["n"]
    lines = q1(f"SELECT coalesce(sum(l.qty),0)::int AS n FROM order_lines l JOIN orders o ON o.id=l.order_id WHERE o.order_date > {window}")["n"]
    by_week = q(f"""SELECT to_char(date_trunc('week', r.created_at), 'YYYY-MM-DD') AS week, count(*)::int AS returns
                    FROM returns r WHERE {BASE} AND r.created_at > {window} GROUP BY 1 ORDER BY 1""")
    by_category = q(f"""SELECT p.category, count(*)::int AS returns FROM returns r JOIN products p ON p.sku=r.sku
                        WHERE {BASE} AND r.created_at > {window} GROUP BY 1 ORDER BY 2 DESC""")
    by_channel = q(f"""SELECT r.channel, count(*)::int AS returns FROM returns r
                       WHERE {BASE} AND r.created_at > {window} GROUP BY 1 ORDER BY 2 DESC""")
    return {"window_weeks": weeks, "returns": total, "units_sold": lines, "return_rate": _rate(total, lines),
            "by_week": by_week, "by_category": by_category, "by_channel": by_channel}


DIMENSIONS = {
    "category": ("p.category", "JOIN products p ON p.sku=l.sku", "JOIN products p ON p.sku=r.sku"),
    "store": ("o.store_id", "", ""),
    "channel": ("o.channel", "", ""),
}


def return_rate_by_dimension(args: dict) -> dict:
    dim = args.get("dimension", "category")
    days = _days(args, 180)
    if dim == "reason":
        units = q1(f"SELECT coalesce(sum(l.qty),0)::int AS n FROM order_lines l JOIN orders o ON o.id=l.order_id WHERE o.order_date > now() - interval '{days} days'")["n"]
        rows = [{"key": r["k"], "orders": units, "returns": r["n"], "rate": _rate(r["n"], units)}
                for r in q(f"SELECT r.reason_code AS k, count(*)::int AS n FROM returns r WHERE {BASE} AND r.created_at > now() - interval '{days} days' GROUP BY 1 ORDER BY 2 DESC")]
        return {"dimension": dim, "window_days": days, "rows": rows, "note": "orders = all units sold in the window; rate = share of units returned for that reason"}
    if dim not in DIMENSIONS:
        raise ToolArgError("dimension must be category, store, channel or reason")
    col, join_l, join_r = DIMENSIONS[dim]
    sold = {r["k"]: r["n"] for r in q(f"""SELECT {col} AS k, sum(l.qty)::int AS n FROM order_lines l JOIN orders o ON o.id=l.order_id {join_l}
                                          WHERE o.order_date > now() - interval '{days} days' GROUP BY 1""")}
    ret = {r["k"]: r["n"] for r in q(f"""SELECT {col} AS k, count(*)::int AS n FROM returns r JOIN orders o ON o.id=r.order_id {join_r}
                                         WHERE {BASE} AND r.created_at > now() - interval '{days} days' GROUP BY 1""")}
    rows = [{"key": k, "orders": sold.get(k, 0), "returns": ret.get(k, 0), "rate": _rate(ret.get(k, 0), sold.get(k, 0))}
            for k in sorted(set(sold) | set(ret))]
    rows.sort(key=lambda r: -r["rate"])
    return {"dimension": dim, "window_days": days, "rows": rows,
            "note": "orders = units sold; returns attributed to the originating order's store and channel"}


STAGES = ["registered", "in_transit_to_centre", "awaiting_check", "routed", "completed"]


def reverse_logistics_pipeline(args: dict) -> dict:
    days = _days(args, 90)
    rows = q(f"""SELECT r.status, r.store_id, s.region, r.channel, coalesce(r.final_route, r.proposed_route) AS route,
                        extract(epoch FROM now() - r.created_at)/86400 AS age_d,
                        extract(epoch FROM r.decided_at - r.created_at)/86400 AS cycle_d
                 FROM returns r JOIN orders o ON o.id=r.order_id JOIN stores s ON s.id=o.store_id
                 WHERE {BASE} AND (r.status <> 'completed' OR r.decided_at > now() - interval '{days} days')""")
    counts = {s: 0 for s in STAGES}
    by_route: dict[str, dict[str, int]] = {}
    transit, cycles = [], []
    for r in rows:
        sla = TRANSIT_DAYS.get(r["region"], 3.0) + (1.0 if r["channel"] == "ecommerce" else 0.0)
        if r["status"] in ("registered", "evaluating"):
            st = "registered"
        elif r["status"] in ("approved", "executing"):
            st = "routed"
        elif r["status"] == "completed":
            st = "completed"
            transit.append(sla)
            if r["cycle_d"] is not None:
                cycles.append(float(r["cycle_d"]))
        elif r["store_id"] != "RC-CHN" and float(r["age_d"]) < sla:
            st = "in_transit_to_centre"
        else:
            st = "awaiting_check"
        counts[st] += 1
        route = r["route"] or "undecided"
        by_route.setdefault(route, {s: 0 for s in STAGES})[st] += 1
    cyc = sum(cycles) / len(cycles) if cycles else 0.0
    avg_days = {"registered": 0.2, "in_transit_to_centre": round(sum(transit) / len(transit), 1) if transit else 0.0,
                "awaiting_check": round(cyc * 0.7, 2), "routed": round(cyc * 0.3, 2), "completed": None}
    return {"window_days": days, "stages": [{"stage": s, "items": counts[s], "avg_days": avg_days[s]} for s in STAGES],
            "by_route": [{"route": k, **v} for k, v in sorted(by_route.items())],
            "assumptions": "Stage from case status; in-transit and transit days modelled from the 3PL linehaul SLA by origin region "
                           "(South 2, West 3, North/East 4 days, +1 for e-commerce pickup; KA-RET-RL-CONTRACTS). "
                           "Check and routing days split the observed case cycle time 70/30."}


def disposition_economics(args: dict) -> dict:
    days = _days(args, 365)
    cat = _category(args)
    rows = q(f"""SELECT r.final_route AS route, p.category, count(*)::int AS items, sum(v.gross_value)::int AS gross,
                        sum(v.repair_cost + v.handling_cost + v.logistics_cost)::int AS costs, sum(v.supplier_credit)::int AS supplier_credit,
                        sum(v.net_value)::int AS net_recovery, round(sum(v.carbon_saved_kg)::numeric, 1)::float AS carbon_saved_kg
                 FROM returns r JOIN products p ON p.sku=r.sku JOIN route_valuations v ON v.return_id=r.id AND v.route=r.final_route
                 WHERE {BASE} AND r.status='completed' AND r.decided_at > now() - interval '{days} days'
                   AND (%s::text IS NULL OR p.category=%s)
                 GROUP BY 1,2 ORDER BY 1,2""", (cat, cat))
    totals = {k: sum(r[k] for r in rows) for k in ("items", "gross", "costs", "supplier_credit", "net_recovery")}
    totals["carbon_saved_kg"] = round(sum(r["carbon_saved_kg"] for r in rows), 1)
    return {"window_days": days, "currency": "INR", "rows": rows, "totals": totals,
            "note": "Valuation of the final route per completed case (route_valuations); costs = repair + handling + logistics."}


def _loss_flag(return_id: str) -> bool:
    # Synthetic custody-loss incident: deterministic ~2.5% of completed returns (sha1(id) mod 40 == 0).
    return int(hashlib.sha1(return_id.encode()).hexdigest(), 16) % 40 == 0


def insurance_exposure(args: dict) -> dict:
    days = _days(args, 365)
    rows = q(f"""SELECT r.id, r.reason_code, r.status, r.grade, r.final_route, p.category, p.price
                 FROM returns r JOIN products p ON p.sku=r.sku
                 WHERE {BASE} AND r.created_at > now() - interval '{days} days'""")
    agg: dict[tuple[str, str], dict] = {}

    def add(kind: str, cat: str, value: int, claimable: int):
        a = agg.setdefault((kind, cat), {"claim_type": kind, "category": cat, "claims": 0, "insured_value": 0, "estimated_claimable": 0})
        a["claims"] += 1
        a["insured_value"] += value
        a["estimated_claimable"] += claimable

    for r in rows:
        if r["reason_code"] == "damaged_in_transit":
            add("transit_damage", r["category"], r["price"], max(0, math.floor(r["price"] * TRANSIT_COVER) - TRANSIT_DEDUCTIBLE))
        elif (r["status"] == "completed" and r["final_route"] != "recycle" and r["grade"] != "D"
              and r["price"] >= LOSS_MIN_VALUE and _loss_flag(r["id"])):
            add("post_return_loss", r["category"], r["price"], max(0, math.floor(r["price"] * LOSS_COVER) - LOSS_DEDUCTIBLE))
    out = sorted(agg.values(), key=lambda a: (a["claim_type"], a["category"]))
    totals = {}
    for a in out:
        t = totals.setdefault(a["claim_type"], {"claims": 0, "insured_value": 0, "estimated_claimable": 0})
        for k in t:
            t[k] += a[k]
    return {"window_days": days, "currency": "INR", "rows": out, "totals": totals,
            "assumptions": "Synthetic rules. Transit damage: returns with reason damaged_in_transit, 90% of invoice value less INR 250 "
                           "deductible (policy SGI/MOT/2026/0412). Post-return loss: deterministic synthetic custody-loss flag on ~2.5% "
                           "of completed returns valued INR 1,000+ (not recycled, not grade D), 80% less INR 500 deductible "
                           "(policy SGI/SIC/2026/0977)."}


def compliance_report(args: dict) -> dict:
    days = _days(args, 365)
    rows = q(f"""SELECT r.id, r.final_route, r.safety, r.sku FROM returns r
                 WHERE {BASE} AND r.safety IS NOT NULL AND r.created_at > now() - interval '{days} days'""")
    by_rule: dict[str, dict] = {}
    blocked_cases = quarantined = unsafe = 0
    for r in rows:
        s = r["safety"] or {}
        blocked = s.get("blocked_routes") or []
        if blocked:
            blocked_cases += 1
        if s.get("quarantine"):
            quarantined += 1
        if r["final_route"] == "resale" and "resale" in blocked:
            unsafe += 1
        for rule in s.get("rules_applied") or []:
            b = by_rule.setdefault(rule["id"], {"rule_id": rule["id"], "rule": rule.get("text", ""), "version": rule.get("version"),
                                                "cases": 0, "cases_with_blocked_routes": 0})
            b["cases"] += 1
            if blocked:
                b["cases_with_blocked_routes"] += 1
    hc = q1(f"""SELECT count(*)::int AS performed,
                       sum(CASE WHEN (a.test_result->>'passed')::boolean THEN 1 ELSE 0 END)::int AS passed,
                       sum(CASE WHEN a.test_result IS NOT NULL AND NOT (a.test_result->>'passed')::boolean THEN 1 ELSE 0 END)::int AS failed
                FROM approvals a JOIN returns r ON r.id=a.return_id
                WHERE {BASE} AND a.checkpoint='HC-SAFETY' AND a.valid AND a.created_at > now() - interval '{days} days'""")
    pending = q1(f"""SELECT count(*)::int AS n FROM human_tasks t JOIN returns r ON r.id=t.return_id
                     WHERE {BASE} AND t.checkpoint='HC-SAFETY' AND t.status='open'""")["n"]
    recalls = q(f"""SELECT c.id AS recall_id, c.batch, c.sku, p.category, c.issued_at, c.active,
                           (SELECT count(*)::int FROM returns r WHERE {BASE} AND r.sku=c.sku AND r.created_at >= c.issued_at) AS returns_received,
                           (SELECT count(*)::int FROM returns r WHERE {BASE} AND r.sku=c.sku AND r.created_at >= c.issued_at
                              AND (r.safety->>'quarantine')::boolean) AS quarantined,
                           (SELECT count(*)::int FROM returns r WHERE {BASE} AND r.sku=c.sku AND r.created_at >= c.issued_at
                              AND r.final_route='resale') AS resold
                    FROM recalls c JOIN products p ON p.sku=c.sku ORDER BY c.issued_at""")
    return {"window_days": days, "cases_evaluated": len(rows), "cases_with_blocked_routes": blocked_cases, "quarantined": quarantined,
            "safety_gate_rules": sorted(by_rule.values(), key=lambda b: -b["cases"]),
            "hc_safety": {"performed": hc["performed"] or 0, "passed": hc["passed"] or 0, "failed": hc["failed"] or 0, "pending": pending},
            "unsafe_resale": unsafe, "recall_batches": recalls, "recall_batches_handled": len(recalls)}


def fresh_order_recommendation(args: dict) -> dict:
    cat = _category(args)
    limit = int(args.get("limit", 20))
    rows = q("""WITH d AS (
                  SELECT l.sku, sum(CASE WHEN o.order_date > now() - interval '28 days' THEN l.qty ELSE 0 END)::int AS last28,
                         sum(CASE WHEN o.order_date <= now() - interval '28 days' AND o.order_date > now() - interval '56 days' THEN l.qty ELSE 0 END)::int AS prev28
                  FROM order_lines l JOIN orders o ON o.id=l.order_id WHERE o.order_date > now() - interval '56 days' GROUP BY 1),
                rs AS (
                  SELECT r.sku, count(*)::int AS n FROM returns r
                  WHERE NOT r.is_validation AND coalesce(r.final_route, r.proposed_route)='resale' AND coalesce(r.grade,'A') IN ('A','B')
                    AND (r.status <> 'completed' OR r.decided_at > now() - interval '14 days') GROUP BY 1)
                SELECT p.sku, p.category, coalesce(d.last28,0) AS last28, coalesce(d.prev28,0) AS prev28, coalesce(rs.n,0) AS resellable
                FROM products p LEFT JOIN d ON d.sku=p.sku LEFT JOIN rs ON rs.sku=p.sku
                WHERE (%s::text IS NULL OR p.category=%s)""", (cat, cat))
    out = []
    for r in rows:
        forecast = math.ceil(0.7 * r["last28"] + 0.3 * r["prev28"])
        out.append({"sku": r["sku"], "category": r["category"], "forecast_demand_28d": forecast,
                    "resellable_returns_in_pipeline": r["resellable"], "recommended_fresh_order": max(0, forecast - r["resellable"])})
    out.sort(key=lambda x: (-x["forecast_demand_28d"], x["sku"]))
    out = out[:max(1, min(limit, 80))]
    return {"horizon_days": 28, "rows": out,
            "totals": {k: sum(x[k] for x in out) for k in ("forecast_demand_28d", "resellable_returns_in_pipeline", "recommended_fresh_order")},
            "method": "forecast = ceil(0.7 x units sold last 28 days + 0.3 x previous 28 days); resellable = grade A/B returns routed "
                      "to resale that are open or decided in the last 14 days; recommended = max(0, forecast - resellable)."}


# ------------------------------------------------------------------ registry

_DAYS = {"type": "integer", "minimum": 1, "maximum": 730}
_CAT = {"type": "string", "enum": ["apparel", "small_electronics", "homeware", "personal_care"]}

TOOLS: dict[str, dict] = {
    "returns_summary": {
        "fn": returns_summary, "audiences": ["retailer", "3pl", "insurer", "regulator"],
        "description": "Return volumes by week, category and channel, and the overall return rate (returns / units sold) for the window.",
        "inputSchema": {"type": "object", "properties": {"weeks": {"type": "integer", "minimum": 1, "maximum": 52, "default": 12}}, "additionalProperties": False},
    },
    "return_rate_by_dimension": {
        "fn": return_rate_by_dimension, "audiences": ["retailer", "regulator"],
        "description": "Return rate by category, store, channel or reason: rows of {key, orders (units sold), returns, rate}.",
        "inputSchema": {"type": "object", "properties": {"dimension": {"type": "string", "enum": ["category", "store", "channel", "reason"], "default": "category"},
                                                         "days": _DAYS | {"default": 180}}, "additionalProperties": False},
    },
    "reverse_logistics_pipeline": {
        "fn": reverse_logistics_pipeline, "audiences": ["retailer", "3pl"],
        "description": "Items by reverse-logistics stage (registered, in transit to centre, awaiting check, routed, completed) and by destination route, "
                       "with average days per stage. Transit days are modelled from the 3PL linehaul SLA by region (assumption, see result).",
        "inputSchema": {"type": "object", "properties": {"days": _DAYS | {"default": 90}}, "additionalProperties": False},
    },
    "disposition_economics": {
        "fn": disposition_economics, "audiences": ["retailer", "insurer"],
        "description": "Per final route and category: items, gross value, costs, supplier credit, net recovery (INR) and carbon saved (kg).",
        "inputSchema": {"type": "object", "properties": {"days": _DAYS | {"default": 365}, "category": _CAT}, "additionalProperties": False},
    },
    "insurance_exposure": {
        "fn": insurance_exposure, "audiences": ["retailer", "insurer"],
        "description": "Transit-damage and post-return loss claims by category: counts, insured value, estimated claimable (INR). "
                       "Assumption: derived by deterministic synthetic rules (transit damage = reason damaged_in_transit at 90% less INR 250; "
                       "post-return loss = synthetic ~2.5% custody-loss flag on completed items of INR 1,000+ at 80% less INR 500).",
        "inputSchema": {"type": "object", "properties": {"days": _DAYS | {"default": 365}}, "additionalProperties": False},
    },
    "compliance_report": {
        "fn": compliance_report, "audiences": ["retailer", "regulator"],
        "description": "Safety-gate blocks by rule ID, HC-SAFETY checks performed/passed/failed, unsafe resale count (must be 0) and recall batches handled.",
        "inputSchema": {"type": "object", "properties": {"days": _DAYS | {"default": 365}}, "additionalProperties": False},
    },
    "fresh_order_recommendation": {
        "fn": fresh_order_recommendation, "audiences": ["retailer"],
        "description": "Per SKU: 28-day forecast demand, resellable returns in the pipeline, and recommended fresh order = max(0, demand - resellable).",
        "inputSchema": {"type": "object", "properties": {"category": _CAT, "limit": {"type": "integer", "minimum": 1, "maximum": 80, "default": 20}},
                        "additionalProperties": False},
    },
}


def list_tools(audience: str) -> list[dict]:
    return [{"name": n, "description": t["description"], "inputSchema": t["inputSchema"], "audiences": t["audiences"],
             "available": audience in t["audiences"]} for n, t in TOOLS.items()]


def call(name: str, arguments: dict | None, audience: str) -> dict:
    if name not in TOOLS:
        raise KeyError(name)
    if audience not in TOOLS[name]["audiences"]:
        raise ToolRefused(name, audience)
    args = arguments or {}
    if not isinstance(args, dict):
        raise ToolArgError("arguments must be an object")
    allowed = set(TOOLS[name]["inputSchema"]["properties"])
    extra = set(args) - allowed
    if extra:
        raise ToolArgError(f"unknown argument(s): {', '.join(sorted(extra))}")
    try:
        return TOOLS[name]["fn"](args)
    except (TypeError, ValueError) as exc:
        raise ToolArgError(str(exc)) from exc
