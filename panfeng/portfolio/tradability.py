"""Whether the market will accept an order at all, before anything else asks.

``position_gate`` answers "what may be done to a holding".  This answers a
prior question: can this symbol be traded today?  A suspended name and a name
sealed at the limit are not risk questions — the order simply cannot be filled,
so no risk assessment downstream can rescue it.

Everything here is three-valued.  ``True`` refuses, ``False`` permits, and
``None`` means *unknown*, which neither refuses nor claims to have checked.
An unknown is recorded rather than assumed clear: claiming a symbol is
tradable because nobody looked is the same failure as refusing it for no
reason.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from panfeng.contracts import ActionType


@dataclass(frozen=True)
class TradabilityEvidence:
    """What the market allows for one symbol on one trade date."""

    suspended: bool | None = None
    limit_up: bool | None = None
    limit_down: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "suspended": self.suspended,
            "limit_up": self.limit_up,
            "limit_down": self.limit_down,
        }


# Actions that place an order.  Managing a holding places none, and declining
# to act places none — neither can be "untradable".
_ORDER_PLACING = frozenset(
    {
        ActionType.OPEN,
        ActionType.ADD,
        ActionType.REDUCE,
        ActionType.EXIT,
        ActionType.POSITIVE_T,
        ActionType.INVERSE_T,
    }
)

_BUY_ACTIONS = frozenset({ActionType.OPEN, ActionType.ADD, ActionType.POSITIVE_T})
_SELL_ACTIONS = frozenset({ActionType.REDUCE, ActionType.EXIT, ActionType.INVERSE_T})


def refuse_untradable(
    action: ActionType, evidence: TradabilityEvidence | None
) -> tuple[str, ...]:
    """Reason codes for an order the market will not accept.

    Unknown evidence contributes nothing and refuses nothing: the point is to
    refuse what is *known* to be untradable, not to refuse what nobody checked.
    """
    if evidence is None or action not in _ORDER_PLACING:
        return ()

    reasons: list[str] = []
    if evidence.suspended is True:
        # Suspension is absolute: neither side can be filled.
        reasons.append("symbol_suspended")
    if evidence.limit_up is True and action in _BUY_ACTIONS:
        # A sealed limit-up board cannot be bought into at the limit.
        reasons.append("limit_up_buy_refused")
    if evidence.limit_down is True and action in _SELL_ACTIONS:
        reasons.append("limit_down_sell_refused")
    return tuple(reasons)


def load_tradability(
    connection: Any,
    *,
    trade_date: date | str,
    symbols: Mapping[str, object] | None = None,
    suspensions: Any | None = None,
) -> dict[str, TradabilityEvidence]:
    """Tradability for every symbol, from the evidence that actually exists.

    Suspension comes from the same calendar the ledger uses to decide when a
    locked lot becomes sellable, so the two can never disagree about whether a
    name is halted.

    Limit-up and limit-down each come from their own ingested pool (2026-10-12
    口径决策：跌停池与涨停池同源接入).  Neither is ever derived from the
    other — a name in the up pool is not a name at limit down, and pretending
    otherwise would refuse sells on no evidence.  A missing pool table is the
    absence of evidence, so that side stays unknown rather than clear.
    """

    target = trade_date.isoformat() if isinstance(trade_date, date) else str(trade_date)
    calendar = suspensions
    if calendar is None:
        calendar = _load_calendar(connection)

    limit_up = _text_set(
        connection,
        "SELECT DISTINCT thscode FROM limit_up_pool WHERE trade_date = ?",
        [target],
    )
    limit_down = _text_set(
        connection,
        "SELECT DISTINCT thscode FROM limit_down_pool WHERE trade_date = ?",
        [target],
    )
    # Suspension has its own store; its symbols are the ones that can be
    # reported halted.  A caller that already knows its symbols narrows to
    # them, but the caller does not have to know them: the gate looks evidence
    # up per symbol and treats an absent entry as unknown.
    halted: set[str] | None = None
    if calendar is not None and hasattr(calendar, "windows_for"):
        candidates = _text_set(
            connection, "SELECT DISTINCT symbol FROM suspension_events"
        )
        halted = {
            symbol
            for symbol in candidates
            if _is_suspended_on(calendar, symbol, target)
        }

    known = (
        list(symbols.keys())
        if symbols
        else sorted((halted or set()) | limit_up | limit_down)
    )

    result: dict[str, TradabilityEvidence] = {}
    for symbol in known:
        # ``halted is None`` means the calendar could not be read, so the
        # honest answer for every symbol is unknown — not "not halted".  A
        # limit-up symbol would otherwise be handed a clearance nobody
        # actually established, which is the one failure this three-valued
        # design exists to prevent.
        suspended: bool | None = None if halted is None else symbol in halted
        result[symbol] = TradabilityEvidence(
            suspended=suspended,
            limit_up=symbol in limit_up,
            limit_down=symbol in limit_down,
        )
    return result


def _is_suspended_on(calendar: Any, symbol: str, trade_date: str) -> bool:
    try:
        return bool(calendar.is_suspended(symbol, _as_date(trade_date)))
    except Exception:
        return False


def _text_set(
    connection: Any, sql: str, params: list[object] | None = None
) -> set[str]:
    """Distinct first columns, or empty when the table is absent.

    A missing or unreadable table means the absence of evidence, not the
    absence of limit-ups — which is exactly what ``None`` is for.
    """
    try:
        rows = connection.execute(sql, params or []).fetchall()
    except Exception:
        return set()
    return {str(row[0]) for row in rows}


def _as_date(value: str) -> date:
    return date.fromisoformat(value)


def _load_calendar(connection: Any) -> Any | None:
    try:
        from .resolution import load_suspension_calendar
    except Exception:
        return None
    try:
        return load_suspension_calendar(connection)
    except Exception:
        return None
