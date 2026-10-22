"""Timezone-aware market time helpers and point-in-time filtering."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo
from panfeng.contracts import Session


MARKET_TIMEZONE = "Asia/Shanghai"
MARKET_TZ = ZoneInfo(MARKET_TIMEZONE)
# P0-2: trading-session subset of contracts.Session (offline/review are
# automation modes that never drive the data pipeline).
SESSIONS = frozenset({Session.PREOPEN, Session.INTRADAY, Session.CLOSE})
SESSION_WINDOWS = {
    "preopen": ((time(9, 15), time(9, 30)),),
    "intraday": ((time(9, 30), time(11, 30, 59)), (time(13, 0), time(15, 0, 59))),
    "close": ((time(15, 0), time(16, 0, 59)),),
}


def _coerce_trade_date(value: date | str) -> date:
    if isinstance(value, datetime):
        raise ValueError("trade_date must be an ISO date")
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValueError("trade_date must be an ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("trade_date must be an ISO date") from exc
    if parsed.isoformat() != value:
        raise ValueError("trade_date must be an ISO date")
    return parsed


def _aware(value: datetime | None, field_name: str) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value


def _session(value: str) -> str:
    if not isinstance(value, str) or value not in SESSIONS:
        raise ValueError("session must be one of preopen, intraday, or close")
    return value


def _time_in_window(candidate: time, session: str) -> bool:
    for start, end in SESSION_WINDOWS[session]:
        if start <= candidate <= end:
            return True
    return False


@dataclass(frozen=True)
class TradingCalendar:
    sessions_by_date: Mapping[str, tuple[str, ...]]

    def __init__(self, sessions_by_date: Mapping[str, Sequence[str]]):
        normalized: dict[str, tuple[str, ...]] = {}
        for raw_date, raw_sessions in sessions_by_date.items():
            trade_date = _coerce_trade_date(raw_date).isoformat()
            sessions = tuple(_session(str(item)) for item in raw_sessions)
            normalized[trade_date] = sessions
        object.__setattr__(self, "sessions_by_date", normalized)

    def has_session(self, trade_date: date | str, session: str) -> bool:
        return session in self.sessions_by_date.get(
            _coerce_trade_date(trade_date).isoformat(), ()
        )

    def require_session(self, trade_date: date | str, session: str) -> None:
        if not self.has_session(trade_date, session):
            raise ValueError("missing trading calendar session")

    def previous_trade_date(self, trade_date: date | str) -> date | None:
        target = _coerce_trade_date(trade_date)
        available = sorted(date.fromisoformat(item) for item in self.sessions_by_date)
        previous = [item for item in available if item < target]
        return previous[-1] if previous else None


@dataclass(frozen=True)
class TimeContext:
    trade_date: date
    session: str
    as_of: datetime
    checked_at: datetime
    calendar: TradingCalendar
    timezone: str = MARKET_TIMEZONE

    def __post_init__(self) -> None:
        trade_date = _coerce_trade_date(self.trade_date)
        session = _session(self.session)
        as_of = _aware(self.as_of, "as_of")
        checked_at = _aware(self.checked_at, "checked_at")
        if as_of is None:
            raise AssertionError("as_of is None after _aware")
        if checked_at is None:
            raise AssertionError("checked_at is None after _aware")
        if checked_at < as_of:
            raise ValueError("checked_at cannot be earlier than as_of")
        self.calendar.require_session(trade_date, session)
        local_as_of = as_of.astimezone(MARKET_TZ)
        local_checked_at = checked_at.astimezone(MARKET_TZ)
        if local_as_of.date() != trade_date:
            raise ValueError("as_of must fall on trade_date in Asia/Shanghai")
        if local_checked_at.date() != trade_date:
            raise ValueError("checked_at must fall on trade_date in Asia/Shanghai")
        if not _time_in_window(local_as_of.timetz().replace(tzinfo=None), session):
            raise ValueError("as_of must be within the configured trading session")
        object.__setattr__(self, "trade_date", trade_date)
        object.__setattr__(self, "session", session)
        object.__setattr__(self, "as_of", as_of)
        object.__setattr__(self, "checked_at", checked_at)

    @property
    def market_as_of(self) -> datetime:
        return self.as_of.astimezone(MARKET_TZ)

    @property
    def expected_data_date(self) -> date:
        if self.session == "close":
            return self.trade_date
        previous = self.calendar.previous_trade_date(self.trade_date)
        if previous is None:
            raise ValueError(
                "missing trading calendar session for previous trading date"
            )
        return previous


def _row_checked_at(row: Mapping[str, object], field_name: str) -> datetime | None:
    value = row.get(field_name)
    if value is None:
        return None
    if not isinstance(value, datetime):
        raise ValueError(f"{field_name} must be timezone-aware")
    return _aware(value, field_name)


def _row_data_date(row: Mapping[str, object], field_name: str) -> date | None:
    value = row.get(field_name)
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be an ISO date")
    return _coerce_trade_date(value)


def filter_point_in_time_rows(
    rows: Sequence[Mapping[str, object]],
    *,
    time_context: TimeContext,
    checked_at_field: str = "checked_at",
    data_date_field: str = "data_date",
) -> list[Mapping[str, object]]:
    """Keep only rows known by the provenance audit cutoff without date lookahead."""

    allowed_date = time_context.expected_data_date
    result: list[Mapping[str, object]] = []
    for row in rows:
        checked_at = _row_checked_at(row, checked_at_field)
        data_date = _row_data_date(row, data_date_field)
        if checked_at is not None and checked_at > time_context.checked_at:
            continue
        if data_date is not None and data_date > allowed_date:
            continue
        result.append(row)
    return result
