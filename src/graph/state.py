"""TypedDict state schema for the LangGraph prior-authorization StateGraph."""

from __future__ import annotations

from typing import Any, TypedDict


class PriorAuthGraphState(TypedDict, total=False):
    """Mutable checkpointed state flowing through the LangGraph pipeline."""

    # Input metadata (raw patient object is NEVER serialized into LLM prompts or traces)
    case_id: str
    procedure_code: str
    procedure_name: str
    service_date: str
    raw_clinical_notes: str

    # Post-redaction safe state
    redacted_clinical_notes: str
    redaction_audit: dict[str, Any]
    evidence_snippets: list[dict[str, Any]]

    # MCP Retrieval & Policy state
    active_policy_id: str
    active_policy_version: str
    retrieved_clauses: list[dict[str, Any]]
    active_clauses: list[dict[str, Any]]

    # Proposer -> Critic -> Escalation Gate outputs
    proposer_draft: dict[str, Any]
    critic_audit: dict[str, Any]
    final_decision: str
    escalated_to_hitl: bool
    hitl_packet_id: str | None
    hitl_packet: dict[str, Any] | None
