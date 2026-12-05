# Architecture — Auditable Healthcare Prior-Authorization Agent

This document describes the system architecture, safety invariants, data privacy boundary, and retrieval design of the **Auditable Healthcare Prior-Authorization Agent**.

## 1. End-to-End LangGraph Orchestration (Proposer → Critic → Escalation Gate)

![Architecture Diagram](docs/architecture.svg)

*[Open Editable Excalidraw Source](docs/architecture.excalidraw) &bull; [Try Live Interactive Clinician Demo](https://ritwikareddykancharla.github.io/healthcare-prior-auth-agent/)*

Every prior-authorization request executes through a stateful **LangGraph `StateGraph`** backed by persistent checkpoint memory (`MemorySaver`, thread-keyed by `case_id`). No decision can bypass the Critic audit or Escalation Gate safety barrier.

```mermaid
flowchart TD
    IN["Incoming Synthetic PA Case<br/>(CPT/HCPCS + Service Date + Raw Notes)"] --> REDACT["Node 0: PHI Redaction Middleware<br/>(Deterministic Regex + Entity Scrubber)<br/>Purges raw_clinical_notes from state"]
    REDACT --> LEAK{"Zero-Leak Audit<br/>0 Raw Identifiers?"}
    LEAK -- "Leak Detected" --> ABORT["Hard Fail / Block Emission"]
    LEAK -- "0 Leaks Verified" --> PROP["Node 1: Proposer Node<br/>Queries MCP Tools + Evaluates<br/>Medical-Necessity Criteria"]

    PROP --> MCP["MCP Server (stdio / in-process)<br/>1. fetch_patient_evidence<br/>2. search_policy_criteria<br/>3. get_policy_clause"]
    MCP --> PROP

    PROP --> CRIT["Node 2: Critic Node<br/>Independent Audit:<br/>- Policy version active on service_date?<br/>- Checksum & clause existence?<br/>- Conflicting lab/imaging dates?<br/>- Incomplete/pending/illegible evidence?<br/>- Unresolved red-flag ambiguity?"]

    CRIT --> GATE{"Node 3: Escalation Gate<br/>Hard Safety Invariant:<br/>Any conflict, gap, version error,<br/>or confidence < 0.85?"}

    GATE -- "YES (NEVER auto-deny ambiguity)" --> HITL["Emit ESCALATE_HUMAN<br/>Persist ClinicianReviewPacket<br/>to SQLite HITL Queue"]
    GATE -- "NO (Critic PASS + High Confidence)" --> AUTO["Audited Determination<br/>APPROVE or DENY_CRITERIA_NOT_MET<br/>with Clause Checksums & Span Offsets"]

    HITL --> UI["Clinician Review Dashboard<br/>(Approve / Request Info / Deny)"]
    AUTO --> OTEL["OpenTelemetry Waterfall Trace<br/>(+ Optional LangFuse Export)"]
    HITL --> OTEL
```

## 2. Effective-Date Hybrid RAG over Model Context Protocol (MCP)

Standard single-pass vector RAG fails on healthcare coverage policies because policy versions (e.g., `LCD-L34220-v1` effective `2025-01-01..2025-06-30` vs. `LCD-L34220-v2` effective `2025-07-01..2026-12-31`) share ~85% lexical and semantic overlap while changing critical numeric thresholds (such as 4 weeks vs. 6 weeks of physical therapy, or 6 months vs. 3 months of supervised weight management).

Our MCP server (`src/mcp_server/server.py`) enforces **hard temporal filtering BEFORE ranking**, followed by hybrid lexical + dense retrieval, Reciprocal Rank Fusion (RRF), and cross-encoder-style pairwise reranking:

```mermaid
flowchart LR
    Q["MCP Call: search_policy_criteria<br/>(procedure_code, service_date, redacted_query)"] --> TF["Hard Temporal & Procedure Filter<br/>effective_start <= service_date <= effective_end<br/>AND procedure_code match"]
    TF --> BM25["BM25Okapi Lexical Scorer<br/>(exact CPT/HCPCS, clinical terms, units)"]
    TF --> DENSE["256-dim Dense Vector Scorer<br/>(word + char-trigram + medical concept axes)"]
    BM25 --> RRF["Reciprocal Rank Fusion<br/>RRF(d) = 1/(60+r_bm25) + 1/(60+r_dense)"]
    DENSE --> RRF
    RRF --> RERANK["Pairwise Cross-Encoder-Style Reranker<br/>(query-clause term overlap + title alignment + required prior)"]
    RERANK --> VERIFY["MCP Tool: get_policy_clause<br/>Returns exact clause text + SHA-256 checksum"]
```

### MCP Tool Contracts (`src/mcp_server/server.py`)
Built on the official Python `mcp` SDK (`mcp.server.MCPServer`), runnable standalone over JSON-RPC 2.0 stdio (`uv run python -m src.mcp_server.server`) or invoked in-process with identical schemas:
- `search_policy_criteria(procedure_code, service_date, clinical_query, top_k=5)`
- `get_policy_clause(policy_id, clause_id)`
- `fetch_patient_evidence(case_id)` (always scrubbed via `PhiRedactor`, returning exact `[span_start, span_end]` offsets)

## 3. Deterministic PHI Redaction Boundary & Observability

All synthetic patient identifiers (`patient_name`, `mrn`, `ssn`, `dob`, `phone`, `email`, `address`) are scrubbed deterministically **before** crossing the trust boundary into MCP retrieval queries, LangGraph checkpoints, LLM prompts, OpenTelemetry spans, LangFuse exports, or HITL packets. Clinical event dates (labs, radiographs, exams, `service_date`) are explicitly preserved so medical-necessity recency windows remain accurate.

```mermaid
flowchart LR
    subgraph TRUST["Trusted Ingestion Boundary"]
        RAW["Raw Synthetic Chart<br/>(Name, MRN, SSN, DOB, Phone, Email, Address)"] --> SCRUB["PhiRedactor Middleware<br/>(Entity + Safe Harbor Regex Scrubbing)"]
        SCRUB --> AUDIT["Automated Leak Auditor<br/>detect_phi_leaks() == 0"]
    end

    AUDIT -- "Safe Redacted Text<br/>[REDACTED_NAME], [REDACTED_MRN],<br/>[REDACTED_DOB], [REDACTED_SSN]" --> SAFE_MCP["MCP Retrieval & Evidence Spans"]
    AUDIT --> SAFE_LG["LangGraph MemorySaver Checkpoints<br/>(raw_clinical_notes purged)"]
    AUDIT --> SAFE_LLM["Clinical Reasoner / Optional LLM<br/>(Anthropic / OpenAI / AWS Bedrock)"]
    AUDIT --> SAFE_OTEL["OpenTelemetry Waterfall + LangFuse"]
    AUDIT --> SAFE_HITL["SQLite HITL Clinician Review Queue"]
```

## 4. Safety & Governance Invariants

1. **Zero Raw PHI Leakage (`0 / 50` enforced in CI)**: Every trace span, LangGraph checkpoint, API response, and HITL packet is audited by `detect_phi_leaks()`.
2. **Never Auto-Deny Ambiguity (`0.0%` false auto-denials enforced in CI)**: Conflicting lab/imaging dates, future-dated tests, contradictory clinical measurements (e.g., BMI 34.7 vs. 35.6), pending/illegible records, or unresolved red-flag symptoms (e.g., possible cauda equina) unconditionally route to `ESCALATE_HUMAN` with a structured `ClinicianReviewPacket`.
3. **Verifiable Effective-Date Citations (`0.0%` unsupported citations enforced in CI)**: Every cited clause is checked against the MCP store for existence, SHA-256 checksum integrity, and effective-date validity on `service_date`.
4. **Offline-First + Production-Ready Adapters**: Runs 100% deterministically offline by default (`PRIOR_AUTH_LLM_PROVIDER=deterministic`) and seamlessly activates Anthropic (`ANTHROPIC_API_KEY`), OpenAI (`OPENAI_API_KEY`), AWS Bedrock (`AWS_BEDROCK_ENABLED=true`), and LangFuse (`LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY`) when configured.
