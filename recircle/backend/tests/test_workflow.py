"""Router precedence, safety gate, valuation, refund independence, assurance and ledger per agent."""
import json

import pytest

from app.db import q

SCENARIOS = ["SCN-APP-STD", "SCN-APP-RPR", "SCN-APP-HYG", "SCN-APP-DSP", "SCN-ELE-FT", "SCN-PC-OPN", "SCN-HOM-MSP"]


@pytest.fixture(scope="module")
def cases(make_case):
    return {sid: make_case(sid) for sid in SCENARIOS}


@pytest.mark.parametrize("sid", SCENARIOS)
def test_router_precedence_and_route(cases, scenario_map, sid):
    c, sc = cases[sid], scenario_map[sid]
    assert c["path"] == sc["expected_path"]
    assert (c["final_route"] or c["proposed_route"]) == sc["expected_route"]


@pytest.mark.parametrize("sid", SCENARIOS)
def test_assurance_step_runs_and_passes(cases, sid):
    c = cases[sid]
    assert c["assurance"] is not None and c["assurance"]["passed"], c["assurance"]
    assert {ch["id"] for ch in c["assurance"]["checks"]} == {"AS-01", "AS-02", "AS-03", "AS-04", "AS-05"}
    assert c["assurance"]["reviewer"] is None  # fallback mode: no second-family review
    runs = {r["agent"]: r for r in c["agent_runs"]}
    assert runs["decision_assurance"]["step"] == 7 and runs["decision_assurance"]["title"] == "Decision Assurance Check"


def test_standard_case_auto_approved_da01(cases):
    c = cases["SCN-APP-STD"]
    assert c["status"] == "completed" and c["final_route"] == "resale"
    assert any(a["approver"] == "Delegated authority rule DA-01" for a in c["approvals"])
    steps = {r["agent"]: r["step"] for r in c["agent_runs"]}
    assert steps["recovery_routing"] == 8 and steps["customer_experience"] == 9


@pytest.mark.parametrize("sid", ["SCN-PC-OPN", "SCN-APP-HYG"])
def test_safety_gate_blocks_resale(cases, sid):
    c = cases[sid]
    assert "resale" in c["safety"]["blocked_routes"]
    assert c["proposed_route"] != "resale"
    assert any(t["checkpoint"] == "HC-SAFETY" for t in c["tasks"])


def test_blocked_route_decision_409(client, cases):
    c = cases["SCN-PC-OPN"]
    task = next(t for t in c["tasks"] if t["checkpoint"] == "HC-DISPOSITION" and t["status"] == "open")
    r = client.post(f"/api/tasks/{task['id']}/decision",
                    json={"decision": "amend", "route": "resale", "reason": "test", "approver": "Pytest", "role": "returns_operations"})
    assert r.status_code == 409


def test_valuation_jacket_numbers(cases):
    by = {v["route"]: v for v in cases["SCN-APP-RPR"]["valuations"]}
    assert by["repair"]["net_value"] == 1950
    assert by["supplier_return"]["net_value"] == 1250
    assert by["recycle"]["net_value"] == 100
    assert by["repair"]["workings"].endswith("= 1,950")


@pytest.mark.parametrize("sid", SCENARIOS)
def test_refund_independent_of_disposition(cases, sid):
    c = cases[sid]
    line = next(ln for ln in c["order"]["lines"] if ln["id"] == c["line_id"])
    assert c["refund"]["decided_by"] == "refund_policy"
    assert c["refund"]["amount"] == line["unit_price"] * line["qty"]
    expected = "referred_to_customer_service" if sid == "SCN-APP-DSP" else ("issued" if c["status"] == "completed" else "eligible")
    assert c["refund"]["status"] == expected


def test_ledger_row_per_agent_call(cases):
    c = cases["SCN-APP-STD"]
    rows = q("SELECT agent, mode, prompt_id, prompt_version, template_sha256, git_commit, envelope FROM prompt_ledger WHERE return_id=%s", (c["id"],))
    agents = [r["agent"] for r in rows]
    llm_agents = {r["agent"] for r in c["agent_runs"] if r["agent"] != "router"}
    assert llm_agents <= set(agents), (llm_agents, agents)
    assert len(rows) == len([r for r in c["agent_runs"] if r["agent"] != "router"])
    for r in rows:
        assert r["prompt_id"].startswith("PRM-") and r["prompt_version"] == "1.0" and len(r["template_sha256"]) == 64
        assert r["git_commit"] and r["mode"] == "fallback"
    assert {r["envelope"] for r in rows if r["agent"] == "decision_assurance"} == {"validate"}


def test_sse_stream_shows_assurance_step(client, make_case):
    c = make_case("SCN-APP-RPR", assess=False)
    with client.stream("GET", f"/api/returns/{c['id']}/run") as r:
        events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    starts = [e for e in events if e["type"] == "agent_start"]
    da = next(e for e in starts if e["agent"] == "decision_assurance")
    assert da["title"] == "Decision Assurance Check" and da["step"] == 7
    order = [e["agent"] for e in starts]
    assert order.index("orchestrator") + 1 == order.index("decision_assurance")
    done = next(e for e in events if e["type"] == "agent_done" and e["agent"] == "decision_assurance")
    assert done["run"]["output"]["passed"] is True
    assert events[-1]["type"] == "complete" and events[-1]["case"]["assurance"]["passed"]
