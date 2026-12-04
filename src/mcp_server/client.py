"""Typed MCP client wrapper that records every MCP tool call in OpenTelemetry traces."""

from __future__ import annotations

from typing import Any

from src.mcp_server.server import PriorAuthMCPServer
from src.models import EvidenceSnippet, PolicyClause, PriorAuthCase, RetrievedClause
from src.telemetry.tracer import CaseTraceCollector


class PriorAuthMCPClient:
    """In-process MCP tool client backed by `PriorAuthMCPServer`."""

    def __init__(self, server: PriorAuthMCPServer | None = None) -> None:
        self.server = server or PriorAuthMCPServer()

    def register_case(self, case: PriorAuthCase) -> None:
        self.server.register_case(case)

    def search_policy_criteria(
        self,
        procedure_code: str,
        service_date: str,
        clinical_query: str,
        top_k: int = 5,
        tracer: CaseTraceCollector | None = None,
    ) -> tuple[dict[str, Any] | None, list[RetrievedClause]]:
        args = {
            "procedure_code": procedure_code,
            "service_date": service_date,
            "clinical_query": clinical_query[:300],
            "top_k": top_k,
        }
        if tracer is not None:
            with tracer.span(
                name="mcp.tool.search_policy_criteria",
                node="mcp_retrieval",
                attributes={
                    "mcp_tool": "search_policy_criteria",
                    "procedure_code": procedure_code,
                    "service_date": service_date,
                    "top_k": top_k,
                },
            ) as span_ctx:
                raw = self.server.call_tool_sync("search_policy_criteria", args)
                results = [RetrievedClause.model_validate(r) for r in raw.get("results", [])]
                active = raw.get("active_policy")
                span_ctx["attributes"]["active_policy_id"] = (
                    active["policy_id"] if active else "NONE"
                )
                span_ctx["attributes"]["retrieved_clauses"] = [
                    {
                        "clause_id": r.clause.clause_id,
                        "bm25": r.bm25_score,
                        "dense": r.dense_score,
                        "rerank": r.rerank_score,
                    }
                    for r in results
                ]
                return active, results

        raw = self.server.call_tool_sync("search_policy_criteria", args)
        return raw.get("active_policy"), [
            RetrievedClause.model_validate(r) for r in raw.get("results", [])
        ]

    def get_policy_clause(
        self,
        policy_id: str,
        clause_id: str,
        tracer: CaseTraceCollector | None = None,
    ) -> PolicyClause | None:
        args = {"policy_id": policy_id, "clause_id": clause_id}
        if tracer is not None:
            with tracer.span(
                name="mcp.tool.get_policy_clause",
                node="mcp_retrieval",
                attributes={
                    "mcp_tool": "get_policy_clause",
                    "policy_id": policy_id,
                    "clause_id": clause_id,
                },
            ) as span_ctx:
                raw = self.server.call_tool_sync("get_policy_clause", args)
                span_ctx["attributes"]["found"] = bool(raw.get("found"))
                if not raw.get("found"):
                    return None
                return PolicyClause.model_validate(raw["clause"])

        raw = self.server.call_tool_sync("get_policy_clause", args)
        if not raw.get("found"):
            return None
        return PolicyClause.model_validate(raw["clause"])

    def fetch_patient_evidence(
        self,
        case_id: str,
        tracer: CaseTraceCollector | None = None,
    ) -> tuple[str, list[EvidenceSnippet]]:
        args = {"case_id": case_id}
        if tracer is not None:
            with tracer.span(
                name="mcp.tool.fetch_patient_evidence",
                node="mcp_retrieval",
                attributes={"mcp_tool": "fetch_patient_evidence", "case_id": case_id},
            ) as span_ctx:
                raw = self.server.call_tool_sync("fetch_patient_evidence", args)
                snippets = [EvidenceSnippet.model_validate(s) for s in raw.get("snippets", [])]
                span_ctx["attributes"]["snippet_count"] = len(snippets)
                span_ctx["attributes"]["redaction_passed"] = bool(
                    raw.get("redaction_audit", {}).get("passed_zero_leak_check", False)
                )
                return str(raw.get("redacted_clinical_notes", "")), snippets

        raw = self.server.call_tool_sync("fetch_patient_evidence", args)
        return str(raw.get("redacted_clinical_notes", "")), [
            EvidenceSnippet.model_validate(s) for s in raw.get("snippets", [])
        ]
