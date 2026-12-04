"""Domain schemas for the Auditable Healthcare Prior-Authorization Agent."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class DecisionType(str, Enum):
    APPROVE = "APPROVE"
    DENY_CRITERIA_NOT_MET = "DENY_CRITERIA_NOT_MET"
    ESCALATE_HUMAN = "ESCALATE_HUMAN"


class CriterionStatus(str, Enum):
    MET = "MET"
    NOT_MET = "NOT_MET"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    CONFLICTING_EVIDENCE = "CONFLICTING_EVIDENCE"


class CaseCategory(str, Enum):
    CLEAR_APPROVAL = "clear_approval"
    MISSING_PREREQUISITE = "missing_prerequisite"
    POLICY_AMENDMENT = "policy_amendment"
    AMBIGUOUS_EDGE_CASE = "ambiguous_edge_case"


class HitlStatus(str, Enum):
    PENDING_REVIEW = "PENDING_REVIEW"
    CLINICIAN_APPROVED = "CLINICIAN_APPROVED"
    CLINICIAN_REQUESTED_INFO = "CLINICIAN_REQUESTED_INFO"
    CLINICIAN_DENIED = "CLINICIAN_DENIED"


class ThresholdSpec(BaseModel):
    """Structured threshold specification embedded in a CMS-style policy clause."""

    metric: str
    operator: Literal[">=", "<=", ">", "<", "==", "in", "present", "within_days"]
    value: Any
    unit: str | None = None
    alternative_override: str | None = None
    recency_days: int | None = None


class PolicyClause(BaseModel):
    """Individual auditable clinical coverage clause with effective-date bounds."""

    policy_id: str
    version: str
    procedure_code: str
    procedure_name: str
    effective_start: str  # YYYY-MM-DD
    effective_end: str  # YYYY-MM-DD
    clause_id: str
    criterion_key: str
    title: str
    text: str
    required: bool = True
    threshold_spec: ThresholdSpec
    sha256_checksum: str


class CoveragePolicy(BaseModel):
    """Effective-dated CMS-style LCD/NCD clinical coverage policy."""

    policy_id: str
    version: str
    title: str
    procedure_code: str
    procedure_name: str
    payer_source: str = "CMS Public LCD/NCD Synthetic Reference"
    effective_start: str
    effective_end: str
    amendment_summary: str
    clauses: list[PolicyClause]


class SyntheticPatient(BaseModel):
    """100% synthetic patient demographics (never real PHI)."""

    synthetic_marker: Literal["100_PERCENT_SYNTHETIC"] = "100_PERCENT_SYNTHETIC"
    patient_name: str
    mrn: str
    ssn: str
    dob: str
    phone: str
    email: str
    address: str


class PriorAuthCase(BaseModel):
    """Synthetic prior-authorization request with embedded PHI tokens for leak testing."""

    case_id: str
    category: CaseCategory
    procedure_code: str
    procedure_name: str
    service_date: str  # YYYY-MM-DD
    requesting_specialty: str
    patient: SyntheticPatient
    clinical_notes: str
    expected_policy_id: str
    expected_decision: DecisionType
    expected_escalation_reasons: list[str] = Field(default_factory=list)
    scenario_summary: str = ""


class EvidenceSnippet(BaseModel):
    """Redacted clinical evidence snippet with character span offsets."""

    snippet_id: str
    section: str
    text: str
    span_start: int
    span_end: int


class RetrievedClause(BaseModel):
    """Policy clause returned by hybrid RAG with component retrieval scores."""

    clause: PolicyClause
    bm25_score: float
    dense_score: float
    rrf_score: float
    rerank_score: float
    effective_date_matched: bool


class CriterionAssessment(BaseModel):
    """Structured evaluation of a single medical-necessity criterion."""

    clause_id: str
    policy_id: str
    clause_checksum: str
    criterion_key: str
    title: str
    status: CriterionStatus
    rationale: str
    evidence_spans: list[EvidenceSnippet] = Field(default_factory=list)
    extracted_value: Any = None
    observed_date: str | None = None
    conflict_detected: bool = False


class ProposerDraft(BaseModel):
    """Output of the LangGraph Proposer Node."""

    policy_id: str
    policy_version: str
    service_date: str
    proposed_decision: DecisionType
    confidence: float = Field(ge=0.0, le=1.0)
    criteria_assessments: list[CriterionAssessment]
    cited_clause_ids: list[str]
    summary: str
    provider_used: str = "deterministic"


class CriticFinding(BaseModel):
    """Individual finding raised by the Critic Node."""

    severity: Literal["INFO", "WARNING", "CRITICAL"]
    code: str
    message: str
    clause_id: str | None = None


class CriticAudit(BaseModel):
    """Output of the LangGraph Critic Node."""

    audit_status: Literal["PASS", "REVISE", "ESCALATE"]
    calibrated_confidence: float = Field(ge=0.0, le=1.0)
    policy_version_valid: bool
    unsupported_citations: list[str] = Field(default_factory=list)
    missing_required_clauses: list[str] = Field(default_factory=list)
    date_conflicts: list[str] = Field(default_factory=list)
    incomplete_evidence_flags: list[str] = Field(default_factory=list)
    ambiguity_flags: list[str] = Field(default_factory=list)
    findings: list[CriticFinding] = Field(default_factory=list)
    recommended_decision: DecisionType


class RedactionAuditReport(BaseModel):
    """Result of deterministic PHI scrubbing and zero-leak verification."""

    redactions_applied: dict[str, int] = Field(default_factory=dict)
    total_redactions: int = 0
    leaks_detected: list[str] = Field(default_factory=list)
    passed_zero_leak_check: bool = True


class TraceSpan(BaseModel):
    """OpenTelemetry-compatible execution span for waterfall rendering."""

    span_id: str
    trace_id: str
    parent_span_id: str | None = None
    name: str
    node: str
    start_time_ms: float
    duration_ms: float
    status: Literal["OK", "WARNING", "ERROR"] = "OK"
    attributes: dict[str, Any] = Field(default_factory=dict)
    tokens_in: int = 0
    tokens_out: int = 0
    estimated_cost_usd: float = 0.0


class CaseTrace(BaseModel):
    """Full trajectory waterfall trace for a single prior-authorization adjudication."""

    trace_id: str
    case_id: str
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    total_latency_ms: float
    total_tokens_in: int
    total_tokens_out: int
    total_cost_usd: float
    phi_leak_count: int
    spans: list[TraceSpan] = Field(default_factory=list)
    langfuse_exported: bool = False


class ClinicianReviewPacket(BaseModel):
    """Structured packet persisted into the HITL Escalation Queue."""

    packet_id: str
    case_id: str
    trace_id: str
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    procedure_code: str
    procedure_name: str
    service_date: str
    active_policy_id: str
    active_policy_version: str
    redacted_clinical_notes: str
    escalation_reasons: list[str]
    proposer_summary: str
    critic_findings: list[CriticFinding]
    criteria_assessments: list[CriterionAssessment]
    cited_clauses: list[PolicyClause]
    status: HitlStatus = HitlStatus.PENDING_REVIEW
    clinician_reviewer: str | None = None
    clinician_notes: str | None = None
    resolved_at: str | None = None


class AdjudicationResult(BaseModel):
    """End-to-end result of adjudicating a prior-authorization case."""

    case_id: str
    trace_id: str
    procedure_code: str
    procedure_name: str
    service_date: str
    final_decision: DecisionType
    active_policy_id: str
    active_policy_version: str
    escalated_to_hitl: bool
    hitl_packet_id: str | None = None
    redaction_audit: RedactionAuditReport
    proposer_draft: ProposerDraft
    critic_audit: CriticAudit
    trace: CaseTrace


class HitlResolutionRequest(BaseModel):
    """Request body for resolving a pending HITL review packet."""

    resolution: Literal["CLINICIAN_APPROVED", "CLINICIAN_REQUESTED_INFO", "CLINICIAN_DENIED"]
    reviewer: str = Field(min_length=2, max_length=120)
    notes: str = Field(min_length=3, max_length=2000)


class EvalCaseOutcome(BaseModel):
    """Per-case evaluation outcome for one system (baseline or LangGraph+MCP)."""

    case_id: str
    category: CaseCategory
    expected_policy_id: str
    predicted_policy_id: str
    policy_version_correct: bool
    expected_decision: DecisionType
    predicted_decision: DecisionType
    decision_correct: bool
    false_auto_denial_on_ambiguous: bool
    unsupported_citations: int
    total_citations: int
    phi_leaks: int
    latency_ms: float
    estimated_cost_usd: float


class EvalSystemMetrics(BaseModel):
    """Aggregate metrics for a benchmarked system over the 50-case suite."""

    system_name: str
    total_cases: int
    overall_decision_accuracy: float
    policy_version_accuracy: float
    amendment_case_accuracy: float
    ambiguous_case_escalation_rate: float
    false_auto_denial_rate_ambiguous: float
    false_auto_denial_count_ambiguous: int
    unsupported_citation_rate: float
    phi_leak_count: int
    avg_latency_ms: float
    p95_latency_ms: float
    total_cost_usd: float
    avg_cost_per_case_usd: float


class EvalGateCheck(BaseModel):
    """Individual deployment gate threshold verification."""

    metric: str
    threshold: str
    actual: str
    passed: bool


class EvalReport(BaseModel):
    """Complete head-to-head benchmark report & deployment gate verdict."""

    generated_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    dataset_path: str
    total_cases: int
    baseline_metrics: EvalSystemMetrics
    agent_metrics: EvalSystemMetrics
    gate_checks: list[EvalGateCheck]
    deployment_gate_passed: bool
    category_breakdown: dict[str, dict[str, float]]
    baseline_outcomes: list[EvalCaseOutcome]
    agent_outcomes: list[EvalCaseOutcome]
