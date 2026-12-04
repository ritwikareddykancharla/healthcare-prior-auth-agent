import { useState } from "react";
import type { ClinicianReviewPacket } from "../types";

interface Props {
  packets: ClinicianReviewPacket[];
  onResolve: (
    packetId: string,
    resolution: "CLINICIAN_APPROVED" | "CLINICIAN_REQUESTED_INFO" | "CLINICIAN_DENIED",
    reviewer: string,
    notes: string
  ) => Promise<void>;
  onRefresh: () => void;
}

export function HitlQueue({ packets, onResolve, onRefresh }: Props) {
  const [selectedId, setSelectedId] = useState<string | null>(
    packets[0]?.packet_id ?? null
  );
  const [reviewer, setReviewer] = useState("Dr. Jordan Vance, MD (Medical Director)");
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [statusFilter, setStatusFilter] = useState<string>("ALL");

  const filtered = packets.filter((p) =>
    statusFilter === "ALL" ? true : p.status === statusFilter
  );
  const active =
    filtered.find((p) => p.packet_id === selectedId) ?? filtered[0] ?? null;

  async function handleAction(
    resolution: "CLINICIAN_APPROVED" | "CLINICIAN_REQUESTED_INFO" | "CLINICIAN_DENIED"
  ) {
    if (!active) return;
    const finalNotes =
      notes.trim() ||
      (resolution === "CLINICIAN_APPROVED"
        ? "Clinician verified supporting documentation in EMR; approved."
        : resolution === "CLINICIAN_REQUESTED_INFO"
          ? "Requested clarifying documentation from ordering provider prior to determination."
          : "Clinician confirmed medical-necessity criteria not met after manual audit.");
    setSubmitting(true);
    try {
      await onResolve(active.packet_id, resolution, reviewer, finalNotes);
      setNotes("");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="hitl-layout">
      <div className="card hitl-sidebar">
        <div className="card-header">
          <div>
            <h3>HITL Escalation Queue</h3>
            <p className="muted">
              Ambiguous &amp; conflicting cases — <strong>never auto-denied</strong>
            </p>
          </div>
          <button className="btn btn-secondary" onClick={onRefresh}>
            Refresh
          </button>
        </div>

        <div className="filter-row">
          {["ALL", "PENDING_REVIEW", "CLINICIAN_APPROVED", "CLINICIAN_REQUESTED_INFO"].map(
            (st) => (
              <button
                key={st}
                className={`chip ${statusFilter === st ? "chip-active" : ""}`}
                onClick={() => setStatusFilter(st)}
              >
                {st.replace("CLINICIAN_", "").replace("_", " ")}
              </button>
            )
          )}
        </div>

        {filtered.length === 0 ? (
          <div className="empty-state">
            No HITL review packets match this filter. Adjudicate an ambiguous case (e.g.{" "}
            <code>SYNTHETIC-PA-038</code>) to enqueue a Clinician Review Packet.
          </div>
        ) : (
          <div className="packet-list">
            {filtered.map((pkt) => (
              <button
                key={pkt.packet_id}
                className={`packet-item ${active?.packet_id === pkt.packet_id ? "active" : ""}`}
                onClick={() => setSelectedId(pkt.packet_id)}
              >
                <div className="packet-item-top">
                  <strong>{pkt.case_id}</strong>
                  <span className={`pill pill-sm status-badge-${pkt.status.toLowerCase()}`}>
                    {pkt.status.replace("CLINICIAN_", "").replace("_", " ")}
                  </span>
                </div>
                <div className="packet-item-sub">
                  {pkt.procedure_code} &bull; {pkt.procedure_name}
                </div>
                <div className="packet-item-reasons">
                  {pkt.escalation_reasons.map((r) => (
                    <span key={r} className="tag-warn">
                      {r}
                    </span>
                  ))}
                </div>
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="hitl-detail">
        {!active ? (
          <div className="card empty-state">
            Select a Clinician Review Packet from the escalation queue to inspect cited
            CMS policy clauses and redacted evidence.
          </div>
        ) : (
          <>
            <div className="card">
              <div className="card-header">
                <div>
                  <h3>
                    Clinician Review Packet: <code>{active.packet_id}</code>
                  </h3>
                  <p className="muted">
                    Case <strong>{active.case_id}</strong> &bull; {active.procedure_name} (
                    {active.procedure_code}) &bull; Service Date{" "}
                    <strong>{active.service_date}</strong> &bull; Policy{" "}
                    <code>{active.active_policy_id}</code> (v{active.active_policy_version})
                  </p>
                </div>
                <span className={`pill status-badge-${active.status.toLowerCase()}`}>
                  {active.status}
                </span>
              </div>

              <div className="section-block">
                <h4>Escalation Triggers &amp; Critic Audit Findings</h4>
                <div className="findings-list">
                  {active.critic_findings.map((f, idx) => (
                    <div key={`${f.code}-${idx}`} className={`finding finding-${f.severity.toLowerCase()}`}>
                      <span className="finding-code">{f.code}</span>
                      <span>{f.message}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="section-block">
                <h4>PHI-Redacted Clinical Chart (0 Raw Identifiers)</h4>
                <pre className="clinical-pre">{active.redacted_clinical_notes}</pre>
              </div>

              <div className="section-block">
                <h4>Cited Effective-Dated CMS Clauses ({active.active_policy_id})</h4>
                <div className="clause-grid">
                  {active.cited_clauses.map((c) => (
                    <div key={c.clause_id} className="clause-card">
                      <div className="clause-top">
                        <strong>{c.clause_id}</strong>
                        <span className="muted">
                          Effective {c.effective_start} &rarr; {c.effective_end} &bull; sha256:{" "}
                          <code>{c.sha256_checksum}</code>
                        </span>
                      </div>
                      <div className="clause-title">{c.title}</div>
                      <p className="clause-text">{c.text}</p>
                    </div>
                  ))}
                </div>
              </div>

              <div className="section-block resolution-box">
                <h4>Clinician Determination</h4>
                {active.status !== "PENDING_REVIEW" ? (
                  <div className="resolved-banner">
                    <strong>{active.status}</strong> by {active.clinician_reviewer} at{" "}
                    {active.resolved_at}
                    <p>{active.clinician_notes}</p>
                  </div>
                ) : (
                  <div className="resolution-form">
                    <label>
                      Reviewing Clinician
                      <input
                        type="text"
                        value={reviewer}
                        onChange={(e) => setReviewer(e.target.value)}
                      />
                    </label>
                    <label>
                      Clinical Audit Rationale / Provider Query
                      <textarea
                        rows={3}
                        placeholder="Document clinical rationale or specific missing documentation requested from provider..."
                        value={notes}
                        onChange={(e) => setNotes(e.target.value)}
                      />
                    </label>
                    <div className="btn-row">
                      <button
                        className="btn btn-approve"
                        disabled={submitting}
                        onClick={() => handleAction("CLINICIAN_APPROVED")}
                      >
                        Approve Authorization
                      </button>
                      <button
                        className="btn btn-warn"
                        disabled={submitting}
                        onClick={() => handleAction("CLINICIAN_REQUESTED_INFO")}
                      >
                        Request Provider Info
                      </button>
                      <button
                        className="btn btn-danger"
                        disabled={submitting}
                        onClick={() => handleAction("CLINICIAN_DENIED")}
                      >
                        Uphold Denial
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
