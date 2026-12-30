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
from decimal import Decimal, InvalidOperation
import hashlib
from typing import Any

from panfeng.stop.policy import StopPolicyAdjustment

_TABLE = "stop_state_history"
_ADJUSTMENTS_TABLE = "stop_policy_adjustments"
_VALID_ADJUSTMENT_FIELDS = frozenset(
    {"warning_price", "structural_stop", "disaster_stop"}
)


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


def _parse_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return dec if dec.is_finite() else None


def record_policy_adjustment(
    connection: Any,
    *,
    account_id: str,
    symbol: str,
    position_role: str,
    adjustment: StopPolicyAdjustment,
    adjusted_at: datetime | None = None,
) -> str:
    """Append one stop-policy line adjustment; returns the adjustment id."""
    for name, value in (
        ("account_id", account_id),
        ("symbol", symbol),
        ("position_role", position_role),
        ("stop_policy_id", adjustment.stop_policy_id),
        ("reason", adjustment.reason),
    ):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} must be a non-empty string")
    if adjustment.field not in _VALID_ADJUSTMENT_FIELDS:
        raise ValueError(
            f"field must be one of {sorted(_VALID_ADJUSTMENT_FIELDS)}, got {adjustment.field!r}"
        )
    if adjusted_at is not None:
        stamp = adjusted_at
    else:
        parsed = datetime.fromisoformat(adjustment.adjusted_at.replace("Z", "+00:00"))
        stamp = parsed
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("adjusted_at must be timezone-aware")

    prev_str = str(adjustment.previous_value)
    new_str = str(adjustment.new_value)
    adjustment_id = hashlib.sha256(
        "|".join(
            (
                account_id,
                symbol,
                position_role,
                adjustment.stop_policy_id,
                adjustment.field,
                prev_str,
                new_str,
                stamp.astimezone(timezone.utc).isoformat(),
                adjustment.reason,
            )
        ).encode("utf-8")
    ).hexdigest()
    connection.execute(
        f"""INSERT OR IGNORE INTO {_ADJUSTMENTS_TABLE}
        (adjustment_id, account_id, symbol, position_role, stop_policy_id,
         field, previous_value, new_value, reason, adjusted_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            adjustment_id,
            account_id,
            symbol,
            position_role,
            adjustment.stop_policy_id,
            adjustment.field,
            prev_str,
            new_str,
            adjustment.reason,
            stamp,
        ],
    )
    return adjustment_id


def latest_policy_lines(
    connection: Any,
    *,
    account_id: str,
    symbol: str,
    position_role: str,
    since: datetime | None = None,
    until: datetime | None = None,
) -> dict[str, Decimal]:
    """Return active raised stop lines within the current open-lot lifecycle.

    For ``structural_stop``, returns the maximum recorded value (monotonic
    up-only invariant).  For ``warning_price`` and ``disaster_stop``, returns
    the latest recorded value within ``[since, until]`` (open on omitted bounds).
    """
    if since is not None and (since.tzinfo is None or since.utcoffset() is None):
        raise ValueError("since must be timezone-aware")
    if until is not None and (until.tzinfo is None or until.utcoffset() is None):
        raise ValueError("until must be timezone-aware")
    params: list[Any] = [account_id, symbol, position_role]
    where = "WHERE account_id = ? AND symbol = ? AND position_role = ?"
    if since is not None:
        where += " AND adjusted_at >= ?"
        params.append(since)
    if until is not None:
        where += " AND adjusted_at <= ?"
        params.append(until)
    rows = connection.execute(
        f"""SELECT field, new_value
            FROM {_ADJUSTMENTS_TABLE}
            {where}
            ORDER BY adjusted_at ASC, adjustment_id ASC""",
        params,
    ).fetchall()
    lines: dict[str, Decimal] = {}
    for field, raw_value in rows:
        dec = _parse_decimal(raw_value)
        if dec is None or dec <= 0:
            continue
        if field == "structural_stop":
            existing = lines.get(field)
            if existing is None or dec > existing:
                lines[field] = dec
        elif field in _VALID_ADJUSTMENT_FIELDS:
            lines[field] = dec
    return lines


def list_policy_adjustments(
    connection: Any,
    *,
    account_id: str | None = None,
    symbol: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """List persisted stop-policy adjustments newest-first."""
    clauses: list[str] = []
    params: list[Any] = []
    if account_id:
        clauses.append("account_id = ?")
        params.append(account_id)
    if symbol:
        clauses.append("symbol = ?")
        params.append(symbol)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)
    rows = connection.execute(
        f"""SELECT adjustment_id, account_id, symbol, position_role,
                   stop_policy_id, field, previous_value, new_value,
                   reason, CAST(adjusted_at AS VARCHAR)
            FROM {_ADJUSTMENTS_TABLE}
            {where}
            ORDER BY adjusted_at DESC, adjustment_id DESC
            LIMIT ?""",
        params,
    ).fetchall()
    return [
        {
            "adjustment_id": row[0],
            "account_id": row[1],
            "symbol": row[2],
            "position_role": row[3],
            "stop_policy_id": row[4],
            "field": row[5],
            "previous_value": row[6],
            "new_value": row[7],
            "reason": row[8],
            "adjusted_at": row[9],
        }
        for row in rows
    ]
