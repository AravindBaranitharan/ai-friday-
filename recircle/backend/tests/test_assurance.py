"""Decision assurance flags forced inconsistencies (unit and end to end)."""
from app import assurance
from app.services import valuation


def _base():
    f = {"category": "apparel", "path": "standard", "checklist": {}, "product": {"hygiene_sensitive": False, "price": 1000}}
    insp = {"grade": "A", "confidence": 0.9, "conflicts": [], "missing_evidence": []}
    safety = {"blocked_routes": ["resale"], "required_checks": ["hygiene_inspection"], "quarantine": False}
    orc = {"recommendation": {"route": "resale", "confidence": 0.9}, "checkpoints": [], "next_status": "approved"}
    return f, insp, safety, orc


def test_blocked_route_and_missing_checkpoints_fail():
    f, insp, safety, orc = _base()
    checks = {c["id"]: c for c in assurance.deterministic_checks(f, insp, safety, [], orc)}
    assert not checks["AS-01"]["passed"]          # resale blocked by gate
    assert not checks["AS-03"]["passed"]          # HC-SAFETY not raised
    assert not checks["AS-04"]["passed"]          # DA-01 with required checks


def test_missing_evidence_with_disposition_fails():
    f, insp, safety, orc = _base()
    safety = {"blocked_routes": [], "required_checks": [], "quarantine": False}
    insp["missing_evidence"] = ["Product photo (front view)"]
    checks = {c["id"]: c for c in assurance.deterministic_checks(f, insp, safety, [], orc)}
    assert not checks["AS-02"]["passed"]


def test_forced_valuation_inconsistency_blocks_da01(client, make_case, monkeypatch):
    real = valuation.calculate

    def tampered(*a, **kw):  # the assurance recomputation disagrees with the numbers the agents used
        rows = real(*a, **kw)
        for r in rows:
            if r["route"] == "resale":
                r["net_value"] += 100
        return rows

    monkeypatch.setattr(assurance.valuation, "calculate", tampered)
    monkeypatch.setattr("app.workflow.valuation", type("V", (), {"calculate": staticmethod(real), "ROUTES": valuation.ROUTES})())
    c = make_case("SCN-APP-STD")
    assert c["assurance"]["passed"] is False
    as05 = next(x for x in c["assurance"]["checks"] if x["id"] == "AS-05")
    assert not as05["passed"] and "resale" in as05["detail"]
    assert c["status"] == "awaiting_approval"
    assert not any(a["approver"] == "Delegated authority rule DA-01" for a in c["approvals"])
    cond = [t for t in c["tasks"] if t["checkpoint"] == "HC-CONDITION" and t["status"] == "open"]
    assert cond and cond[0]["reason"].startswith("Assurance check:")
