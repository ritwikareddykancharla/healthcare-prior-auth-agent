"""Tests for Effective-Date Hybrid RAG retrieval and MCP server tool contracts."""

from __future__ import annotations

import pytest

from src.mcp_server.retrieval import HybridPolicyRetriever, NaiveVectorRetriever, PolicyRepository
from src.mcp_server.server import PriorAuthMCPServer
from src.models import PriorAuthCase
from src.privacy.phi_redactor import detect_phi_leaks


def test_effective_date_filtering_across_midyear_amendments(
    hybrid_retriever: HybridPolicyRetriever,
) -> None:
    """Service dates before vs after July 1, 2025 must return strictly matching LCD versions."""
    before = hybrid_retriever.search_policy_criteria(
        procedure_code="72148",
        service_date="2025-06-15",
        clinical_query="lumbar radiculopathy 5 weeks physical therapy",
        top_k=5,
    )
    after = hybrid_retriever.search_policy_criteria(
        procedure_code="72148",
        service_date="2025-07-18",
        clinical_query="lumbar radiculopathy 5 weeks physical therapy",
        top_k=5,
    )

    assert len(before) == 3
    assert len(after) == 3
    assert all(r.clause.policy_id == "LCD-L34220-v1" for r in before)
    assert all(r.clause.policy_id == "LCD-L34220-v2" for r in after)
    assert all(r.effective_date_matched for r in before + after)
    # Verify hybrid scoring fields populated
    assert all(r.rerank_score > 0.0 and r.rrf_score > 0.0 for r in before)


def test_bariatric_loosened_amendment_version_switch(
    hybrid_retriever: HybridPolicyRetriever,
) -> None:
    v1 = hybrid_retriever.search_policy_criteria(
        procedure_code="43775",
        service_date="2025-07-10",
        clinical_query="bariatric sleeve gastrectomy 4 months supervised weight management",
        top_k=5,
    )
    v2 = hybrid_retriever.search_policy_criteria(
        procedure_code="43775",
        service_date="2025-08-19",
        clinical_query="bariatric sleeve gastrectomy 4 months supervised weight management",
        top_k=5,
    )
    assert all(r.clause.policy_id == "NCD-100.1-v1" for r in v1)
    assert all(r.clause.policy_id == "NCD-100.1-v2" for r in v2)


def test_mcp_server_tool_schemas_and_handlers(
    mcp_server: PriorAuthMCPServer,
    cases_by_id: dict[str, PriorAuthCase],
) -> None:
    tools = mcp_server.list_tools()
    tool_names = {t.name for t in tools}
    assert tool_names == {
        "search_policy_criteria",
        "get_policy_clause",
        "fetch_patient_evidence",
    }

    # 1. search_policy_criteria
    search_res = mcp_server.call_tool_sync(
        "search_policy_criteria",
        {
            "procedure_code": "J0135",
            "service_date": "2025-09-25",
            "clinical_query": "rheumatoid arthritis failed 2 csDMARDs negative QuantiFERON",
            "top_k": 5,
        },
    )
    assert search_res["active_policy"]["policy_id"] == "LCD-L38910-v2"
    assert len(search_res["results"]) == 3

    # 2. get_policy_clause
    clause_res = mcp_server.call_tool_sync(
        "get_policy_clause",
        {"policy_id": "LCD-L38910-v2", "clause_id": "L38910-v2-C2"},
    )
    assert clause_res["found"] is True
    assert len(clause_res["clause"]["sha256_checksum"]) == 16
    assert clause_res["clause"]["effective_start"] == "2025-06-01"

    # 3. fetch_patient_evidence (must return PHI-redacted snippets with valid span offsets!)
    case = cases_by_id["SYNTHETIC-PA-005"]
    ev_res = mcp_server.call_tool_sync("fetch_patient_evidence", {"case_id": case.case_id})
    assert ev_res["found"] is True
    assert ev_res["redaction_audit"]["passed_zero_leak_check"] is True
    assert detect_phi_leaks(ev_res, case.patient) == []

    notes = ev_res["redacted_clinical_notes"]
    assert len(ev_res["snippets"]) >= 3
    for snip in ev_res["snippets"]:
        assert notes[snip["span_start"] : snip["span_end"]] == snip["text"]


def test_naive_vector_retriever_suffers_version_contamination(
    naive_retriever: NaiveVectorRetriever,
    policy_repo: PolicyRepository,
) -> None:
    """Confirm baseline naive vector search without date filtering retrieves mixed/wrong versions."""
    results = naive_retriever.search_top_k(
        procedure_code="72148",
        clinical_query="lumbar radiculopathy conservative physical therapy radiograph neurological exam",
        service_date="2025-05-15",
        top_k=3,
    )
    assert len(results) == 3
    # At least one chunk should mismatch the active effective date on 2025-05-15
    mismatched = [r for r in results if not r.effective_date_matched]
    assert len(mismatched) >= 1
    assert len(policy_repo.policies) == 12


@pytest.mark.asyncio
async def test_official_mcp_sdk_tool_registration(mcp_server: PriorAuthMCPServer) -> None:
    """Verify tools are properly registered on the official `mcp.server.MCPServer` instance."""
    registered = await mcp_server.server.list_tools()
    names = {t.name for t in registered}
    assert {"search_policy_criteria", "get_policy_clause", "fetch_patient_evidence"} <= names
