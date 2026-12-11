"""Budget governor, retries with backoff, schema repair, spend header and ledger rows (fake client)."""
import json

import httpx
import openai

from app import governor, llm
from app.agents.base import prompt
from app.db import q

FB = {"answer": "deterministic"}
VALID = json.dumps({"answer": "From the model [POL-APP-003]"})


def _err(cls, status):
    req = httpx.Request("POST", "http://gateway.test/chat/completions")
    return cls("boom", response=httpx.Response(status, request=req), body=None)


def _ledger(rid):
    return q("SELECT * FROM prompt_ledger WHERE return_id=%s ORDER BY id DESC LIMIT 1", (rid,))[0]


def test_preflight_estimate_formula():
    est = governor.estimate(4000, 800, "gpt-4o-mini")
    assert abs(est - (1000 / 1e6 * 0.15 + 800 / 1e6 * 0.60) * 1.3) < 1e-9


def test_reserve_never_spendable():
    ok, reason = governor.preflight("reserve", 0.0)
    assert not ok and "never spendable" in reason


def test_governor_refuses_call_over_tiny_envelope(live_fake, monkeypatch, ledger_scope):
    fake = live_fake([VALID])
    monkeypatch.setitem(governor.ENVELOPES, "validate", 1e-9)
    out, meta = llm.call_json(prompt("policy_assistant"), {"question": "q"}, FB, agent="policy_assistant")
    assert out == FB and meta.mode == "budget_blocked" and "exceeds 'validate' envelope" in meta.blocked_reason
    assert fake.calls == []  # the call was never sent
    row = _ledger(ledger_scope)
    assert row["mode"] == "budget_blocked" and row["blocked_reason"] and row["envelope"] == "validate"
    assert governor.status()["blocked_calls"] >= 1


def test_retries_with_backoff_then_success(live_fake, ledger_scope):
    fake = live_fake([_err(openai.RateLimitError, 429), _err(openai.InternalServerError, 503), VALID])
    out, meta = llm.call_json(prompt("policy_assistant"), {"question": "q"}, FB, agent="policy_assistant")
    assert meta.mode == "live" and meta.retries == 2 and out["answer"].startswith("From the model")
    assert fake.sleeps == [2.0, 8.0] and len(fake.calls) == 3
    assert _ledger(ledger_scope)["retries"] == 2


def test_retries_exhausted_falls_back(live_fake, ledger_scope):
    live_fake([_err(openai.RateLimitError, 429)] * 3)
    out, meta = llm.call_json(prompt("policy_assistant"), {"question": "q"}, FB, agent="policy_assistant")
    assert out == FB and meta.mode == "fallback" and meta.retries == 2 and "RateLimitError" in meta.error


def test_non_retryable_error_not_retried(live_fake, ledger_scope):
    fake = live_fake([_err(openai.BadRequestError, 400)])
    _, meta = llm.call_json(prompt("policy_assistant"), {"question": "q"}, FB, agent="policy_assistant")
    assert meta.mode == "fallback" and meta.retries == 0 and len(fake.calls) == 1


def test_invalid_output_repaired_once(live_fake, ledger_scope):
    fake = live_fake(['{"wrong": 1}', VALID])
    out, meta = llm.call_json(prompt("policy_assistant"), {"question": "q"}, FB, agent="policy_assistant")
    assert meta.mode == "live" and meta.repaired and meta.schema_ok is True and out["answer"].startswith("From the model")
    assert "Return valid JSON for this schema" in fake.calls[1]["messages"][-1]["content"]
    row = _ledger(ledger_scope)
    assert row["repaired"] and row["schema_ok"] and row["tokens_in"] == 200


def test_still_invalid_after_repair_falls_back(live_fake, ledger_scope):
    fake = live_fake(["not json", '{"answer": 5}'])
    out, meta = llm.call_json(prompt("policy_assistant"), {"question": "q"}, FB, agent="policy_assistant")
    assert out == FB and meta.mode == "fallback" and meta.schema_ok is False and meta.repaired and len(fake.calls) == 2
    assert _ledger(ledger_scope)["schema_ok"] is False


def test_spend_header_used_for_cost(live_fake, ledger_scope):
    live_fake([VALID], headers={"x-litellm-response-cost": "0.0123"})
    _, meta = llm.call_json(prompt("policy_assistant"), {"question": "q"}, FB, agent="policy_assistant")
    assert meta.cost_usd == 0.0123 and meta.extra["cost_source"] == "gateway_header"
    row = _ledger(ledger_scope)
    assert row["cost_usd"] == 0.0123 and row["model_family"] == "openai" and row["prompt_id"] == "PRM-POLICY-ASSISTANT"


def test_model_family_inference():
    fam = llm.model_family
    assert fam("gpt-4o-mini") == "openai" and fam("o3-mini") == "openai"
    assert fam("claude-sonnet-4") == "anthropic" and fam("us.anthropic.claude-3-5-sonnet") == "anthropic"
    assert fam("deepseek-v4-flash") == "deepseek" and fam("llama-3.1-70b") == "meta"
    assert fam("kimi-k2") == "moonshot" and fam("gemini-2.5-pro") == "google"


def test_budget_blocked_case_still_routes(client, make_case, live_fake, monkeypatch):
    """With live mode on and every envelope exhausted, agents run their fallbacks labelled budget_blocked."""
    fake = live_fake([])
    for env in ("build", "validate"):
        monkeypatch.setitem(governor.ENVELOPES, env, 0.0)
    c = make_case("SCN-APP-RPR")
    assert fake.calls == []
    modes = {r["agent"]: r["mode"] for r in c["agent_runs"]}
    assert modes["orchestrator"] == "budget_blocked" and modes["router"] == "deterministic"
    assert c["path"] == "agentic" and c["proposed_route"] == "repair" and c["assurance"]["passed"]
