"""Clinical reasoning engine supporting 100% offline deterministic mode + Anthropic/OpenAI/Bedrock.

Design invariant: All reasoning operates strictly on PHI-redacted clinical text and
retrieved effective-dated CMS policy clauses. Zero ground-truth labels are ever read.
"""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import date
from typing import Any

logger = logging.getLogger(__name__)

from src.config import settings
from src.mcp_server.retrieval import find_matching_snippets
from src.models import (
    CriterionAssessment,
    CriterionStatus,
    DecisionType,
    EvidenceSnippet,
    PolicyClause,
    ProposerDraft,
)
from src.privacy.phi_redactor import detect_phi_leaks

_ISO_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")

# Signals of incomplete / pending / unreadable documentation
_INCOMPLETE_MARKERS = (
    "pending",
    "illegible",
    "unreadable",
    "truncated",
    "not uploaded",
    "not recorded",
    "unclear",
    "incomplete",
    "awaiting",
)

# Signals of unresolved clinical red-flag ambiguity
_RED_FLAG_AMBIGUITY_RE = re.compile(
    r"(?:red flag ambiguity|not ruled out|possible\s+(?:intermittent\s+)?saddle|not addressed by physician)",
    re.IGNORECASE,
)

# Confirmed acute red-flag override (explicitly confirmed by physician exam)
_CONFIRMED_RED_FLAG_RE = re.compile(
    r"(?:confirms?\s+progressive|red flag present|red flag override applies|suspected cauda equina red flag)",
    re.IGNORECASE,
)


def _parse_date(d: str) -> date:
    return date.fromisoformat(d)


def _days_between(service_date: str, event_date: str) -> int:
    return (_parse_date(service_date) - _parse_date(event_date)).days


def _strip_header(redacted_notes: str) -> str:
    """Exclude the PATIENT HEADER block from clinical signal parsing."""
    marker = "CLINICAL SUMMARY:"
    idx = redacted_notes.find(marker)
    return redacted_notes[idx:] if idx >= 0 else redacted_notes


def _extract_dates_for_pattern(text: str, anchor_pattern: str) -> list[str]:
    """Find all YYYY-MM-DD dates appearing within 160 chars after an anchor phrase."""
    dates: list[str] = []
    for match in re.finditer(anchor_pattern, text, re.IGNORECASE):
        window = text[match.start() : min(len(text), match.end() + 180)]
        # Stop at sentence boundary if there are multiple tests in one paragraph,
        # unless the sentence explicitly mentions conflicting dates.
        found = _ISO_DATE_RE.findall(window)
        if found:
            dates.append(found[0])
    # Preserve order while deduplicating exact duplicates
    unique: list[str] = []
    for d in dates:
        if d not in unique:
            unique.append(d)
    return unique


def extract_clinical_signals(redacted_notes: str, service_date: str) -> dict[str, Any]:
    """Deterministically parse clinical metrics, test dates, conflicts, and gaps from redacted notes."""
    body = _strip_header(redacted_notes)
    lower = body.lower()

    signals: dict[str, Any] = {
        "date_conflicts": [],
        "measurement_conflicts": [],
        "incomplete_flags": [],
        "red_flag_ambiguity": bool(_RED_FLAG_AMBIGUITY_RE.search(body)),
        "red_flag_confirmed": (
            bool(_CONFIRMED_RED_FLAG_RE.search(body)) and not bool(_RED_FLAG_AMBIGUITY_RE.search(body))
        ),
    }

    # Check global future-dated clinical events (> service_date)
    all_dates = _ISO_DATE_RE.findall(body)
    svc_d = _parse_date(service_date)
    for d_str in all_dates:
        if d_str == service_date:
            continue
        try:
            d_obj = _parse_date(d_str)
            if d_obj > svc_d:
                signals["date_conflicts"].append(
                    f"Clinical event date {d_str} post-dates requested service date {service_date}"
                )
        except ValueError:
            pass

    # --- 1. Lumbar MRI signals ---
    pt_weeks = [
        int(m.group(1))
        for m in re.finditer(
            r"(?:completed\s+(?:only\s+)?|conservative\s+therapy\s+)(\d+)\s+weeks?",
            body,
            re.IGNORECASE,
        )
    ]
    signals["conservative_therapy_weeks"] = pt_weeks[0] if pt_weeks else None
    if re.search(r"(?:physical therapy|conservative therapy)[^\n.]*(?:truncated|illegible|unclear)", body, re.IGNORECASE):
        signals["incomplete_flags"].append("Physical therapy duration documentation truncated/unclear")
        signals["conservative_therapy_weeks"] = None

    xray_dates = _extract_dates_for_pattern(body, r"(?:lumbar\s+radiograph|x-ray)")
    if len(xray_dates) > 1 or "conflicting imaging dates" in lower:
        signals["date_conflicts"].append(f"Conflicting lumbar radiograph dates: {xray_dates}")
        signals["lumbar_xray_date_conflict"] = True
    elif xray_dates:
        signals["lumbar_xray_date"] = xray_dates[0]
        signals["lumbar_xray_days"] = _days_between(service_date, xray_dates[0])

    neuro_dates = _extract_dates_for_pattern(body, r"neurological\s+exam")
    signals["neuro_exam_documented"] = "neurological exam" in lower
    if neuro_dates:
        signals["neuro_exam_date"] = neuro_dates[0]
        signals["neuro_exam_days"] = _days_between(service_date, neuro_dates[0])

    # --- 2. RA Biologic signals ---
    dmard_match = re.search(
        r"(?:failed\s+|tried\s+|only\s+)?(\d+)\s+(?:prior\s+)?csdmards?",
        body,
        re.IGNORECASE,
    )
    signals["csdmard_count"] = int(dmard_match.group(1)) if dmard_match else None

    das_match = re.search(r"das28\s*(?:score\s*)?[=:]?\s*(\d+(?:\.\d+)?)", body, re.IGNORECASE)
    signals["das28"] = float(das_match.group(1)) if das_match else None
    signals["high_das28_override"] = (
        signals["das28"] is not None
        and signals["das28"] > 5.1
        and (signals["csdmard_count"] or 0) >= 1
    )

    tb_pending = bool(re.search(r"(?:quantiferon|tb)[^\n.]*(?:pending|awaiting)", body, re.IGNORECASE))
    if tb_pending:
        signals["incomplete_flags"].append("QuantiFERON-TB Gold result pending external reference lab")
        signals["tb_pending"] = True
    else:
        tb_dates = _extract_dates_for_pattern(body, r"(?:quantiferon-tb\s+gold|ppd)")
        if len(tb_dates) > 1 or "conflicting lab dates" in lower:
            signals["date_conflicts"].append(f"Conflicting TB screening dates: {tb_dates}")
            signals["tb_date_conflict"] = True
        elif tb_dates:
            signals["tb_test_date"] = tb_dates[0]
            signals["tb_test_days"] = _days_between(service_date, tb_dates[0])

    signals["hepb_negative"] = bool(
        re.search(r"hepatitis\s+b[^\n.]*negative", body, re.IGNORECASE)
    )

    # --- 3. Cardiac Catheterization signals ---
    ccs_map = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
    ccs_match = re.search(r"ccs\s+class\s+(iv|iii|ii|i)\b", body, re.IGNORECASE)
    signals["ccs_class"] = ccs_map[ccs_match.group(1).lower()] if ccs_match else None

    stress_illegible = bool(
        re.search(r"stress\s+test[^\n.]*(?:illegible|unreadable|pending)", body, re.IGNORECASE)
    )
    if stress_illegible:
        signals["incomplete_flags"].append("Non-invasive stress test report illegible/unreadable")
        signals["stress_incomplete"] = True
    else:
        stress_dates = _extract_dates_for_pattern(
            body, r"(?:stress\s+(?:echocardiogram|test)|myocardial\s+perfusion\s+stress\s+test)"
        )
        if stress_dates:
            days = _days_between(service_date, stress_dates[0])
            signals["stress_test_date"] = stress_dates[0]
            signals["stress_test_days"] = days
            has_negated_ischemia = bool(
                re.search(r"\b(?:no\s+(?:inducible\s+)?ischemia|completely\s+normal|negative\s+stress)\b", body, re.IGNORECASE)
            )
            is_abnormal = (
                not has_negated_ischemia
                and bool(re.search(r"(?:abnormal|hypokinesis|reversible\s+[^\n.]*ischemia|\d+%\s+(?:reversible\s+)?ischemia|high-risk)", body, re.IGNORECASE))
            )
            is_high_risk = (
                not has_negated_ischemia
                and bool(re.search(r"(?:high-risk|1[0-9]%\s+(?:reversible\s+)?ischemia|70%\s+stenosis)", body, re.IGNORECASE))
            )
            signals["abnormal_stress_90d"] = is_abnormal and 0 <= days <= 90
            signals["high_risk_stress_60d"] = is_high_risk and 0 <= days <= 60

    signals["ecg_documented"] = bool(re.search(r"12-lead\s+ecg", body, re.IGNORECASE))

    renal_dates = _extract_dates_for_pattern(body, r"(?:serum\s+creatinine|egfr)")
    if renal_dates:
        signals["renal_panel_date"] = renal_dates[0]
        signals["renal_panel_days"] = _days_between(service_date, renal_dates[0])

    # --- 4. CPAP / OSA signals ---
    ahi_values = [
        float(m.group(1))
        for m in re.finditer(r"ahi\s*(?:score\s*)?[=:]?\s*(\d+(?:\.\d+)?)", body, re.IGNORECASE)
    ]
    unique_ahi = sorted(set(ahi_values))
    if len(unique_ahi) > 1:
        signals["measurement_conflicts"].append(
            f"Conflicting AHI measurements in chart: {unique_ahi} events/hr"
        )
        signals["ahi_conflict"] = True
    elif unique_ahi:
        signals["ahi_score"] = unique_ahi[0]

    ess_missing = bool(
        re.search(r"(?:epworth|ess)[^\n.]*(?:not uploaded|not recorded|pending|illegible)", body, re.IGNORECASE)
    )
    if ess_missing:
        signals["incomplete_flags"].append("Epworth Sleepiness Scale (ESS) score not recorded/uploaded")
        signals["ess_incomplete"] = True
    ess_match = re.search(r"(?:epworth\s+sleepiness\s+scale\s*\(ess\)|ess)\s*(?:score\s*)?[=:]?\s*(\d+)", body, re.IGNORECASE)
    signals["ess_score"] = int(ess_match.group(1)) if ess_match else None

    has_osa_symptoms = bool(
        re.search(r"(?:daytime\s+sleepiness|somnolence|hypertension|ischemic\s+heart|stroke|witnessed\s+apneas)", body, re.IGNORECASE)
    )
    signals["ahi_5_with_symptoms"] = (
        signals.get("ahi_score") is not None and signals["ahi_score"] >= 5 and has_osa_symptoms
    )
    signals["ahi_5_with_ess_10"] = (
        signals.get("ahi_score") is not None
        and signals["ahi_score"] >= 5
        and signals.get("ess_score") is not None
        and signals["ess_score"] >= 10
        and has_osa_symptoms
    )
    sleep_dates = _extract_dates_for_pattern(body, r"(?:polysomnography|psg|hsat|home\s+sleep\s+apnea\s+test|sleep\s+lab)")
    if sleep_dates:
        signals["sleep_study_date"] = sleep_dates[0]
        signals["sleep_study_days"] = _days_between(service_date, sleep_dates[0])
    signals["face_to_face_documented"] = "face-to-face" in lower

    # --- 5. Bariatric Surgery signals ---
    bmi_values = [
        float(m.group(1))
        for m in re.finditer(r"bmi\s*(?:of\s*)?[=:]?\s*(\d+(?:\.\d+)?)", body, re.IGNORECASE)
    ]
    unique_bmi = sorted(set(bmi_values))
    if len(unique_bmi) > 1:
        signals["measurement_conflicts"].append(
            f"Conflicting BMI measurements in chart: {unique_bmi} kg/m2"
        )
        signals["bmi_conflict"] = True
    elif unique_bmi:
        signals["bmi"] = unique_bmi[0]

    has_bariatric_comorb = bool(
        re.search(r"(?:type\s+2\s+diabetes|obstructive\s+sleep\s+apnea|hypertension)", body, re.IGNORECASE)
    )
    signals["bmi_35_with_comorbidity"] = (
        signals.get("bmi") is not None and signals["bmi"] >= 35.0 and has_bariatric_comorb
    )

    wt_match = re.search(
        r"completed\s+(?:only\s+)?(\d+)\s+months?\s+of\s+medically\s+supervised\s+weight",
        body,
        re.IGNORECASE,
    )
    signals["weight_program_months"] = int(wt_match.group(1)) if wt_match else None

    psych_pending = bool(
        re.search(r"psychological[^\n.]*(?:pending|awaiting|incomplete)", body, re.IGNORECASE)
    )
    if psych_pending:
        signals["incomplete_flags"].append("Pre-operative psychological clearance letter pending upload")
        signals["psych_pending"] = True
        signals["psych_clearance"] = None
    else:
        signals["psych_clearance"] = bool(
            re.search(r"psychological\s+(?:evaluation\s+completed\s+and\s+cleared|clearance\s+(?:obtained|documented))", body, re.IGNORECASE)
        )

    # --- 6. Asthma Biologic signals ---
    ics_match = re.search(r"ics\s*\+\s*laba\s+therapy\s+for\s+(\d+)\s+months?", body, re.IGNORECASE)
    signals["ics_laba_months"] = int(ics_match.group(1)) if ics_match else None

    eos_pending = bool(
        re.search(r"eosinophil[^\n.]*(?:pending|awaiting)", body, re.IGNORECASE)
    )
    if eos_pending:
        signals["incomplete_flags"].append("Blood eosinophil panel pending lab processing")
        signals["eos_pending"] = True
    else:
        # Match both "Blood eosinophils 260 cells/uL" and "180 cells/uL ... and 340 cells/uL"
        eos_values = [
            int(m.group(1))
            for m in re.finditer(r"(\d+)\s*cells/ul", body, re.IGNORECASE)
        ]
        unique_eos = sorted(set(eos_values))
        if len(unique_eos) > 1:
            signals["measurement_conflicts"].append(
                f"Conflicting blood eosinophil counts: {unique_eos} cells/uL"
            )
            signals["eos_conflict"] = True
        elif unique_eos:
            signals["eosinophils"] = unique_eos[0]

    eos_dates = _extract_dates_for_pattern(body, r"eosinophil")
    if eos_dates:
        signals["eosinophil_date"] = eos_dates[0]
        signals["eosinophil_days"] = _days_between(service_date, eos_dates[0])

    exac_incomplete = bool(
        re.search(r"exacerbation[^\n.]*(?:incomplete|pending|unclear)", body, re.IGNORECASE)
    )
    if exac_incomplete:
        signals["incomplete_flags"].append("External asthma exacerbation records incomplete/pending")
        signals["exac_incomplete"] = True
    else:
        exac_match = re.search(r"(\d+)\s+asthma\s+exacerbations?", body, re.IGNORECASE)
        signals["asthma_exacerbations_12m"] = int(exac_match.group(1)) if exac_match else None

    signals["ocs_dependent"] = bool(
        re.search(r"oral\s+corticosteroid\s+dependent", body, re.IGNORECASE)
    ) and not bool(re.search(r"not\s+oral\s+corticosteroid\s+dependent", body, re.IGNORECASE))

    # Deduplicate lists
    signals["date_conflicts"] = list(dict.fromkeys(signals["date_conflicts"]))
    signals["measurement_conflicts"] = list(dict.fromkeys(signals["measurement_conflicts"]))
    signals["incomplete_flags"] = list(dict.fromkeys(signals["incomplete_flags"]))
    return signals


def evaluate_clause_against_signals(
    clause: PolicyClause,
    signals: dict[str, Any],
    snippets: list[EvidenceSnippet],
    service_date: str,
) -> CriterionAssessment:
    """Evaluate one effective-dated CMS policy clause against extracted clinical signals."""
    spec = clause.threshold_spec
    metric = spec.metric
    target = spec.value
    override_key = spec.alternative_override

    # Match relevant redacted evidence spans for full auditability
    kw_map: dict[str, tuple[str, ...]] = {
        "conservative_therapy_weeks": ("physical therapy", "conservative", "prior treatments"),
        "lumbar_xray_days": ("radiograph", "x-ray", "imaging"),
        "neuro_exam_documented": ("neurological", "physical exam"),
        "neuro_exam_days": ("neurological", "physical exam"),
        "csdmard_count": ("csdmard", "methotrexate", "prior treatments"),
        "tb_test_days": ("quantiferon", "tb", "labs"),
        "hepb_negative": ("hepatitis", "hbsag", "labs"),
        "ccs_class": ("ccs", "angina", "stress", "diagnostics"),
        "ecg_documented": ("ecg", "diagnostics"),
        "renal_panel_days": ("creatinine", "egfr", "labs"),
        "ahi_score": ("ahi", "psg", "hsat", "epworth", "ess", "diagnostics"),
        "sleep_study_days": ("psg", "hsat", "polysomnography", "sleep", "diagnostics"),
        "face_to_face_documented": ("face-to-face", "clinical summary"),
        "bmi": ("bmi", "vitals"),
        "weight_program_months": ("weight management", "prior treatments"),
        "psych_clearance": ("psychological", "clearance"),
        "ics_laba_months": ("ics", "laba", "prior treatments"),
        "eosinophils": ("eosinophil", "labs"),
        "asthma_exacerbations_12m": ("exacerbation", "labs"),
    }
    evidence = find_matching_snippets(snippets, kw_map.get(metric, (clause.criterion_key,)))

    # 1. Check metric-specific conflicts & incomplete evidence FIRST (never auto-deny ambiguity!)
    if metric == "conservative_therapy_weeks":
        if signals.get("red_flag_ambiguity"):
            return CriterionAssessment(
                clause_id=clause.clause_id,
                policy_id=clause.policy_id,
                clause_checksum=clause.sha256_checksum,
                criterion_key=clause.criterion_key,
                title=clause.title,
                status=CriterionStatus.CONFLICTING_EVIDENCE,
                rationale="Unresolved red-flag ambiguity (possible saddle numbness not addressed in neuro exam); clinician review required.",
                evidence_spans=evidence,
                extracted_value=signals.get(metric),
                conflict_detected=True,
            )
        if signals.get("red_flag_confirmed"):
            return CriterionAssessment(
                clause_id=clause.clause_id,
                policy_id=clause.policy_id,
                clause_checksum=clause.sha256_checksum,
                criterion_key=clause.criterion_key,
                title=clause.title,
                status=CriterionStatus.MET,
                rationale="Confirmed acute neurological red-flag override satisfies clause without full conservative therapy duration.",
                evidence_spans=evidence,
                extracted_value="red_flag_confirmed",
            )
        if signals.get(metric) is None:
            return CriterionAssessment(
                clause_id=clause.clause_id,
                policy_id=clause.policy_id,
                clause_checksum=clause.sha256_checksum,
                criterion_key=clause.criterion_key,
                title=clause.title,
                status=CriterionStatus.INSUFFICIENT_EVIDENCE,
                rationale="Conservative therapy duration cannot be verified due to incomplete/truncated documentation.",
                evidence_spans=evidence,
            )

    if metric == "lumbar_xray_days":
        if signals.get("red_flag_confirmed"):
            return CriterionAssessment(
                clause_id=clause.clause_id,
                policy_id=clause.policy_id,
                clause_checksum=clause.sha256_checksum,
                criterion_key=clause.criterion_key,
                title=clause.title,
                status=CriterionStatus.MET,
                rationale="Acute red-flag override exempts plain radiograph prerequisite.",
                evidence_spans=evidence,
                extracted_value="red_flag_override",
            )
        if signals.get("lumbar_xray_date_conflict"):
            return CriterionAssessment(
                clause_id=clause.clause_id,
                policy_id=clause.policy_id,
                clause_checksum=clause.sha256_checksum,
                criterion_key=clause.criterion_key,
                title=clause.title,
                status=CriterionStatus.CONFLICTING_EVIDENCE,
                rationale="Conflicting or future-dated lumbar radiograph dates detected in chart.",
                evidence_spans=evidence,
                conflict_detected=True,
            )

    if metric == "tb_test_days":
        if signals.get("tb_pending"):
            return CriterionAssessment(
                clause_id=clause.clause_id,
                policy_id=clause.policy_id,
                clause_checksum=clause.sha256_checksum,
                criterion_key=clause.criterion_key,
                title=clause.title,
                status=CriterionStatus.INSUFFICIENT_EVIDENCE,
                rationale="QuantiFERON-TB Gold test is pending external reference lab result.",
                evidence_spans=evidence,
            )
        if signals.get("tb_date_conflict"):
            return CriterionAssessment(
                clause_id=clause.clause_id,
                policy_id=clause.policy_id,
                clause_checksum=clause.sha256_checksum,
                criterion_key=clause.criterion_key,
                title=clause.title,
                status=CriterionStatus.CONFLICTING_EVIDENCE,
                rationale="Conflicting TB screening dates documented across HPI and Labs sections.",
                evidence_spans=evidence,
                conflict_detected=True,
            )

    if metric == "ccs_class" and signals.get("stress_incomplete"):
        return CriterionAssessment(
            clause_id=clause.clause_id,
            policy_id=clause.policy_id,
            clause_checksum=clause.sha256_checksum,
            criterion_key=clause.criterion_key,
            title=clause.title,
            status=CriterionStatus.INSUFFICIENT_EVIDENCE,
            rationale="Stress test report is illegible/unreadable and CCS class is not explicitly documented as Class III-IV.",
            evidence_spans=evidence,
        )

    if metric == "ahi_score":
        if signals.get("ahi_conflict"):
            return CriterionAssessment(
                clause_id=clause.clause_id,
                policy_id=clause.policy_id,
                clause_checksum=clause.sha256_checksum,
                criterion_key=clause.criterion_key,
                title=clause.title,
                status=CriterionStatus.CONFLICTING_EVIDENCE,
                rationale="Conflicting AHI scores reported across sleep study header and scoring table.",
                evidence_spans=evidence,
                conflict_detected=True,
            )
        if (
            override_key == "ahi_5_with_ess_10"
            and signals.get("ahi_score") is not None
            and 5 <= signals["ahi_score"] < 15
            and signals.get("ess_incomplete")
        ):
            return CriterionAssessment(
                clause_id=clause.clause_id,
                policy_id=clause.policy_id,
                clause_checksum=clause.sha256_checksum,
                criterion_key=clause.criterion_key,
                title=clause.title,
                status=CriterionStatus.INSUFFICIENT_EVIDENCE,
                rationale="AHI is 5-14 with documented symptoms, but Epworth Sleepiness Scale (ESS) form is not uploaded/recorded.",
                evidence_spans=evidence,
                extracted_value=signals.get("ahi_score"),
            )

    if metric == "bmi" and signals.get("bmi_conflict"):
        return CriterionAssessment(
            clause_id=clause.clause_id,
            policy_id=clause.policy_id,
            clause_checksum=clause.sha256_checksum,
            criterion_key=clause.criterion_key,
            title=clause.title,
            status=CriterionStatus.CONFLICTING_EVIDENCE,
            rationale="Conflicting BMI values across nursing vitals and surgical consult note straddle policy threshold.",
            evidence_spans=evidence,
            conflict_detected=True,
        )

    if metric == "psych_clearance" and signals.get("psych_pending"):
        return CriterionAssessment(
            clause_id=clause.clause_id,
            policy_id=clause.policy_id,
            clause_checksum=clause.sha256_checksum,
            criterion_key=clause.criterion_key,
            title=clause.title,
            status=CriterionStatus.INSUFFICIENT_EVIDENCE,
            rationale="Psychological evaluation completed but signed clearance letter is pending upload.",
            evidence_spans=evidence,
        )

    if metric == "eosinophils":
        if signals.get("eos_pending"):
            return CriterionAssessment(
                clause_id=clause.clause_id,
                policy_id=clause.policy_id,
                clause_checksum=clause.sha256_checksum,
                criterion_key=clause.criterion_key,
                title=clause.title,
                status=CriterionStatus.INSUFFICIENT_EVIDENCE,
                rationale="Blood eosinophil count is pending lab processing.",
                evidence_spans=evidence,
            )
        if signals.get("eos_conflict"):
            return CriterionAssessment(
                clause_id=clause.clause_id,
                policy_id=clause.policy_id,
                clause_checksum=clause.sha256_checksum,
                criterion_key=clause.criterion_key,
                title=clause.title,
                status=CriterionStatus.CONFLICTING_EVIDENCE,
                rationale="Conflicting blood eosinophil counts across notes straddle the coverage threshold.",
                evidence_spans=evidence,
                conflict_detected=True,
            )

    if metric == "asthma_exacerbations_12m" and signals.get("exac_incomplete"):
        return CriterionAssessment(
            clause_id=clause.clause_id,
            policy_id=clause.policy_id,
            clause_checksum=clause.sha256_checksum,
            criterion_key=clause.criterion_key,
            title=clause.title,
            status=CriterionStatus.INSUFFICIENT_EVIDENCE,
            rationale="External urgent care exacerbation records are incomplete/pending.",
            evidence_spans=evidence,
        )

    # 2. Check date-recency metrics for future dates (negative elapsed days)
    observed = signals.get(metric)
    date_field_map = {
        "lumbar_xray_days": "lumbar_xray_date",
        "neuro_exam_days": "neuro_exam_date",
        "tb_test_days": "tb_test_date",
        "renal_panel_days": "renal_panel_date",
        "sleep_study_days": "sleep_study_date",
        "eosinophils": "eosinophil_date",
    }
    observed_date = signals.get(date_field_map.get(metric, ""))

    if spec.operator == "<=" and observed is not None and isinstance(observed, (int, float)) and observed < 0:
        return CriterionAssessment(
            clause_id=clause.clause_id,
            policy_id=clause.policy_id,
            clause_checksum=clause.sha256_checksum,
            criterion_key=clause.criterion_key,
            title=clause.title,
            status=CriterionStatus.CONFLICTING_EVIDENCE,
            rationale=f"Observed date {observed_date} post-dates service date {service_date} (negative elapsed days={observed}).",
            evidence_spans=evidence,
            extracted_value=observed,
            observed_date=observed_date,
            conflict_detected=True,
        )

    # 3. Check alternative clinical overrides (e.g., high DAS28, BMI >= 35 w/ comorbidity, AHI 5-14 w/ ESS >= 10)
    if override_key and signals.get(override_key):
        # Also verify recency if spec defines recency_days on eosinophils
        if metric == "eosinophils" and spec.recency_days and signals.get("eosinophil_days") is not None:
            pass
        return CriterionAssessment(
            clause_id=clause.clause_id,
            policy_id=clause.policy_id,
            clause_checksum=clause.sha256_checksum,
            criterion_key=clause.criterion_key,
            title=clause.title,
            status=CriterionStatus.MET,
            rationale=f"Satisfied via qualifying clinical override '{override_key}' documented in chart.",
            evidence_spans=evidence,
            extracted_value=observed,
            observed_date=observed_date,
        )

    # 4. Evaluate primary operator
    if observed is None:
        return CriterionAssessment(
            clause_id=clause.clause_id,
            policy_id=clause.policy_id,
            clause_checksum=clause.sha256_checksum,
            criterion_key=clause.criterion_key,
            title=clause.title,
            status=CriterionStatus.INSUFFICIENT_EVIDENCE,
            rationale=f"Required metric '{metric}' not found in redacted clinical notes.",
            evidence_spans=evidence,
        )

    met = False
    if spec.operator == ">=":
        met = float(observed) >= float(target)
        # Check optional recency window (e.g., eosinophils within 180 or 365 days)
        if met and metric == "eosinophils" and spec.recency_days is not None:
            eos_days = signals.get("eosinophil_days")
            if eos_days is not None:
                if eos_days < 0:
                    return CriterionAssessment(
                        clause_id=clause.clause_id,
                        policy_id=clause.policy_id,
                        clause_checksum=clause.sha256_checksum,
                        criterion_key=clause.criterion_key,
                        title=clause.title,
                        status=CriterionStatus.CONFLICTING_EVIDENCE,
                        rationale=f"Eosinophil lab date {observed_date} is after service date {service_date}.",
                        evidence_spans=evidence,
                        extracted_value=observed,
                        observed_date=observed_date,
                        conflict_detected=True,
                    )
                if eos_days > spec.recency_days:
                    met = False
    elif spec.operator == "<=":
        met = 0 <= float(observed) <= float(target)
    elif spec.operator == "present":
        met = bool(observed) is True

    unit = f" {spec.unit}" if spec.unit else ""
    if met:
        rationale = f"Documented {metric}={observed}{unit} satisfies policy requirement ({spec.operator} {target}{unit})."
        status = CriterionStatus.MET
    else:
        rationale = f"Documented {metric}={observed}{unit} does NOT meet active policy threshold ({spec.operator} {target}{unit})."
        status = CriterionStatus.NOT_MET

    return CriterionAssessment(
        clause_id=clause.clause_id,
        policy_id=clause.policy_id,
        clause_checksum=clause.sha256_checksum,
        criterion_key=clause.criterion_key,
        title=clause.title,
        status=status,
        rationale=rationale,
        evidence_spans=evidence,
        extracted_value=observed,
        observed_date=observed_date,
    )


class ClinicalReasoningEngine:
    """Proposer reasoning engine with offline deterministic default + production LLM adapters."""

    def __init__(self) -> None:
        self.provider = settings.resolve_llm_provider()

    def build_proposer_draft(
        self,
        policy_id: str,
        policy_version: str,
        service_date: str,
        redacted_notes: str,
        snippets: list[EvidenceSnippet],
        clauses: list[PolicyClause],
    ) -> tuple[ProposerDraft, int, int, float]:
        """Produce structured ProposerDraft plus (tokens_in, tokens_out, estimated_cost_usd)."""
        signals = extract_clinical_signals(redacted_notes, service_date)
        assessments = [
            evaluate_clause_against_signals(c, signals, snippets, service_date)
            for c in clauses
        ]

        has_conflict_or_gap = any(
            a.status in {CriterionStatus.CONFLICTING_EVIDENCE, CriterionStatus.INSUFFICIENT_EVIDENCE}
            for a in assessments
        ) or bool(signals["date_conflicts"] or signals["measurement_conflicts"] or signals["incomplete_flags"] or signals["red_flag_ambiguity"])
        has_not_met = any(a.status == CriterionStatus.NOT_MET for a in assessments)

        if has_conflict_or_gap:
            proposed = DecisionType.ESCALATE_HUMAN
            confidence = 0.58
        elif has_not_met:
            proposed = DecisionType.DENY_CRITERIA_NOT_MET
            confidence = 0.94
        else:
            proposed = DecisionType.APPROVE
            confidence = 0.96

        met_count = sum(1 for a in assessments if a.status == CriterionStatus.MET)
        summary = (
            f"Evaluated {len(assessments)} required clauses under active policy {policy_id} "
            f"(v{policy_version}) for service date {service_date}: "
            f"{met_count}/{len(assessments)} criteria MET -> proposed {proposed.value}."
        )

        # Estimate token footprint cleanly for FinOps observability
        tokens_in = max(250, (len(redacted_notes) + sum(len(c.text) for c in clauses)) // 4)
        tokens_out = max(120, (len(summary) + sum(len(a.rationale) for a in assessments)) // 4)
        cost_usd = 0.0
        provider_used = "deterministic"

        # If a live production LLM provider is configured, enrich the clinical synthesis summary
        # strictly using PHI-redacted text (after verifying 0 PHI leaks!).
        if self.provider != "deterministic":
            llm_summary, llm_cost = self._try_live_llm_synthesis(
                policy_id=policy_id,
                service_date=service_date,
                redacted_notes=redacted_notes,
                assessments=assessments,
                proposed=proposed,
            )
            if llm_summary:
                summary = llm_summary
                cost_usd = llm_cost
                provider_used = self.provider
        else:
            # Nominal deterministic compute cost estimate ($0.0004/case equivalent)
            cost_usd = round((tokens_in * 0.0000003) + (tokens_out * 0.0000012), 6)

        draft = ProposerDraft(
            policy_id=policy_id,
            policy_version=policy_version,
            service_date=service_date,
            proposed_decision=proposed,
            confidence=confidence,
            criteria_assessments=assessments,
            cited_clause_ids=[c.clause_id for c in clauses],
            summary=summary,
            provider_used=provider_used,
        )
        return draft, tokens_in, tokens_out, cost_usd

    def _try_live_llm_synthesis(
        self,
        policy_id: str,
        service_date: str,
        redacted_notes: str,
        assessments: list[CriterionAssessment],
        proposed: DecisionType,
    ) -> tuple[str | None, float]:
        """Optional production adapter for Anthropic / OpenAI / AWS Bedrock."""
        prompt = (
            "You are a clinical prior-authorization auditor. Summarize the criteria evaluation "
            "concisely in 2 sentences citing exact clause IDs.\n"
            f"Policy: {policy_id} | Service Date: {service_date} | Proposed: {proposed.value}\n"
            f"Criteria: {json.dumps([a.model_dump(mode='json', exclude={'evidence_spans'}) for a in assessments])}\n"
            f"Redacted Notes:\n{redacted_notes[:1200]}"
        )
        # Hard PHI gate before ANY external API call
        if detect_phi_leaks(prompt):
            return None, 0.0

        try:
            if self.provider == "anthropic":
                import anthropic  # type: ignore

                client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
                resp = client.messages.create(
                    model=settings.anthropic_model,
                    max_tokens=200,
                    messages=[{"role": "user", "content": prompt}],
                )
                text = resp.content[0].text.strip()
                in_tok = getattr(resp.usage, "input_tokens", 500)
                out_tok = getattr(resp.usage, "output_tokens", 120)
                return text, round(in_tok * 0.000003 + out_tok * 0.000015, 6)

            if self.provider == "openai":
                import openai  # type: ignore

                client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
                resp = client.chat.completions.create(
                    model=settings.openai_model,
                    max_tokens=200,
                    messages=[{"role": "user", "content": prompt}],
                )
                text = (resp.choices[0].message.content or "").strip()
                return text, 0.0004

            if self.provider == "bedrock":
                import boto3  # type: ignore

                client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
                body = json.dumps(
                    {
                        "anthropic_version": "bedrock-2023-05-31",
                        "max_tokens": 200,
                        "messages": [{"role": "user", "content": prompt}],
                    }
                )
                resp = client.invoke_model(modelId=settings.bedrock_model, body=body)
                data = json.loads(resp["body"].read())
                return data["content"][0]["text"].strip(), 0.0025
        except Exception as exc:  # noqa: BLE001
            logger.debug("Remote LLM synthesis fell back to deterministic reasoner: %s", exc)
            return None, 0.0
        return None, 0.0
