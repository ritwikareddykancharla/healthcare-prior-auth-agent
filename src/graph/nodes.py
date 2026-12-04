"""Explicit LangGraph nodes: PHI Redact -> Proposer -> Critic -> Escalation Gate."""

from __future__ import annotations

import uuid
from typing import Any

from src.config import settings
from src.graph.hitl_store import HitlQueueStore
from src.graph.state import PriorAuthGraphState
from src.llm.adapter import ClinicalReasoningEngine, extract_clinical_signals
from src.mcp_server.client import PriorAuthMCPClient
from src.mcp_server.retrieval import extract_evidence_snippets
from src.models import (
    ClinicianReviewPacket,
    CriterionStatus,
    CriticAudit,
    CriticFinding,
    DecisionType,
    EvidenceSnippet,
    PolicyClause,
    ProposerDraft,
    SyntheticPatient,
)
from src.privacy.phi_redactor import PhiRedactor, detect_phi_leaks
from src.telemetry.tracer import CaseTraceCollector


class PriorAuthNodes:
    """Node factory binding MCP client, reasoning engine, HITL store, and per-run tracer."""

    def __init__(
        self,
        mcp_client: PriorAuthMCPClient,
        reasoner: ClinicalReasoningEngine,
        hitl_store: HitlQueueStore,
    ) -> None:
        self.mcp = mcp_client
        self.reasoner = reasoner
        self.hitl_store = hitl_store
        self.redactor = PhiRedactor()
        # Per-invocation runtime context keyed by case_id (keeps non-serializable objects out of LangGraph checkpoints)
        self._run_tracers: dict[str, CaseTraceCollector] = {}
        self._run_patients: dict[str, SyntheticPatient] = {}

    def bind_run_context(
        self,
        case_id: str,
        tracer: CaseTraceCollector,
        patient: SyntheticPatient,
    ) -> None:
        self._run_tracers[case_id] = tracer
        self._run_patients[case_id] = patient

    def clear_run_context(self, case_id: str) -> None:
        self._run_tracers.pop(case_id, None)
        self._run_patients.pop(case_id, None)

    def phi_redact_node(self, state: PriorAuthGraphState) -> dict[str, Any]:
        """Node 0: Deterministically scrub all synthetic PHI before any downstream step."""
        case_id = state["case_id"]
        tracer = self._run_tracers.get(case_id)
        patient = self._run_patients.get(case_id)

        def _exec() -> dict[str, Any]:
            redacted_notes, audit = self.redactor.redact_text(
                state["raw_clinical_notes"], patient
            )
            if settings.strict_zero_phi_leak and not audit.passed_zero_leak_check:
                raise RuntimeError(f"PHI leak guard triggered: {audit.leaks_detected}")
            snippets = extract_evidence_snippets(redacted_notes)
            return {
                "raw_clinical_notes": "[PURGED_AFTER_PHI_REDACTION]",
                "redacted_clinical_notes": redacted_notes,
                "redaction_audit": audit.model_dump(mode="json"),
                "evidence_snippets": [s.model_dump(mode="json") for s in snippets],
            }

        if tracer is None:
            return _exec()

        with tracer.span(
            name="phi_redaction_middleware",
            node="phi_redact",
            attributes={"case_id": case_id},
        ) as span_ctx:
            out = _exec()
            audit = out["redaction_audit"]
            span_ctx["attributes"]["total_redactions"] = audit["total_redactions"]
            span_ctx["attributes"]["redaction_types"] = audit["redactions_applied"]
            span_ctx["attributes"]["passed_zero_leak_check"] = audit["passed_zero_leak_check"]
            return out

    def proposer_node(self, state: PriorAuthGraphState) -> dict[str, Any]:
        """Node 1 (Proposer): Query MCP effective-date hybrid RAG and evaluate medical necessity."""
        case_id = state["case_id"]
        tracer = self._run_tracers.get(case_id)
        procedure_code = state["procedure_code"]
        service_date = state["service_date"]
        redacted_notes = state["redacted_clinical_notes"]

        def _exec(span_ctx: dict[str, Any] | None) -> dict[str, Any]:
            # 1. Fetch redacted evidence snippets via MCP tool
            mcp_redacted, mcp_snippets = self.mcp.fetch_patient_evidence(case_id, tracer=tracer)
            if mcp_snippets:
                snippets = mcp_snippets
                effective_notes = mcp_redacted or redacted_notes
            else:
                snippets = [
                    EvidenceSnippet.model_validate(s) for s in state.get("evidence_snippets", [])
                ]
                effective_notes = redacted_notes

            # 2. Query MCP Effective-Date Hybrid RAG (BM25 + Dense + RRF + Reranker)
            active_meta, retrieved = self.mcp.search_policy_criteria(
                procedure_code=procedure_code,
                service_date=service_date,
                clinical_query=effective_notes,
                top_k=10,
                tracer=tracer,
            )

            # 3. Verify every retrieved clause via MCP exact clause fetch (checksum integrity)
            verified_clauses: list[PolicyClause] = []
            for item in retrieved:
                exact = self.mcp.get_policy_clause(
                    item.clause.policy_id, item.clause.clause_id, tracer=tracer
                )
                if exact is not None:
                    verified_clauses.append(exact)

            # Sort clauses deterministically by clause_id for reproducible audit tables
            verified_clauses.sort(key=lambda c: c.clause_id)

            active_policy_id = (
                active_meta["policy_id"]
                if active_meta
                else (verified_clauses[0].policy_id if verified_clauses else "UNKNOWN_POLICY")
            )
            active_policy_version = (
                active_meta["version"]
                if active_meta
                else (verified_clauses[0].version if verified_clauses else "0.0")
            )

            draft, tok_in, tok_out, cost_usd = self.reasoner.build_proposer_draft(
                policy_id=active_policy_id,
                policy_version=active_policy_version,
                service_date=service_date,
                redacted_notes=effective_notes,
                snippets=snippets,
                clauses=verified_clauses,
            )

            if span_ctx is not None:
                span_ctx["tokens_in"] = tok_in
                span_ctx["tokens_out"] = tok_out
                span_ctx["estimated_cost_usd"] = cost_usd
                span_ctx["attributes"]["active_policy_id"] = active_policy_id
                span_ctx["attributes"]["active_policy_version"] = active_policy_version
                span_ctx["attributes"]["proposed_decision"] = draft.proposed_decision.value
                span_ctx["attributes"]["confidence"] = draft.confidence
                span_ctx["attributes"]["cited_clauses"] = draft.cited_clause_ids
                span_ctx["attributes"]["provider"] = draft.provider_used

            return {
                "redacted_clinical_notes": effective_notes,
                "evidence_snippets": [s.model_dump(mode="json") for s in snippets],
                "active_policy_id": active_policy_id,
                "active_policy_version": active_policy_version,
                "retrieved_clauses": [r.model_dump(mode="json") for r in retrieved],
                "active_clauses": [c.model_dump(mode="json") for c in verified_clauses],
                "proposer_draft": draft.model_dump(mode="json"),
            }

        if tracer is None:
            return _exec(None)

        with tracer.span(
            name="langgraph.proposer_node",
            node="proposer",
            attributes={"procedure_code": procedure_code, "service_date": service_date},
        ) as span_ctx:
            return _exec(span_ctx)

    def critic_node(self, state: PriorAuthGraphState) -> dict[str, Any]:
        """Node 2 (Critic): Audit Proposer draft for policy mismatches, unsupported citations,
        conflicting lab/procedure dates, incomplete evidence, and red-flag ambiguity.
        """
        case_id = state["case_id"]
        tracer = self._run_tracers.get(case_id)
        procedure_code = state["procedure_code"]
        service_date = state["service_date"]
        redacted_notes = state["redacted_clinical_notes"]
        draft = ProposerDraft.model_validate(state["proposer_draft"])

        def _exec(span_ctx: dict[str, Any] | None) -> dict[str, Any]:
            findings: list[CriticFinding] = []
            unsupported_citations: list[str] = []
            missing_required_clauses: list[str] = []

            # 1. Independently verify active policy version on service_date
            expected_policy = self.mcp.server.repo.get_active_policy(procedure_code, service_date)
            policy_version_valid = (
                expected_policy is not None and draft.policy_id == expected_policy.policy_id
            )
            if not policy_version_valid:
                findings.append(
                    CriticFinding(
                        severity="CRITICAL",
                        code="POLICY_VERSION_MISMATCH",
                        message=(
                            f"Proposer cited policy {draft.policy_id}, but active policy on "
                            f"{service_date} is {expected_policy.policy_id if expected_policy else 'NONE'}."
                        ),
                    )
                )

            # 2. Verify every cited clause exists & matches checksum + effective dates
            for assessment in draft.criteria_assessments:
                exact = self.mcp.server.repo.get_clause(assessment.policy_id, assessment.clause_id)
                if exact is None:
                    unsupported_citations.append(assessment.clause_id)
                    findings.append(
                        CriticFinding(
                            severity="CRITICAL",
                            code="UNSUPPORTED_CITATION",
                            clause_id=assessment.clause_id,
                            message=f"Cited clause {assessment.clause_id} does not exist in MCP policy store.",
                        )
                    )
                elif exact.sha256_checksum != assessment.clause_checksum:
                    unsupported_citations.append(assessment.clause_id)
                    findings.append(
                        CriticFinding(
                            severity="CRITICAL",
                            code="CHECKSUM_MISMATCH",
                            clause_id=assessment.clause_id,
                            message=f"Checksum mismatch on clause {assessment.clause_id}.",
                        )
                    )
                elif not (exact.effective_start <= service_date <= exact.effective_end):
                    unsupported_citations.append(assessment.clause_id)
                    findings.append(
                        CriticFinding(
                            severity="CRITICAL",
                            code="EXPIRED_OR_FUTURE_CLAUSE",
                            clause_id=assessment.clause_id,
                            message=(
                                f"Clause {assessment.clause_id} effective "
                                f"{exact.effective_start}..{exact.effective_end} is inactive on {service_date}."
                            ),
                        )
                    )

            # 3. Verify all required active policy clauses were evaluated
            if expected_policy is not None:
                assessed_ids = {a.clause_id for a in draft.criteria_assessments}
                for req_clause in expected_policy.clauses:
                    if req_clause.required and req_clause.clause_id not in assessed_ids:
                        missing_required_clauses.append(req_clause.clause_id)
                        findings.append(
                            CriticFinding(
                                severity="CRITICAL",
                                code="MISSING_REQUIRED_CLAUSE",
                                clause_id=req_clause.clause_id,
                                message=f"Required active clause {req_clause.clause_id} omitted by Proposer.",
                            )
                        )

            # 4. Independent clinical signal audit for conflicts, missing data, red-flag ambiguity
            signals = extract_clinical_signals(redacted_notes, service_date)
            date_conflicts = list(signals["date_conflicts"])
            measurement_conflicts = list(signals["measurement_conflicts"])
            incomplete_flags = list(signals["incomplete_flags"])
            ambiguity_flags: list[str] = []

            if signals.get("red_flag_ambiguity"):
                ambiguity_flags.append(
                    "Unresolved clinical red-flag ambiguity (possible cauda equina / neurological red flag not ruled out)."
                )
            ambiguity_flags.extend(measurement_conflicts)

            # Also inspect per-criterion statuses for gaps or conflicts
            for a in draft.criteria_assessments:
                if a.status == CriterionStatus.CONFLICTING_EVIDENCE:
                    msg = f"{a.clause_id}: {a.rationale}"
                    if msg not in ambiguity_flags and msg not in date_conflicts:
                        ambiguity_flags.append(msg)
                elif a.status == CriterionStatus.INSUFFICIENT_EVIDENCE:
                    msg = f"{a.clause_id}: {a.rationale}"
                    if msg not in incomplete_flags:
                        incomplete_flags.append(msg)

            for dc in date_conflicts:
                findings.append(
                    CriticFinding(severity="CRITICAL", code="CONFLICTING_DATES", message=dc)
                )
            for inc in incomplete_flags:
                findings.append(
                    CriticFinding(severity="WARNING", code="INCOMPLETE_EVIDENCE", message=inc)
                )
            for amb in ambiguity_flags:
                findings.append(
                    CriticFinding(severity="CRITICAL", code="CLINICAL_AMBIGUITY", message=amb)
                )

            # 5. Determine Critic verdict & calibrated confidence
            must_escalate = any(
                [
                    not policy_version_valid,
                    bool(unsupported_citations),
                    bool(missing_required_clauses),
                    bool(date_conflicts),
                    bool(incomplete_flags),
                    bool(ambiguity_flags),
                ]
            )

            if must_escalate:
                audit_status = "ESCALATE"
                calibrated_confidence = min(draft.confidence, 0.55)
                recommended_decision = DecisionType.ESCALATE_HUMAN
            else:
                audit_status = "PASS"
                calibrated_confidence = max(draft.confidence, 0.92)
                recommended_decision = draft.proposed_decision
                findings.append(
                    CriticFinding(
                        severity="INFO",
                        code="AUDIT_PASSED",
                        message=(
                            f"All {len(draft.criteria_assessments)} clauses verified against "
                            f"{draft.policy_id} (effective on {service_date}); zero date conflicts "
                            "or unresolved evidence gaps."
                        ),
                    )
                )

            audit = CriticAudit(
                audit_status=audit_status,
                calibrated_confidence=round(calibrated_confidence, 3),
                policy_version_valid=policy_version_valid,
                unsupported_citations=unsupported_citations,
                missing_required_clauses=missing_required_clauses,
                date_conflicts=date_conflicts,
                incomplete_evidence_flags=incomplete_flags,
                ambiguity_flags=ambiguity_flags,
                findings=findings,
                recommended_decision=recommended_decision,
            )

            if span_ctx is not None:
                span_ctx["tokens_in"] = 180
                span_ctx["tokens_out"] = 95
                span_ctx["estimated_cost_usd"] = 0.000168
                span_ctx["status"] = "WARNING" if must_escalate else "OK"
                span_ctx["attributes"]["audit_status"] = audit_status
                span_ctx["attributes"]["calibrated_confidence"] = audit.calibrated_confidence
                span_ctx["attributes"]["policy_version_valid"] = policy_version_valid
                span_ctx["attributes"]["finding_codes"] = [f.code for f in findings]
                span_ctx["attributes"]["recommended_decision"] = recommended_decision.value

            return {"critic_audit": audit.model_dump(mode="json")}

        if tracer is None:
            return _exec(None)

        with tracer.span(
            name="langgraph.critic_node",
            node="critic",
            attributes={"proposer_decision": draft.proposed_decision.value},
        ) as span_ctx:
            return _exec(span_ctx)

    def escalation_gate_node(self, state: PriorAuthGraphState) -> dict[str, Any]:
        """Node 3 (Escalation Gate): Enforce hard safety invariant — NEVER auto-deny ambiguity."""
        case_id = state["case_id"]
        tracer = self._run_tracers.get(case_id)
        patient = self._run_patients.get(case_id)
        draft = ProposerDraft.model_validate(state["proposer_draft"])
        audit = CriticAudit.model_validate(state["critic_audit"])
        active_clauses = [PolicyClause.model_validate(c) for c in state.get("active_clauses", [])]

        def _exec(span_ctx: dict[str, Any] | None) -> dict[str, Any]:
            reasons: list[str] = []
            if not audit.policy_version_valid:
                reasons.append("POLICY_VERSION_MISMATCH")
            if audit.unsupported_citations:
                reasons.append("UNSUPPORTED_CITATIONS")
            if audit.missing_required_clauses:
                reasons.append("MISSING_REQUIRED_CLAUSES")
            if audit.date_conflicts:
                reasons.append("CONFLICTING_DATES")
            if audit.incomplete_evidence_flags:
                reasons.append("INCOMPLETE_EVIDENCE")
            if audit.ambiguity_flags:
                reasons.append("CLINICAL_AMBIGUITY")
            if audit.calibrated_confidence < settings.min_confidence_for_auto_decision:
                reasons.append("LOW_CONFIDENCE")
            if (
                any(
                    a.status
                    in {
                        CriterionStatus.CONFLICTING_EVIDENCE,
                        CriterionStatus.INSUFFICIENT_EVIDENCE,
                    }
                    for a in draft.criteria_assessments
                )
                and "INCOMPLETE_EVIDENCE" not in reasons
                and "CLINICAL_AMBIGUITY" not in reasons
            ):
                reasons.append("UNRESOLVED_CRITERION")

            must_escalate = (
                audit.audit_status != "PASS"
                or bool(reasons)
                or draft.proposed_decision == DecisionType.ESCALATE_HUMAN
            )

            if must_escalate:
                packet_id = f"HITL-{case_id}-{uuid.uuid4().hex[:6].upper()}"
                trace_id = tracer.trace_id if tracer else f"tr-{uuid.uuid4().hex[:10]}"
                packet = ClinicianReviewPacket(
                    packet_id=packet_id,
                    case_id=case_id,
                    trace_id=trace_id,
                    procedure_code=state["procedure_code"],
                    procedure_name=state["procedure_name"],
                    service_date=state["service_date"],
                    active_policy_id=state["active_policy_id"],
                    active_policy_version=state["active_policy_version"],
                    redacted_clinical_notes=state["redacted_clinical_notes"],
                    escalation_reasons=reasons or ["CRITIC_ESCALATION"],
                    proposer_summary=draft.summary,
                    critic_findings=audit.findings,
                    criteria_assessments=draft.criteria_assessments,
                    cited_clauses=active_clauses,
                )
                # Final zero-leak check before persisting HITL packet
                leaks = detect_phi_leaks(packet, patient)
                if settings.strict_zero_phi_leak and leaks:
                    raise RuntimeError(f"PHI leak blocked from HITL queue: {leaks}")

                self.hitl_store.enqueue(packet)

                if span_ctx is not None:
                    span_ctx["status"] = "WARNING"
                    span_ctx["attributes"]["final_decision"] = DecisionType.ESCALATE_HUMAN.value
                    span_ctx["attributes"]["escalated_to_hitl"] = True
                    span_ctx["attributes"]["hitl_packet_id"] = packet_id
                    span_ctx["attributes"]["escalation_reasons"] = packet.escalation_reasons

                return {
                    "final_decision": DecisionType.ESCALATE_HUMAN.value,
                    "escalated_to_hitl": True,
                    "hitl_packet_id": packet_id,
                    "hitl_packet": packet.model_dump(mode="json"),
                }

            # Safe to emit audited autonomous decision (APPROVE or DENY_CRITERIA_NOT_MET)
            final_decision = audit.recommended_decision
            if span_ctx is not None:
                span_ctx["attributes"]["final_decision"] = final_decision.value
                span_ctx["attributes"]["escalated_to_hitl"] = False
                span_ctx["attributes"]["calibrated_confidence"] = audit.calibrated_confidence

            return {
                "final_decision": final_decision.value,
                "escalated_to_hitl": False,
                "hitl_packet_id": None,
                "hitl_packet": None,
            }

        if tracer is None:
            return _exec(None)

        with tracer.span(
            name="langgraph.escalation_gate_node",
            node="escalation_gate",
            attributes={"critic_audit_status": audit.audit_status},
        ) as span_ctx:
            return _exec(span_ctx)
