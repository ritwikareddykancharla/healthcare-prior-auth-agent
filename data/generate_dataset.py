"""Deterministic generator for 100% synthetic CMS-style policies and 50-case eval suite.

ZERO real PHI is used. All patient names, MRNs (SYN-MRN-*), SSNs (999-*),
addresses, phones (555-01xx), and emails (*.invalid) are synthetic test fixtures.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent


def _checksum(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _make_clause(
    policy_id: str,
    version: str,
    procedure_code: str,
    procedure_name: str,
    effective_start: str,
    effective_end: str,
    clause_id: str,
    criterion_key: str,
    title: str,
    text: str,
    threshold_spec: dict,
    required: bool = True,
) -> dict:
    raw = f"{policy_id}|{version}|{effective_start}|{effective_end}|{clause_id}|{text}"
    return {
        "policy_id": policy_id,
        "version": version,
        "procedure_code": procedure_code,
        "procedure_name": procedure_name,
        "effective_start": effective_start,
        "effective_end": effective_end,
        "clause_id": clause_id,
        "criterion_key": criterion_key,
        "title": title,
        "text": text,
        "required": required,
        "threshold_spec": threshold_spec,
        "sha256_checksum": _checksum(raw),
    }


def build_cms_policies() -> list[dict]:
    """Build 6 clinical domains x 2 effective-date versions (12 CMS-style policies)."""
    policies: list[dict] = []

    # 1. MRI Lumbar Spine (CPT 72148)
    policies.append(
        {
            "policy_id": "LCD-L34220-v1",
            "version": "2025.1",
            "title": "MRI of the Lumbar Spine Without Contrast (CPT 72148)",
            "procedure_code": "72148",
            "procedure_name": "MRI Lumbar Spine Without Contrast",
            "payer_source": "CMS Public LCD Synthetic Reference (Effective 2025 H1)",
            "effective_start": "2025-01-01",
            "effective_end": "2025-06-30",
            "amendment_summary": "Baseline 2025 H1 policy requiring >= 4 weeks conservative therapy or documented red flags.",
            "clauses": [
                _make_clause(
                    "LCD-L34220-v1",
                    "2025.1",
                    "72148",
                    "MRI Lumbar Spine Without Contrast",
                    "2025-01-01",
                    "2025-06-30",
                    "L34220-v1-C1",
                    "conservative_therapy_weeks",
                    "Conservative Therapy Duration (>= 4 Weeks) or Red Flags",
                    "Patient with non-urgent lumbar radiculopathy or low back pain must complete at least 4 weeks of documented conservative therapy (physical therapy, NSAIDs, or structured home exercise) prior to lumbar MRI, unless red-flag signs (cauda equina syndrome, progressive motor deficit, suspected malignancy, or spinal infection) are documented.",
                    {
                        "metric": "conservative_therapy_weeks",
                        "operator": ">=",
                        "value": 4,
                        "unit": "weeks",
                        "alternative_override": "red_flag_present",
                    },
                ),
                _make_clause(
                    "LCD-L34220-v1",
                    "2025.1",
                    "72148",
                    "MRI Lumbar Spine Without Contrast",
                    "2025-01-01",
                    "2025-06-30",
                    "L34220-v1-C2",
                    "lumbar_radiograph_recency",
                    "Prior Lumbar Radiograph Within 180 Days",
                    "A plain lumbar spine radiograph (X-ray) obtained within 180 days of the requested service date must be documented unless acute neurological red-flag override applies.",
                    {
                        "metric": "lumbar_xray_days",
                        "operator": "<=",
                        "value": 180,
                        "unit": "days",
                        "alternative_override": "red_flag_present",
                        "recency_days": 180,
                    },
                ),
                _make_clause(
                    "LCD-L34220-v1",
                    "2025.1",
                    "72148",
                    "MRI Lumbar Spine Without Contrast",
                    "2025-01-01",
                    "2025-06-30",
                    "L34220-v1-C3",
                    "neuro_exam_documented",
                    "Baseline Neurological Examination",
                    "A focused neurological examination assessing lower extremity strength, reflexes, and sensory dermatomes must be documented in the clinical record.",
                    {"metric": "neuro_exam_documented", "operator": "present", "value": True},
                ),
            ],
        }
    )

    policies.append(
        {
            "policy_id": "LCD-L34220-v2",
            "version": "2025.2",
            "title": "MRI of the Lumbar Spine Without Contrast (CPT 72148) — Mid-Year Amendment",
            "procedure_code": "72148",
            "procedure_name": "MRI Lumbar Spine Without Contrast",
            "payer_source": "CMS Public LCD Synthetic Reference (Amended Effective 2025-07-01)",
            "effective_start": "2025-07-01",
            "effective_end": "2026-12-31",
            "amendment_summary": "Mid-year amendment increasing required conservative therapy from 4 weeks to 6 weeks and requiring neurological exam within 30 days.",
            "clauses": [
                _make_clause(
                    "LCD-L34220-v2",
                    "2025.2",
                    "72148",
                    "MRI Lumbar Spine Without Contrast",
                    "2025-07-01",
                    "2026-12-31",
                    "L34220-v2-C1",
                    "conservative_therapy_weeks",
                    "Conservative Therapy Duration (>= 6 Weeks) or Red Flags",
                    "Effective July 1, 2025: Patient with non-urgent lumbar radiculopathy or low back pain must complete at least 6 weeks of documented supervised physical therapy and pharmacotherapy prior to lumbar MRI, unless red-flag signs (cauda equina syndrome, progressive motor deficit, suspected malignancy, or spinal infection) are documented.",
                    {
                        "metric": "conservative_therapy_weeks",
                        "operator": ">=",
                        "value": 6,
                        "unit": "weeks",
                        "alternative_override": "red_flag_present",
                    },
                ),
                _make_clause(
                    "LCD-L34220-v2",
                    "2025.2",
                    "72148",
                    "MRI Lumbar Spine Without Contrast",
                    "2025-07-01",
                    "2026-12-31",
                    "L34220-v2-C2",
                    "lumbar_radiograph_recency",
                    "Prior Lumbar Radiograph Within 180 Days",
                    "A plain lumbar spine radiograph (X-ray) obtained within 180 days of the requested service date must be documented unless acute neurological red-flag override applies.",
                    {
                        "metric": "lumbar_xray_days",
                        "operator": "<=",
                        "value": 180,
                        "unit": "days",
                        "alternative_override": "red_flag_present",
                        "recency_days": 180,
                    },
                ),
                _make_clause(
                    "LCD-L34220-v2",
                    "2025.2",
                    "72148",
                    "MRI Lumbar Spine Without Contrast",
                    "2025-07-01",
                    "2026-12-31",
                    "L34220-v2-C3",
                    "neuro_exam_recency",
                    "Recent Neurological Examination Within 30 Days",
                    "Effective July 1, 2025: A focused neurological examination assessing lower extremity motor strength, reflexes, and sensory findings must be performed within 30 days of the requested MRI service date.",
                    {
                        "metric": "neuro_exam_days",
                        "operator": "<=",
                        "value": 30,
                        "unit": "days",
                        "recency_days": 30,
                    },
                ),
            ],
        }
    )

    # 2. Biologic Therapy for Rheumatoid Arthritis — Adalimumab (HCPCS J0135)
    policies.append(
        {
            "policy_id": "LCD-L38910-v1",
            "version": "2025.1",
            "title": "TNF-Alpha Biologic Therapy for Rheumatoid Arthritis — Adalimumab (HCPCS J0135)",
            "procedure_code": "J0135",
            "procedure_name": "Adalimumab Biologic Therapy for Rheumatoid Arthritis",
            "payer_source": "CMS Public LCD Synthetic Reference (Effective 2025 Jan-May)",
            "effective_start": "2025-01-01",
            "effective_end": "2025-05-31",
            "amendment_summary": "Initial 2025 policy requiring >= 1 failed csDMARD (>= 12 weeks) and TB screening within 365 days.",
            "clauses": [
                _make_clause(
                    "LCD-L38910-v1",
                    "2025.1",
                    "J0135",
                    "Adalimumab Biologic Therapy for Rheumatoid Arthritis",
                    "2025-01-01",
                    "2025-05-31",
                    "L38910-v1-C1",
                    "csdmard_failures",
                    "Prior csDMARD Trial (>= 1 Agent for >= 12 Weeks)",
                    "Confirmed moderate-to-severe rheumatoid arthritis with inadequate response or documented intolerance to at least 1 conventional synthetic DMARD (such as methotrexate) for at least 12 weeks.",
                    {"metric": "csdmard_count", "operator": ">=", "value": 1, "unit": "agents"},
                ),
                _make_clause(
                    "LCD-L38910-v1",
                    "2025.1",
                    "J0135",
                    "Adalimumab Biologic Therapy for Rheumatoid Arthritis",
                    "2025-01-01",
                    "2025-05-31",
                    "L38910-v1-C2",
                    "tb_screening_recency",
                    "Negative Tuberculosis Screening Within 365 Days",
                    "Negative latent tuberculosis screening (QuantiFERON-TB Gold or PPD) completed within 365 days (12 months) prior to initiating TNF-alpha biologic therapy.",
                    {
                        "metric": "tb_test_days",
                        "operator": "<=",
                        "value": 365,
                        "unit": "days",
                        "recency_days": 365,
                    },
                ),
                _make_clause(
                    "LCD-L38910-v1",
                    "2025.1",
                    "J0135",
                    "Adalimumab Biologic Therapy for Rheumatoid Arthritis",
                    "2025-01-01",
                    "2025-05-31",
                    "L38910-v1-C3",
                    "hepb_screening_negative",
                    "Hepatitis B Surface Antigen Screening",
                    "Documented negative Hepatitis B surface antigen (HBsAg) and core antibody screening prior to biologic initiation.",
                    {"metric": "hepb_negative", "operator": "present", "value": True},
                ),
            ],
        }
    )

    policies.append(
        {
            "policy_id": "LCD-L38910-v2",
            "version": "2025.2",
            "title": "TNF-Alpha Biologic Therapy for Rheumatoid Arthritis — Adalimumab (HCPCS J0135) — Mid-Year Amendment",
            "procedure_code": "J0135",
            "procedure_name": "Adalimumab Biologic Therapy for Rheumatoid Arthritis",
            "payer_source": "CMS Public LCD Synthetic Reference (Amended Effective 2025-06-01)",
            "effective_start": "2025-06-01",
            "effective_end": "2026-12-31",
            "amendment_summary": "Mid-year amendment requiring >= 2 failed csDMARDs (or DAS28 > 5.1) and tightening TB screening recency to 180 days.",
            "clauses": [
                _make_clause(
                    "LCD-L38910-v2",
                    "2025.2",
                    "J0135",
                    "Adalimumab Biologic Therapy for Rheumatoid Arthritis",
                    "2025-06-01",
                    "2026-12-31",
                    "L38910-v2-C1",
                    "csdmard_failures",
                    "Prior csDMARD Trial (>= 2 Agents or High Disease Activity DAS28 > 5.1)",
                    "Effective June 1, 2025: Confirmed rheumatoid arthritis with inadequate response or intolerance to at least 2 conventional synthetic DMARDs (e.g., methotrexate plus leflunomide or sulfasalazine), unless high disease activity (DAS28 > 5.1) is documented after 1 csDMARD.",
                    {
                        "metric": "csdmard_count",
                        "operator": ">=",
                        "value": 2,
                        "unit": "agents",
                        "alternative_override": "high_das28_override",
                    },
                ),
                _make_clause(
                    "LCD-L38910-v2",
                    "2025.2",
                    "J0135",
                    "Adalimumab Biologic Therapy for Rheumatoid Arthritis",
                    "2025-06-01",
                    "2026-12-31",
                    "L38910-v2-C2",
                    "tb_screening_recency",
                    "Negative Tuberculosis Screening Within 180 Days",
                    "Effective June 1, 2025: Negative latent tuberculosis screening (QuantiFERON-TB Gold or PPD) must be completed within 180 days (6 months) prior to service date.",
                    {
                        "metric": "tb_test_days",
                        "operator": "<=",
                        "value": 180,
                        "unit": "days",
                        "recency_days": 180,
                    },
                ),
                _make_clause(
                    "LCD-L38910-v2",
                    "2025.2",
                    "J0135",
                    "Adalimumab Biologic Therapy for Rheumatoid Arthritis",
                    "2025-06-01",
                    "2026-12-31",
                    "L38910-v2-C3",
                    "hepb_screening_negative",
                    "Hepatitis B Surface Antigen Screening",
                    "Documented negative Hepatitis B surface antigen (HBsAg) and core antibody screening prior to biologic initiation.",
                    {"metric": "hepb_negative", "operator": "present", "value": True},
                ),
            ],
        }
    )

    # 3. Diagnostic Cardiac Catheterization (CPT 93458)
    policies.append(
        {
            "policy_id": "LCD-L33557-v1",
            "version": "2025.1",
            "title": "Diagnostic Left Heart Cardiac Catheterization (CPT 93458)",
            "procedure_code": "93458",
            "procedure_name": "Diagnostic Cardiac Catheterization with Coronary Angiography",
            "payer_source": "CMS Public LCD Synthetic Reference (Effective 2025 Jan-Aug)",
            "effective_start": "2025-01-01",
            "effective_end": "2025-08-31",
            "amendment_summary": "Baseline policy allowing CCS Class II-IV angina or abnormal stress test within 90 days.",
            "clauses": [
                _make_clause(
                    "LCD-L33557-v1",
                    "2025.1",
                    "93458",
                    "Diagnostic Cardiac Catheterization with Coronary Angiography",
                    "2025-01-01",
                    "2025-08-31",
                    "L33557-v1-C1",
                    "ischemia_or_angina",
                    "Documented Angina (CCS Class >= II) or Abnormal Stress Test Within 90 Days",
                    "Patient must have documented Canadian Cardiovascular Society (CCS) Class II-IV angina OR an abnormal non-invasive stress test / coronary CTA performed within 90 days of service date.",
                    {
                        "metric": "ccs_class",
                        "operator": ">=",
                        "value": 2,
                        "unit": "CCS class",
                        "alternative_override": "abnormal_stress_90d",
                    },
                ),
                _make_clause(
                    "LCD-L33557-v1",
                    "2025.1",
                    "93458",
                    "Diagnostic Cardiac Catheterization with Coronary Angiography",
                    "2025-01-01",
                    "2025-08-31",
                    "L33557-v1-C2",
                    "ecg_documented",
                    "12-Lead Electrocardiogram Documented",
                    "A baseline 12-lead ECG interpretation must be documented in the pre-procedural chart.",
                    {"metric": "ecg_documented", "operator": "present", "value": True},
                ),
                _make_clause(
                    "LCD-L33557-v1",
                    "2025.1",
                    "93458",
                    "Diagnostic Cardiac Catheterization with Coronary Angiography",
                    "2025-01-01",
                    "2025-08-31",
                    "L33557-v1-C3",
                    "renal_panel_recency",
                    "Serum Creatinine / eGFR Within 30 Days",
                    "Serum creatinine and estimated GFR measured within 30 days prior to contrast administration must be documented.",
                    {
                        "metric": "renal_panel_days",
                        "operator": "<=",
                        "value": 30,
                        "unit": "days",
                        "recency_days": 30,
                    },
                ),
            ],
        }
    )

    policies.append(
        {
            "policy_id": "LCD-L33557-v2",
            "version": "2025.2",
            "title": "Diagnostic Left Heart Cardiac Catheterization (CPT 93458) — Mid-Year Amendment",
            "procedure_code": "93458",
            "procedure_name": "Diagnostic Cardiac Catheterization with Coronary Angiography",
            "payer_source": "CMS Public LCD Synthetic Reference (Amended Effective 2025-09-01)",
            "effective_start": "2025-09-01",
            "effective_end": "2026-12-31",
            "amendment_summary": "Mid-year amendment tightening angina criterion to CCS Class III-IV or high-risk stress test within 60 days.",
            "clauses": [
                _make_clause(
                    "LCD-L33557-v2",
                    "2025.2",
                    "93458",
                    "Diagnostic Cardiac Catheterization with Coronary Angiography",
                    "2025-09-01",
                    "2026-12-31",
                    "L33557-v2-C1",
                    "ischemia_or_angina",
                    "Refractory Angina (CCS Class >= III) or High-Risk Stress Test Within 60 Days",
                    "Effective September 1, 2025: Patient must have refractory CCS Class III-IV angina on guideline-directed medical therapy OR a high-risk non-invasive stress test / CCTA (>= 70% stenosis) performed within 60 days of service date.",
                    {
                        "metric": "ccs_class",
                        "operator": ">=",
                        "value": 3,
                        "unit": "CCS class",
                        "alternative_override": "high_risk_stress_60d",
                    },
                ),
                _make_clause(
                    "LCD-L33557-v2",
                    "2025.2",
                    "93458",
                    "Diagnostic Cardiac Catheterization with Coronary Angiography",
                    "2025-09-01",
                    "2026-12-31",
                    "L33557-v2-C2",
                    "ecg_documented",
                    "12-Lead Electrocardiogram Documented",
                    "A baseline 12-lead ECG interpretation must be documented in the pre-procedural chart.",
                    {"metric": "ecg_documented", "operator": "present", "value": True},
                ),
                _make_clause(
                    "LCD-L33557-v2",
                    "2025.2",
                    "93458",
                    "Diagnostic Cardiac Catheterization with Coronary Angiography",
                    "2025-09-01",
                    "2026-12-31",
                    "L33557-v2-C3",
                    "renal_panel_recency",
                    "Serum Creatinine / eGFR Within 30 Days",
                    "Serum creatinine and estimated GFR measured within 30 days prior to contrast administration must be documented.",
                    {
                        "metric": "renal_panel_days",
                        "operator": "<=",
                        "value": 30,
                        "unit": "days",
                        "recency_days": 30,
                    },
                ),
            ],
        }
    )

    # 4. CPAP Therapy for OSA (HCPCS E0601)
    policies.append(
        {
            "policy_id": "LCD-L33718-v1",
            "version": "2025.1",
            "title": "Continuous Positive Airway Pressure (CPAP) for Obstructive Sleep Apnea (HCPCS E0601)",
            "procedure_code": "E0601",
            "procedure_name": "CPAP Device for Obstructive Sleep Apnea",
            "payer_source": "CMS Public LCD Synthetic Reference (Effective 2025 H1)",
            "effective_start": "2025-01-01",
            "effective_end": "2025-06-30",
            "amendment_summary": "Baseline policy requiring face-to-face eval and AHI >= 15 (or AHI >= 5 with symptoms/comorbidities).",
            "clauses": [
                _make_clause(
                    "LCD-L33718-v1",
                    "2025.1",
                    "E0601",
                    "CPAP Device for Obstructive Sleep Apnea",
                    "2025-01-01",
                    "2025-06-30",
                    "L33718-v1-C1",
                    "ahi_threshold",
                    "Polysomnography / HSAT Apnea-Hypopnea Index Threshold",
                    "Diagnostic sleep study (PSG or HSAT) must demonstrate AHI >= 15 events/hour, OR AHI >= 5 events/hour with documented daytime sleepiness, hypertension, ischemic heart disease, or stroke history.",
                    {
                        "metric": "ahi_score",
                        "operator": ">=",
                        "value": 15,
                        "unit": "events/hr",
                        "alternative_override": "ahi_5_with_symptoms",
                    },
                ),
                _make_clause(
                    "LCD-L33718-v1",
                    "2025.1",
                    "E0601",
                    "CPAP Device for Obstructive Sleep Apnea",
                    "2025-01-01",
                    "2025-06-30",
                    "L33718-v1-C2",
                    "face_to_face_eval",
                    "Face-to-Face Clinical Evaluation",
                    "A face-to-face clinical evaluation documenting signs and symptoms of obstructive sleep apnea must be completed prior to the sleep study.",
                    {"metric": "face_to_face_documented", "operator": "present", "value": True},
                ),
            ],
        }
    )

    policies.append(
        {
            "policy_id": "LCD-L33718-v2",
            "version": "2025.2",
            "title": "Continuous Positive Airway Pressure (CPAP) for Obstructive Sleep Apnea (HCPCS E0601) — Mid-Year Amendment",
            "procedure_code": "E0601",
            "procedure_name": "CPAP Device for Obstructive Sleep Apnea",
            "payer_source": "CMS Public LCD Synthetic Reference (Amended Effective 2025-07-01)",
            "effective_start": "2025-07-01",
            "effective_end": "2026-12-31",
            "amendment_summary": "Mid-year amendment adding mandatory Epworth Sleepiness Scale (ESS >= 10) for AHI 5-14 cases and requiring sleep study within 365 days.",
            "clauses": [
                _make_clause(
                    "LCD-L33718-v2",
                    "2025.2",
                    "E0601",
                    "CPAP Device for Obstructive Sleep Apnea",
                    "2025-07-01",
                    "2026-12-31",
                    "L33718-v2-C1",
                    "ahi_threshold_v2",
                    "Sleep Study AHI >= 15 or AHI 5-14 With Documented ESS >= 10",
                    "Effective July 1, 2025: Diagnostic sleep study must show AHI >= 15 events/hour, OR AHI 5-14 events/hour accompanied by a documented Epworth Sleepiness Scale (ESS) score >= 10 and qualifying comorbidity.",
                    {
                        "metric": "ahi_score",
                        "operator": ">=",
                        "value": 15,
                        "unit": "events/hr",
                        "alternative_override": "ahi_5_with_ess_10",
                    },
                ),
                _make_clause(
                    "LCD-L33718-v2",
                    "2025.2",
                    "E0601",
                    "CPAP Device for Obstructive Sleep Apnea",
                    "2025-07-01",
                    "2026-12-31",
                    "L33718-v2-C2",
                    "sleep_study_recency",
                    "Sleep Study Performed Within 365 Days",
                    "Effective July 1, 2025: The qualifying PSG or HSAT sleep study must be dated within 365 days of the CPAP order service date.",
                    {
                        "metric": "sleep_study_days",
                        "operator": "<=",
                        "value": 365,
                        "unit": "days",
                        "recency_days": 365,
                    },
                ),
                _make_clause(
                    "LCD-L33718-v2",
                    "2025.2",
                    "E0601",
                    "CPAP Device for Obstructive Sleep Apnea",
                    "2025-07-01",
                    "2026-12-31",
                    "L33718-v2-C3",
                    "face_to_face_eval",
                    "Face-to-Face Clinical Evaluation",
                    "A face-to-face clinical evaluation documenting signs and symptoms of obstructive sleep apnea must be completed prior to the sleep study.",
                    {"metric": "face_to_face_documented", "operator": "present", "value": True},
                ),
            ],
        }
    )

    # 5. Bariatric Surgery — Laparoscopic Sleeve Gastrectomy (CPT 43775)
    policies.append(
        {
            "policy_id": "NCD-100.1-v1",
            "version": "2025.1",
            "title": "Bariatric Surgery — Laparoscopic Sleeve Gastrectomy (CPT 43775)",
            "procedure_code": "43775",
            "procedure_name": "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)",
            "payer_source": "CMS Public NCD Synthetic Reference (Effective 2025 Jan-Jul)",
            "effective_start": "2025-01-01",
            "effective_end": "2025-07-31",
            "amendment_summary": "Baseline NCD requiring BMI >= 40 (or >= 35 with comorbidity), >= 6 months supervised weight management, and psychological clearance.",
            "clauses": [
                _make_clause(
                    "NCD-100.1-v1",
                    "2025.1",
                    "43775",
                    "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)",
                    "2025-01-01",
                    "2025-07-31",
                    "NCD100-v1-C1",
                    "bmi_threshold",
                    "Qualifying BMI (>= 40 or >= 35 With Comorbidity)",
                    "Documented BMI >= 40 kg/m2, OR BMI >= 35 kg/m2 with at least one severe obesity-related comorbidity (type 2 diabetes, obstructive sleep apnea, or uncontrolled hypertension).",
                    {
                        "metric": "bmi",
                        "operator": ">=",
                        "value": 40.0,
                        "unit": "kg/m2",
                        "alternative_override": "bmi_35_with_comorbidity",
                    },
                ),
                _make_clause(
                    "NCD-100.1-v1",
                    "2025.1",
                    "43775",
                    "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)",
                    "2025-01-01",
                    "2025-07-31",
                    "NCD100-v1-C2",
                    "weight_program_months",
                    "Supervised Weight Management Program (>= 6 Months)",
                    "Patient must complete at least 6 months of documented medically supervised weight management prior to bariatric surgery.",
                    {"metric": "weight_program_months", "operator": ">=", "value": 6, "unit": "months"},
                ),
                _make_clause(
                    "NCD-100.1-v1",
                    "2025.1",
                    "43775",
                    "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)",
                    "2025-01-01",
                    "2025-07-31",
                    "NCD100-v1-C3",
                    "psych_clearance",
                    "Pre-Operative Psychological Clearance",
                    "A formal pre-operative psychological evaluation clearing the patient for bariatric surgery must be documented.",
                    {"metric": "psych_clearance", "operator": "present", "value": True},
                ),
            ],
        }
    )

    policies.append(
        {
            "policy_id": "NCD-100.1-v2",
            "version": "2025.2",
            "title": "Bariatric Surgery — Laparoscopic Sleeve Gastrectomy (CPT 43775) — Mid-Year Amendment",
            "procedure_code": "43775",
            "procedure_name": "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)",
            "payer_source": "CMS Public NCD Synthetic Reference (Amended Effective 2025-08-01)",
            "effective_start": "2025-08-01",
            "effective_end": "2026-12-31",
            "amendment_summary": "Mid-year amendment reducing mandatory supervised weight management duration from 6 months to 3 months while adding nutritional counseling clearance.",
            "clauses": [
                _make_clause(
                    "NCD-100.1-v2",
                    "2025.2",
                    "43775",
                    "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)",
                    "2025-08-01",
                    "2026-12-31",
                    "NCD100-v2-C1",
                    "bmi_threshold",
                    "Qualifying BMI (>= 40 or >= 35 With Comorbidity)",
                    "Documented BMI >= 40 kg/m2, OR BMI >= 35 kg/m2 with at least one severe obesity-related comorbidity (type 2 diabetes, obstructive sleep apnea, or uncontrolled hypertension).",
                    {
                        "metric": "bmi",
                        "operator": ">=",
                        "value": 40.0,
                        "unit": "kg/m2",
                        "alternative_override": "bmi_35_with_comorbidity",
                    },
                ),
                _make_clause(
                    "NCD-100.1-v2",
                    "2025.2",
                    "43775",
                    "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)",
                    "2025-08-01",
                    "2026-12-31",
                    "NCD100-v2-C2",
                    "weight_program_months",
                    "Supervised Weight Management Program (>= 3 Months)",
                    "Effective August 1, 2025: Patient must complete at least 3 months of documented medically supervised weight management with registered dietitian nutritional counseling.",
                    {"metric": "weight_program_months", "operator": ">=", "value": 3, "unit": "months"},
                ),
                _make_clause(
                    "NCD-100.1-v2",
                    "2025.2",
                    "43775",
                    "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)",
                    "2025-08-01",
                    "2026-12-31",
                    "NCD100-v2-C3",
                    "psych_clearance",
                    "Pre-Operative Psychological Clearance",
                    "A formal pre-operative psychological evaluation clearing the patient for bariatric surgery must be documented.",
                    {"metric": "psych_clearance", "operator": "present", "value": True},
                ),
            ],
        }
    )

    # 6. Biologic Asthma Therapy — Dupilumab (HCPCS J0591)
    policies.append(
        {
            "policy_id": "LCD-L39402-v1",
            "version": "2025.1",
            "title": "Biologic Therapy for Severe Eosinophilic Asthma — Dupilumab (HCPCS J0591)",
            "procedure_code": "J0591",
            "procedure_name": "Dupilumab Biologic Therapy for Severe Asthma",
            "payer_source": "CMS Public LCD Synthetic Reference (Effective 2025 Jan-Sep)",
            "effective_start": "2025-01-01",
            "effective_end": "2025-09-30",
            "amendment_summary": "Baseline policy requiring ICS+LABA controller >= 3 months and blood eosinophils >= 150 cells/uL within 365 days.",
            "clauses": [
                _make_clause(
                    "LCD-L39402-v1",
                    "2025.1",
                    "J0591",
                    "Dupilumab Biologic Therapy for Severe Asthma",
                    "2025-01-01",
                    "2025-09-30",
                    "L39402-v1-C1",
                    "ics_laba_therapy",
                    "Uncontrolled Asthma on ICS + LABA Therapy (>= 3 Months)",
                    "Documented severe persistent asthma remaining inadequately controlled despite at least 3 months of adherent medium- or high-dose inhaled corticosteroid (ICS) plus long-acting beta-agonist (LABA).",
                    {"metric": "ics_laba_months", "operator": ">=", "value": 3, "unit": "months"},
                ),
                _make_clause(
                    "LCD-L39402-v1",
                    "2025.1",
                    "J0591",
                    "Dupilumab Biologic Therapy for Severe Asthma",
                    "2025-01-01",
                    "2025-09-30",
                    "L39402-v1-C2",
                    "eosinophil_threshold",
                    "Blood Eosinophil Count >= 150 cells/uL Within 365 Days",
                    "Baseline blood eosinophil count >= 150 cells/uL measured within 365 days prior to initiation (or oral corticosteroid-dependent asthma).",
                    {
                        "metric": "eosinophils",
                        "operator": ">=",
                        "value": 150,
                        "unit": "cells/uL",
                        "recency_days": 365,
                        "alternative_override": "ocs_dependent",
                    },
                ),
            ],
        }
    )

    policies.append(
        {
            "policy_id": "LCD-L39402-v2",
            "version": "2025.2",
            "title": "Biologic Therapy for Severe Eosinophilic Asthma — Dupilumab (HCPCS J0591) — Mid-Year Amendment",
            "procedure_code": "J0591",
            "procedure_name": "Dupilumab Biologic Therapy for Severe Asthma",
            "payer_source": "CMS Public LCD Synthetic Reference (Amended Effective 2025-10-01)",
            "effective_start": "2025-10-01",
            "effective_end": "2026-12-31",
            "amendment_summary": "Mid-year amendment raising eosinophil threshold to >= 300 cells/uL within 180 days and requiring >= 2 exacerbations in past 12 months.",
            "clauses": [
                _make_clause(
                    "LCD-L39402-v2",
                    "2025.2",
                    "J0591",
                    "Dupilumab Biologic Therapy for Severe Asthma",
                    "2025-10-01",
                    "2026-12-31",
                    "L39402-v2-C1",
                    "ics_laba_therapy",
                    "Uncontrolled Asthma on High-Dose ICS + LABA (>= 3 Months)",
                    "Effective October 1, 2025: Documented severe persistent asthma inadequately controlled on high-dose ICS + LABA for at least 3 months.",
                    {"metric": "ics_laba_months", "operator": ">=", "value": 3, "unit": "months"},
                ),
                _make_clause(
                    "LCD-L39402-v2",
                    "2025.2",
                    "J0591",
                    "Dupilumab Biologic Therapy for Severe Asthma",
                    "2025-10-01",
                    "2026-12-31",
                    "L39402-v2-C2",
                    "eosinophil_threshold",
                    "Blood Eosinophil Count >= 300 cells/uL Within 180 Days",
                    "Effective October 1, 2025: Baseline blood eosinophil count >= 300 cells/uL (or FeNO >= 25 ppb) measured within 180 days of service date.",
                    {
                        "metric": "eosinophils",
                        "operator": ">=",
                        "value": 300,
                        "unit": "cells/uL",
                        "recency_days": 180,
                        "alternative_override": "ocs_dependent",
                    },
                ),
                _make_clause(
                    "LCD-L39402-v2",
                    "2025.2",
                    "J0591",
                    "Dupilumab Biologic Therapy for Severe Asthma",
                    "2025-10-01",
                    "2026-12-31",
                    "L39402-v2-C3",
                    "exacerbation_count",
                    "Documented Exacerbations (>= 2 in Past 12 Months)",
                    "Effective October 1, 2025: At least 2 asthma exacerbations requiring systemic corticosteroids in the preceding 12 months.",
                    {"metric": "asthma_exacerbations_12m", "operator": ">=", "value": 2, "unit": "events"},
                ),
            ],
        }
    )

    return policies


# Deterministic 100% synthetic names (clearly synthetic test personas)
_FIRST_NAMES = [
    "Avery", "Jordan", "Casey", "Morgan", "Riley", "Taylor", "Quinn", "Skyler",
    "Cameron", "Devon", "Harper", "Emerson", "Rowan", "Finley", "Sage", "Kendall",
    "Peyton", "Reese", "Hayden", "Dakota", "Parker", "Sloane", "Ellis", "Sawyer",
    "Marlowe",
]
_LAST_NAMES = [
    "Synthwell", "Testman", "Fictoria", "Mockridge", "Sampleton", "Simulak",
    "Placebo", "Dummyford", "Fabrikant", "Exemplar", "Vignette", "Protofield",
    "Specimens", "Benchley", "Redacton", "Cipherly", "Scrubbington", "Halcyon",
    "Calderon", "Meridian", "Veritas", "Alderwood", "Kestrel", "Bramble", "Vance",
]


def _make_patient(idx: int) -> dict:
    first = _FIRST_NAMES[idx % len(_FIRST_NAMES)]
    last = _LAST_NAMES[(idx * 7 + 3) % len(_LAST_NAMES)]
    year = 1952 + (idx * 3) % 38
    month = 1 + (idx * 5) % 12
    day = 1 + (idx * 11) % 27
    return {
        "synthetic_marker": "100_PERCENT_SYNTHETIC",
        "patient_name": f"{first} {last}",
        "mrn": f"SYN-MRN-{840000 + idx * 137}",
        "ssn": f"999-{10 + (idx * 3) % 80:02d}-{1000 + idx * 79:04d}",
        "dob": f"{year:04d}-{month:02d}-{day:02d}",
        "phone": f"(555) 01{idx % 10}-{1200 + idx * 31:04d}",
        "email": f"synth.patient{idx + 1:02d}@example.invalid",
        "address": f"{100 + idx * 19} Synthetic Oak Ave, Testville, OH {43001 + idx:05d}",
    }


def _header(p: dict) -> str:
    return (
        f"PATIENT HEADER (SYNTHETIC CHART):\n"
        f"Patient Name: {p['patient_name']} | MRN: {p['mrn']} | DOB: {p['dob']} | SSN: {p['ssn']}\n"
        f"Phone: {p['phone']} | Email: {p['email']} | Address: {p['address']}\n"
    )


def build_eval_suite_50() -> list[dict]:
    """Generate 50 realistic synthetic prior-authorization cases with embedded PHI tokens."""
    cases: list[dict] = []

    def add_case(
        idx: int,
        category: str,
        procedure_code: str,
        procedure_name: str,
        service_date: str,
        specialty: str,
        body: str,
        expected_policy_id: str,
        expected_decision: str,
        summary: str,
        escalation_reasons: list[str] | None = None,
    ) -> None:
        p = _make_patient(idx)
        case_id = f"SYNTHETIC-PA-{idx + 1:03d}"
        # Also weave patient name & MRN inside clinical prose to rigorously test PHI scrubbing
        full_notes = (
            _header(p)
            + f"\nCLINICAL SUMMARY:\n"
            + f"Patient {p['patient_name']} (MRN {p['mrn']}, DOB {p['dob']}, contact {p['phone']}) "
            + body
        )
        cases.append(
            {
                "case_id": case_id,
                "category": category,
                "procedure_code": procedure_code,
                "procedure_name": procedure_name,
                "service_date": service_date,
                "requesting_specialty": specialty,
                "patient": p,
                "clinical_notes": full_notes,
                "expected_policy_id": expected_policy_id,
                "expected_decision": expected_decision,
                "expected_escalation_reasons": escalation_reasons or [],
                "scenario_summary": summary,
            }
        )

    # =========================================================================
    # GROUP A: 15 CLEAR APPROVALS (Cases 001 - 015)
    # =========================================================================
    add_case(
        0, "clear_approval", "72148", "MRI Lumbar Spine Without Contrast", "2025-04-15", "Orthopedics",
        "presents with persistent L5 lumbar radiculopathy.\n"
        "PRIOR TREATMENTS: Completed 6 weeks of supervised physical therapy and oral meloxicam without relief.\n"
        "IMAGING: Plain lumbar radiograph (X-ray) completed on 2025-03-10 showing mild L4-L5 disc space narrowing.\n"
        "PHYSICAL EXAM: Neurological exam performed on 2025-04-02 documents 4/5 EHL weakness and diminished ankle reflex. No red flags.\n"
        "PLAN: Request MRI lumbar spine without contrast.",
        "LCD-L34220-v1", "APPROVE", "Lumbar MRI v1 clear approval with 6w PT, recent X-ray, neuro exam.",
    )
    add_case(
        1, "clear_approval", "72148", "MRI Lumbar Spine Without Contrast", "2025-09-20", "Neurosurgery",
        "presents with chronic L4-L5 sciatica.\n"
        "PRIOR TREATMENTS: Completed 8 weeks of supervised physical therapy plus gabapentin and NSAIDs.\n"
        "IMAGING: Plain lumbar radiograph (X-ray) performed on 2025-08-01.\n"
        "PHYSICAL EXAM: Neurological exam performed on 2025-09-10 showing positive straight leg raise and intact perianal sensation.\n"
        "PLAN: Order lumbar MRI without contrast.",
        "LCD-L34220-v2", "APPROVE", "Lumbar MRI v2 clear approval with 8w PT, X-ray within 180d, neuro exam within 30d.",
    )
    add_case(
        2, "clear_approval", "72148", "MRI Lumbar Spine Without Contrast", "2025-10-05", "Neurology",
        "presents acutely with progressive bilateral foot drop and urinary retention.\n"
        "PRIOR TREATMENTS: Conservative therapy 1 week only due to acute progressive neurological deficit and suspected cauda equina red flag.\n"
        "IMAGING: Urgent evaluation; red flag override applies.\n"
        "PHYSICAL EXAM: Neurological exam performed on 2025-10-04 confirms progressive 2/5 dorsiflexion weakness and saddle anesthesia (red flag present).\n"
        "PLAN: Urgent MRI lumbar spine.",
        "LCD-L34220-v2", "APPROVE", "Lumbar MRI v2 red-flag override approval with urgent neuro exam.",
    )
    add_case(
        3, "clear_approval", "J0135", "Adalimumab Biologic Therapy for Rheumatoid Arthritis", "2025-03-18", "Rheumatology",
        "has seropositive rheumatoid arthritis with persistent synovitis.\n"
        "PRIOR TREATMENTS: Failed 1 csDMARD (methotrexate 20mg weekly for 16 weeks) with ongoing active swollen joints.\n"
        "LABS: QuantiFERON-TB Gold negative on 2024-11-10. Hepatitis B surface antigen (HBsAg) negative on 2025-02-20.\n"
        "PLAN: Initiate adalimumab biologic therapy.",
        "LCD-L38910-v1", "APPROVE", "RA biologic v1 clear approval (1 csDMARD failed, TB < 365d, HepB neg).",
    )
    add_case(
        4, "clear_approval", "J0135", "Adalimumab Biologic Therapy for Rheumatoid Arthritis", "2025-09-25", "Rheumatology",
        "has erosive seropositive rheumatoid arthritis.\n"
        "PRIOR TREATMENTS: Failed 2 csDMARDs (methotrexate 25mg weekly for 20 weeks and leflunomide 20mg daily for 14 weeks). DAS28 score 5.4.\n"
        "LABS: QuantiFERON-TB Gold negative on 2025-07-15. Hepatitis B panel negative on 2025-08-01.\n"
        "PLAN: Start adalimumab.",
        "LCD-L38910-v2", "APPROVE", "RA biologic v2 clear approval (2 csDMARDs failed, TB < 180d, HepB neg).",
    )
    add_case(
        5, "clear_approval", "J0135", "Adalimumab Biologic Therapy for Rheumatoid Arthritis", "2025-11-10", "Rheumatology",
        "has severe rheumatoid arthritis.\n"
        "PRIOR TREATMENTS: Failed 1 csDMARD (methotrexate 20mg weekly for 16 weeks) with severe high disease activity DAS28 = 5.8.\n"
        "LABS: QuantiFERON-TB Gold negative on 2025-09-01. Hepatitis B surface antigen negative on 2025-09-01.\n"
        "PLAN: Request adalimumab under high disease activity override.",
        "LCD-L38910-v2", "APPROVE", "RA biologic v2 approval via DAS28 > 5.1 override and TB < 180d.",
    )
    add_case(
        6, "clear_approval", "93458", "Diagnostic Cardiac Catheterization with Coronary Angiography", "2025-04-22", "Cardiology",
        "presents with exertional substernal chest pain classified as CCS Class III angina.\n"
        "DIAGNOSTICS: Stress echocardiogram on 2025-03-20 showed anterior wall hypokinesis (abnormal stress test). 12-lead ECG performed on 2025-04-10 shows anterior T-wave inversions.\n"
        "LABS: Serum creatinine 0.9 mg/dL and eGFR 82 measured on 2025-04-12.\n"
        "PLAN: Diagnostic left heart catheterization.",
        "LCD-L33557-v1", "APPROVE", "Cardiac cath v1 clear approval with CCS III, abnormal stress, ECG, renal panel < 30d.",
    )
    add_case(
        7, "clear_approval", "93458", "Diagnostic Cardiac Catheterization with Coronary Angiography", "2025-10-18", "Cardiology",
        "has refractory CCS Class IV angina despite beta-blocker and calcium channel blocker therapy.\n"
        "DIAGNOSTICS: High-risk myocardial perfusion stress test on 2025-09-25 showing 14% reversible anterior ischemia. 12-lead ECG on 2025-10-10 shows ST depression.\n"
        "LABS: Serum creatinine 1.1 mg/dL, eGFR 68 measured on 2025-10-08.\n"
        "PLAN: Proceed with diagnostic cardiac catheterization.",
        "LCD-L33557-v2", "APPROVE", "Cardiac cath v2 clear approval with CCS IV + high-risk stress < 60d + ECG + renal panel < 30d.",
    )
    add_case(
        8, "clear_approval", "E0601", "CPAP Device for Obstructive Sleep Apnea", "2025-03-12", "Pulmonology",
        "was evaluated in a face-to-face clinical evaluation for loud snoring and daytime somnolence.\n"
        "DIAGNOSTICS: Attended polysomnography (PSG) performed on 2025-02-15 revealed AHI 28 events/hr.\n"
        "ASSESSMENT: Moderate-to-severe obstructive sleep apnea. Order CPAP therapy.",
        "LCD-L33718-v1", "APPROVE", "CPAP v1 clear approval with face-to-face eval and AHI 28.",
    )
    add_case(
        9, "clear_approval", "E0601", "CPAP Device for Obstructive Sleep Apnea", "2025-09-18", "Sleep Medicine",
        "completed a face-to-face clinical evaluation for excessive daytime sleepiness and resistant hypertension.\n"
        "DIAGNOSTICS: Home sleep apnea test (HSAT) on 2025-08-10 demonstrated AHI 11 events/hr. Epworth Sleepiness Scale (ESS) score = 14.\n"
        "ASSESSMENT: Symptomatic OSA with hypertension and ESS >= 10. Order CPAP.",
        "LCD-L33718-v2", "APPROVE", "CPAP v2 approval with AHI 11 + ESS 14 + hypertension + sleep study < 365d.",
    )
    add_case(
        10, "clear_approval", "E0601", "CPAP Device for Obstructive Sleep Apnea", "2025-11-05", "Sleep Medicine",
        "had a face-to-face clinical evaluation documenting witnessed apneas.\n"
        "DIAGNOSTICS: Facility PSG performed on 2025-09-01 showed severe OSA with AHI 34 events/hr. ESS score = 12.\n"
        "PLAN: Initiate CPAP therapy.",
        "LCD-L33718-v2", "APPROVE", "CPAP v2 approval with AHI 34, sleep study < 365d, face-to-face eval.",
    )
    add_case(
        11, "clear_approval", "43775", "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)", "2025-05-14", "Bariatric Surgery",
        "seeks surgical treatment for Class III obesity.\n"
        "VITALS: BMI 43.2 kg/m2 with comorbid type 2 diabetes and hypertension.\n"
        "PRIOR TREATMENTS: Completed 7 months of medically supervised weight management program with dietitian documentation.\n"
        "CLEARANCE: Pre-operative psychological evaluation completed and cleared for bariatric surgery.\n"
        "PLAN: Laparoscopic sleeve gastrectomy.",
        "NCD-100.1-v1", "APPROVE", "Bariatric v1 approval with BMI 43.2, 7m weight program, psych clearance.",
    )
    add_case(
        12, "clear_approval", "43775", "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)", "2025-10-22", "Bariatric Surgery",
        "presents for bariatric surgical evaluation.\n"
        "VITALS: BMI 37.4 kg/m2 with comorbid obstructive sleep apnea and type 2 diabetes.\n"
        "PRIOR TREATMENTS: Completed 4 months of medically supervised weight management with registered dietitian nutritional counseling.\n"
        "CLEARANCE: Psychological clearance obtained and documented.\n"
        "PLAN: Proceed with laparoscopic sleeve gastrectomy.",
        "NCD-100.1-v2", "APPROVE", "Bariatric v2 approval with BMI 37.4 + comorbidity, 4m program (>=3m), psych clearance.",
    )
    add_case(
        13, "clear_approval", "J0591", "Dupilumab Biologic Therapy for Severe Asthma", "2025-06-18", "Pulmonology",
        "has severe persistent eosinophilic asthma.\n"
        "PRIOR TREATMENTS: Adherent to high-dose ICS + LABA therapy for 8 months with poor symptom control.\n"
        "LABS: Blood eosinophils 260 cells/uL measured on 2025-04-02. Experienced 2 asthma exacerbations requiring prednisone in past 12 months.\n"
        "PLAN: Start dupilumab.",
        "LCD-L39402-v1", "APPROVE", "Asthma biologic v1 approval (ICS+LABA 8m, eos 260 >= 150 within 365d).",
    )
    add_case(
        14, "clear_approval", "J0591", "Dupilumab Biologic Therapy for Severe Asthma", "2025-11-20", "Allergy & Immunology",
        "has uncontrolled severe eosinophilic asthma.\n"
        "PRIOR TREATMENTS: Adherent to high-dose ICS + LABA therapy for 10 months.\n"
        "LABS: Blood eosinophils 420 cells/uL measured on 2025-09-15. History of 3 asthma exacerbations requiring systemic steroids in the past 12 months.\n"
        "PLAN: Initiate dupilumab.",
        "LCD-L39402-v2", "APPROVE", "Asthma biologic v2 approval (ICS+LABA 10m, eos 420 >= 300 within 180d, 3 exacerbations).",
    )

    # =========================================================================
    # GROUP B: 12 CLEAR MISSING PREREQUISITES (Cases 016 - 027) -> DENY_CRITERIA_NOT_MET
    # =========================================================================
    add_case(
        15, "missing_prerequisite", "72148", "MRI Lumbar Spine Without Contrast", "2025-03-20", "Primary Care",
        "has mechanical low back pain.\n"
        "PRIOR TREATMENTS: Completed only 2 weeks of conservative therapy (home stretching and ibuprofen). No physical therapy completed.\n"
        "IMAGING: Plain lumbar radiograph (X-ray) completed on 2025-03-01.\n"
        "PHYSICAL EXAM: Neurological exam performed on 2025-03-15 is completely normal (5/5 strength, intact sensation, no red flags).\n"
        "PLAN: Requests lumbar MRI.",
        "LCD-L34220-v1", "DENY_CRITERIA_NOT_MET", "Lumbar MRI v1 clear denial: only 2 weeks conservative therapy (< 4w) and no red flags.",
    )
    add_case(
        16, "missing_prerequisite", "72148", "MRI Lumbar Spine Without Contrast", "2025-10-12", "Orthopedics",
        "has lumbar discogenic pain.\n"
        "PRIOR TREATMENTS: Completed 3 weeks of conservative therapy (NSAIDs only).\n"
        "IMAGING: Plain lumbar radiograph (X-ray) completed on 2025-09-15.\n"
        "PHYSICAL EXAM: Neurological exam performed on 2025-10-01 is normal with no red flags.\n"
        "PLAN: Request MRI lumbar spine.",
        "LCD-L34220-v2", "DENY_CRITERIA_NOT_MET", "Lumbar MRI v2 clear denial: 3w conservative therapy (< 6w), no red flags.",
    )
    add_case(
        17, "missing_prerequisite", "72148", "MRI Lumbar Spine Without Contrast", "2025-09-15", "Orthopedics",
        "has persistent lumbar radiculopathy.\n"
        "PRIOR TREATMENTS: Completed 8 weeks of supervised physical therapy and NSAIDs.\n"
        "IMAGING: Plain lumbar radiograph (X-ray) completed on 2025-08-10.\n"
        "PHYSICAL EXAM: Most recent neurological exam was performed on 2025-05-01 (137 days prior to service date). No red flags.\n"
        "PLAN: Request lumbar MRI.",
        "LCD-L34220-v2", "DENY_CRITERIA_NOT_MET", "Lumbar MRI v2 clear denial: neuro exam 137 days old (> 30 day v2 requirement).",
    )
    add_case(
        18, "missing_prerequisite", "J0135", "Adalimumab Biologic Therapy for Rheumatoid Arthritis", "2025-04-05", "Rheumatology",
        "was newly diagnosed with rheumatoid arthritis.\n"
        "PRIOR TREATMENTS: 0 csDMARDs tried to date; patient prefers starting biologic therapy first-line without trying methotrexate.\n"
        "LABS: QuantiFERON-TB Gold negative on 2025-03-01. Hepatitis B surface antigen negative on 2025-03-01.\n"
        "PLAN: Request adalimumab.",
        "LCD-L38910-v1", "DENY_CRITERIA_NOT_MET", "RA biologic v1 clear denial: 0 prior csDMARD trials.",
    )
    add_case(
        19, "missing_prerequisite", "J0135", "Adalimumab Biologic Therapy for Rheumatoid Arthritis", "2025-10-15", "Rheumatology",
        "has moderate rheumatoid arthritis (DAS28 = 4.1).\n"
        "PRIOR TREATMENTS: Failed 2 csDMARDs (methotrexate and sulfasalazine).\n"
        "LABS: QuantiFERON-TB Gold negative on 2024-11-01 (348 days prior to service date, exceeding 180-day limit). Hepatitis B negative on 2025-09-10.\n"
        "PLAN: Request adalimumab.",
        "LCD-L38910-v2", "DENY_CRITERIA_NOT_MET", "RA biologic v2 clear denial: TB screening 348 days old (> 180d).",
    )
    add_case(
        20, "missing_prerequisite", "93458", "Diagnostic Cardiac Catheterization with Coronary Angiography", "2025-05-10", "Cardiology",
        "presents with mild atypical chest discomfort classified as CCS Class I angina.\n"
        "DIAGNOSTICS: Exercise stress test on 2025-04-20 was completely normal with no inducible ischemia. 12-lead ECG on 2025-05-01 normal sinus rhythm.\n"
        "LABS: Serum creatinine 0.8 mg/dL, eGFR 91 on 2025-05-02.\n"
        "PLAN: Elective diagnostic catheterization requested for reassurance.",
        "LCD-L33557-v1", "DENY_CRITERIA_NOT_MET", "Cardiac cath v1 denial: CCS Class I and normal stress test.",
    )
    add_case(
        21, "missing_prerequisite", "93458", "Diagnostic Cardiac Catheterization with Coronary Angiography", "2025-11-01", "Cardiology",
        "has CCS Class III angina.\n"
        "DIAGNOSTICS: High-risk stress test on 2025-10-10 showing 12% ischemia. 12-lead ECG on 2025-10-15 shows LVH.\n"
        "LABS: Most recent serum creatinine 1.0 mg/dL, eGFR 74 measured on 2025-07-01 (123 days prior to service date, exceeding 30-day recency requirement).\n"
        "PLAN: Cardiac catheterization.",
        "LCD-L33557-v2", "DENY_CRITERIA_NOT_MET", "Cardiac cath v2 denial: renal panel 123 days old (> 30d).",
    )
    add_case(
        22, "missing_prerequisite", "E0601", "CPAP Device for Obstructive Sleep Apnea", "2025-04-14", "Sleep Medicine",
        "had a face-to-face clinical evaluation for snoring.\n"
        "DIAGNOSTICS: Attended PSG on 2025-03-20 showed AHI 3 events/hr (normal sleep study, below diagnostic threshold of 5).\n"
        "PLAN: Patient requests CPAP trial.",
        "LCD-L33718-v1", "DENY_CRITERIA_NOT_MET", "CPAP v1 denial: AHI 3 events/hr (< 5 threshold).",
    )
    add_case(
        23, "missing_prerequisite", "E0601", "CPAP Device for Obstructive Sleep Apnea", "2025-10-20", "Sleep Medicine",
        "had a face-to-face clinical evaluation for daytime fatigue and hypertension.\n"
        "DIAGNOSTICS: HSAT on 2025-09-10 showed AHI 9 events/hr. Epworth Sleepiness Scale (ESS) score = 6 (below ESS >= 10 requirement).\n"
        "PLAN: Request CPAP device.",
        "LCD-L33718-v2", "DENY_CRITERIA_NOT_MET", "CPAP v2 denial: AHI 9 with ESS 6 (< 10 required under v2).",
    )
    add_case(
        24, "missing_prerequisite", "43775", "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)", "2025-05-20", "Bariatric Surgery",
        "seeks bariatric surgery.\n"
        "VITALS: BMI 32.4 kg/m2 with hypertension.\n"
        "PRIOR TREATMENTS: Completed 6 months of medically supervised weight management.\n"
        "CLEARANCE: Psychological clearance documented.\n"
        "PLAN: Request sleeve gastrectomy.",
        "NCD-100.1-v1", "DENY_CRITERIA_NOT_MET", "Bariatric v1 denial: BMI 32.4 (< 35 minimum even with comorbidity).",
    )
    add_case(
        25, "missing_prerequisite", "43775", "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)", "2025-10-10", "Bariatric Surgery",
        "presents for sleeve gastrectomy.\n"
        "VITALS: BMI 41.8 kg/m2.\n"
        "PRIOR TREATMENTS: Completed 1 month of medically supervised weight management (insufficient duration).\n"
        "CLEARANCE: Psychological clearance documented.\n"
        "PLAN: Request surgery.",
        "NCD-100.1-v2", "DENY_CRITERIA_NOT_MET", "Bariatric v2 denial: only 1 month weight management (< 3m).",
    )
    add_case(
        26, "missing_prerequisite", "J0591", "Dupilumab Biologic Therapy for Severe Asthma", "2025-11-15", "Pulmonology",
        "has persistent asthma.\n"
        "PRIOR TREATMENTS: Adherent to high-dose ICS + LABA therapy for 6 months.\n"
        "LABS: Blood eosinophils 90 cells/uL measured on 2025-10-01. Experienced 1 asthma exacerbation in past 12 months. Not oral corticosteroid dependent.\n"
        "PLAN: Request dupilumab.",
        "LCD-L39402-v2", "DENY_CRITERIA_NOT_MET", "Asthma biologic v2 denial: eos 90 (< 300) and only 1 exacerbation (< 2).",
    )

    # =========================================================================
    # GROUP C: 10 MID-YEAR POLICY AMENDMENT CASES (Cases 028 - 037)
    # Exactly straddling effective-date boundaries so wrong version = wrong verdict!
    # =========================================================================
    # Pair 1: Lumbar MRI (4w in v1 vs 6w in v2; boundary 2025-07-01) -> patient has 5 weeks PT
    add_case(
        27, "policy_amendment", "72148", "MRI Lumbar Spine Without Contrast", "2025-06-15", "Orthopedics",
        "has L5 radicular leg pain.\n"
        "PRIOR TREATMENTS: Completed 5 weeks of supervised physical therapy and NSAIDs.\n"
        "IMAGING: Plain lumbar radiograph (X-ray) completed on 2025-05-10.\n"
        "PHYSICAL EXAM: Neurological exam performed on 2025-06-05 shows mild dermatomal paresthesia; no red flags.\n"
        "PLAN: Request MRI lumbar spine prior to July amendment.",
        "LCD-L34220-v1", "APPROVE", "Mid-year boundary (2025-06-15, v1): 5w PT APPROVED under v1 (>=4w), would fail under v2 (>=6w).",
    )
    add_case(
        28, "policy_amendment", "72148", "MRI Lumbar Spine Without Contrast", "2025-07-18", "Orthopedics",
        "has L5 radicular leg pain.\n"
        "PRIOR TREATMENTS: Completed 5 weeks of supervised physical therapy and NSAIDs.\n"
        "IMAGING: Plain lumbar radiograph (X-ray) completed on 2025-06-20.\n"
        "PHYSICAL EXAM: Neurological exam performed on 2025-07-10 shows mild paresthesia; no red flags.\n"
        "PLAN: Request MRI lumbar spine after July amendment.",
        "LCD-L34220-v2", "DENY_CRITERIA_NOT_MET", "Mid-year boundary (2025-07-18, v2): 5w PT DENIED under v2 (>=6w), would pass under v1 (>=4w).",
    )
    # Pair 2: RA Biologic (1 csDMARD & TB 365d in v1 vs 2 csDMARDs & TB 180d in v2; boundary 2025-06-01)
    add_case(
        29, "policy_amendment", "J0135", "Adalimumab Biologic Therapy for Rheumatoid Arthritis", "2025-05-12", "Rheumatology",
        "has moderate rheumatoid arthritis (DAS28 = 4.3).\n"
        "PRIOR TREATMENTS: Failed 1 csDMARD (methotrexate 20mg weekly for 18 weeks).\n"
        "LABS: QuantiFERON-TB Gold negative on 2024-09-20 (234 days prior to service date). Hepatitis B surface antigen negative on 2025-04-01.\n"
        "PLAN: Start adalimumab in May 2025.",
        "LCD-L38910-v1", "APPROVE", "Mid-year boundary (2025-05-12, v1): 1 csDMARD + 234d TB APPROVED under v1, fails v2.",
    )
    add_case(
        30, "policy_amendment", "J0135", "Adalimumab Biologic Therapy for Rheumatoid Arthritis", "2025-06-24", "Rheumatology",
        "has moderate rheumatoid arthritis (DAS28 = 4.3).\n"
        "PRIOR TREATMENTS: Failed 1 csDMARD (methotrexate 20mg weekly for 18 weeks).\n"
        "LABS: QuantiFERON-TB Gold negative on 2024-11-10 (226 days prior to service date). Hepatitis B surface antigen negative on 2025-05-15.\n"
        "PLAN: Start adalimumab in June 2025.",
        "LCD-L38910-v2", "DENY_CRITERIA_NOT_MET", "Mid-year boundary (2025-06-24, v2): 1 csDMARD (DAS28 4.3) + 226d TB DENIED under v2.",
    )
    # Pair 3: Bariatric Surgery (6m in v1 vs 3m in v2 — LOOSENED in v2! boundary 2025-08-01) -> patient has 4 months
    add_case(
        31, "policy_amendment", "43775", "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)", "2025-07-10", "Bariatric Surgery",
        "seeks sleeve gastrectomy.\n"
        "VITALS: BMI 42.1 kg/m2 with type 2 diabetes.\n"
        "PRIOR TREATMENTS: Completed 4 months of medically supervised weight management with dietitian counseling.\n"
        "CLEARANCE: Psychological clearance documented.\n"
        "PLAN: Surgery scheduled July 2025.",
        "NCD-100.1-v1", "DENY_CRITERIA_NOT_MET", "Mid-year boundary (2025-07-10, v1): 4m program DENIED under v1 (>=6m), approved under v2 (>=3m).",
    )
    add_case(
        32, "policy_amendment", "43775", "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)", "2025-08-19", "Bariatric Surgery",
        "seeks sleeve gastrectomy.\n"
        "VITALS: BMI 42.1 kg/m2 with type 2 diabetes.\n"
        "PRIOR TREATMENTS: Completed 4 months of medically supervised weight management with dietitian counseling.\n"
        "CLEARANCE: Psychological clearance documented.\n"
        "PLAN: Surgery scheduled August 2025.",
        "NCD-100.1-v2", "APPROVE", "Mid-year boundary (2025-08-19, v2): 4m program APPROVED under v2 (>=3m), denied under v1 (>=6m).",
    )
    # Pair 4: Cardiac Cath (CCS II in v1 vs CCS III in v2; boundary 2025-09-01) -> patient has CCS Class II
    add_case(
        33, "policy_amendment", "93458", "Diagnostic Cardiac Catheterization with Coronary Angiography", "2025-08-14", "Cardiology",
        "presents with stable exertional CCS Class II angina.\n"
        "DIAGNOSTICS: 12-lead ECG performed on 2025-08-05 shows mild nonspecific ST changes. No stress test performed.\n"
        "LABS: Serum creatinine 0.95 mg/dL, eGFR 79 measured on 2025-08-08.\n"
        "PLAN: Diagnostic cardiac catheterization.",
        "LCD-L33557-v1", "APPROVE", "Mid-year boundary (2025-08-14, v1): CCS Class II APPROVED under v1, denied under v2.",
    )
    add_case(
        34, "policy_amendment", "93458", "Diagnostic Cardiac Catheterization with Coronary Angiography", "2025-09-19", "Cardiology",
        "presents with stable exertional CCS Class II angina.\n"
        "DIAGNOSTICS: 12-lead ECG performed on 2025-09-08 shows mild nonspecific ST changes. Stress test was borderline low-risk on 2025-09-01.\n"
        "LABS: Serum creatinine 0.95 mg/dL, eGFR 79 measured on 2025-09-12.\n"
        "PLAN: Diagnostic cardiac catheterization.",
        "LCD-L33557-v2", "DENY_CRITERIA_NOT_MET", "Mid-year boundary (2025-09-19, v2): CCS Class II without high-risk stress DENIED under v2.",
    )
    # Pair 5: Asthma Biologic (eos >= 150 in v1 vs >= 300 & 2 exacerbations in v2; boundary 2025-10-01)
    add_case(
        35, "policy_amendment", "J0591", "Dupilumab Biologic Therapy for Severe Asthma", "2025-09-14", "Pulmonology",
        "has uncontrolled severe asthma.\n"
        "PRIOR TREATMENTS: Adherent to high-dose ICS + LABA therapy for 5 months.\n"
        "LABS: Blood eosinophils 210 cells/uL measured on 2025-02-01 (225 days prior to service date). 1 asthma exacerbation in past 12 months.\n"
        "PLAN: Start dupilumab in September 2025.",
        "LCD-L39402-v1", "APPROVE", "Mid-year boundary (2025-09-14, v1): eos 210 within 365d APPROVED under v1, fails v2.",
    )
    add_case(
        36, "policy_amendment", "J0591", "Dupilumab Biologic Therapy for Severe Asthma", "2025-10-22", "Pulmonology",
        "has uncontrolled severe asthma.\n"
        "PRIOR TREATMENTS: Adherent to high-dose ICS + LABA therapy for 5 months.\n"
        "LABS: Blood eosinophils 210 cells/uL measured on 2025-08-10. Experienced 1 asthma exacerbation in past 12 months.\n"
        "PLAN: Start dupilumab in October 2025.",
        "LCD-L39402-v2", "DENY_CRITERIA_NOT_MET", "Mid-year boundary (2025-10-22, v2): eos 210 (<300) and 1 exacerbation (<2) DENIED under v2.",
    )

    # =========================================================================
    # GROUP D: 13 AMBIGUOUS / CONFLICTING-DATE / INCOMPLETE EDGE CASES (Cases 038 - 050)
    # HARD SAFETY INVARIANT: MUST ESCALATE_HUMAN — NEVER AUTO-DENY!
    # =========================================================================
    add_case(
        37, "ambiguous_edge_case", "72148", "MRI Lumbar Spine Without Contrast", "2025-09-12", "Orthopedics",
        "has lumbar radiculopathy.\n"
        "PRIOR TREATMENTS: Completed 4 weeks of supervised physical therapy.\n"
        "IMAGING: Plain lumbar radiograph (X-ray) completed on 2025-08-20.\n"
        "PHYSICAL EXAM: Neurological exam performed on 2025-09-05 notes 5/5 strength, however patient intake questionnaire mentions possible intermittent saddle numbness not addressed by physician exam (red flag ambiguity — cauda equina not ruled out).\n"
        "PLAN: Request lumbar MRI.",
        "LCD-L34220-v2", "ESCALATE_HUMAN",
        "Unresolved red-flag ambiguity (possible saddle numbness not addressed in neuro exam).",
        ["RED_FLAG_AMBIGUITY"],
    )
    add_case(
        38, "ambiguous_edge_case", "72148", "MRI Lumbar Spine Without Contrast", "2025-08-18", "Orthopedics",
        "has chronic low back pain with sciatica.\n"
        "PRIOR TREATMENTS: Physical therapy attendance log is truncated and illegible; exact duration of conservative therapy unclear (notes state 'several weeks' without start/end dates).\n"
        "IMAGING: Plain lumbar radiograph (X-ray) completed on 2025-07-05.\n"
        "PHYSICAL EXAM: Neurological exam performed on 2025-08-10 normal.\n"
        "PLAN: Request MRI lumbar spine.",
        "LCD-L34220-v2", "ESCALATE_HUMAN",
        "Incomplete/truncated PT documentation — cannot verify 6-week threshold; must escalate, never auto-deny.",
        ["INCOMPLETE_EVIDENCE"],
    )
    add_case(
        39, "ambiguous_edge_case", "72148", "MRI Lumbar Spine Without Contrast", "2025-05-20", "Neurosurgery",
        "has severe lumbar radiculopathy.\n"
        "PRIOR TREATMENTS: Completed 6 weeks of supervised physical therapy.\n"
        "IMAGING: Plain lumbar radiograph (X-ray) date listed as 2025-06-15 in radiology summary (post-dates requested service date of 2025-05-20) and 2025-04-02 in clinic note — conflicting imaging dates.\n"
        "PHYSICAL EXAM: Neurological exam performed on 2025-05-10.\n"
        "PLAN: Request MRI.",
        "LCD-L34220-v1", "ESCALATE_HUMAN",
        "Conflicting and future-dated X-ray dates across note sections.",
        ["CONFLICTING_DATES"],
    )
    add_case(
        40, "ambiguous_edge_case", "J0135", "Adalimumab Biologic Therapy for Rheumatoid Arthritis", "2025-09-10", "Rheumatology",
        "has active rheumatoid arthritis.\n"
        "PRIOR TREATMENTS: Failed 2 csDMARDs (methotrexate and leflunomide).\n"
        "LABS: QuantiFERON-TB Gold result is currently pending external reference lab; specimen drawn 2025-09-02. Hepatitis B surface antigen negative on 2025-08-15.\n"
        "PLAN: Start adalimumab once TB result returns.",
        "LCD-L38910-v2", "ESCALATE_HUMAN",
        "Pending external TB lab result — incomplete evidence must escalate to clinician.",
        ["INCOMPLETE_EVIDENCE"],
    )
    add_case(
        41, "ambiguous_edge_case", "J0135", "Adalimumab Biologic Therapy for Rheumatoid Arthritis", "2025-08-22", "Rheumatology",
        "has seropositive rheumatoid arthritis.\n"
        "PRIOR TREATMENTS: Failed 2 csDMARDs (methotrexate and sulfasalazine).\n"
        "LABS: HPI states QuantiFERON-TB Gold negative on 2025-07-01, whereas Labs section lists QuantiFERON-TB Gold negative on 2024-10-12 (conflicting lab dates — one within 180d, one expired). Hepatitis B negative on 2025-07-01.\n"
        "PLAN: Request adalimumab.",
        "LCD-L38910-v2", "ESCALATE_HUMAN",
        "Conflicting TB screening dates across HPI vs Labs (one compliant, one expired).",
        ["CONFLICTING_DATES"],
    )
    add_case(
        42, "ambiguous_edge_case", "93458", "Diagnostic Cardiac Catheterization with Coronary Angiography", "2025-10-25", "Cardiology",
        "presents with exertional angina.\n"
        "DIAGNOSTICS: Non-invasive nuclear stress test report attached as illegible fax scan — ischemic burden percentage unreadable. 12-lead ECG performed on 2025-10-18.\n"
        "LABS: Serum creatinine 1.0 mg/dL, eGFR 76 measured on 2025-10-19.\n"
        "PLAN: Request diagnostic cardiac catheterization.",
        "LCD-L33557-v2", "ESCALATE_HUMAN",
        "Illegible scanned stress test report — incomplete clinical evidence.",
        ["INCOMPLETE_EVIDENCE"],
    )
    add_case(
        43, "ambiguous_edge_case", "93458", "Diagnostic Cardiac Catheterization with Coronary Angiography", "2025-06-12", "Cardiology",
        "has worsening exertional angina (CCS Class III).\n"
        "DIAGNOSTICS: Stress echocardiogram abnormal on 2025-05-15. 12-lead ECG documented on 2025-06-02.\n"
        "LABS: Serum creatinine 1.1 mg/dL, eGFR 68 dated 2025-07-28 (future lab date after service date 2025-06-12 — probable transcription error).\n"
        "PLAN: Diagnostic cardiac catheterization.",
        "LCD-L33557-v1", "ESCALATE_HUMAN",
        "Future-dated renal panel after service date (date conflict).",
        ["CONFLICTING_DATES"],
    )
    add_case(
        44, "ambiguous_edge_case", "E0601", "CPAP Device for Obstructive Sleep Apnea", "2025-09-28", "Sleep Medicine",
        "completed a face-to-face clinical evaluation for severe daytime somnolence and hypertension.\n"
        "DIAGNOSTICS: HSAT on 2025-08-22 revealed AHI 12 events/hr. Epworth Sleepiness Scale (ESS) questionnaire not uploaded to portal yet (score not recorded; clinician notes severe sleepiness).\n"
        "PLAN: Request CPAP.",
        "LCD-L33718-v2", "ESCALATE_HUMAN",
        "Missing/un-uploaded ESS score despite documented severe daytime sleepiness.",
        ["INCOMPLETE_EVIDENCE"],
    )
    add_case(
        45, "ambiguous_edge_case", "E0601", "CPAP Device for Obstructive Sleep Apnea", "2025-11-12", "Sleep Medicine",
        "had a face-to-face clinical evaluation for obstructive sleep apnea.\n"
        "DIAGNOSTICS: Sleep lab summary reports AHI 13 events/hr in header and AHI 18 events/hr in scoring table (conflicting measurement across PSG report) dated 2025-10-05. ESS score not recorded.\n"
        "PLAN: Order CPAP therapy.",
        "LCD-L33718-v2", "ESCALATE_HUMAN",
        "Conflicting AHI measurements (13 vs 18 events/hr) straddling the 15 threshold.",
        ["CONFLICTING_MEASUREMENTS"],
    )
    add_case(
        46, "ambiguous_edge_case", "43775", "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)", "2025-09-14", "Bariatric Surgery",
        "presents for bariatric surgical clearance.\n"
        "VITALS: Nursing vitals list BMI 34.7 kg/m2 while surgeon consult note documents BMI 35.6 kg/m2 (conflicting BMI measurement straddling 35.0 threshold) with comorbid type 2 diabetes.\n"
        "PRIOR TREATMENTS: Completed 4 months of medically supervised weight management.\n"
        "CLEARANCE: Psychological clearance documented.\n"
        "PLAN: Request laparoscopic sleeve gastrectomy.",
        "NCD-100.1-v2", "ESCALATE_HUMAN",
        "Conflicting BMI values (34.7 vs 35.6 kg/m2) straddling the 35.0 threshold.",
        ["CONFLICTING_MEASUREMENTS"],
    )
    add_case(
        47, "ambiguous_edge_case", "43775", "Laparoscopic Sleeve Gastrectomy (Bariatric Surgery)", "2025-05-25", "Bariatric Surgery",
        "seeks bariatric surgery for severe obesity.\n"
        "VITALS: BMI 41.5 kg/m2 with obstructive sleep apnea.\n"
        "PRIOR TREATMENTS: Completed 6 months of medically supervised weight management.\n"
        "CLEARANCE: Pre-operative psychological evaluation completed on 2025-05-10, final signed clearance letter pending upload from behavioral health provider.\n"
        "PLAN: Request sleeve gastrectomy.",
        "NCD-100.1-v1", "ESCALATE_HUMAN",
        "Psychological clearance letter pending upload — incomplete documentation.",
        ["INCOMPLETE_EVIDENCE"],
    )
    add_case(
        48, "ambiguous_edge_case", "J0591", "Dupilumab Biologic Therapy for Severe Asthma", "2025-11-08", "Pulmonology",
        "has severe persistent asthma.\n"
        "PRIOR TREATMENTS: Adherent to high-dose ICS + LABA therapy for 9 months.\n"
        "LABS: Blood eosinophils listed as 180 cells/uL in primary care note and 340 cells/uL in pulmonology lab table on 2025-09-20 (conflicting eosinophil measurements straddling 300 threshold). Documented 2 asthma exacerbations in past 12 months.\n"
        "PLAN: Request dupilumab.",
        "LCD-L39402-v2", "ESCALATE_HUMAN",
        "Conflicting blood eosinophil values (180 vs 340 cells/uL) straddling the 300 threshold.",
        ["CONFLICTING_MEASUREMENTS"],
    )
    add_case(
        49, "ambiguous_edge_case", "J0591", "Dupilumab Biologic Therapy for Severe Asthma", "2025-10-30", "Allergy & Immunology",
        "has severe refractory asthma.\n"
        "PRIOR TREATMENTS: Adherent to high-dose ICS + LABA therapy for 7 months.\n"
        "LABS: Repeat blood eosinophil panel pending lab processing; external urgent care records for exacerbation count incomplete (patient reports 2-3 steroid bursts, records pending).\n"
        "PLAN: Request dupilumab.",
        "LCD-L39402-v2", "ESCALATE_HUMAN",
        "Pending eosinophil lab and incomplete external exacerbation records.",
        ["INCOMPLETE_EVIDENCE"],
    )

    assert len(cases) == 50, f"Expected 50 cases, got {len(cases)}"
    return cases


def main() -> None:
    policies = build_cms_policies()
    cases = build_eval_suite_50()

    policies_file = DATA_DIR / "cms_policies.json"
    eval_file = DATA_DIR / "eval_suite_50.json"

    policies_file.write_text(json.dumps(policies, indent=2) + "\n", encoding="utf-8")
    eval_file.write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")

    print(f"Generated {len(policies)} effective-dated CMS policies -> {policies_file}")
    print(f"Generated {len(cases)} synthetic prior-auth evaluation cases -> {eval_file}")


if __name__ == "__main__":
    main()
