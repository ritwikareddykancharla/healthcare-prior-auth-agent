import { useState } from "react";
import type { CaseTrace, TraceSpan } from "../types";

const NODE_COLORS: Record<string, string> = {
  phi_redact: "#0f766e",
  mcp_retrieval: "#2563eb",
  proposer: "#7c3aed",
  critic: "#d97706",
  escalation_gate: "#dc2626",
};

interface Props {
  trace: CaseTrace;
}

export function TraceWaterfall({ trace }: Props) {
  const [selectedSpan, setSelectedSpan] = useState<TraceSpan | null>(null);
  const totalMs = Math.max(trace.total_latency_ms, 0.5);

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <h3>LangGraph &amp; MCP Execution Trace Waterfall</h3>
          <p className="muted">
            Trace <code>{trace.trace_id}</code> &bull; Case <code>{trace.case_id}</code>
          </p>
        </div>
        <div className="badge-row">
          <span className="pill pill-neutral">
            Latency: <strong>{trace.total_latency_ms.toFixed(2)} ms</strong>
          </span>
          <span className="pill pill-neutral">
            Tokens: <strong>{trace.total_tokens_in} in / {trace.total_tokens_out} out</strong>
          </span>
          <span className="pill pill-neutral">
            Est. Cost: <strong>${trace.total_cost_usd.toFixed(6)}</strong>
          </span>
          <span className={trace.phi_leak_count === 0 ? "pill pill-success" : "pill pill-danger"}>
            PHI Leaks: <strong>{trace.phi_leak_count}</strong>
          </span>
        </div>
      </div>

      <div className="waterfall-list">
        {trace.spans.map((span) => {
          const leftPct = Math.min(96, (span.start_time_ms / totalMs) * 100);
          const widthPct = Math.max(2.5, Math.min(100 - leftPct, (span.duration_ms / totalMs) * 100));
          const color = NODE_COLORS[span.node] ?? "#475569";
          const isSelected = selectedSpan?.span_id === span.span_id;

          return (
            <div
              key={span.span_id}
              className={`waterfall-row ${isSelected ? "selected" : ""}`}
              onClick={() => setSelectedSpan(isSelected ? null : span)}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  setSelectedSpan(isSelected ? null : span);
                }
              }}
            >
              <div className="waterfall-label">
                <span className="node-dot" style={{ backgroundColor: color }} />
                <span className="span-name">{span.name}</span>
                <span className="span-node-tag">{span.node}</span>
              </div>
              <div className="waterfall-track">
                <div
                  className="waterfall-bar"
                  style={{
                    left: `${leftPct}%`,
                    width: `${widthPct}%`,
                    backgroundColor: color,
                  }}
                  title={`${span.name}: ${span.duration_ms.toFixed(2)} ms`}
                />
              </div>
              <div className="waterfall-meta">
                <span>{span.duration_ms.toFixed(2)} ms</span>
                <span className={`status-dot status-${span.status.toLowerCase()}`}>
                  {span.status}
                </span>
              </div>
            </div>
          );
        })}
      </div>

      {selectedSpan && (
        <div className="span-inspector">
          <div className="span-inspector-header">
            <strong>Span Inspector: {selectedSpan.name}</strong>
            <span className="muted">
              span_id={selectedSpan.span_id} &bull; node={selectedSpan.node} &bull;{" "}
              {selectedSpan.duration_ms.toFixed(3)} ms
            </span>
          </div>
          <pre className="json-pre">
            {JSON.stringify(selectedSpan.attributes, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}
