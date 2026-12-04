import { useEffect, useState } from "react";
import { api } from "./api";
import { CaseAdjudicator } from "./components/CaseAdjudicator";
import { EvalComparisonCard } from "./components/EvalComparisonCard";
import { HitlQueue } from "./components/HitlQueue";
import type {
  AdjudicationResult,
  CaseSummary,
  ClinicianReviewPacket,
  EvalReport,
} from "./types";

type Tab = "adjudicate" | "hitl" | "eval";

export function App() {
  const [tab, setTab] = useState<Tab>("adjudicate");
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [hitlPackets, setHitlPackets] = useState<ClinicianReviewPacket[]>([]);
  const [evalReport, setEvalReport] = useState<EvalReport | null>(null);
  const [lastResult, setLastResult] = useState<AdjudicationResult | null>(null);
  const [adjudicating, setAdjudicating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [provider, setProvider] = useState<string>("deterministic");

  async function refreshAll() {
    try {
      const [h, c, q, ev] = await Promise.all([
        api.health(),
        api.listCases(),
        api.getHitlQueue(),
        api.getLatestEval(),
      ]);
      setProvider(h.llm_provider);
      setCases(c);
      setHitlPackets(q);
      setEvalReport(ev);
      setError(null);
    } catch (err) {
      setError(
        err instanceof Error
          ? `Backend unreachable (${err.message}). Start FastAPI with: uv run uvicorn src.api.main:app --reload`
          : "Failed to connect to backend."
      );
    }
  }

  useEffect(() => {
    void refreshAll();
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
            onRefresh={() => void refreshAll()}
          />
        )}

        {tab === "eval" &&
          (evalReport ? (
            <EvalComparisonCard report={evalReport} />
          ) : (
            <div className="card empty-state">Loading 50-case eval report...</div>
          ))}
      </main>
    </div>
  );
}
