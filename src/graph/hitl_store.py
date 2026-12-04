"""Persistent SQLite-backed Human-in-the-Loop (HITL) Escalation Queue."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from src.config import settings
from src.models import ClinicianReviewPacket, HitlResolutionRequest, HitlStatus


class HitlQueueStore:
    """Persistent storage for ambiguous prior-auth cases escalated for clinician review."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path or settings.hitl_db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS hitl_packets (
                    packet_id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    resolved_at TEXT,
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_hitl_case_id ON hitl_packets(case_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_hitl_status ON hitl_packets(status)"
            )

    def enqueue(self, packet: ClinicianReviewPacket) -> ClinicianReviewPacket:
        """Persist a new `ClinicianReviewPacket` into the HITL escalation queue."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO hitl_packets
                (packet_id, case_id, status, created_at, resolved_at, payload_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    packet.packet_id,
                    packet.case_id,
                    packet.status.value,
                    packet.created_at,
                    packet.resolved_at,
                    packet.model_dump_json(),
                ),
            )
        return packet

    def list_packets(self, status: HitlStatus | None = None) -> list[ClinicianReviewPacket]:
        with self._connect() as conn:
            if status is not None:
                rows = conn.execute(
                    "SELECT payload_json FROM hitl_packets WHERE status = ? ORDER BY created_at DESC",
                    (status.value,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload_json FROM hitl_packets ORDER BY created_at DESC"
                ).fetchall()
        return [ClinicianReviewPacket.model_validate_json(row["payload_json"]) for row in rows]

    def get(self, packet_id: str) -> ClinicianReviewPacket | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM hitl_packets WHERE packet_id = ? OR case_id = ? ORDER BY created_at DESC LIMIT 1",
                (packet_id, packet_id),
            ).fetchone()
        if row is None:
            return None
        return ClinicianReviewPacket.model_validate_json(row["payload_json"])

    def resolve(
        self,
        packet_id: str,
        req: HitlResolutionRequest,
    ) -> ClinicianReviewPacket | None:
        packet = self.get(packet_id)
        if packet is None:
            return None

        updated = packet.model_copy(
            update={
                "status": HitlStatus(req.resolution),
                "clinician_reviewer": req.reviewer,
                "clinician_notes": req.notes,
                "resolved_at": datetime.now(UTC).isoformat(),
            }
        )
        self.enqueue(updated)
        return updated

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM hitl_packets")
