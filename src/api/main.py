"""FastAPI backend exposing adjudication, HITL clinician queue, OTel traces, and eval report."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from src.config import settings
from src.eval.run_eval import run_benchmark
from src.graph.hitl_store import HitlQueueStore
from src.graph.workflow import PriorAuthAgentWorkflow
from src.models import (
    AdjudicationResult,
    CaseTrace,
    ClinicianReviewPacket,
    EvalReport,
    HitlResolutionRequest,
    HitlStatus,
    PriorAuthCase,
)
from src.privacy.phi_redactor import PhiRedactor
from src.telemetry.tracer import trace_store


def _load_case_catalog(path: Path) -> dict[str, PriorAuthCase]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    cases = [PriorAuthCase.model_validate(item) for item in raw]
    return {c.case_id: c for c in cases}


def create_app(
    hitl_db_path: Path | None = None,
    eval_suite_path: Path | None = None,
    eval_report_path: Path | None = None,
) -> FastAPI:
    app = FastAPI(
        title="Auditable Healthcare Prior-Authorization Agent API",
        version="1.0.0",
        description=(
            "LangGraph + Effective-Date Hybrid RAG over MCP + Deterministic PHI Redaction "
            "+ Clinician HITL Escalation Queue"
        ),
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    suite_path = eval_suite_path or settings.eval_suite_path
    report_path = eval_report_path or settings.eval_report_path
    hitl_store = HitlQueueStore(hitl_db_path or settings.hitl_db_path)
    workflow = PriorAuthAgentWorkflow(hitl_store=hitl_store)
    case_catalog = _load_case_catalog(suite_path)
    redactor = PhiRedactor()

    # Attach handles onto app.state for inspection in tests
    app.state.workflow = workflow
    app.state.hitl_store = hitl_store
    app.state.case_catalog = case_catalog
    app.state.report_path = report_path

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": settings.otel_service_name,
            "llm_provider": settings.resolve_llm_provider(),
            "langfuse_enabled": settings.langfuse_configured(),
            "loaded_cases": len(case_catalog),
            "pending_hitl_packets": len(hitl_store.list_packets(HitlStatus.PENDING_REVIEW)),
        }

    @app.get("/api/v1/cases")
    def list_cases(category: Annotated[str | None, Query()] = None) -> list[dict[str, Any]]:
        """List synthetic cases with PHI deterministically scrubbed from previews."""
        items: list[dict[str, Any]] = []
        for case in case_catalog.values():
            if category and case.category.value != category:
                continue
            redacted_notes, _ = redactor.redact_text(case.clinical_notes, case.patient)
            items.append(
                {
                    "case_id": case.case_id,
                    "category": case.category.value,
                    "procedure_code": case.procedure_code,
                    "procedure_name": case.procedure_name,
                    "service_date": case.service_date,
                    "requesting_specialty": case.requesting_specialty,
                    "scenario_summary": case.scenario_summary,
                    "expected_policy_id": case.expected_policy_id,
                    "expected_decision": case.expected_decision.value,
                    "redacted_notes_preview": redacted_notes[:240],
                }
            )
        return items

    @app.post("/api/v1/cases/{case_id}/adjudicate", response_model=AdjudicationResult)
    def adjudicate_case(case_id: str) -> AdjudicationResult:
        """Run a synthetic case through PHI Redact -> MCP Hybrid RAG -> Proposer -> Critic -> Escalation Gate."""
        case = case_catalog.get(case_id)
        if case is None:
            raise HTTPException(status_code=404, detail=f"Case {case_id} not found")
        return workflow.adjudicate(case)

    @app.get("/api/v1/hitl/queue", response_model=list[ClinicianReviewPacket])
    def get_hitl_queue(
        status: Annotated[HitlStatus | None, Query()] = None,
    ) -> list[ClinicianReviewPacket]:
        """Return persisted Clinician Review Packets from the HITL Escalation Queue."""
        return hitl_store.list_packets(status=status)

    @app.post("/api/v1/hitl/{packet_id}/resolve", response_model=ClinicianReviewPacket)
    def resolve_hitl_packet(
        packet_id: str,
        req: HitlResolutionRequest,
    ) -> ClinicianReviewPacket:
        """Clinician resolves a pending HITL review packet (approve / request info / deny)."""
        updated = hitl_store.resolve(packet_id, req)
        if updated is None:
            raise HTTPException(status_code=404, detail=f"HITL packet {packet_id} not found")
        return updated

    @app.get("/api/v1/traces/{identifier}", response_model=CaseTrace)
    def get_trace(identifier: str) -> CaseTrace:
        """Retrieve an OpenTelemetry waterfall trace by `trace_id` or `case_id`."""
        trace = trace_store.get(identifier)
        if trace is None:
            raise HTTPException(status_code=404, detail=f"Trace {identifier} not found")
        return trace

    @app.get("/api/v1/eval/latest", response_model=EvalReport)
    def get_latest_eval() -> EvalReport:
        """Return the latest 50-case evaluation gate report (generates if missing)."""
        if report_path.exists():
            return EvalReport.model_validate_json(report_path.read_text(encoding="utf-8"))
        return run_benchmark(
            eval_suite_path=suite_path,
            report_output_path=report_path,
            persist_hitl_to_default_db=False,
        )

    return app


app = create_app()
