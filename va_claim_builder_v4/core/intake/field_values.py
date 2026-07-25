from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

from core.claims import ClaimManager
from core.projects import ProjectInfo


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


CLAIM_FIELD_VALUE_SCHEMA = """
CREATE TABLE IF NOT EXISTS claim_field_values (
    value_id TEXT PRIMARY KEY,
    claim_id TEXT NOT NULL,
    field_name TEXT NOT NULL,
    value_text TEXT NOT NULL,
    value_state TEXT NOT NULL DEFAULT 'pending',
    source_document_id TEXT,
    source_evidence_ids_json TEXT NOT NULL DEFAULT '[]',
    source_page INTEGER,
    confidence REAL NOT NULL DEFAULT 0,
    extraction_method TEXT NOT NULL DEFAULT 'local-rules',
    conflict_status TEXT NOT NULL DEFAULT 'none',
    fingerprint TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(claim_id, field_name, fingerprint),
    FOREIGN KEY(claim_id) REFERENCES claims(claim_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS workspace_staleness (
    claim_id TEXT NOT NULL,
    workspace TEXT NOT NULL,
    stale INTEGER NOT NULL DEFAULT 1,
    reason TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    PRIMARY KEY(claim_id, workspace),
    FOREIGN KEY(claim_id) REFERENCES claims(claim_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_claim_field_review
    ON claim_field_values(claim_id, value_state, field_name, updated_at);
CREATE INDEX IF NOT EXISTS idx_claim_field_source
    ON claim_field_values(source_document_id, value_state);
CREATE INDEX IF NOT EXISTS idx_workspace_stale
    ON workspace_staleness(workspace, stale, updated_at);
"""


CLAIM_COLUMN_FIELDS = {
    "condition_name",
    "claim_type",
    "secondary_to",
    "description",
    "service_event",
    "current_diagnosis",
    "symptoms",
    "notes",
}

FIELD_LABELS = {
    "condition_name": "Condition",
    "normalized_condition": "Normalized condition",
    "claim_type": "Claim type",
    "primary_condition": "Primary condition",
    "secondary_to": "Secondary to condition",
    "direct_service_connection": "Direct service connection",
    "secondary_service_connection": "Secondary service connection",
    "aggravation": "Aggravation",
    "service_event": "Service event / injury / exposure",
    "onset": "Onset",
    "description": "Claim description",
    "current_diagnosis": "Current diagnosis",
    "diagnosis_codes": "Diagnosis codes",
    "diagnosis_dates": "Diagnosis dates",
    "providers": "Providers",
    "facilities": "Facilities",
    "specialty": "Specialty",
    "symptoms": "Symptoms and functional impact",
    "treatment_history": "Treatment history",
    "medications": "Medications",
    "imaging": "Imaging",
    "laboratory_testing": "Laboratory testing",
    "procedures": "Procedures",
    "chronicity": "Chronicity",
    "continuity": "Continuity",
    "functional_impact": "Functional impact",
    "occupational_impact": "Occupational impact",
    "favorable_evidence": "Favorable evidence",
    "contradictory_evidence": "Contradictory evidence",
    "supporting_documents": "Supporting documents",
}


@dataclass(frozen=True, slots=True)
class FieldValue:
    value_id: str
    claim_id: str
    field_name: str
    value_text: str
    value_state: str
    source_document_id: str | None
    source_evidence_ids: tuple[str, ...]
    source_page: int | None
    confidence: float
    extraction_method: str
    conflict_status: str
    fingerprint: str
    created_at: str
    updated_at: str


class ClaimFieldValueManager:
    """Versioned, provenance-aware values shown directly in claim forms."""

    STATES = {"pending", "accepted", "confirmed", "rejected", "superseded"}

    def __init__(self, project: ProjectInfo):
        self.project = project
        with self._connect() as connection:
            connection.executescript(CLAIM_FIELD_VALUE_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.project.database_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def add_pending(
        self,
        claim_id: str,
        field_name: str,
        value: str,
        *,
        document_id: str | None = None,
        evidence_ids: Iterable[str] = (),
        source_page: int | None = None,
        confidence: float = 0.0,
        extraction_method: str = "local-rules",
    ) -> FieldValue | None:
        text = str(value).strip()
        if not text:
            return None
        fingerprint = hashlib.sha256(
            json.dumps(
                [claim_id, field_name, text, document_id, source_page],
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest()
        now = _now()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT value_id, value_state FROM claim_field_values "
                "WHERE claim_id=? AND field_name=? AND fingerprint=?",
                (claim_id, field_name, fingerprint),
            ).fetchone()
            if row:
                if row["value_state"] == "pending":
                    connection.execute(
                        "UPDATE claim_field_values SET confidence=?, extraction_method=?, "
                        "source_evidence_ids_json=?, updated_at=? WHERE value_id=?",
                        (
                            max(0.0, min(1.0, float(confidence))),
                            extraction_method,
                            json.dumps(sorted(set(evidence_ids))),
                            now,
                            row["value_id"],
                        ),
                    )
                return self.get(row["value_id"])
            conflict = "conflict" if self._confirmed_text(connection, claim_id, field_name) else "none"
            value_id = str(uuid.uuid4())
            connection.execute(
                """INSERT INTO claim_field_values(
                    value_id,claim_id,field_name,value_text,value_state,source_document_id,
                    source_evidence_ids_json,source_page,confidence,extraction_method,
                    conflict_status,fingerprint,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    value_id,
                    claim_id,
                    field_name,
                    text,
                    "pending",
                    document_id,
                    json.dumps(sorted(set(evidence_ids))),
                    source_page,
                    max(0.0, min(1.0, float(confidence))),
                    extraction_method,
                    conflict,
                    fingerprint,
                    now,
                    now,
                ),
            )
        return self.get(value_id)

    def record_confirmed(self, claim_id: str, field_name: str, value: str) -> FieldValue | None:
        text = str(value).strip()
        if not text:
            return None
        fingerprint = hashlib.sha256(
            json.dumps([claim_id, field_name, text, "confirmed"]).encode("utf-8")
        ).hexdigest()
        now = _now()
        with self._connect() as connection:
            connection.execute(
                "UPDATE claim_field_values SET value_state='superseded',updated_at=? "
                "WHERE claim_id=? AND field_name=? AND value_state='confirmed'",
                (now, claim_id, field_name),
            )
            row = connection.execute(
                "SELECT value_id FROM claim_field_values WHERE claim_id=? AND field_name=? AND fingerprint=?",
                (claim_id, field_name, fingerprint),
            ).fetchone()
            if row:
                connection.execute(
                    "UPDATE claim_field_values SET value_state='confirmed',conflict_status='none',updated_at=? "
                    "WHERE value_id=?",
                    (now, row["value_id"]),
                )
                value_id = row["value_id"]
            else:
                value_id = str(uuid.uuid4())
                connection.execute(
                    """INSERT INTO claim_field_values VALUES(
                        ?,?,?,?,'confirmed',NULL,'[]',NULL,1,'user-entry','none',?,?,?
                    )""",
                    (value_id, claim_id, field_name, text, fingerprint, now, now),
                )
            connection.execute(
                "UPDATE claim_field_values SET conflict_status='conflict',updated_at=? "
                "WHERE claim_id=? AND field_name=? AND value_state='pending' AND value_text<>?",
                (now, claim_id, field_name, text),
            )
        return self.get(value_id)

    def get(self, value_id: str) -> FieldValue:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM claim_field_values WHERE value_id=?", (value_id,)
            ).fetchone()
        if row is None:
            raise KeyError(value_id)
        return self._row(row)

    def list(
        self,
        *,
        claim_id: str | None = None,
        state: str = "",
        field_name: str = "",
    ) -> list[FieldValue]:
        query = "SELECT * FROM claim_field_values WHERE 1=1"
        args: list[object] = []
        if claim_id:
            query += " AND claim_id=?"
            args.append(claim_id)
        if state:
            query += " AND value_state=?"
            args.append(state)
        if field_name:
            query += " AND field_name=?"
            args.append(field_name)
        query += (
            " ORDER BY CASE value_state WHEN 'confirmed' THEN 0 WHEN 'accepted' THEN 1 "
            "WHEN 'pending' THEN 2 ELSE 3 END, confidence DESC, updated_at DESC"
        )
        with self._connect() as connection:
            return [self._row(row) for row in connection.execute(query, args)]

    def pending(self, claim_id: str | None = None) -> list[FieldValue]:
        return self.list(claim_id=claim_id, state="pending")

    def decide(self, value_id: str, state: str) -> FieldValue:
        if state not in {"accepted", "rejected", "pending"}:
            raise ValueError(state)
        item = self.get(value_id)
        now = _now()
        conflict = item.conflict_status
        if state == "accepted":
            with self._connect() as connection:
                confirmed = self._confirmed_text(connection, item.claim_id, item.field_name)
                if confirmed and confirmed.strip() != item.value_text.strip():
                    conflict = "blocked_by_confirmed"
                    state = "pending"
                else:
                    if item.field_name in CLAIM_COLUMN_FIELDS:
                        current = ClaimManager(self.project).get(item.claim_id)
                        existing = str(getattr(current, item.field_name, "")).strip()
                        if existing and existing != item.value_text:
                            conflict = "blocked_by_confirmed"
                            state = "pending"
                        elif not existing:
                            ClaimManager(self.project).update(
                                item.claim_id, **{item.field_name: item.value_text}
                            )
                    if state == "accepted":
                        connection.execute(
                            "UPDATE claim_field_values SET value_state='superseded',updated_at=? "
                            "WHERE claim_id=? AND field_name=? AND value_state='accepted' AND value_id<>?",
                            (now, item.claim_id, item.field_name, item.value_id),
                        )
        with self._connect() as connection:
            connection.execute(
                "UPDATE claim_field_values SET value_state=?,conflict_status=?,updated_at=? WHERE value_id=?",
                (state, conflict, now, value_id),
            )
        if state == "accepted":
            self.mark_downstream_stale(item.claim_id, f"{FIELD_LABELS.get(item.field_name, item.field_name)} changed")
        return self.get(value_id)

    def accept_non_conflicting(
        self, claim_id: str, value_ids: Iterable[str] | None = None
    ) -> dict[str, int]:
        selected = set(value_ids or ())
        pending = [
            item for item in self.pending(claim_id)
            if not selected or item.value_id in selected
        ]
        result = {"accepted": 0, "conflicts": 0, "skipped": 0}
        seen_fields: set[str] = set()
        for item in pending:
            if item.field_name in seen_fields:
                result["skipped"] += 1
                continue
            seen_fields.add(item.field_name)
            decided = self.decide(item.value_id, "accepted")
            if decided.value_state == "accepted":
                result["accepted"] += 1
            else:
                result["conflicts"] += 1
        return result

    def best(self, claim_id: str, field_name: str) -> FieldValue | None:
        rows = self.list(claim_id=claim_id, field_name=field_name)
        return next(
            (row for row in rows if row.value_state in {"confirmed", "accepted", "pending"}),
            None,
        )

    def mark_downstream_stale(self, claim_id: str, reason: str) -> None:
        now = _now()
        with self._connect() as connection:
            connection.executemany(
                """INSERT INTO workspace_staleness VALUES(?,?,1,?,?)
                ON CONFLICT(claim_id,workspace) DO UPDATE SET
                    stale=1,reason=excluded.reason,updated_at=excluded.updated_at""",
                [
                    (claim_id, workspace, reason, now)
                    for workspace in ("rating_strategy", "claim_optimizer", "submission_builder")
                ],
            )

    def stale_workspaces(self, claim_id: str | None = None) -> list[dict]:
        query = "SELECT * FROM workspace_staleness WHERE stale=1"
        args: list[str] = []
        if claim_id:
            query += " AND claim_id=?"
            args.append(claim_id)
        query += " ORDER BY updated_at DESC"
        with self._connect() as connection:
            return [dict(row) for row in connection.execute(query, args)]

    @staticmethod
    def _confirmed_text(
        connection: sqlite3.Connection, claim_id: str, field_name: str
    ) -> str:
        row = connection.execute(
            "SELECT value_text FROM claim_field_values "
            "WHERE claim_id=? AND field_name=? AND value_state='confirmed' "
            "ORDER BY updated_at DESC LIMIT 1",
            (claim_id, field_name),
        ).fetchone()
        return str(row[0]) if row else ""

    @staticmethod
    def _row(row: sqlite3.Row) -> FieldValue:
        return FieldValue(
            row["value_id"],
            row["claim_id"],
            row["field_name"],
            row["value_text"],
            row["value_state"],
            row["source_document_id"],
            tuple(json.loads(row["source_evidence_ids_json"] or "[]")),
            row["source_page"],
            float(row["confidence"]),
            row["extraction_method"],
            row["conflict_status"],
            row["fingerprint"],
            row["created_at"],
            row["updated_at"],
        )
