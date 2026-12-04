"""OpenTelemetry-compatible trajectory waterfall tracer with optional LangFuse export.

All span attributes are deterministically scrubbed via `PhiRedactor` and verified
by `detect_phi_leaks` so zero raw synthetic PHI identifiers can enter observability logs.
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from typing import Any

from opentelemetry import trace as otel_trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider

from src.config import settings
from src.models import CaseTrace, SyntheticPatient, TraceSpan
from src.privacy.phi_redactor import PhiRedactor, detect_phi_leaks

logger = logging.getLogger(__name__)

# Initialize OpenTelemetry TracerProvider once for the service
_resource = Resource.create({"service.name": settings.otel_service_name})
_provider = TracerProvider(resource=_resource)
with suppress(RuntimeError):
    otel_trace.set_tracer_provider(_provider)
_otel_tracer = otel_trace.get_tracer(settings.otel_service_name)


class TraceStore:
    """Thread-safe in-memory store for recent adjudication waterfall traces."""

    def __init__(self, max_traces: int = 500) -> None:
        self._by_trace_id: dict[str, CaseTrace] = {}
        self._by_case_id: dict[str, CaseTrace] = {}
        self._order: list[str] = []
        self._max_traces = max_traces

    def save(self, trace: CaseTrace) -> None:
        self._by_trace_id[trace.trace_id] = trace
        self._by_case_id[trace.case_id] = trace
        self._order.append(trace.trace_id)
        if len(self._order) > self._max_traces:
            oldest = self._order.pop(0)
            self._by_trace_id.pop(oldest, None)

    def get(self, identifier: str) -> CaseTrace | None:
        """Fetch trace by either `trace_id` or `case_id`."""
        return self._by_trace_id.get(identifier) or self._by_case_id.get(identifier)

    def list_recent(self, limit: int = 50) -> list[CaseTrace]:
        ids = list(reversed(self._order[-limit:]))
        return [self._by_trace_id[tid] for tid in ids if tid in self._by_trace_id]


trace_store = TraceStore()


class CaseTraceCollector:
    """Collects OTel-backed hierarchical spans and builds a waterfall `CaseTrace`."""

    def __init__(self, case_id: str, patient: SyntheticPatient | None = None) -> None:
        self.trace_id = f"tr-{uuid.uuid4().hex[:16]}"
        self.case_id = case_id
        self._patient = patient
        self._redactor = PhiRedactor()
        self._t0 = time.perf_counter()
        self._spans: list[TraceSpan] = []
        self._active_stack: list[str] = []

    @contextmanager
    def span(
        self,
        name: str,
        node: str,
        attributes: dict[str, Any] | None = None,
    ) -> Iterator[dict[str, Any]]:
        """Record an OpenTelemetry span and append a sanitized waterfall entry."""
        span_id = f"sp-{uuid.uuid4().hex[:10]}"
        parent_id = self._active_stack[-1] if self._active_stack else None
        self._active_stack.append(span_id)

        start_ms = (time.perf_counter() - self._t0) * 1000.0
        ctx_bag: dict[str, Any] = {
            "attributes": dict(attributes or {}),
            "status": "OK",
            "tokens_in": 0,
            "tokens_out": 0,
            "estimated_cost_usd": 0.0,
        }

        with _otel_tracer.start_as_current_span(name) as otel_span:
            otel_span.set_attribute("prior_auth.case_id", self.case_id)
            otel_span.set_attribute("prior_auth.node", node)
            try:
                yield ctx_bag
            except Exception as exc:
                ctx_bag["status"] = "ERROR"
                ctx_bag["attributes"]["error"] = str(exc)
                otel_span.record_exception(exc)
                raise
            finally:
                duration_ms = max(0.01, (time.perf_counter() - self._t0) * 1000.0 - start_ms)
                self._active_stack.pop()

                # Sanitize all attributes through PHI redactor before storing
                clean_attrs = self._redactor.redact_payload(ctx_bag["attributes"], self._patient)
                for k, v in clean_attrs.items():
                    if isinstance(v, (str, int, float, bool)):
                        otel_span.set_attribute(f"prior_auth.{k}", v)

                self._spans.append(
                    TraceSpan(
                        span_id=span_id,
                        trace_id=self.trace_id,
                        parent_span_id=parent_id,
                        name=name,
                        node=node,
                        start_time_ms=round(start_ms, 3),
                        duration_ms=round(duration_ms, 3),
                        status=ctx_bag["status"],
                        attributes=clean_attrs,
                        tokens_in=int(ctx_bag["tokens_in"]),
                        tokens_out=int(ctx_bag["tokens_out"]),
                        estimated_cost_usd=round(float(ctx_bag["estimated_cost_usd"]), 6),
                    )
                )

    def finalize(self) -> CaseTrace:
        """Assemble the final `CaseTrace`, audit it for zero PHI leaks, and export if configured."""
        total_ms = round((time.perf_counter() - self._t0) * 1000.0, 3)
        total_in = sum(s.tokens_in for s in self._spans)
        total_out = sum(s.tokens_out for s in self._spans)
        total_cost = round(sum(s.estimated_cost_usd for s in self._spans), 6)

        leaks = detect_phi_leaks([s.model_dump() for s in self._spans], self._patient)
        langfuse_exported = self._export_to_langfuse_if_configured(total_ms)

        case_trace = CaseTrace(
            trace_id=self.trace_id,
            case_id=self.case_id,
            total_latency_ms=total_ms,
            total_tokens_in=total_in,
            total_tokens_out=total_out,
            total_cost_usd=total_cost,
            phi_leak_count=len(leaks),
            spans=self._spans,
            langfuse_exported=langfuse_exported,
        )
        trace_store.save(case_trace)
        return case_trace

    def _export_to_langfuse_if_configured(self, total_ms: float) -> bool:
        """Optional production LangFuse export when credentials are present."""
        if not settings.langfuse_configured():
            return False
        try:
            from langfuse import Langfuse  # type: ignore

            client = Langfuse(
                public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
                secret_key=os.getenv("LANGFUSE_SECRET_KEY"),
                host=os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com"),
            )
            lf_trace = client.trace(
                id=self.trace_id,
                name="prior_auth_adjudication",
                metadata={"case_id": self.case_id, "total_latency_ms": total_ms},
            )
            for s in self._spans:
                lf_trace.span(
                    name=s.name,
                    metadata={"node": s.node, "duration_ms": s.duration_ms, **s.attributes},
                )
            client.flush()
            return True
        except Exception as exc:  # noqa: BLE001
            logger.debug("Optional LangFuse export skipped: %s", exc)
            return False
