from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCORE_FIELDS = (
    "pronunciation_accuracy",
    "grammar_accuracy",
    "naturalness",
    "lyrical_meaning",
    "cultural_authenticity",
    "emotional_expression",
    "vocal_quality",
    "instrument_authenticity",
    "rhythm_accuracy",
    "melody_quality",
    "song_structure",
    "audio_quality",
    "originality",
)
OUTPUT_HASH = re.compile(r"^[a-f0-9]{64}$")
LOW_QUALITY_THRESHOLD = 60


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("""
        CREATE TABLE IF NOT EXISTS human_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            output_sha256 TEXT NOT NULL,
            reviewer_id TEXT NOT NULL,
            consent_record_id TEXT NOT NULL,
            scores_json TEXT NOT NULL,
            flagged_for_review INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            review_state TEXT NOT NULL DEFAULT 'pending_manual_review',
            reviewed_by TEXT,
            review_note TEXT,
            reviewed_at TEXT
        )
    """)
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(human_feedback)")}
    for column in ("reviewed_by", "review_note", "reviewed_at"):
        if column not in columns:
            connection.execute(f"ALTER TABLE human_feedback ADD COLUMN {column} TEXT")
    return connection


@contextmanager
def _database(path: Path) -> Iterator[sqlite3.Connection]:
    connection = _connect(path)
    try:
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def record_feedback(
    path: Path,
    output_sha256: str,
    reviewer_id: str,
    consent_record_id: str,
    scores: dict[str, int],
    consent_verified: bool,
) -> dict[str, Any]:
    if not OUTPUT_HASH.fullmatch(output_sha256):
        raise ValueError("output_sha256 must be a lowercase SHA-256 hex digest.")
    if not reviewer_id.strip() or not consent_record_id.strip():
        raise ValueError("reviewer_id and consent_record_id are required.")
    if consent_verified is not True:
        raise ValueError("Training-use consent for human feedback must be verified.")
    if set(scores) != set(SCORE_FIELDS):
        raise ValueError(f"scores must contain exactly: {', '.join(SCORE_FIELDS)}.")
    if any(isinstance(score, bool) or not isinstance(score, int) or not 1 <= score <= 100 for score in scores.values()):
        raise ValueError("Every feedback score must be an integer from 1 to 100.")

    flagged = min(scores.values()) < LOW_QUALITY_THRESHOLD
    created_at = datetime.now(timezone.utc).isoformat()
    with _database(path) as connection:
        cursor = connection.execute(
            "INSERT INTO human_feedback (output_sha256, reviewer_id, consent_record_id, scores_json, flagged_for_review, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (output_sha256, reviewer_id.strip(), consent_record_id.strip(), json.dumps(scores, sort_keys=True), int(flagged), created_at),
        )
        feedback_id = cursor.lastrowid
    return {
        "id": feedback_id,
        "output_sha256": output_sha256,
        "flagged_for_review": flagged,
        "review_state": "pending_manual_review",
        "training_ingested": False,
        "created_at": created_at,
    }


def feedback_summary(path: Path) -> dict[str, int]:
    with _database(path) as connection:
        rows = connection.execute(
            "SELECT review_state, COUNT(*) AS count FROM human_feedback GROUP BY review_state"
        ).fetchall()
        flagged = connection.execute("SELECT COUNT(*) FROM human_feedback WHERE flagged_for_review = 1").fetchone()[0]
    counts = {row["review_state"]: row["count"] for row in rows}
    return {
        "total": sum(counts.values()),
        "pending_manual_review": counts.get("pending_manual_review", 0),
        "flagged": flagged,
    }


def list_feedback(path: Path, limit: int = 50) -> list[dict[str, Any]]:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100.")
    with _database(path) as connection:
        rows = connection.execute(
            "SELECT id, output_sha256, reviewer_id, scores_json, flagged_for_review, created_at, review_state, reviewed_by, review_note, reviewed_at FROM human_feedback ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "output_sha256": row["output_sha256"],
            "reviewer_id": row["reviewer_id"],
            "scores": json.loads(row["scores_json"]),
            "flagged_for_review": bool(row["flagged_for_review"]),
            "created_at": row["created_at"],
            "review_state": row["review_state"],
            "reviewed_by": row["reviewed_by"],
            "review_note": row["review_note"],
            "reviewed_at": row["reviewed_at"],
            "training_ingested": False,
        }
        for row in rows
    ]


def resolve_feedback(
    path: Path,
    feedback_id: int,
    reviewer_id: str,
    decision: str,
    review_note: str,
    consent_verified: bool,
) -> dict[str, Any]:
    if decision not in {"accept", "reject"}:
        raise ValueError("decision must be accept or reject.")
    if not reviewer_id.strip() or not review_note.strip():
        raise ValueError("A second reviewer ID and review note are required.")
    if consent_verified is not True:
        raise ValueError("Verified review consent is required.")
    reviewed_at = datetime.now(timezone.utc).isoformat()
    next_state = "accepted_for_preference_research" if decision == "accept" else "rejected_after_review"
    with _database(path) as connection:
        row = connection.execute(
            "SELECT reviewer_id, review_state FROM human_feedback WHERE id = ?",
            (feedback_id,),
        ).fetchone()
        if row is None:
            raise ValueError("Feedback record does not exist.")
        if row["review_state"] != "pending_manual_review":
            raise ValueError("Feedback record has already been reviewed.")
        if row["reviewer_id"] == reviewer_id.strip():
            raise ValueError("A different reviewer must perform the second review.")
        connection.execute(
            "UPDATE human_feedback SET review_state = ?, reviewed_by = ?, review_note = ?, reviewed_at = ? WHERE id = ?",
            (next_state, reviewer_id.strip(), review_note.strip(), reviewed_at, feedback_id),
        )
    return {
        "id": feedback_id,
        "review_state": next_state,
        "training_ingested": False,
        "reviewed_at": reviewed_at,
    }
