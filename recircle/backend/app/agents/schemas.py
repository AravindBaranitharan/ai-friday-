"""Pydantic output schemas per agent (G5). A live model response is validated against its
agent's schema; an invalid response gets exactly one repair call, then the deterministic
fallback (schema_ok=false). Schemas cover the fields an agent's guard reads from the model;
fields owned by deterministic services are optional because the guard re-imposes them."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class _Out(BaseModel):
    model_config = ConfigDict(extra="allow")


class CustomerOrderOut(_Out):
    customer_flags: list[str] = []
    reason_theme: str


class ProductInspectionOut(_Out):
    grade: Literal["A", "B", "C", "D"]
    confidence: float = Field(ge=0, le=1)
    findings: list[str]
    missing_evidence: list[str] = []
    conflicts: list[str] = []
    evidence_request: Optional[str] = None


class SafetyComplianceOut(_Out):
    explanation: str


class RecoveryValueOut(_Out):
    best_route: Optional[Literal["resale", "repair", "supplier_return", "recycle"]] = None
    explanation: str


class Recommendation(_Out):
    route: Literal["resale", "repair", "supplier_return", "recycle"]
    location: Optional[str] = None
    rationale: str
    confidence: float = Field(ge=0, le=1)


class OrchestratorOut(_Out):
    recommendation: Optional[Recommendation] = None
    checkpoints: list = []
    next_status: Optional[str] = None


class RecoveryRoutingOut(_Out):
    handoff_note: str


class Message(_Out):
    subject: str
    body: str
    channel: Optional[str] = None


class CustomerExperienceOut(_Out):
    message: Message
    evidence_cited: list[str] = []


class PolicyAssistantOut(_Out):
    answer: str


class DecisionAssuranceOut(_Out):
    agrees: bool
    note: str


class VisionOut(_Out):
    findings: list[str]


SCHEMAS: dict[str, type[BaseModel]] = {
    "customer_order": CustomerOrderOut, "product_inspection": ProductInspectionOut, "safety_compliance": SafetyComplianceOut,
    "recovery_value": RecoveryValueOut, "orchestrator": OrchestratorOut, "recovery_routing": RecoveryRoutingOut,
    "customer_experience": CustomerExperienceOut, "policy_assistant": PolicyAssistantOut,
    "decision_assurance": DecisionAssuranceOut, "product_inspection_vision": VisionOut,
}
