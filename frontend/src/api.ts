import type {
  AdjudicationResult,
  CaseSummary,
  CaseTrace,
  ClinicianReviewPacket,
  EvalReport,
} from "./types";

const BASE = "";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${BASE}${url}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(`HTTP ${resp.status}: ${text}`);
  }
  return (await resp.json()) as T;
}

export const api = {
  health: () =>
    requestJson<{
      status: string;
      service: string;
      llm_provider: string;
      langfuse_enabled: boolean;
      loaded_cases: number;
      pending_hitl_packets: number;
    }>("/health"),

  listCases: (category?: string) =>
    requestJson<CaseSummary[]>(
      category ? `/api/v1/cases?category=${encodeURIComponent(category)}` : "/api/v1/cases"
    ),

  adjudicateCase: (caseId: string) =>
    requestJson<AdjudicationResult>(`/api/v1/cases/${encodeURIComponent(caseId)}/adjudicate`, {
      method: "POST",
    }),

  getHitlQueue: (status?: string) =>
    requestJson<ClinicianReviewPacket[]>(
      status ? `/api/v1/hitl/queue?status=${encodeURIComponent(status)}` : "/api/v1/hitl/queue"
    ),

  resolveHitlPacket: (
    packetId: string,
    payload: {
      resolution: "CLINICIAN_APPROVED" | "CLINICIAN_REQUESTED_INFO" | "CLINICIAN_DENIED";
      reviewer: string;
      notes: string;
    }
  ) =>
    requestJson<ClinicianReviewPacket>(
      `/api/v1/hitl/${encodeURIComponent(packetId)}/resolve`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  getTrace: (id: string) =>
    requestJson<CaseTrace>(`/api/v1/traces/${encodeURIComponent(id)}`),

  getLatestEval: () => requestJson<EvalReport>("/api/v1/eval/latest"),
};
