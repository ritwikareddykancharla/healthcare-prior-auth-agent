export type DecisionType =
  | "APPROVE"
  | "DENY_CRITERIA_NOT_MET"
  | "ESCALATE_HUMAN";

export type CriterionStatus =
  | "MET"
  | "NOT_MET"
  | "INSUFFICIENT_EVIDENCE"
  | "CONFLICTING_EVIDENCE";

export type HitlStatus =
  | "PENDING_REVIEW"
  | "CLINICIAN_APPROVED"
  | "CLINICIAN_REQUESTED_INFO"
  | "CLINICIAN_DENIED";

export interface CaseSummary {
  case_id: string;
  category: string;
  procedure_code: string;
  procedure_name: string;
  service_date: string;
  requesting_specialty: string;
  scenario_summary: string;
  expected_policy_id: string;
  expected_decision: DecisionType;
  redacted_notes_preview: string;
}

export interface EvidenceSnippet {
  snippet_id: string;
  section: string;
  text: string;
  span_start: number;
  span_end: number;
}

export interface CriterionAssessment {
  clause_id: string;
  policy_id: string;
  clause_checksum: string;
  criterion_key: string;
  title: string;
  status: CriterionStatus;
  rationale: string;
  evidence_spans: EvidenceSnippet[];
  extracted_value: unknown;
  observed_date: string | null;
  conflict_detected: boolean;
}

export interface CriticFinding {
  severity: "INFO" | "WARNING" | "CRITICAL";
  code: string;
  message: string;
  clause_id: string | null;
}

export interface TraceSpan {
  span_id: string;
  trace_id: string;
  parent_span_id: string | null;
  name: string;
  node: string;
  start_time_ms: number;
  duration_ms: number;
  status: "OK" | "WARNING" | "ERROR";
  attributes: Record<string, unknown>;
  tokens_in: number;
  tokens_out: number;
  estimated_cost_usd: number;
}

export interface CaseTrace {
  trace_id: string;
  case_id: string;
  created_at: string;
  total_latency_ms: number;
  total_tokens_in: number;
  total_tokens_out: number;
  total_cost_usd: number;
  phi_leak_count: number;
  spans: TraceSpan[];
  langfuse_exported: boolean;
}

export interface AdjudicationResult {
  case_id: string;
  trace_id: string;
  procedure_code: string;
  procedure_name: string;
  service_date: string;
  final_decision: DecisionType;
  active_policy_id: string;
  active_policy_version: string;
  escalated_to_hitl: boolean;
  hitl_packet_id: string | null;
  redaction_audit: {
    redactions_applied: Record<string, number>;
    total_redactions: number;
    leaks_detected: string[];
    passed_zero_leak_check: boolean;
  };
  proposer_draft: {
    policy_id: string;
    policy_version: string;
    service_date: string;
    proposed_decision: DecisionType;
    confidence: number;
    criteria_assessments: CriterionAssessment[];
    cited_clause_ids: string[];
    summary: string;
    provider_used: string;
  };
  critic_audit: {
    audit_status: "PASS" | "REVISE" | "ESCALATE";
    calibrated_confidence: number;
    policy_version_valid: boolean;
    unsupported_citations: string[];
    missing_required_clauses: string[];
    date_conflicts: string[];
    incomplete_evidence_flags: string[];
    ambiguity_flags: string[];
    findings: CriticFinding[];
    recommended_decision: DecisionType;
  };
  trace: CaseTrace;
}

export interface PolicyClause {
  policy_id: string;
  version: string;
  procedure_code: string;
  procedure_name: string;
  effective_start: string;
  effective_end: string;
  clause_id: string;
  criterion_key: string;
  title: string;
  text: string;
  required: boolean;
  sha256_checksum: string;
}

export interface ClinicianReviewPacket {
  packet_id: string;
  case_id: string;
  trace_id: string;
  created_at: string;
  procedure_code: string;
  procedure_name: string;
  service_date: string;
  active_policy_id: string;
  active_policy_version: string;
  redacted_clinical_notes: string;
  escalation_reasons: string[];
  proposer_summary: string;
  critic_findings: CriticFinding[];
  criteria_assessments: CriterionAssessment[];
  cited_clauses: PolicyClause[];
  status: HitlStatus;
  clinician_reviewer: string | null;
  clinician_notes: string | null;
  resolved_at: string | null;
}

export interface EvalSystemMetrics {
  system_name: string;
  total_cases: number;
  overall_decision_accuracy: number;
  policy_version_accuracy: number;
  amendment_case_accuracy: number;
  ambiguous_case_escalation_rate: number;
  false_auto_denial_rate_ambiguous: number;
  false_auto_denial_count_ambiguous: number;
  unsupported_citation_rate: number;
  phi_leak_count: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  total_cost_usd: number;
  avg_cost_per_case_usd: number;
}

export interface EvalGateCheck {
  metric: string;
  threshold: string;
  actual: string;
  passed: boolean;
}

export interface EvalReport {
  generated_at: string;
  dataset_path: string;
  total_cases: number;
  baseline_metrics: EvalSystemMetrics;
  agent_metrics: EvalSystemMetrics;
  gate_checks: EvalGateCheck[];
  deployment_gate_passed: boolean;
  category_breakdown: Record<
    string,
    {
      count: number;
      baseline_accuracy: number;
      agent_accuracy: number;
      baseline_policy_version_accuracy: number;
      agent_policy_version_accuracy: number;
    }
  >;
}
