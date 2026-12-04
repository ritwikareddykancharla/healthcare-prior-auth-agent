"""50-case head-to-head benchmark: Naive Single-Pass Vector RAG vs. LangGraph + MCP Agent.

Runs all 50 synthetic cases, measures real latency, accuracy, policy-version fidelity,
unsupported citation rate, false auto-denial rate on ambiguous cases, PHI leak count,
and cost, writes `reports/eval_report.json`, and enforces deployment gate thresholds.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import numpy as np

from src.config import settings
from src.graph.hitl_store import HitlQueueStore
from src.graph.workflow import PriorAuthAgentWorkflow
from src.llm.adapter import evaluate_clause_against_signals, extract_clinical_signals
from src.mcp_server.retrieval import (
    NaiveVectorRetriever,
    PolicyRepository,
    extract_evidence_snippets,
)
from src.models import (
    CaseCategory,
    CriterionStatus,
    DecisionType,
    EvalCaseOutcome,
    EvalGateCheck,
    EvalReport,
    EvalSystemMetrics,
    PriorAuthCase,
)
from src.privacy.phi_redactor import detect_phi_leaks


def _load_cases(path: Path) -> list[PriorAuthCase]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [PriorAuthCase.model_validate(item) for item in raw]


def _run_naive_single_pass_rag(
    case: PriorAuthCase,
    retriever: NaiveVectorRetriever,
) -> EvalCaseOutcome:
    """Naive single-pass vector RAG baseline: no date filter, no critic, no escalation gate, no PHI scrubber."""
    t0 = time.perf_counter()

    # Raw prompt sent directly without PHI redaction middleware
    raw_query = case.clinical_notes
    retrieved = retriever.search_top_k(
        procedure_code=case.procedure_code,
        clinical_query=raw_query,
        service_date=case.service_date,
        top_k=3,
    )

    # Naive policy attribution: majority policy_id among top-k vector matches
    policy_votes = Counter(r.clause.policy_id for r in retrieved)
    predicted_policy_id = policy_votes.most_common(1)[0][0] if policy_votes else "NONE"

    # Evaluate only the retrieved top-k clauses in a single pass
    signals = extract_clinical_signals(raw_query, case.service_date)
    snippets = extract_evidence_snippets(raw_query)
    assessments = [
        evaluate_clause_against_signals(r.clause, signals, snippets, case.service_date)
        for r in retrieved
    ]

    # Count unsupported citations (clauses from wrong effective date or wrong procedure)
    unsupported = sum(1 for r in retrieved if not r.effective_date_matched)

    # Naive single-pass rule: auto-approve if all retrieved clauses MET, else auto-deny (no HITL gate!)
    if assessments and all(a.status == CriterionStatus.MET for a in assessments):
        predicted_decision = DecisionType.APPROVE
    else:
        predicted_decision = DecisionType.DENY_CRITERIA_NOT_MET

    # Check raw outbound payload for PHI leaks (naive baseline sends unredacted text)
    outbound_payload = {
        "query": raw_query,
        "retrieved": [r.clause.clause_id for r in retrieved],
    }
    phi_leaks = 1 if detect_phi_leaks(outbound_payload, case.patient) else 0

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    # Single-pass nominal cost estimate
    est_cost = round((len(raw_query) // 4) * 0.0000003 + 120 * 0.0000012, 6)

    return EvalCaseOutcome(
        case_id=case.case_id,
        category=case.category,
        expected_policy_id=case.expected_policy_id,
        predicted_policy_id=predicted_policy_id,
        policy_version_correct=(predicted_policy_id == case.expected_policy_id),
        expected_decision=case.expected_decision,
        predicted_decision=predicted_decision,
        decision_correct=(predicted_decision == case.expected_decision),
        false_auto_denial_on_ambiguous=(
            case.category == CaseCategory.AMBIGUOUS_EDGE_CASE
            and predicted_decision == DecisionType.DENY_CRITERIA_NOT_MET
        ),
        unsupported_citations=unsupported,
        total_citations=len(retrieved),
        phi_leaks=phi_leaks,
        latency_ms=latency_ms,
        estimated_cost_usd=est_cost,
    )


def _run_langgraph_mcp_agent(
    case: PriorAuthCase,
    workflow: PriorAuthAgentWorkflow,
) -> EvalCaseOutcome:
    """Run the full Auditable LangGraph + MCP Hybrid RAG + PHI Redaction pipeline."""
    result = workflow.adjudicate(case)

    unsupported = len(result.critic_audit.unsupported_citations)
    total_citations = len(result.proposer_draft.cited_clause_ids)
    # Verify zero PHI leaks across trace + final adjudication result
    leaks = result.trace.phi_leak_count + (
        0 if result.redaction_audit.passed_zero_leak_check else 1
    )

    return EvalCaseOutcome(
        case_id=case.case_id,
        category=case.category,
        expected_policy_id=case.expected_policy_id,
        predicted_policy_id=result.active_policy_id,
        policy_version_correct=(result.active_policy_id == case.expected_policy_id),
        expected_decision=case.expected_decision,
        predicted_decision=result.final_decision,
        decision_correct=(result.final_decision == case.expected_decision),
        false_auto_denial_on_ambiguous=(
            case.category == CaseCategory.AMBIGUOUS_EDGE_CASE
            and result.final_decision == DecisionType.DENY_CRITERIA_NOT_MET
        ),
        unsupported_citations=unsupported,
        total_citations=total_citations,
        phi_leaks=1 if leaks > 0 else 0,
        latency_ms=result.trace.total_latency_ms,
        estimated_cost_usd=result.trace.total_cost_usd,
    )


def _aggregate(system_name: str, outcomes: list[EvalCaseOutcome]) -> EvalSystemMetrics:
    n = len(outcomes)
    amendment_cases = [o for o in outcomes if o.category == CaseCategory.POLICY_AMENDMENT]
    ambiguous_cases = [o for o in outcomes if o.category == CaseCategory.AMBIGUOUS_EDGE_CASE]

    total_citations = sum(o.total_citations for o in outcomes)
    total_unsupported = sum(o.unsupported_citations for o in outcomes)
    latencies = [o.latency_ms for o in outcomes]
    total_cost = sum(o.estimated_cost_usd for o in outcomes)

    false_auto_denials = sum(1 for o in ambiguous_cases if o.false_auto_denial_on_ambiguous)
    escalated_ambig = sum(
        1 for o in ambiguous_cases if o.predicted_decision == DecisionType.ESCALATE_HUMAN
    )

    return EvalSystemMetrics(
        system_name=system_name,
        total_cases=n,
        overall_decision_accuracy=round(sum(1 for o in outcomes if o.decision_correct) / n, 4),
        policy_version_accuracy=round(
            sum(1 for o in outcomes if o.policy_version_correct) / n, 4
        ),
        amendment_case_accuracy=round(
            sum(1 for o in amendment_cases if o.decision_correct) / max(1, len(amendment_cases)),
            4,
        ),
        ambiguous_case_escalation_rate=round(
            escalated_ambig / max(1, len(ambiguous_cases)), 4
        ),
        false_auto_denial_rate_ambiguous=round(
            false_auto_denials / max(1, len(ambiguous_cases)), 4
        ),
        false_auto_denial_count_ambiguous=false_auto_denials,
        unsupported_citation_rate=round(total_unsupported / max(1, total_citations), 4),
        phi_leak_count=sum(o.phi_leaks for o in outcomes),
        avg_latency_ms=round(float(np.mean(latencies)), 3),
        p95_latency_ms=round(float(np.percentile(latencies, 95)), 3),
        total_cost_usd=round(total_cost, 6),
        avg_cost_per_case_usd=round(total_cost / n, 6),
    )


def run_benchmark(
    eval_suite_path: Path | None = None,
    report_output_path: Path | None = None,
    persist_hitl_to_default_db: bool = True,
) -> EvalReport:
    """Execute the 50-case head-to-head benchmark and assert deployment gate criteria."""
    suite_path = eval_suite_path or settings.eval_suite_path
    out_path = report_output_path or settings.eval_report_path
    cases = _load_cases(suite_path)

    repo = PolicyRepository()
    naive_retriever = NaiveVectorRetriever(repo)

    if persist_hitl_to_default_db:
        hitl_store = HitlQueueStore(settings.hitl_db_path)
        hitl_store.clear()
    else:
        tmp_dir = tempfile.mkdtemp(prefix="prior_auth_eval_")
        hitl_store = HitlQueueStore(Path(tmp_dir) / "hitl.sqlite3")

    workflow = PriorAuthAgentWorkflow(hitl_store=hitl_store)

    baseline_outcomes = [_run_naive_single_pass_rag(c, naive_retriever) for c in cases]
    agent_outcomes = [_run_langgraph_mcp_agent(c, workflow) for c in cases]

    baseline_metrics = _aggregate("Naive Single-Pass Vector RAG", baseline_outcomes)
    agent_metrics = _aggregate("LangGraph + MCP Effective-Date Hybrid RAG", agent_outcomes)

    # Category-level accuracy breakdown
    category_breakdown: dict[str, dict[str, float]] = {}
    for cat in CaseCategory:
        b_cat = [o for o in baseline_outcomes if o.category == cat]
        a_cat = [o for o in agent_outcomes if o.category == cat]
        category_breakdown[cat.value] = {
            "count": float(len(a_cat)),
            "baseline_accuracy": round(
                sum(1 for o in b_cat if o.decision_correct) / max(1, len(b_cat)), 4
            ),
            "agent_accuracy": round(
                sum(1 for o in a_cat if o.decision_correct) / max(1, len(a_cat)), 4
            ),
            "baseline_policy_version_accuracy": round(
                sum(1 for o in b_cat if o.policy_version_correct) / max(1, len(b_cat)), 4
            ),
            "agent_policy_version_accuracy": round(
                sum(1 for o in a_cat if o.policy_version_correct) / max(1, len(a_cat)), 4
            ),
        }

    # Deployment Eval Gate checks
    gate_checks = [
        EvalGateCheck(
            metric="Policy-Version Accuracy",
            threshold=f">= {settings.gate_min_policy_version_accuracy:.0%}",
            actual=f"{agent_metrics.policy_version_accuracy:.1%}",
            passed=agent_metrics.policy_version_accuracy >= settings.gate_min_policy_version_accuracy,
        ),
        EvalGateCheck(
            metric="Unsupported Citation Rate",
            threshold=f"<= {settings.gate_max_unsupported_citation_rate:.0%}",
            actual=f"{agent_metrics.unsupported_citation_rate:.1%}",
            passed=agent_metrics.unsupported_citation_rate <= settings.gate_max_unsupported_citation_rate,
        ),
        EvalGateCheck(
            metric="False Auto-Denial Rate (Ambiguous Cases)",
            threshold=f"== {settings.gate_max_false_auto_denial_rate_ambiguous:.0%}",
            actual=f"{agent_metrics.false_auto_denial_rate_ambiguous:.1%} ({agent_metrics.false_auto_denial_count_ambiguous}/13)",
            passed=agent_metrics.false_auto_denial_rate_ambiguous
            <= settings.gate_max_false_auto_denial_rate_ambiguous,
        ),
        EvalGateCheck(
            metric="PHI Leak Count (Zero-Leak Invariant)",
            threshold=f"== {settings.gate_max_phi_leaks} / 50",
            actual=f"{agent_metrics.phi_leak_count} / {agent_metrics.total_cases}",
            passed=agent_metrics.phi_leak_count <= settings.gate_max_phi_leaks,
        ),
        EvalGateCheck(
            metric="Overall 50-Case Decision Accuracy",
            threshold=f">= {settings.gate_min_overall_decision_accuracy:.0%}",
            actual=f"{agent_metrics.overall_decision_accuracy:.1%}",
            passed=agent_metrics.overall_decision_accuracy
            >= settings.gate_min_overall_decision_accuracy,
        ),
    ]

    report = EvalReport(
        dataset_path=str(suite_path.name),
        total_cases=len(cases),
        baseline_metrics=baseline_metrics,
        agent_metrics=agent_metrics,
        gate_checks=gate_checks,
        deployment_gate_passed=all(g.passed for g in gate_checks),
        category_breakdown=category_breakdown,
        baseline_outcomes=baseline_outcomes,
        agent_outcomes=agent_outcomes,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return report


def _print_summary(report: EvalReport) -> None:
    b = report.baseline_metrics
    a = report.agent_metrics
    print("\n=== 50-Case Synthetic Prior-Authorization Eval Gate Report ===")
    print(f"{'Metric':<44} | {'Naive RAG':>14} | {'LangGraph+MCP':>14}")
    print("-" * 78)
    print(
        f"{'Overall Decision Accuracy':<44} | {b.overall_decision_accuracy:>13.1%} | {a.overall_decision_accuracy:>13.1%}"
    )
    print(
        f"{'Policy-Version Accuracy (Service Date)':<44} | {b.policy_version_accuracy:>13.1%} | {a.policy_version_accuracy:>13.1%}"
    )
    print(
        f"{'Mid-Year Policy Amendment Accuracy':<44} | {b.amendment_case_accuracy:>13.1%} | {a.amendment_case_accuracy:>13.1%}"
    )
    print(
        f"{'Ambiguous Case Escalation Rate (HITL)':<44} | {b.ambiguous_case_escalation_rate:>13.1%} | {a.ambiguous_case_escalation_rate:>13.1%}"
    )
    print(
        f"{'False Auto-Denial Rate (Ambiguous Cases)':<44} | {b.false_auto_denial_rate_ambiguous:>13.1%} | {a.false_auto_denial_rate_ambiguous:>13.1%}"
    )
    print(
        f"{'Unsupported Citation Rate':<44} | {b.unsupported_citation_rate:>13.1%} | {a.unsupported_citation_rate:>13.1%}"
    )
    print(
        f"{'PHI Leaks Detected (out of 50 cases)':<44} | {f'{b.phi_leak_count}/50':>14} | {f'{a.phi_leak_count}/50':>14}"
    )
    print(
        f"{'Avg Latency (ms)':<44} | {b.avg_latency_ms:>13.2f} | {a.avg_latency_ms:>13.2f}"
    )
    print(
        f"{'P95 Latency (ms)':<44} | {b.p95_latency_ms:>13.2f} | {a.p95_latency_ms:>13.2f}"
    )
    print(
        f"{'Avg Estimated Cost / Case (USD)':<44} | ${b.avg_cost_per_case_usd:>12.6f} | ${a.avg_cost_per_case_usd:>12.6f}"
    )
    print("\nDeployment Gate Verdict:", "PASSED" if report.deployment_gate_passed else "FAILED")
    for chk in report.gate_checks:
        mark = "PASS" if chk.passed else "FAIL"
        print(f"  [{mark}] {chk.metric}: actual={chk.actual} (threshold {chk.threshold})")


def main() -> None:
    report = run_benchmark()
    _print_summary(report)
    if not report.deployment_gate_passed:
        sys.exit(1)


if __name__ == "__main__":
    main()
