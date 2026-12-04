"""Real LangGraph StateGraph orchestration with persistent MemorySaver checkpointing."""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from src.graph.hitl_store import HitlQueueStore
from src.graph.nodes import PriorAuthNodes
from src.graph.state import PriorAuthGraphState
from src.llm.adapter import ClinicalReasoningEngine
from src.mcp_server.client import PriorAuthMCPClient
from src.models import (
    AdjudicationResult,
    CriticAudit,
    DecisionType,
    PriorAuthCase,
    ProposerDraft,
    RedactionAuditReport,
)
from src.privacy.phi_redactor import detect_phi_leaks
from src.telemetry.tracer import CaseTraceCollector


class PriorAuthAgentWorkflow:
    """LangGraph-powered Prior-Authorization Agent with MCP Hybrid RAG & HITL safety gate."""

    def __init__(
        self,
        mcp_client: PriorAuthMCPClient | None = None,
        reasoner: ClinicalReasoningEngine | None = None,
        hitl_store: HitlQueueStore | None = None,
    ) -> None:
        self.mcp = mcp_client or PriorAuthMCPClient()
        self.reasoner = reasoner or ClinicalReasoningEngine()
        self.hitl_store = hitl_store or HitlQueueStore()
        self.checkpointer = MemorySaver()
        self.nodes = PriorAuthNodes(self.mcp, self.reasoner, self.hitl_store)
        self.graph = self._compile_graph()

    def _compile_graph(self):
        builder = StateGraph(PriorAuthGraphState)
        builder.add_node("phi_redact", self.nodes.phi_redact_node)
        builder.add_node("proposer", self.nodes.proposer_node)
        builder.add_node("critic", self.nodes.critic_node)
        builder.add_node("escalation_gate", self.nodes.escalation_gate_node)

        builder.add_edge(START, "phi_redact")
        builder.add_edge("phi_redact", "proposer")
        builder.add_edge("proposer", "critic")
        builder.add_edge("critic", "escalation_gate")
        builder.add_edge("escalation_gate", END)

        return builder.compile(checkpointer=self.checkpointer)

    def adjudicate(self, case: PriorAuthCase) -> AdjudicationResult:
        """Run a synthetic prior-authorization case end-to-end through the LangGraph StateGraph."""
        self.mcp.register_case(case)
        tracer = CaseTraceCollector(case_id=case.case_id, patient=case.patient)
        self.nodes.bind_run_context(case.case_id, tracer, case.patient)

        initial_state: PriorAuthGraphState = {
            "case_id": case.case_id,
            "procedure_code": case.procedure_code,
            "procedure_name": case.procedure_name,
            "service_date": case.service_date,
            "raw_clinical_notes": case.clinical_notes,
        }
        config = {"configurable": {"thread_id": case.case_id}}

        try:
            final_state = self.graph.invoke(initial_state, config=config)
        finally:
            self.nodes.clear_run_context(case.case_id)

        case_trace = tracer.finalize()

        # Audit final graph state + trace for zero PHI leaks
        leaks_in_state = detect_phi_leaks(final_state, case.patient)
        redaction_audit = RedactionAuditReport.model_validate(final_state["redaction_audit"])
        if leaks_in_state:
            redaction_audit = redaction_audit.model_copy(
                update={
                    "leaks_detected": sorted(set(redaction_audit.leaks_detected + leaks_in_state)),
                    "passed_zero_leak_check": False,
                }
            )
            case_trace = case_trace.model_copy(
                update={"phi_leak_count": case_trace.phi_leak_count + len(leaks_in_state)}
            )

        return AdjudicationResult(
            case_id=case.case_id,
            trace_id=case_trace.trace_id,
            procedure_code=case.procedure_code,
            procedure_name=case.procedure_name,
            service_date=case.service_date,
            final_decision=DecisionType(final_state["final_decision"]),
            active_policy_id=final_state["active_policy_id"],
            active_policy_version=final_state["active_policy_version"],
            escalated_to_hitl=bool(final_state["escalated_to_hitl"]),
            hitl_packet_id=final_state.get("hitl_packet_id"),
            redaction_audit=redaction_audit,
            proposer_draft=ProposerDraft.model_validate(final_state["proposer_draft"]),
            critic_audit=CriticAudit.model_validate(final_state["critic_audit"]),
            trace=case_trace,
        )

    def get_checkpoint(self, case_id: str) -> dict[str, Any] | None:
        """Inspect persisted LangGraph checkpoint state for a `case_id` thread."""
        snapshot = self.graph.get_state({"configurable": {"thread_id": case_id}})
        if snapshot is None or not snapshot.values:
            return None
        return dict(snapshot.values)
