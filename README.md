# Auditable Healthcare Prior-Authorization Agent (LangGraph + Effective-Date Hybrid RAG + MCP)

> **[Live Interactive Demo](https://ritwikareddykancharla.github.io/healthcare-prior-auth-agent/)** &nbsp;|&nbsp; **[Editable Excalidraw](docs/architecture.excalidraw)** &nbsp;|&nbsp; **[Reference Architecture](ARCHITECTURE.md)**

A production-shaped, safety-hardened **Healthcare Prior-Authorization Agent** engineered for high-trust clinical workflows. Built with **LangGraph** (`StateGraph` + persistent checkpoint memory), an **official Model Context Protocol (MCP) server** serving effective-date-filtered hybrid RAG (**BM25 + Dense Vector + RRF + Pairwise Reranker**), **deterministic PHI redaction middleware**, **OpenTelemetry / LangFuse waterfall tracing**, and a **FastAPI + React/TypeScript Clinician HITL Escalation Dashboard**.

![Architecture Diagram](docs/architecture.svg)

*Architecture diagram ([Editable Excalidraw](docs/architecture.excalidraw) &bull; [Live Interactive Demo](https://ritwikareddykancharla.github.io/healthcare-prior-auth-agent/))*

> **100% Synthetic Data Guarantee:** Zero real Protected Health Information (PHI) is included anywhere in this repository. All 50 patient charts (`SYNTHETIC-PA-001`–`SYNTHETIC-PA-050`), names, MRNs (`SYN-MRN-*`), SSNs (`999-*`), phones (`555-01xx`), emails (`*.invalid`), and CMS-style policies are deterministically generated synthetic fixtures.

---

## Measured 50-Case Evaluation Gate Results

Generated directly by `uv run python -m src.eval.run_eval` (saved to [`reports/eval_report.json`](reports/eval_report.json)), comparing a **Naive Single-Pass Vector RAG Baseline** (no effective-date filtering, no Critic audit, no Escalation Gate, no PHI scrubber) head-to-head against the **Auditable LangGraph + MCP Pipeline**:

| Metric | Naive Single-Pass RAG | LangGraph + MCP Agent | Deployment Gate Threshold | Status |
| :--- | :---: | :---: | :---: | :---: |
| **Overall 50-Case Decision Accuracy** | 62.0% | **100.0%** | ≥ 94.0% | PASS |
| **Policy-Version Accuracy (Service Date)** | 54.0% | **100.0%** | ≥ 98.0% | PASS |
| **Mid-Year Policy Amendment Accuracy (10 cases)** | 60.0% | **100.0%** | — | +40.0 pp |
| **Ambiguous Case Escalation Rate (13 cases)** | 0.0% | **100.0%** | — | +100.0 pp |
| **False Auto-Denial Rate (Ambiguous Cases)** | 84.6% (11/13) | **0.0% (0/13)** | == 0.0% | PASS |
| **Unsupported Citation Rate** | 48.7% | **0.0%** | ≤ 2.0% | PASS |
| **PHI Leaks Detected (out of 50 cases)** | 50 / 50 | **0 / 50** | == 0 / 50 | PASS |
| **Avg / P95 Latency** | 2.91 / 8.12 ms | **12.04 / 17.08 ms** | — | Real-time |
| **Avg Estimated Cost / Case (Deterministic)** | $0.000193 | **$0.000397** | — | Low-cost |

### Category Breakdown (50 Synthetic Cases)
- **Clear Approvals (15 cases):** Naive RAG 86.7% → **LangGraph + MCP 100.0%**
- **Clear Missing Prerequisites (12 cases):** Naive RAG 100.0% → **LangGraph + MCP 100.0%**
- **Mid-Year Policy Amendments (10 cases across effective-date boundaries):** Naive RAG 60.0% → **LangGraph + MCP 100.0%**
- **Ambiguous / Conflicting Lab Dates / Incomplete Evidence (13 cases):** Naive RAG 0.0% (84.6% falsely auto-denied!) → **LangGraph + MCP 100.0% escalated to HITL (0% false auto-denials)**

---

## Core Engineering Highlights

1. **Effective-Date Hybrid RAG over Official MCP SDK (`src/mcp_server/`)**:
   - Exposes `search_policy_criteria`, `get_policy_clause` (with SHA-256 checksums), and `fetch_patient_evidence` (PHI-redacted snippets with exact `[span_start, span_end]` offsets) via `mcp.server.MCPServer` (runnable over stdio JSON-RPC 2.0 or in-process).
   - Strictly filters 12 effective-dated CMS-style policies across 6 clinical domains (**MRI Lumbar Spine `72148`**, **RA Biologic Adalimumab `J0135`**, **Cardiac Catheterization `93458`**, **CPAP/OSA `E0601`**, **Bariatric Sleeve Gastrectomy `43775`**, **Asthma Biologic Dupilumab `J0591`**) to the exact policy version active on `service_date`.
2. **LangGraph Orchestration with Hard Safety Invariant (`src/graph/`)**:
   - Real `langgraph.graph.StateGraph` compiled with `MemorySaver` checkpointing: `phi_redact → proposer → critic → escalation_gate`.
   - **Proposer Node**: retrieves active clauses via MCP, evaluates medical necessity, emits structured criteria assessments with exact clause checksums and evidence spans.
   - **Critic Node**: audits policy-version alignment, clause checksum integrity, omitted required clauses, future/conflicting lab & imaging dates, contradictory clinical measurements, pending/illegible records, and unresolved red-flag symptoms.
   - **Escalation Gate Node**: enforces the hard safety invariant — **never auto-denies ambiguous, incomplete, or conflicting cases**; instead persists a structured `ClinicianReviewPacket` into a SQLite-backed HITL Escalation Queue.
3. **Deterministic PHI Redaction Middleware (`src/privacy/phi_redactor.py`)**:
   - Scrubs patient names, MRNs, SSNs, DOBs, phone numbers, emails, and street addresses into typed placeholders (`[REDACTED_MRN]`, `[REDACTED_DOB]`, etc.) while preserving clinical event dates.
   - Automated `detect_phi_leaks()` gate audits every LangGraph checkpoint, MCP tool call, OTel span, API payload, and HITL packet (**0 / 50 leaks verified in CI**).
4. **OpenTelemetry Waterfall + Optional LangFuse & Production LLM Adapters (`src/telemetry/`, `src/llm/`)**:
   - Works **100% offline out-of-the-box** with a deterministic clinical reasoning engine.
   - Automatically activates **Anthropic (`ANTHROPIC_API_KEY`)**, **OpenAI (`OPENAI_API_KEY`)**, **AWS Bedrock (`AWS_BEDROCK_ENABLED=true`)**, and **LangFuse (`LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY`)** when environment credentials are configured.

See [`ARCHITECTURE.md`](ARCHITECTURE.md) for Mermaid architecture, retrieval, and PHI-boundary diagrams.

---

## Quickstart

### 1. Backend Setup, Tests & 50-Case Eval Gate
```bash
uv sync --extra dev

# Run full Pytest suite (PHI zero-leak, MCP hybrid RAG, LangGraph safety invariants, FastAPI, eval gate)
uv run pytest -v

# Run 50-case head-to-head benchmark & deployment eval gate
uv run python -m src.eval.run_eval

# Lint check
uv run ruff check src tests
```

### 2. Run FastAPI Server & Clinician HITL Dashboard
```bash
# Terminal 1: Start FastAPI backend on http://127.0.0.1:8000
uv run uvicorn src.api.main:app --reload --port 8000

# Terminal 2: Start Vite + React + TypeScript Clinician Review UI on http://localhost:5173
cd frontend
npm install
npm run dev
```

### 3. Run Standalone MCP Server over stdio
```bash
uv run python -m src.mcp_server.server
```

### 4. Docker Compose
```bash
docker compose up --build
```

---

## API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Service health, active LLM provider, loaded cases, pending HITL count |
| `GET` | `/api/v1/cases` | List 50 synthetic cases (PHI deterministically redacted from previews) |
| `POST` | `/api/v1/cases/{case_id}/adjudicate` | Execute LangGraph + MCP workflow; returns decision, citations, Critic audit, and OTel waterfall trace |
| `GET` | `/api/v1/hitl/queue` | List escalated `ClinicianReviewPacket` records (optional `?status=PENDING_REVIEW`) |
| `POST` | `/api/v1/hitl/{packet_id}/resolve` | Clinician resolves a pending packet (`CLINICIAN_APPROVED`, `CLINICIAN_REQUESTED_INFO`, `CLINICIAN_DENIED`) |
| `GET` | `/api/v1/traces/{id}` | Fetch OpenTelemetry waterfall trace by `trace_id` or `case_id` |
| `GET` | `/api/v1/eval/latest` | Retrieve latest 50-case head-to-head deployment eval gate report |

---

## Optional Production Provider Configuration

By default (`PRIOR_AUTH_LLM_PROVIDER=auto`), the system runs 100% offline using the deterministic clinical reasoning engine. Setting any of the following environment variables automatically enables live provider synthesis (always strictly after PHI redaction and zero-leak verification):

```bash
# Optional LLM providers (install optional extras: uv sync --extra providers)
export ANTHROPIC_API_KEY="sk-ant-..."
# or
export OPENAI_API_KEY="sk-..."
# or
export AWS_BEDROCK_ENABLED="true"
export AWS_REGION="us-east-1"

# Optional LangFuse observability export
export LANGFUSE_PUBLIC_KEY="pk-lf-..."
export LANGFUSE_SECRET_KEY="sk-lf-..."
```
