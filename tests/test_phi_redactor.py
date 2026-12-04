"""Unit and invariant tests for deterministic PHI redaction and zero-leak auditing."""

from __future__ import annotations

from src.models import PriorAuthCase
from src.privacy.phi_redactor import PhiRedactor, audit_payload_for_phi_leaks, detect_phi_leaks


def test_zero_phi_leaks_across_all_50_synthetic_cases(all_cases: list[PriorAuthCase]) -> None:
    """Hard invariant: 0 / 50 synthetic cases may leak ANY raw PHI identifier after redaction."""
    redactor = PhiRedactor()
    assert len(all_cases) == 50

    for case in all_cases:
        redacted, report = redactor.redact_text(case.clinical_notes, case.patient)
        assert report.passed_zero_leak_check, (
            f"PHI leak in {case.case_id}: {report.leaks_detected}"
        )
        assert report.total_redactions >= 7
        assert case.patient.patient_name not in redacted
        assert case.patient.mrn not in redacted
        assert case.patient.ssn not in redacted
        assert case.patient.dob not in redacted
        assert case.patient.phone not in redacted
        assert case.patient.email not in redacted
        assert case.patient.address not in redacted


def test_clinical_dates_preserved_while_dob_redacted(cases_by_id: dict[str, PriorAuthCase]) -> None:
    """PHI scrubber must redact patient DOB without erasing clinical imaging/lab dates."""
    case = cases_by_id["SYNTHETIC-PA-001"]
    redactor = PhiRedactor()
    redacted, report = redactor.redact_text(case.clinical_notes, case.patient)

    assert report.passed_zero_leak_check
    assert "[REDACTED_DOB]" in redacted
    # Clinical dates must survive intact for recency evaluation
    assert "2025-03-10" in redacted
    assert "2025-04-02" in redacted


def test_leak_auditor_catches_unredacted_payload(cases_by_id: dict[str, PriorAuthCase]) -> None:
    case = cases_by_id["SYNTHETIC-PA-004"]
    leaks = detect_phi_leaks({"raw_prompt": case.clinical_notes}, case.patient)
    assert "RAW_SSN_LEAK" in leaks
    assert "RAW_MRN_LEAK" in leaks
    assert "RAW_PATIENT_NAME_LEAK" in leaks
    assert "RAW_DOB_LEAK" in leaks

    audit = audit_payload_for_phi_leaks({"raw_prompt": case.clinical_notes}, case.patient)
    assert not audit.passed_zero_leak_check


def test_recursive_payload_redaction(cases_by_id: dict[str, PriorAuthCase]) -> None:
    case = cases_by_id["SYNTHETIC-PA-012"]
    redactor = PhiRedactor()
    dirty = {
        "nested": [
            {"note": case.clinical_notes, "ssn": case.patient.ssn},
            {"contact": f"{case.patient.patient_name} <{case.patient.email}>"},
        ]
    }
    clean = redactor.redact_payload(dirty, case.patient)
    assert detect_phi_leaks(clean, case.patient) == []
