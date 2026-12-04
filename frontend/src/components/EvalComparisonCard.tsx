import type { EvalReport } from "../types";

interface Props {
  report: EvalReport;
}

const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

export function EvalComparisonCard({ report }: Props) {
  const b = report.baseline_metrics;
  const a = report.agent_metrics;

  const comparisonRows = [
    {
      label: "Overall 50-Case Decision Accuracy",
      baseline: b.overall_decision_accuracy,
      agent: a.overall_decision_accuracy,
      format: pct,
      higherIsBetter: true,
    },
    {
      label: "Effective-Date Policy Version Accuracy",
      baseline: b.policy_version_accuracy,
      agent: a.policy_version_accuracy,
      format: pct,
      higherIsBetter: true,
    },
    {
      label: "Mid-Year Policy Amendment Accuracy",
      baseline: b.amendment_case_accuracy,
      agent: a.amendment_case_accuracy,
      format: pct,
      higherIsBetter: true,
    },
    {
      label: "Ambiguous Case Escalation Rate (HITL)",
      baseline: b.ambiguous_case_escalation_rate,
      agent: a.ambiguous_case_escalation_rate,
      format: pct,
      higherIsBetter: true,
    },
    {
      label: "False Auto-Denial Rate (Ambiguous Cases)",
      baseline: b.false_auto_denial_rate_ambiguous,
      agent: a.false_auto_denial_rate_ambiguous,
      format: pct,
      higherIsBetter: false,
    },
    {
      label: "Unsupported Citation Rate",
      baseline: b.unsupported_citation_rate,
      agent: a.unsupported_citation_rate,
      format: pct,
      higherIsBetter: false,
    },
  ];

  return (
    <div className="stack">
      <div className="card">
        <div className="card-header">
          <div>
            <h3>50-Case Synthetic Deployment Eval Gate</h3>
            <p className="muted">
              Head-to-head comparison: <strong>{b.system_name}</strong> vs.{" "}
              <strong>{a.system_name}</strong> ({report.total_cases} cases)
            </p>
          </div>
          <span
            className={
              report.deployment_gate_passed ? "pill pill-success" : "pill pill-danger"
            }
          >
            Eval Gate: <strong>{report.deployment_gate_passed ? "PASSED" : "FAILED"}</strong>
          </span>
        </div>

        <div className="kpi-grid">
          <div className="kpi-card kpi-good">
            <div className="kpi-label">Decision Accuracy</div>
            <div className="kpi-value">{pct(a.overall_decision_accuracy)}</div>
            <div className="kpi-sub">vs {pct(b.overall_decision_accuracy)} Naive RAG</div>
          </div>
          <div className="kpi-card kpi-good">
            <div className="kpi-label">Policy-Version Fidelity</div>
            <div className="kpi-value">{pct(a.policy_version_accuracy)}</div>
            <div className="kpi-sub">vs {pct(b.policy_version_accuracy)} Naive RAG</div>
          </div>
          <div className="kpi-card kpi-good">
            <div className="kpi-label">False Auto-Denials (Ambiguous)</div>
            <div className="kpi-value">{a.false_auto_denial_count_ambiguous} / 13</div>
            <div className="kpi-sub">
              vs {b.false_auto_denial_count_ambiguous} / 13 ({pct(b.false_auto_denial_rate_ambiguous)}) Naive RAG
            </div>
          </div>
          <div className="kpi-card kpi-good">
            <div className="kpi-label">PHI Leaks Across 50 Cases</div>
            <div className="kpi-value">{a.phi_leak_count} / 50</div>
            <div className="kpi-sub">vs {b.phi_leak_count} / 50 Naive RAG</div>
          </div>
        </div>

        <div className="eval-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Benchmark Metric</th>
                <th>Naive Single-Pass RAG</th>
                <th>LangGraph + MCP Agent</th>
                <th>Delta</th>
              </tr>
            </thead>
            <tbody>
              {comparisonRows.map((row) => {
                const delta = (row.agent - row.baseline) * 100;
                const improved = row.higherIsBetter ? delta >= 0 : delta <= 0;
                return (
                  <tr key={row.label}>
                    <td>{row.label}</td>
                    <td>{row.format(row.baseline)}</td>
                    <td>
                      <strong>{row.format(row.agent)}</strong>
                    </td>
                    <td>
                      <span className={improved ? "delta-good" : "delta-bad"}>
                        {delta >= 0 ? "+" : ""}
                        {delta.toFixed(1)} pp
                      </span>
                    </td>
                  </tr>
                );
              })}
              <tr>
                <td>PHI Leaks Detected (out of 50 cases)</td>
                <td className="delta-bad">{b.phi_leak_count} / 50</td>
                <td className="delta-good">
                  <strong>{a.phi_leak_count} / 50</strong>
                </td>
                <td className="delta-good">-{b.phi_leak_count} leaks</td>
              </tr>
              <tr>
                <td>Avg / P95 Latency (ms)</td>
                <td>
                  {b.avg_latency_ms.toFixed(2)} / {b.p95_latency_ms.toFixed(2)} ms
                </td>
                <td>
                  {a.avg_latency_ms.toFixed(2)} / {a.p95_latency_ms.toFixed(2)} ms
                </td>
                <td className="muted">Safety &amp; audit overhead</td>
              </tr>
              <tr>
                <td>Avg Estimated Cost / Case</td>
                <td>${b.avg_cost_per_case_usd.toFixed(6)}</td>
                <td>${a.avg_cost_per_case_usd.toFixed(6)}</td>
                <td className="muted">Deterministic / local compute</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div className="two-col">
        <div className="card">
          <h3>Deployment Gate Assertions</h3>
          <div className="gate-list">
            {report.gate_checks.map((chk) => (
              <div key={chk.metric} className="gate-item">
                <div>
                  <strong>{chk.metric}</strong>
                  <div className="muted">Threshold: {chk.threshold}</div>
                </div>
                <div className="gate-right">
                  <code>{chk.actual}</code>
                  <span className={chk.passed ? "pill pill-success" : "pill pill-danger"}>
                    {chk.passed ? "PASS" : "FAIL"}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="card">
          <h3>Accuracy by Case Category</h3>
          <table className="data-table">
            <thead>
              <tr>
                <th>Category</th>
                <th>N</th>
                <th>Naive RAG</th>
                <th>LangGraph+MCP</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(report.category_breakdown).map(([cat, stats]) => (
                <tr key={cat}>
                  <td>{cat.replace(/_/g, " ")}</td>
                  <td>{stats.count}</td>
                  <td>{pct(stats.baseline_accuracy)}</td>
                  <td>
                    <strong>{pct(stats.agent_accuracy)}</strong>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
