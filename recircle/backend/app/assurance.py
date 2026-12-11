"""Decision Assurance Check (G7). Runs after the Returns Orchestrator.

Deterministic checks re-derive the decision's invariants independently of the agents:
  AS-01 proposed route eligible and not blocked by the safety gate
  AS-02 mandatory evidence present before any disposition is proposed
  AS-03 required checkpoints raised for safety-relevant categories (HC-SAFETY)
  AS-04 confidence threshold respected (HC-CONDITION below 0.80 or on conflict; DA-01 only at >= 0.80)
  AS-05 valuation numbers recomputed by the calculator and equal
In live mode a second-family model (REVIEW_MODEL, a different family from LLM_MODEL) reviews
the decision. Any failed check or reviewer disagreement raises HC-CONDITION and stops DA-01
auto-approval. Assurance never changes the route, the safety gate or the refund.
"""
from __future__ import annotations

from . import config, llm
from .agents.base import AgentResult, prompt
from .services import valuation

AGENT_ID = "decision_assurance"
TITLE = "Decision Assurance Check"
VAL_FIELDS = ("eligible", "gross_value", "repair_cost", "handling_cost", "logistics_cost", "supplier_credit", "net_value", "rank")


def _check(cid: str, label: str, passed: bool, detail: str) -> dict:
    return {"id": cid, "label": label, "passed": bool(passed), "detail": detail}


def deterministic_checks(f: dict, insp: dict, safety: dict, valuations: list[dict], orc: dict) -> list[dict]:
    rec = orc.get("recommendation")
    route = rec["route"] if rec else None
    cps = set(orc.get("checkpoints") or [c["checkpoint"] for c in orc.get("checkpoints_detail", [])])
    blocked = set(safety.get("blocked_routes") or [])
    by = {v["route"]: v for v in valuations}
    checks = []

    # AS-01
    if route is None:
        checks.append(_check("AS-01", "Proposed route not blocked", True, "No route proposed"))
    else:
        ok = route not in blocked and by.get(route, {}).get("eligible", False)
        checks.append(_check("AS-01", "Proposed route not blocked", ok,
                             f"{route} is eligible; blocked: {', '.join(sorted(blocked)) or 'none'}" if ok
                             else f"{route} is blocked or ineligible (blocked: {', '.join(sorted(blocked)) or 'none'})"))

    # AS-02
    missing = insp.get("missing_evidence") or []
    ok = not (route and missing)
    checks.append(_check("AS-02", "Mandatory evidence present", ok,
                         "Evidence complete" if not missing else
                         (f"Disposition proposed with {len(missing)} evidence item(s) missing" if route
                          else f"Paused for {len(missing)} missing item(s); no disposition proposed")))

    # AS-03 (contract rule 1, re-derived from facts rather than trusting the gate output alone)
    need, why = bool(safety.get("required_checks")), []
    if safety.get("required_checks"):
        why.append("mandatory check(s): " + ", ".join(safety["required_checks"]))
    ck = f.get("checklist") or {}
    if f.get("category") == "small_electronics" and route in ("resale", "repair") \
            and not (f.get("path") == "standard" and ck.get("seal_intact") is True):
        need = True
        why.append("small electronics resale or repair")
    if f.get("category") == "personal_care" and (ck.get("seal_intact") is False or ck.get("product_used") or ck.get("contamination_signs")):
        need = True
        why.append("opened or used personal care")
    hyg_block = f.get("category") == "apparel" and (f.get("product") or {}).get("hygiene_sensitive") \
        and ck.get("hygiene_liner_intact") is False and route == "resale"
    ok = (not need or "HC-SAFETY" in cps or route is None) and not hyg_block
    checks.append(_check("AS-03", "Required safety checkpoints raised", ok,
                         ("Resale proposed for hygiene-sensitive apparel with liner removed" if hyg_block else
                          ("HC-SAFETY raised for " + "; ".join(why) if need and ok else
                           ("No route proposed" if need and route is None else
                            ("HC-SAFETY missing for " + "; ".join(why) if need else "No safety checkpoint required"))))))

    # AS-04
    conf = float(insp.get("confidence") or 0)
    low = conf < 0.80 or bool(insp.get("conflicts"))
    auto = orc.get("next_status") == "approved"
    problems = []
    if route and low and "HC-CONDITION" not in cps:
        problems.append(f"confidence {conf:.2f}{' with conflicts' if insp.get('conflicts') else ''} but HC-CONDITION not raised")
    if auto and (conf < 0.80 or f.get("path") != "standard" or route != "resale" or safety.get("required_checks") or missing):
        problems.append("DA-01 auto-approval outside its conditions")
    if rec and not (0 <= float(rec.get("confidence", 0)) <= 1):
        problems.append("recommendation confidence outside 0..1")
    checks.append(_check("AS-04", "Confidence threshold respected", not problems,
                         "; ".join(problems) if problems else
                         f"Condition confidence {conf:.2f}" + (" (HC-CONDITION raised)" if low and route else "")
                         + ("; DA-01 conditions met" if auto else "")))

    # AS-05
    if not valuations:
        checks.append(_check("AS-05", "Valuation recomputed and equal", True, "No valuation required at this stage"))
    else:
        fresh = {v["route"]: v for v in valuation.calculate(f, insp["grade"], list(safety.get("blocked_routes") or []))}
        diffs = []
        for r, v in by.items():
            fv = fresh.get(r)
            if fv is None:
                diffs.append(f"{r}: unknown route")
                continue
            bad = [k for k in VAL_FIELDS if v.get(k) != fv.get(k)]
            if bad:
                diffs.append(f"{r}: {', '.join(bad)} differ")
            elif v["eligible"] and v["net_value"] != v["gross_value"] + v["supplier_credit"] - v["repair_cost"] - v["handling_cost"] - v["logistics_cost"]:
                diffs.append(f"{r}: net value does not add up")
        checks.append(_check("AS-05", "Valuation recomputed and equal", not diffs,
                             "; ".join(diffs) if diffs else f"{len(by)} route valuations recomputed; all equal"))
    return checks


def reviewer_payload(f, insp, safety, valuations, orc, checks) -> dict:
    return {"path": f.get("path"), "category": f.get("category"), "price": (f.get("product") or {}).get("price"),
            "inspection": {k: insp.get(k) for k in ("grade", "confidence", "conflicts", "missing_evidence")},
            "safety": {k: safety.get(k) for k in ("blocked_routes", "required_checks", "quarantine")},
            "valuations": [{k: v[k] for k in ("route", "eligible", "net_value", "workings", "rank")} for v in valuations],
            "decision": {"recommendation": orc.get("recommendation"), "checkpoints": orc.get("checkpoints"),
                         "next_status": orc.get("next_status")},
            "deterministic_checks": checks}


def run(f: dict, insp: dict, safety: dict, valuations: list[dict], orc: dict, force_fallback: bool = False) -> AgentResult:
    checks = deterministic_checks(f, insp, safety, valuations, orc)
    reviewer, skipped = None, None
    fam_main, fam_rev = llm.model_family(config.LLM_MODEL), llm.model_family(config.REVIEW_MODEL)
    fb = {"agrees": all(c["passed"] for c in checks), "note": "Deterministic checks only (no reviewer output)."}
    if config.live_enabled() and not force_fallback and config.REVIEW_MODEL and fam_rev == fam_main:
        skipped = f"Reviewer skipped: REVIEW_MODEL family '{fam_rev}' equals LLM_MODEL family '{fam_main}'"
        meta = llm.CallMeta(mode="deterministic")
    else:
        raw, meta = llm.call_json(prompt(AGENT_ID), reviewer_payload(f, insp, safety, valuations, orc, checks), fb,
                                  model=config.REVIEW_MODEL or None, force_fallback=force_fallback, agent=AGENT_ID)
        if meta.mode == "live":
            reviewer = {"model": meta.model, "family": llm.model_family(meta.model), "agrees": bool(raw.get("agrees")),
                        "note": str(raw.get("note", ""))[:400]}
        else:
            skipped = {"budget_blocked": "Reviewer not run: budget envelope exhausted",
                       "fallback": "Reviewer not run: fallback mode (no live model)" if not meta.error else f"Reviewer failed: {meta.error}"
                       }.get(meta.mode, "Reviewer not run")
    passed = all(c["passed"] for c in checks) and (reviewer is None or reviewer["agrees"])
    out = {"passed": passed, "checks": checks, "reviewer": reviewer, "reviewer_note": skipped}
    failed = [c for c in checks if not c["passed"]]
    if passed:
        summary = f"All {len(checks)} assurance checks passed" + (f"; {reviewer['family']} reviewer agrees." if reviewer else ".")
    else:
        parts = [f"{c['id']} {c['label'].lower()}" for c in failed]
        if reviewer and not reviewer["agrees"]:
            parts.append(f"{reviewer['family']} reviewer disagrees")
        summary = "Assurance failed: " + "; ".join(parts) + ". HC-CONDITION raised."
    return AgentResult(out, summary, meta)


def failure_reason(out: dict) -> str:
    parts = [f"{c['id']} {c['detail']}" for c in out["checks"] if not c["passed"]]
    if out.get("reviewer") and not out["reviewer"]["agrees"]:
        parts.append(f"reviewer ({out['reviewer']['model']}) disagrees: {out['reviewer']['note']}")
    return "Assurance check: " + "; ".join(parts)
