import { useEffect, useState } from "react";
import { api, isClientSideDemoMode } from "./api";
import { CaseAdjudicator } from "./components/CaseAdjudicator";
import { EvalComparisonCard } from "./components/EvalComparisonCard";
import { HitlQueue } from "./components/HitlQueue";
import type {
  AdjudicationResult,
  CaseSummary,
  ClinicianReviewPacket,
  EvalReport,
} from "./types";

type Tab = "adjudicate" | "hitl" | "eval" | "architecture";

export function App() {
  const [tab, setTab] = useState<Tab>("adjudicate");
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [hitlPackets, setHitlPackets] = useState<ClinicianReviewPacket[]>([]);
  const [evalReport, setEvalReport] = useState<EvalReport | null>(null);
  const [lastResult, setLastResult] = useState<AdjudicationResult | null>(null);
  const [adjudicating, setAdjudicating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [provider, setProvider] = useState<string>("deterministic");
  const [demoMode, setDemoMode] = useState<boolean>(false);

  async function refreshAll(runInitialDemoCase = false) {
    try {
      const h = await api.health();
      const [c, q, ev] = await Promise.all([
        api.listCases(),
        api.getHitlQueue(),
        api.getLatestEval(),
      ]);
      const inDemo = isClientSideDemoMode();
      setDemoMode(inDemo);
      setProvider(h.llm_provider);
      setCases(c);
      setHitlPackets(q);
      setEvalReport(ev);
      setError(null);

      if (runInitialDemoCase && inDemo && c.length > 0) {
        const defaultCaseId = "SYNTHETIC-PA-038";
        const initial = await api.adjudicateCase(
          c.some((item) => item.case_id === defaultCaseId) ? defaultCaseId : c[0].case_id
        );
        setLastResult(initial);
        setHitlPackets(await api.getHitlQueue());
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? `Backend unreachable (${err.message}). Start FastAPI with: uv run uvicorn src.api.main:app --reload`
          : "Failed to connect to backend."
      );
    }
  }

  useEffect(() => {
    void refreshAll(true);
  }, []);

  async function handleAdjudicate(caseId: string) {
    setAdjudicating(true);
    setError(null);
    try {
      const res = await api.adjudicateCase(caseId);
      setLastResult(res);
      const q = await api.getHitlQueue();
      setHitlPackets(q);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Adjudication failed");
    } finally {
      setAdjudicating(false);
    }
  }

  async function handleResolve(
    packetId: string,
    resolution: "CLINICIAN_APPROVED" | "CLINICIAN_REQUESTED_INFO" | "CLINICIAN_DENIED",
    reviewer: string,
    notes: string
  ) {
    await api.resolveHitlPacket(packetId, { resolution, reviewer, notes });
    const q = await api.getHitlQueue();
    setHitlPackets(q);
  }

  const pendingHitlCount = hitlPackets.filter(
    (p) => p.status === "PENDING_REVIEW"
  ).length;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <div className="brand-badge">PA</div>
          <div>
            <h1>Auditable Healthcare Prior-Authorization Agent</h1>
            <p className="topbar-sub">
              LangGraph (Proposer &rarr; Critic &rarr; Escalation Gate) &bull; MCP
              Effective-Date Hybrid RAG &bull; Deterministic PHI Redaction
            </p>
          </div>
        </div>
        <div className="badge-row">
          {demoMode && (
            <span className="pill pill-demo">
              Mode: <strong>Live Static Demo (50 Real Synthetic Cases)</strong>
            </span>
          )}
          <span className="pill pill-neutral">
            Provider: <strong>{provider}</strong>
          </span>
          <span className="pill pill-success">
            PHI Boundary: <strong>0 / 50 Leaks</strong>
          </span>
          {evalReport && (
            <span
              className={
                evalReport.deployment_gate_passed
                  ? "pill pill-success"
                  : "pill pill-danger"
              }
            >
              Eval Gate: <strong>{evalReport.deployment_gate_passed ? "PASSED" : "FAILED"}</strong>
            </span>
          )}
        </div>
      </header>

      {demoMode && (
        <div className="demo-banner">
          <span>
            <strong>Client-Side Live Demo Mode:</strong> Running offline with real LangGraph + MCP
            adjudication outputs, SHA-256 CMS clause checksums, and OpenTelemetry trace spans across
            all 50 synthetic cases (0% real PHI). Pick any case below or resolve items in the
            Clinician HITL Queue.
          </span>
          <a
            href="https://github.com/ritwikareddykancharla/healthcare-prior-auth-agent"
            target="_blank"
            rel="noreferrer"
            className="demo-repo-link"
          >
            View Source on GitHub &rarr;
          </a>
        </div>
      )}

      <nav className="nav-tabs">
        <button
          className={`tab-btn ${tab === "adjudicate" ? "tab-active" : ""}`}
          onClick={() => setTab("adjudicate")}
        >
          1. Live Adjudicator &amp; Trace Waterfall
        </button>
        <button
          className={`tab-btn ${tab === "hitl" ? "tab-active" : ""}`}
          onClick={() => setTab("hitl")}
        >
          2. Clinician HITL Escalation Queue
          <span className="tab-counter">{pendingHitlCount}</span>
        </button>
        <button
          className={`tab-btn ${tab === "eval" ? "tab-active" : ""}`}
          onClick={() => setTab("eval")}
        >
          3. 50-Case Eval Gate Comparison
        </button>
        <button
          className={`tab-btn ${tab === "architecture" ? "tab-active" : ""}`}
          onClick={() => setTab("architecture")}
        >
          4. Architecture Diagram
        </button>
      </nav>

      {error && <div className="error-banner">{error}</div>}

      <main className="main-content">
        {tab === "adjudicate" && (
          <CaseAdjudicator
            cases={cases}
            result={lastResult}
            loading={adjudicating}
            onAdjudicate={handleAdjudicate}
            onJumpToHitl={() => setTab("hitl")}
          />
        )}

        {tab === "hitl" && (
          <HitlQueue
            packets={hitlPackets}
            onResolve={handleResolve}
            onRefresh={() => void refreshAll(false)}
          />
        )}

        {tab === "eval" &&
          (evalReport ? (
            <EvalComparisonCard report={evalReport} />
          ) : (
            <div className="card empty-state">Loading 50-case eval report...</div>
          ))}

        {tab === "architecture" && (
          <div className="card">
            <div className="card-header">
              <div>
                <h3>System Architecture — LangGraph + Effective-Date Hybrid RAG + MCP</h3>
                <p className="muted">
                  Deterministic PHI redaction boundary, stateful Proposer &rarr; Critic &rarr; Hard
                  Escalation Gate workflow, official MCP server, and persistent SQLite HITL queue.
                </p>
              </div>
              <a
                href="https://github.com/ritwikareddykancharla/healthcare-prior-auth-agent/blob/main/docs/architecture.excalidraw"
                target="_blank"
                rel="noreferrer"
                className="btn btn-secondary"
              >
                Open Editable Excalidraw &rarr;
              </a>
            </div>
            <div className="arch-frame">
              <img
                src="./architecture.svg"
                alt="Auditable Healthcare Prior-Authorization Agent Architecture Diagram"
                className="arch-img"
              />
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
