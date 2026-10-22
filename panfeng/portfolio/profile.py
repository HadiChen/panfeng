"""Per-position profiles (P1-1, TODO.md:303).

The lot ledger answers "how much, at what cost, sellable when, which role".
This module answers the other half of "what is this position": the research
thesis it answers to, the planned invalidation, and the last action taken
with its date.

Two rules:

- **A missing judgement is absent, never defaulted.**  A position with no
  bound thesis reads ``None``; inventing ``"trend_following"`` would let a
  report claim a rationale nobody wrote down.
- **Only the last-action pair is derived.**  Every transaction is an action,
  so the ledger keeps that pair fresh (``sync_last_action``); the thesis and
  the invalidation are judgements that only an explicit
  ``record_profile`` call may write.

The last-action date is monotone: a late or out-of-order transaction may not
drag "last action" back into the past, because the field answers "what did we
most recently do", not "what did we do on the date this transaction carries".
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from panfeng.contracts import Side

#: Actions the ledger may derive. Anything else is a caller typo, not a new
#: kind of action.
_DERIVABLE_ACTIONS = frozenset(Side)


@dataclass(frozen=True)
class PositionProfile:
    """The current file on one held position.

    Judgement fields (``thesis_id``, ``planned_invalidation``) are ``None``
    until somebody writes them; ``last_action`` / ``last_action_date`` are
    derived from the ledger and travel together.
    """

    account_id: str
    symbol: str
    updated_at: datetime
    thesis_id: str | None = None
    planned_invalidation: str | None = None
    last_action: str | None = None
    last_action_date: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "account_id", _identity(self.account_id, "account_id"))
        object.__setattr__(self, "symbol", _identity(self.symbol, "symbol"))
        object.__setattr__(self, "updated_at", _aware(self.updated_at, "updated_at"))
        for name in ("thesis_id", "planned_invalidation", "last_action"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, _text(value, name))
        if self.last_action_date is not None:
            object.__setattr__(
                self, "last_action_date", _iso_date(self.last_action_date)
            )
        if (self.last_action is None) != (self.last_action_date is None):
            raise ValueError(
                "last_action and last_action_date must be recorded together"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "account_id": self.account_id,
            "symbol": self.symbol,
            "thesis_id": self.thesis_id,
            "planned_invalidation": self.planned_invalidation,
            "last_action": self.last_action,
            "last_action_date": self.last_action_date,
            "updated_at": self.updated_at.isoformat(),
        }


def record_profile(
    connection: Any,
    *,
    account_id: str,
    symbol: str,
    thesis_id: str | None = None,
    planned_invalidation: str | None = None,
    last_action: str | None = None,
    last_action_date: str | None = None,
    updated_at: datetime | None = None,
) -> PositionProfile:
    """Write (or correct) the profile's judgement fields, returning the result.

    Unspecified fields keep their persisted value: correcting an invalidation
    must not blank the thesis. When no row exists yet, unspecified fields stay
    ``None`` - the profile starts empty rather than defaulted.
    """

    stamp = updated_at or datetime.now(timezone.utc)
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("updated_at must be timezone-aware")
    existing = read_profile(connection, account_id=account_id, symbol=symbol)
    profile = PositionProfile(
        account_id=account_id,
        symbol=symbol,
        updated_at=stamp,
        thesis_id=thesis_id if thesis_id is not None else _existing_thesis(existing),
        planned_invalidation=(
            planned_invalidation
            if planned_invalidation is not None
            else _existing_invalidation(existing)
        ),
        last_action=(
            last_action
            if last_action is not None
            else (existing.last_action if existing else None)
        ),
        last_action_date=(
            last_action_date
            if last_action_date is not None
            else (existing.last_action_date if existing else None)
        ),
    )
    connection.execute(
        """INSERT INTO position_profiles
        (account_id, symbol, thesis_id, planned_invalidation,
         last_action, last_action_date, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (account_id, symbol) DO UPDATE SET
            thesis_id = excluded.thesis_id,
            planned_invalidation = excluded.planned_invalidation,
            last_action = excluded.last_action,
            last_action_date = excluded.last_action_date,
            updated_at = excluded.updated_at""",
        [
            profile.account_id,
            profile.symbol,
            profile.thesis_id,
            profile.planned_invalidation,
            profile.last_action,
            profile.last_action_date,
            profile.updated_at,
        ],
    )
    return profile


def read_profile(
    connection: Any, *, account_id: str, symbol: str
) -> PositionProfile | None:
    row = connection.execute(
        """SELECT thesis_id, planned_invalidation, last_action,
                  last_action_date, CAST(updated_at AS VARCHAR)
           FROM position_profiles WHERE account_id = ? AND symbol = ?""",
        [account_id, symbol],
    ).fetchone()
    if row is None:
        return None
    return PositionProfile(
        account_id=account_id,
        symbol=symbol,
        thesis_id=row[0],
        planned_invalidation=row[1],
        last_action=row[2],
        last_action_date=row[3],
        updated_at=_parse_timestamp(row[4]),
    )


def sync_last_action(
    connection: Any,
    *,
    account_id: str,
    symbol: str,
    side: str,
    trade_date: str,
    updated_at: datetime | None = None,
) -> PositionProfile:
    """Record a ledger action as the position's last action.

    ``side`` is the transaction side (``buy`` / ``sell``). The date is
    monotone: an older trade date leaves the current pair untouched, and the
    same date overwrites (the later trade on a day is the day's last word).
    Judgement fields are never touched here.
    """

    if side not in _DERIVABLE_ACTIONS:
        raise ValueError(f"unsupported last action: {side}")
    action_date = _iso_date(trade_date)
    stamp = updated_at or datetime.now(timezone.utc)
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("updated_at must be timezone-aware")
    existing = read_profile(connection, account_id=account_id, symbol=symbol)
    if (
        existing is not None
        and existing.last_action_date is not None
        and existing.last_action_date > action_date
    ):
        # 迟到/乱序交易：不改写最后动作，只刷新 updated_at 记账。
        return record_profile(
            connection, account_id=account_id, symbol=symbol, updated_at=stamp
        )
    return record_profile(
        connection,
        account_id=account_id,
        symbol=symbol,
        last_action=side,
        last_action_date=action_date,
        updated_at=stamp,
    )


def _existing_thesis(existing: PositionProfile | None) -> str | None:
    return None if existing is None else existing.thesis_id


def _existing_invalidation(existing: PositionProfile | None) -> str | None:
    return None if existing is None else existing.planned_invalidation


def _identity(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _iso_date(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("date must be an ISO date string")
    text = value.strip()
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("date must be an ISO date string") from exc
    if parsed.isoformat() != text:
        raise ValueError("date must be an ISO date string")
    return text


def _aware(value: object, field: str) -> datetime:
    if not isinstance(value, datetime):
        raise ValueError(f"{field} must be a datetime")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return value


def _parse_timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("updated_at must be a timestamp string")
    text = value.strip()
    if text.endswith("+00:00"):
        text = text[:-6] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError("updated_at must be a timestamp string") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed
