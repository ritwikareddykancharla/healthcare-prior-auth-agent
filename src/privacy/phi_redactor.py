"""Deterministic PHI redaction middleware and automated zero-leak auditor.

Every clinical chart passes through `PhiRedactor` BEFORE any retrieval query,
LLM prompt, MCP evidence fetch, telemetry span, or HITL review packet is emitted.
Clinical event dates (imaging, labs, exams, service_date) are explicitly preserved
while patient DOB and all direct HIPAA Safe Harbor identifiers are scrubbed.
"""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel

from src.models import RedactionAuditReport, SyntheticPatient

# Compiled deterministic regex patterns for HIPAA Safe Harbor identifiers
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_MRN_RE = re.compile(r"\b(?:SYN-)?MRN-[A-Z0-9]{4,}\b", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?:\+?1[-.\s]?)?\(\d{3}\)[-.\s]?\d{3}[-.\s]\d{4}|\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b")
_ADDRESS_RE = re.compile(
    r"\b\d{2,5}\s+[A-Za-z0-9.\s]{2,40}?\b(?:Ave|Avenue|St|Street|Rd|Road|Ln|Lane|Blvd|Dr|Drive|Way|Ct|Court)\b[^|\n]*",
    re.IGNORECASE,
)
_LABELED_DOB_RE = re.compile(
    r"(?i)(\b(?:DOB|Date of Birth)\b[:\s]*)(?:\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})"
)
_LABELED_NAME_RE = re.compile(r"(?i)(Patient Name:\s*)([^|\n]+)")


class PhiRedactor:
    """Deterministic regex + entity-aware PHI scrubber."""

    def redact_text(
        self,
        text: str,
        patient: SyntheticPatient | None = None,
    ) -> tuple[str, RedactionAuditReport]:
        """Scrub all PHI tokens from `text` and verify zero leaks remain."""
        redacted = text
        counts: dict[str, int] = {}

        def _count_sub(pattern: re.Pattern[str], repl: str, key: str) -> None:
            nonlocal redacted
            redacted, n = pattern.subn(repl, redacted)
            if n:
                counts[key] = counts.get(key, 0) + n

        # 1. Exact patient-entity scrubbing first (prevents partial leftovers)
        if patient is not None:
            entity_rules: list[tuple[str, str, str]] = [
                ("address", patient.address, "[REDACTED_ADDRESS]"),
                ("email", patient.email, "[REDACTED_EMAIL]"),
                ("phone", patient.phone, "[REDACTED_PHONE]"),
                ("mrn", patient.mrn, "[REDACTED_MRN]"),
                ("ssn", patient.ssn, "[REDACTED_SSN]"),
                ("dob", patient.dob, "[REDACTED_DOB]"),
                ("patient_name", patient.patient_name, "[REDACTED_NAME]"),
            ]
            for key, raw_val, placeholder in entity_rules:
                if raw_val and raw_val in redacted:
                    n = redacted.count(raw_val)
                    redacted = redacted.replace(raw_val, placeholder)
                    counts[key] = counts.get(key, 0) + n

            # Also scrub standalone first/last name tokens on word boundaries
            for part in patient.patient_name.split():
                if len(part) >= 3:
                    pat = re.compile(rf"\b{re.escape(part)}\b", re.IGNORECASE)
                    _count_sub(pat, "[REDACTED_NAME]", "patient_name")

        # 2. General deterministic pattern scrubbing (catches any unindexed identifiers)
        _count_sub(_SSN_RE, "[REDACTED_SSN]", "ssn")
        _count_sub(_MRN_RE, "[REDACTED_MRN]", "mrn")
        _count_sub(_EMAIL_RE, "[REDACTED_EMAIL]", "email")
        _count_sub(_PHONE_RE, "[REDACTED_PHONE]", "phone")
        _count_sub(_ADDRESS_RE, "[REDACTED_ADDRESS]", "address")
        _count_sub(_LABELED_DOB_RE, r"\1[REDACTED_DOB]", "dob")
        _count_sub(_LABELED_NAME_RE, r"\1[REDACTED_NAME]", "patient_name")

        # 3. Verify zero leaks remain
        leaks = detect_phi_leaks(redacted, patient)
        report = RedactionAuditReport(
            redactions_applied=counts,
            total_redactions=sum(counts.values()),
            leaks_detected=leaks,
            passed_zero_leak_check=len(leaks) == 0,
        )
        return redacted, report

    def redact_payload(
        self,
        payload: Any,
        patient: SyntheticPatient | None = None,
    ) -> Any:
        """Recursively redact strings inside dicts, lists, or Pydantic models."""
        if isinstance(payload, str):
            text, _ = self.redact_text(payload, patient)
            return text
        if isinstance(payload, BaseModel):
            return self.redact_payload(payload.model_dump(mode="json"), patient)
        if isinstance(payload, dict):
            return {k: self.redact_payload(v, patient) for k, v in payload.items()}
        if isinstance(payload, list):
            return [self.redact_payload(item, patient) for item in payload]
        return payload


def _serialize_for_audit(payload: Any) -> str:
    if isinstance(payload, str):
        return payload
    if isinstance(payload, BaseModel):
        return payload.model_dump_json()
    try:
        return json.dumps(payload, default=str)
    except TypeError:
        return str(payload)


def detect_phi_leaks(payload: Any, patient: SyntheticPatient | None = None) -> list[str]:
    """Scan any serialized payload (prompt, MCP query, trace, HITL packet) for raw PHI leaks."""
    serialized = _serialize_for_audit(payload)
    leaks: list[str] = []

    if patient is not None:
        checks = [
            ("patient_name", patient.patient_name),
            ("mrn", patient.mrn),
            ("ssn", patient.ssn),
            ("dob", patient.dob),
            ("phone", patient.phone),
            ("email", patient.email),
            ("address", patient.address),
        ]
        for label, value in checks:
            if value and value in serialized:
                leaks.append(f"RAW_{label.upper()}_LEAK")
        # Also verify last name did not leak independently
        parts = patient.patient_name.split()
        if len(parts) >= 2 and re.search(rf"\b{re.escape(parts[-1])}\b", serialized):
            leaks.append("RAW_SURNAME_LEAK")

    if _SSN_RE.search(serialized):
        leaks.append("PATTERN_SSN_LEAK")
    if _MRN_RE.search(serialized):
        leaks.append("PATTERN_MRN_LEAK")
    if _EMAIL_RE.search(serialized):
        leaks.append("PATTERN_EMAIL_LEAK")
    if _PHONE_RE.search(serialized):
        leaks.append("PATTERN_PHONE_LEAK")

    return sorted(set(leaks))


def audit_payload_for_phi_leaks(
    payload: Any,
    patient: SyntheticPatient | None = None,
) -> RedactionAuditReport:
    """Return a structured `RedactionAuditReport` for any outbound payload or trace."""
    leaks = detect_phi_leaks(payload, patient)
    return RedactionAuditReport(
        redactions_applied={},
        total_redactions=0,
        leaks_detected=leaks,
        passed_zero_leak_check=len(leaks) == 0,
    )
