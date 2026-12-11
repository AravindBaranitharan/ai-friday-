"""Auth, ops endpoints (budget, ledger, prompts, doctor), MCP scoping and ingest lineage."""
import csv
import io

import pytest


def test_login_and_me(client, token):
    t = token("admin", "Admin@2026")
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {t}"})
    assert r.status_code == 200 and r.json()["role"] == "admin"


def test_bad_login_401(client):
    assert client.post("/api/auth/login", json={"username": "admin", "password": "nope"}).status_code == 401


def test_bad_token_401(client):
    assert client.get("/api/returns", headers={"Authorization": "Bearer not-a-token"}).status_code == 401


def test_checkpoint_permission_403(client, make_case, token):
    c = make_case("SCN-APP-RPR")
    task = next(t for t in c["tasks"] if t["checkpoint"] == "HC-DISPOSITION")
    t = token("assessor", "Assess@2026")
    r = client.post(f"/api/tasks/{task['id']}/decision", headers={"Authorization": f"Bearer {t}"},
                    json={"decision": "approve", "route": "repair", "reason": "x", "approver": "x"})
    assert r.status_code == 403 and "not authorised" in r.json()["detail"]


def test_ops_budget(client):
    d = client.get("/api/ops/budget").json()
    assert d["limit_usd"] == 50.0 and isinstance(d["blocked_calls"], int)
    envs = {e["name"]: e for e in d["envelopes"]}
    assert {k: v["limit_usd"] for k, v in envs.items()} == {"explore": 10, "build": 20, "validate": 15, "reserve": 5}
    assert envs["reserve"]["spendable"] is False and all(envs[k]["spendable"] for k in ("explore", "build", "validate"))
    assert "budget" in client.get("/api/meta").json()


def test_ops_ledger_and_export(client, make_case):
    make_case("SCN-APP-STD")
    rows = client.get("/api/ops/ledger?limit=5").json()
    assert 0 < len(rows) <= 5 and {"prompt_id", "template_sha256", "git_commit", "schema_ok", "envelope"} <= set(rows[0])
    assert all(r["agent"] == "orchestrator" for r in client.get("/api/ops/ledger?agent=orchestrator&limit=10").json())
    r = client.get("/api/ops/ledger/export?format=csv")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    header = next(csv.reader(io.StringIO(r.text)))
    assert header[:4] == ["id", "ts", "return_id", "agent"]
    r = client.get("/api/ops/ledger/export?format=jsonl")
    assert r.status_code == 200 and r.text.startswith("{")
    assert client.get("/api/ops/ledger/export?format=xml").status_code == 400


def test_ops_prompts(client):
    d = client.get("/api/ops/prompts").json()
    ids = {p["agent"]: p for p in d}
    assert {"orchestrator", "policy_assistant", "decision_assurance", "customer_order"} <= set(ids)
    for p in d:
        assert p["id"].startswith("PRM-") and p["version"] == "1.0" and len(p["sha256"]) == 64 and not p["text"].startswith("---")


def test_ops_doctor_without_key(client):
    d = client.get("/api/ops/doctor").json()
    assert d["key_set"] is False and d["mode"] == "fallback"
    by = {c["id"]: c for c in d["checks"]}
    assert by["DR-02"]["status"] == "skip" and by["DR-07"]["status"] == "pass"  # gpt (openai) vs deepseek
    assert all(c["status"] in ("pass", "warn", "fail", "skip") for c in d["checks"])


def test_mcp_regulator_refused_fresh_order(client, token):
    if client.get("/mcp/health").status_code == 404:
        pytest.skip("MCP server (Stream A) not mounted yet")
    t = token("regulator", "Regulator@2026")
    r = client.post("/mcp", headers={"Authorization": f"Bearer {t}"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "fresh_order_recommendation", "arguments": {}}})
    assert r.json()["error"]["code"] == -32003


def test_ingest_lineage_counts(client):
    r = client.get("/api/data/batches")
    if r.status_code == 404:
        pytest.skip("Ingest (Stream A) not mounted yet")
    batches = r.json()
    assert batches, "seed should create historic batches"
    b = batches[0]
    assert b["rows_staged"] == b["rows_published"] + b["rows_rejected"]
