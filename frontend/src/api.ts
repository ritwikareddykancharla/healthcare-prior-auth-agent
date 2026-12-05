import demoDataRaw from "./demoData.json";
import type {
  AdjudicationResult,
  CaseSummary,
  CaseTrace,
  ClinicianReviewPacket,
  EvalReport,
} from "./types";

interface DemoBundle {
  cases: CaseSummary[];
  adjudications: Record<string, AdjudicationResult>;
  hitl_packets_by_case: Record<string, ClinicianReviewPacket>;
  initial_hitl_case_ids: string[];
  eval_report: EvalReport;
}

const demoBundle = demoDataRaw as unknown as DemoBundle;

const BASE = "";
let demoModeActive: boolean | null = null;
let demoHitlPackets: ClinicianReviewPacket[] | null = null;
const demoTraceById = new Map<string, CaseTrace>();

function ensureDemoState(): ClinicianReviewPacket[] {
  if (demoHitlPackets === null) {
    demoHitlPackets = demoBundle.initial_hitl_case_ids
      .map((cid) => demoBundle.hitl_packets_by_case[cid])
      .filter((p): p is ClinicianReviewPacket => Boolean(p))
      .map((p) => structuredClone(p));
    for (const adj of Object.values(demoBundle.adjudications)) {
      demoTraceById.set(adj.trace.trace_id, adj.trace);
      demoTraceById.set(adj.case_id, adj.trace);
    }
  }
  return demoHitlPackets;
}

async function fetchJsonStrict<T>(url: string, init?: RequestInit, timeoutMs = 2500): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const resp = await fetch(`${BASE}${url}`, {
      headers: { "Content-Type": "application/json" },
      signal: controller.signal,
      ...init,
    });
    const contentType = resp.headers.get("content-type") ?? "";
    if (!resp.ok || !contentType.includes("application/json")) {
      throw new Error(`HTTP ${resp.status} (${contentType || "non-json"})`);
    }
    return (await resp.json()) as T;
  } finally {
    window.clearTimeout(timer);
  }
}

async function detectBackend(): Promise<boolean> {
  if (demoModeActive !== null) {
    return !demoModeActive;
  }
  try {
    const data = await fetchJsonStrict<{ status?: string }>("/health", undefined, 1600);
    if (data && data.status === "ok") {
      demoModeActive = false;
      return true;
    }
  } catch {
    // FastAPI backend unavailable (e.g., GitHub Pages static hosting) -> activate Client-Side Live Demo Mode
  }
  demoModeActive = true;
  ensureDemoState();
  return false;
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

export function isClientSideDemoMode(): boolean {
  return demoModeActive === true;
}

export const api = {
  health: async () => {
    const live = await detectBackend();
    if (live) {
      return fetchJsonStrict<{
        status: string;
        service: string;
        llm_provider: string;
        langfuse_enabled: boolean;
        loaded_cases: number;
        pending_hitl_packets: number;
      }>("/health");
    }
    const packets = ensureDemoState();
    return {
      status: "ok",
      service: "healthcare-prior-auth-agent (client-side live demo)",
      llm_provider: "deterministic-client-demo",
      langfuse_enabled: false,
      loaded_cases: demoBundle.cases.length,
      pending_hitl_packets: packets.filter((p) => p.status === "PENDING_REVIEW").length,
    };
  },

  listCases: async (category?: string): Promise<CaseSummary[]> => {
    const live = await detectBackend();
    if (live) {
      return fetchJsonStrict<CaseSummary[]>(
        category ? `/api/v1/cases?category=${encodeURIComponent(category)}` : "/api/v1/cases"
      );
    }
    ensureDemoState();
    return category
      ? demoBundle.cases.filter((c) => c.category === category)
      : demoBundle.cases;
  },

  adjudicateCase: async (caseId: string): Promise<AdjudicationResult> => {
    const live = await detectBackend();
    if (live) {
      return fetchJsonStrict<AdjudicationResult>(
        `/api/v1/cases/${encodeURIComponent(caseId)}/adjudicate`,
        { method: "POST" },
        15000
      );
    }
    const packets = ensureDemoState();
    await sleep(160);
    const template = demoBundle.adjudications[caseId];
    if (!template) {
      throw new Error(`Case ${caseId} not found in synthetic demo catalog`);
    }
    const result = structuredClone(template);
    const nowIso = new Date().toISOString();
    result.trace.created_at = nowIso;

    if (result.escalated_to_hitl) {
      const existing = packets.find((p) => p.case_id === caseId);
      if (!existing) {
        const pktTemplate = demoBundle.hitl_packets_by_case[caseId];
        if (pktTemplate) {
          const freshPkt = structuredClone(pktTemplate);
          freshPkt.created_at = nowIso;
          packets.unshift(freshPkt);
          result.hitl_packet_id = freshPkt.packet_id;
        }
      } else {
        result.hitl_packet_id = existing.packet_id;
      }
    }
    demoTraceById.set(result.trace.trace_id, result.trace);
    demoTraceById.set(result.case_id, result.trace);
    return result;
  },

  getHitlQueue: async (status?: string): Promise<ClinicianReviewPacket[]> => {
    const live = await detectBackend();
    if (live) {
      return fetchJsonStrict<ClinicianReviewPacket[]>(
        status ? `/api/v1/hitl/queue?status=${encodeURIComponent(status)}` : "/api/v1/hitl/queue"
      );
    }
    const packets = ensureDemoState();
    return status ? packets.filter((p) => p.status === status) : [...packets];
  },

  resolveHitlPacket: async (
    packetId: string,
    payload: {
      resolution: "CLINICIAN_APPROVED" | "CLINICIAN_REQUESTED_INFO" | "CLINICIAN_DENIED";
      reviewer: string;
      notes: string;
    }
  ): Promise<ClinicianReviewPacket> => {
    const live = await detectBackend();
    if (live) {
      return fetchJsonStrict<ClinicianReviewPacket>(
        `/api/v1/hitl/${encodeURIComponent(packetId)}/resolve`,
        {
          method: "POST",
          body: JSON.stringify(payload),
        }
      );
    }
    const packets = ensureDemoState();
    const target = packets.find((p) => p.packet_id === packetId);
    if (!target) {
      throw new Error(`HITL packet ${packetId} not found`);
    }
    target.status = payload.resolution;
    target.clinician_reviewer = payload.reviewer;
    target.clinician_notes = payload.notes;
    target.resolved_at = new Date().toISOString();
    return structuredClone(target);
  },

  getTrace: async (id: string): Promise<CaseTrace> => {
    const live = await detectBackend();
    if (live) {
      return fetchJsonStrict<CaseTrace>(`/api/v1/traces/${encodeURIComponent(id)}`);
    }
    ensureDemoState();
    const found = demoTraceById.get(id);
    if (!found) {
      throw new Error(`Trace ${id} not found`);
    }
    return structuredClone(found);
  },

  getLatestEval: async (): Promise<EvalReport> => {
    const live = await detectBackend();
    if (live) {
      return fetchJsonStrict<EvalReport>("/api/v1/eval/latest");
    }
    ensureDemoState();
    return demoBundle.eval_report;
  },
};
