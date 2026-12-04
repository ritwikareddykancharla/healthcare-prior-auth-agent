"""Official Model Context Protocol (MCP) server for Effective-Date Hybrid RAG.

Exposes three audited clinical tools using the official `mcp` Python SDK (`MCPServer`):
1. `search_policy_criteria(procedure_code, service_date, clinical_query, top_k)`
2. `get_policy_clause(policy_id, clause_id)`
3. `fetch_patient_evidence(case_id)`  (always PHI-redacted with span offsets)

Can be executed over stdio (`uv run python -m src.mcp_server.server`) or invoked
in-process through `PriorAuthMCPServer.call_tool_sync(...)` using identical tool schemas.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import mcp.types as mcp_types
from mcp.server import MCPServer

from src.config import settings
from src.mcp_server.retrieval import (
    HybridPolicyRetriever,
    PolicyRepository,
    extract_evidence_snippets,
)
from src.models import PriorAuthCase
from src.privacy.phi_redactor import PhiRedactor


class PriorAuthMCPServer:
    """MCP tool backend encapsulating policy retrieval and redacted patient evidence."""

    def __init__(
        self,
        policies_path: Path | None = None,
        cases_path: Path | None = None,
    ) -> None:
        self.repo = PolicyRepository(policies_path or settings.policies_path)
        self.retriever = HybridPolicyRetriever(self.repo)
        self.redactor = PhiRedactor()
        self._cases: dict[str, PriorAuthCase] = {}
        self._load_cases(cases_path or settings.eval_suite_path)
        self.server = self._build_mcp_server()

    def _load_cases(self, cases_path: Path) -> None:
        if cases_path.exists():
            raw = json.loads(cases_path.read_text(encoding="utf-8"))
            for item in raw:
                case = PriorAuthCase.model_validate(item)
                self._cases[case.case_id] = case

    def register_case(self, case: PriorAuthCase) -> None:
        """Register an ad-hoc synthetic case for MCP `fetch_patient_evidence` lookup."""
        self._cases[case.case_id] = case

    def list_tools(self) -> list[mcp_types.Tool]:
        return [
            mcp_types.Tool(
                name="search_policy_criteria",
                description=(
                    "Hybrid RAG search (BM25 + dense vector + RRF + pairwise reranking) "
                    "strictly filtered to the CMS coverage policy version active on service_date."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "procedure_code": {"type": "string", "description": "CPT or HCPCS code"},
                        "service_date": {
                            "type": "string",
                            "description": "Requested service date in YYYY-MM-DD format",
                        },
                        "clinical_query": {
                            "type": "string",
                            "description": "Redacted clinical summary or criterion query",
                        },
                        "top_k": {"type": "integer", "default": 5, "minimum": 1, "maximum": 15},
                    },
                    "required": ["procedure_code", "service_date", "clinical_query"],
                },
            ),
            mcp_types.Tool(
                name="get_policy_clause",
                description="Fetch an exact policy clause with effective-date metadata and SHA-256 checksum.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "policy_id": {"type": "string"},
                        "clause_id": {"type": "string"},
                    },
                    "required": ["policy_id", "clause_id"],
                },
            ),
            mcp_types.Tool(
                name="fetch_patient_evidence",
                description=(
                    "Fetch deterministically PHI-redacted clinical evidence snippets with exact "
                    "character span offsets for a synthetic prior-authorization case."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "case_id": {"type": "string"},
                    },
                    "required": ["case_id"],
                },
            ),
        ]

    def call_tool_sync(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Execute an MCP tool synchronously and return a JSON-serializable payload."""
        if name == "search_policy_criteria":
            procedure_code = str(arguments["procedure_code"])
            service_date = str(arguments["service_date"])
            clinical_query = str(arguments["clinical_query"])
            top_k = int(arguments.get("top_k", 5))

            # Defense-in-depth: scrub any stray PHI in query before search
            clean_query, _ = self.redactor.redact_text(clinical_query)
            active_policy = self.repo.get_active_policy(procedure_code, service_date)
            results = self.retriever.search_policy_criteria(
                procedure_code=procedure_code,
                service_date=service_date,
                clinical_query=clean_query,
                top_k=top_k,
            )
            return {
                "active_policy": (
                    {
                        "policy_id": active_policy.policy_id,
                        "version": active_policy.version,
                        "title": active_policy.title,
                        "effective_start": active_policy.effective_start,
                        "effective_end": active_policy.effective_end,
                        "amendment_summary": active_policy.amendment_summary,
                    }
                    if active_policy
                    else None
                ),
                "results": [r.model_dump(mode="json") for r in results],
            }

        if name == "get_policy_clause":
            policy_id = str(arguments["policy_id"])
            clause_id = str(arguments["clause_id"])
            clause = self.repo.get_clause(policy_id, clause_id)
            if clause is None:
                return {"found": False, "error": f"Clause {policy_id}/{clause_id} not found"}
            return {"found": True, "clause": clause.model_dump(mode="json")}

        if name == "fetch_patient_evidence":
            case_id = str(arguments["case_id"])
            case = self._cases.get(case_id)
            if case is None:
                return {"found": False, "error": f"Case {case_id} not found"}
            redacted_notes, audit = self.redactor.redact_text(case.clinical_notes, case.patient)
            snippets = extract_evidence_snippets(redacted_notes)
            return {
                "found": True,
                "case_id": case_id,
                "procedure_code": case.procedure_code,
                "service_date": case.service_date,
                "redaction_audit": audit.model_dump(mode="json"),
                "redacted_clinical_notes": redacted_notes,
                "snippets": [s.model_dump(mode="json") for s in snippets],
            }

        raise ValueError(f"Unknown MCP tool: {name}")

    def _build_mcp_server(self) -> MCPServer:
        mcp_srv = MCPServer(
            name="healthcare-prior-auth-mcp",
            instructions=(
                "Effective-date-filtered hybrid RAG policy server and PHI-redacted "
                "clinical evidence provider for auditable prior authorization."
            ),
        )

        @mcp_srv.tool(
            name="search_policy_criteria",
            description=(
                "Hybrid RAG search (BM25 + dense vector + RRF + pairwise reranking) "
                "strictly filtered to the CMS policy version active on service_date."
            ),
        )
        def search_policy_criteria(
            procedure_code: str,
            service_date: str,
            clinical_query: str,
            top_k: int = 5,
        ) -> str:
            payload = self.call_tool_sync(
                "search_policy_criteria",
                {
                    "procedure_code": procedure_code,
                    "service_date": service_date,
                    "clinical_query": clinical_query,
                    "top_k": top_k,
                },
            )
            return json.dumps(payload, indent=2)

        @mcp_srv.tool(
            name="get_policy_clause",
            description="Fetch an exact policy clause with effective-date metadata and SHA-256 checksum.",
        )
        def get_policy_clause(policy_id: str, clause_id: str) -> str:
            payload = self.call_tool_sync(
                "get_policy_clause",
                {"policy_id": policy_id, "clause_id": clause_id},
            )
            return json.dumps(payload, indent=2)

        @mcp_srv.tool(
            name="fetch_patient_evidence",
            description=(
                "Fetch deterministically PHI-redacted clinical evidence snippets with "
                "character span offsets for a synthetic prior-authorization case."
            ),
        )
        def fetch_patient_evidence(case_id: str) -> str:
            payload = self.call_tool_sync("fetch_patient_evidence", {"case_id": case_id})
            return json.dumps(payload, indent=2)

        return mcp_srv

    def run_stdio(self) -> None:
        """Serve the MCP protocol over stdio JSON-RPC 2.0 transport."""
        self.server.run(transport="stdio")


def main() -> None:
    srv = PriorAuthMCPServer()
    srv.run_stdio()


if __name__ == "__main__":
    main()
