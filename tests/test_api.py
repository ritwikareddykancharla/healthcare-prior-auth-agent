"""Integration tests for FastAPI endpoints, HITL resolution, OTel traces, and zero-PHI-leak API."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.api.main import create_app
from src.models import PriorAuthCase
from src.privacy.phi_redactor import detect_phi_leaks


def test_full_api_lifecycle(tmp_path: Path, cases_by_id: dict[str, PriorAuthCase]) -> None:
    app = create_app(
        hitl_db_path=tmp_path / "api_hitl.sqlite3",
        eval_report_path=tmp_path / "api_eval_report.json",
    )
    client = TestClient(app)

    # 1. Health endpoint
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["loaded_cases"] == 50

    # 2. List cases (must contain zero raw PHI!)
    cases_resp = client.get("/api/v1/cases")
    assert cases_resp.status_code == 200
    cases_list = cases_resp.json()
    assert len(cases_list) == 50
    for c_summary in cases_list[:5]:
        raw_case = cases_by_id[c_summary["case_id"]]
        assert detect_phi_leaks(c_summary, raw_case.patient) == []

    # 3. Adjudicate clear approval case
    adj_ok = client.post("/api/v1/cases/SYNTHETIC-PA-001/adjudicate")
    assert adj_ok.status_code == 200
    ok_body = adj_ok.json()
    assert ok_body["final_decision"] == "APPROVE"
    assert ok_body["escalated_to_hitl"] is False
    assert ok_body["trace"]["phi_leak_count"] == 0
    assert detect_phi_leaks(ok_body, cases_by_id["SYNTHETIC-PA-001"].patient) == []

    # 4. Retrieve trace by trace_id and case_id
    tr_resp = client.get(f"/api/v1/traces/{ok_body['trace_id']}")
    assert tr_resp.status_code == 200
    tr_body = tr_resp.json()
    assert tr_body["case_id"] == "SYNTHETIC-PA-001"
    nodes_seen = {s["node"] for s in tr_body["spans"]}
    assert {"phi_redact", "mcp_retrieval", "proposer", "critic", "escalation_gate"} <= nodes_seen

    # 5. Adjudicate ambiguous case -> MUST escalate to HITL queue
    adj_amb = client.post("/api/v1/cases/SYNTHETIC-PA-041/adjudicate")
    assert adj_amb.status_code == 200
    amb_body = adj_amb.json()
    assert amb_body["final_decision"] == "ESCALATE_HUMAN"
    assert amb_body["escalated_to_hitl"] is True
    packet_id = amb_body["hitl_packet_id"]
    assert packet_id is not None

    # 6. Fetch HITL queue and resolve packet as clinician
    q_resp = client.get("/api/v1/hitl/queue")
    assert q_resp.status_code == 200
    packets = q_resp.json()
    assert len(packets) == 1
    assert packets[0]["packet_id"] == packet_id
    assert detect_phi_leaks(packets[0], cases_by_id["SYNTHETIC-PA-041"].patient) == []

    res_resp = client.post(
        f"/api/v1/hitl/{packet_id}/resolve",
        json={
            "resolution": "CLINICIAN_APPROVED",
            "reviewer": "Dr. Taylor Medical-Director, MD",
            "notes": "Verified updated negative QuantiFERON-TB Gold result directly in EMR.",
        },
    )
    assert res_resp.status_code == 200
    assert res_resp.json()["status"] == "CLINICIAN_APPROVED"

    # 7. Eval latest endpoint
    ev_resp = client.get("/api/v1/eval/latest")
    assert ev_resp.status_code == 200
    ev_body = ev_resp.json()
    assert ev_body["total_cases"] == 50
    assert ev_body["deployment_gate_passed"] is True
    assert ev_body["agent_metrics"]["phi_leak_count"] == 0
    assert ev_body["agent_metrics"]["false_auto_denial_count_ambiguous"] == 0


def test_api_404_errors(tmp_path: Path) -> None:
    app = create_app(hitl_db_path=tmp_path / "err_hitl.sqlite3")
    client = TestClient(app)

    assert client.post("/api/v1/cases/NONEXISTENT/adjudicate").status_code == 404
    assert client.get("/api/v1/traces/NONEXISTENT").status_code == 404
    assert (
        client.post(
            "/api/v1/hitl/NONEXISTENT/resolve",
            json={"resolution": "CLINICIAN_APPROVED", "reviewer": "Dr. X", "notes": "Test note"},
        ).status_code
        == 404
    )
