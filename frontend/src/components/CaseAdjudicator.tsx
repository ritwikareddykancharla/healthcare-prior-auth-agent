import { useState } from "react";
import type { AdjudicationResult, CaseSummary } from "../types";
import { TraceWaterfall } from "./TraceWaterfall";

interface Props {
  cases: CaseSummary[];
  result: AdjudicationResult | null;
  loading: boolean;
  onAdjudicate: (caseId: string) => Promise<void>;
  onJumpToHitl: () => void;
}

export function CaseAdjudicator({
  cases,
  result,
  loading,
  onAdjudicate,
  onJumpToHitl,
}: Props) {
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [selectedCaseId, setSelectedCaseId] = useState<string>(
    result?.case_id ?? cases[0]?.case_id ?? "SYNTHETIC-PA-038"
  );

  const visibleCases = cases.filter((c) =>
    categoryFilter === "all" ? true : c.category === categoryFilter
  );
  const currentCase =
    visibleCases.find((c) => c.case_id === selectedCaseId) ?? visibleCases[0] ?? null;

  return (
    <div className="stack">
      <div className="card">
        <div className="card-header">
          <div>
            <h3>Interactive Prior-Authorization Adjudicator</h3>
            <p className="muted">
              Select any of the 50 synthetic cases to trace PHI Redact &rarr; MCP Hybrid RAG
              &rarr; Proposer &rarr; Critic &rarr; Escalation Gate live.
            </p>
          </div>
          <div className="filter-row">
            {[
              ["all", "All (50)"],
              ["clear_approval", "Clear Approval"],
              ["missing_prerequisite", "Missing Prereq"],
              ["policy_amendment", "Mid-Year Amendment"],
              ["ambiguous_edge_case", "Ambiguous (HITL)"],
            ].map(([val, label]) => (
              <button
                key={val}
                className={`chip ${categoryFilter === val ? "chip-active" : ""}`}
                onClick={() => {
                  setCategoryFilter(val);
                  const first = cases.find((c) =>
                    val === "all" ? true : c.category === val
                  );
                  if (first) setSelectedCaseId(first.case_id);
                }}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="adjudicator-controls">
          <select
            className="case-select"
            value={currentCase?.case_id ?? ""}
            onChange={(e) => setSelectedCaseId(e.target.value)}
          >
            {visibleCases.map((c) => (
              <option key={c.case_id} value={c.case_id}>
                {c.case_id} | {c.procedure_code} | {c.service_date} | [{c.category}]{" "}
                {c.scenario_summary}
              </option>
            ))}
          </select>
          <button
            className="btn btn-primary"
            disabled={loading || !currentCase}
            onClick={() => currentCase && onAdjudicate(currentCase.case_id)}
          >
            {loading ? "Running LangGraph + MCP..." : "Run Adjudication"}
          </button>
        </div>

        {currentCase && (
          <div className="case-preview">
            <strong>{currentCase.procedure_name}</strong> ({currentCase.procedure_code}) &bull;{" "}
            Service Date <code>{currentCase.service_date}</code> &bull; Specialty:{" "}
            {currentCase.requesting_specialty}
            <p className="muted">{currentCase.scenario_summary}</p>
          </div>
        )}
      </div>

      {result && (
        <>
          <div className="card">
            <div className="card-header">
              <div>
                <h3>
                  Determination: <code>{result.case_id}</code>
                </h3>
                <p className="muted">
                  Active Policy <code>{result.active_policy_id}</code> (v
                  {result.active_policy_version}) for service date{" "}
                  <strong>{result.service_date}</strong> &bull; Provider:{" "}
                  <code>{result.proposer_draft.provider_used}</code>
                </p>
              </div>
              <div className="badge-row">
                <span className={`pill decision-${result.final_decision.toLowerCase()}`}>
                  <strong>{result.final_decision}</strong>
                </span>
                <span className="pill pill-success">
                  PHI Scrubbed: {result.redaction_audit.total_redactions} tokens (0 leaks)
                </span>
                <span className="pill pill-neutral">
                  Confidence: {(result.critic_audit.calibrated_confidence * 100).toFixed(0)}%
                </span>
              </div>
            </div>

            <p className="summary-line">{result.proposer_draft.summary}</p>

            {result.escalated_to_hitl && (
              <div className="escalation-callout">
                <div>
                  <strong>Hard Safety Invariant Triggered — Routed to Clinician HITL Queue</strong>
                  <div className="muted">
                    Packet <code>{result.hitl_packet_id}</code> created. Ambiguous or
                    conflicting evidence is never auto-denied.
                  </div>
                </div>
                <button className="btn btn-warn" onClick={onJumpToHitl}>
                  Inspect in HITL Queue &rarr;
                </button>
              </div>
            )}

            <div className="section-block">
              <h4>Auditable Medical-Necessity Criteria Breakdown</h4>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Clause ID &amp; Checksum</th>
                    <th>Criterion</th>
                    <th>Status</th>
                    <th>Clinical Rationale &amp; Evidence Spans</th>
                  </tr>
                </thead>
                <tbody>
                  {result.proposer_draft.criteria_assessments.map((c) => (
                    <tr key={c.clause_id}>
                      <td>
                        <code>{c.clause_id}</code>
                        <div className="muted-xs">sha256: {c.clause_checksum}</div>
                      </td>
                      <td>{c.title}</td>
                      <td>
                        <span className={`pill pill-sm crit-${c.status.toLowerCase()}`}>
                          {c.status}
                        </span>
                      </td>
                      <td>
                        <div>{c.rationale}</div>
                        {c.evidence_spans.length > 0 && (
                          <div className="muted-xs">
                            Spans:{" "}
                            {c.evidence_spans
                              .map((s) => `${s.snippet_id}[${s.span_start}:${s.span_end}]`)
                              .join(", ")}
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="section-block">
              <h4>Critic Audit Verdict ({result.critic_audit.audit_status})</h4>
              <div className="findings-list">
                {result.critic_audit.findings.map((f, idx) => (
                  <div key={`${f.code}-${idx}`} className={`finding finding-${f.severity.toLowerCase()}`}>
                    <span className="finding-code">{f.code}</span>
                    <span>{f.message}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          <TraceWaterfall trace={result.trace} />
        </>
      )}
    </div>
  );
}
