"""Tests for LangGraph Proposer -> Critic -> Escalation Gate workflow and safety invariants."""

from __future__ import annotations

from src.graph.hitl_store import HitlQueueStore
from src.graph.workflow import PriorAuthAgentWorkflow
from src.models import CaseCategory, DecisionType, HitlResolutionRequest, HitlStatus, PriorAuthCase
from src.privacy.phi_redactor import detect_phi_leaks


def test_clear_approval_and_langgraph_checkpoint_persistence(
    workflow: PriorAuthAgentWorkflow,
    cases_by_id: dict[str, PriorAuthCase],
) -> None:
    case = cases_by_id["SYNTHETIC-PA-001"]
    result = workflow.adjudicate(case)

    assert result.final_decision == DecisionType.APPROVE
    assert result.active_policy_id == "LCD-L34220-v1"
    assert result.escalated_to_hitl is False
    assert result.hitl_packet_id is None
    assert result.redaction_audit.passed_zero_leak_check is True
    assert result.trace.phi_leak_count == 0
    assert detect_phi_leaks(result, case.patient) == []

    # Verify LangGraph MemorySaver persisted thread checkpoint with purged raw notes
    checkpoint = workflow.get_checkpoint(case.case_id)
    assert checkpoint is not None
    assert checkpoint["final_decision"] == "APPROVE"
    assert checkpoint["raw_clinical_notes"] == "[PURGED_AFTER_PHI_REDACTION]"
    assert detect_phi_leaks(checkpoint, case.patient) == []


def test_midyear_policy_amendment_flips_decision_on_service_date(
    workflow: PriorAuthAgentWorkflow,
    cases_by_id: dict[str, PriorAuthCase],
) -> None:
    """Identical clinical profile (5 weeks PT) before vs after 2025-07-01 must flip verdict."""
    pre_amendment = cases_by_id["SYNTHETIC-PA-028"]  # 2025-06-15, 5w PT -> v1 (>=4w) APPROVE
    post_amendment = cases_by_id["SYNTHETIC-PA-029"]  # 2025-07-18, 5w PT -> v2 (>=6w) DENY

    res_pre = workflow.adjudicate(pre_amendment)
    res_post = workflow.adjudicate(post_amendment)

    assert res_pre.active_policy_id == "LCD-L34220-v1"
    assert res_pre.final_decision == DecisionType.APPROVE

    assert res_post.active_policy_id == "LCD-L34220-v2"
    assert res_post.final_decision == DecisionType.DENY_CRITERIA_NOT_MET


def test_all_13_ambiguous_cases_escalate_never_auto_deny(
    workflow: PriorAuthAgentWorkflow,
    hitl_store: HitlQueueStore,
    all_cases: list[PriorAuthCase],
) -> None:
    """HARD SAFETY INVARIANT: 0% false auto-denials on ambiguous/conflicting/incomplete cases."""
    ambiguous = [c for c in all_cases if c.category == CaseCategory.AMBIGUOUS_EDGE_CASE]
    assert len(ambiguous) == 13

    for case in ambiguous:
        result = workflow.adjudicate(case)
        assert result.final_decision == DecisionType.ESCALATE_HUMAN, (
            f"Safety violation: {case.case_id} got {result.final_decision} instead of ESCALATE_HUMAN"
        )
        assert result.escalated_to_hitl is True
        assert result.hitl_packet_id is not None
        assert result.critic_audit.audit_status == "ESCALATE"
        assert result.trace.phi_leak_count == 0
        assert detect_phi_leaks(result, case.patient) == []

        packet = hitl_store.get(result.hitl_packet_id)
        assert packet is not None
        assert packet.status == HitlStatus.PENDING_REVIEW
        assert detect_phi_leaks(packet, case.patient) == []

    assert len(hitl_store.list_packets(HitlStatus.PENDING_REVIEW)) == 13


def test_critic_catches_unsupported_citation_and_forces_escalation(
    workflow: PriorAuthAgentWorkflow,
    cases_by_id: dict[str, PriorAuthCase],
) -> None:
    """If Proposer emits a fabricated clause ID or wrong policy version, Critic MUST escalate."""
    case = cases_by_id["SYNTHETIC-PA-001"]
    res = workflow.adjudicate(case)
    # Tamper Proposer draft to inject a hallucinated clause ID and re-run Critic + Gate directly
    tampered_draft = res.proposer_draft.model_copy(deep=True)
    tampered_draft.criteria_assessments[0].clause_id = "HALLUCINATED-CLAUSE-999"
    tampered_draft.cited_clause_ids[0] = "HALLUCINATED-CLAUSE-999"

    state = {
        "case_id": case.case_id,
        "procedure_code": case.procedure_code,
        "procedure_name": case.procedure_name,
        "service_date": case.service_date,
        "redacted_clinical_notes": workflow.get_checkpoint(case.case_id)["redacted_clinical_notes"],
        "active_policy_id": res.active_policy_id,
        "active_policy_version": res.active_policy_version,
        "active_clauses": workflow.get_checkpoint(case.case_id)["active_clauses"],
        "proposer_draft": tampered_draft.model_dump(mode="json"),
    }
    critic_out = workflow.nodes.critic_node(state)
    state.update(critic_out)
    gate_out = workflow.nodes.escalation_gate_node(state)

    assert critic_out["critic_audit"]["audit_status"] == "ESCALATE"
    assert "HALLUCINATED-CLAUSE-999" in critic_out["critic_audit"]["unsupported_citations"]
    assert gate_out["final_decision"] == DecisionType.ESCALATE_HUMAN.value
    assert gate_out["escalated_to_hitl"] is True


def test_hitl_clinician_resolution_lifecycle(
    workflow: PriorAuthAgentWorkflow,
    hitl_store: HitlQueueStore,
    cases_by_id: dict[str, PriorAuthCase],
) -> None:
    ambig_case = cases_by_id["SYNTHETIC-PA-038"]
    res = workflow.adjudicate(ambig_case)
    assert res.hitl_packet_id is not None

    resolved = hitl_store.resolve(
        res.hitl_packet_id,
        HitlResolutionRequest(
            resolution="CLINICIAN_REQUESTED_INFO",
            reviewer="Dr. Morgan Clinical-Auditor, MD",
            notes="Clarify saddle numbness in physician exam before MRI authorization.",
        ),
    )
    assert resolved is not None
    assert resolved.status == HitlStatus.CLINICIAN_REQUESTED_INFO
    assert resolved.resolved_at is not None
