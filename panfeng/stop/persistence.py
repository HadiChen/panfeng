"""Stop-state persistence: append-only history + resume (design §7.3/§14).

Mirrors ``portfolio/position_state.py``: the machine is pure, persistence is
what turns "previous state" from an assumption into a record.  The store owns
the ``stop_state_history`` table (migration 019); this module is the only
read/write path, so first-trigger time can never be silently re-derived.

Resume semantics: :func:`latest_record` returns the newest row for a
(account, symbol, role, stop_policy) quadruple — the stop state lives per
role and per policy, because one symbol's core and trading lots legitimately
sit in different stop states at the same time (§2.1).
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from typing import Any

_TABLE = "stop_state_history"


def latest_record(
    connection: Any,
    *,
    account_id: str,
    symbol: str,
    position_role: str,
    stop_policy_id: str,
) -> dict[str, Any] | None:
    """Newest recorded stop-state row, or ``None`` when there is no history."""
    row = connection.execute(
        f"""SELECT record_id, state, previous_state, confidence,
                   CAST(first_triggered_at AS VARCHAR), trigger_evidence,
                   human_review_required, CAST(recorded_at AS VARCHAR)
           FROM {_TABLE}
           WHERE account_id = ? AND symbol = ? AND position_role = ?
             AND stop_policy_id = ?
           ORDER BY recorded_at DESC, record_id DESC
           LIMIT 1""",
        [account_id, symbol, position_role, stop_policy_id],
    ).fetchone()
    if row is None:
        return None
    return {
        "record_id": row[0],
        "state": row[1],
        "previous_state": row[2],
        "confidence": row[3],
        "first_triggered_at": row[4],
        "trigger_evidence": row[5],
        "human_review_required": bool(row[6]),
        "recorded_at": row[7],
    }


def record_transition(
    connection: Any,
    *,
    account_id: str,
    symbol: str,
    position_role: str,
    stop_policy_id: str,
    state: str,
    previous_state: str,
    confidence: str | None,
    first_triggered_at: datetime | None,
    trigger_evidence: str,
    human_review_required: bool,
    recorded_at: datetime | None = None,
) -> str:
    """Append one transition; returns the record id.  Never rewrites history."""
    for name, value in (
        ("account_id", account_id),
        ("symbol", symbol),
        ("position_role", position_role),
        ("stop_policy_id", stop_policy_id),
        ("state", state),
        ("trigger_evidence", trigger_evidence),
    ):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} must be a non-empty string")
    stamp = recorded_at or datetime.now(timezone.utc)
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("recorded_at must be timezone-aware")
    if first_triggered_at is not None and (
        first_triggered_at.tzinfo is None or first_triggered_at.utcoffset() is None
    ):
        raise ValueError("first_triggered_at must be timezone-aware")

    record_id = hashlib.sha256(
        "|".join(
            (
                account_id,
                symbol,
                position_role,
                stop_policy_id,
                previous_state,
                state,
                stamp.astimezone(timezone.utc).isoformat(),
                trigger_evidence,
            )
        ).encode("utf-8")
    ).hexdigest()
    connection.execute(
        f"""INSERT OR IGNORE INTO {_TABLE}
        (record_id, account_id, symbol, position_role, stop_policy_id,
         state, previous_state, confidence, first_triggered_at,
         trigger_evidence, human_review_required, recorded_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            record_id,
            account_id,
            symbol,
            position_role,
            stop_policy_id,
            state,
            previous_state,
            confidence,
            first_triggered_at,
            trigger_evidence,
            human_review_required,
            stamp,
        ],
    )
    return record_id
