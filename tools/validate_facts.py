#!/usr/bin/env python3
"""Offline watchlist fact audit for the local DuckDB cache."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config, load_watchlist
from panfeng.data.fact_provenance import _command_matches_data_kind
from panfeng.data.facts import (
    DailyBarFact,
    FactValidationIssue,
    validate_daily_bar_facts,
)
from panfeng.data.time_context import (
    MARKET_TZ,
    TimeContext,
    TradingCalendar,
)
from panfeng.storage.write_coordinator import open_read_connection
from panfeng.symbols import SymbolCatalog


UTC = timezone.utc
ISO_DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")


def _fixed_watchlist(catalog: SymbolCatalog) -> list[Any]:
    return [
        entry.symbol
        for entry in catalog.entries.values()
        if entry.symbol.asset_type in {"stock", "etf"}
    ]


def _discover_trade_date(connection, symbols: list[Any]) -> date:
    codes = [symbol.thscode for symbol in symbols]
    placeholders = ", ".join("?" for _ in codes)
    row = connection.execute(
        f"""
        SELECT max(trade_date)
        FROM (
          SELECT trade_date FROM daily_bars WHERE thscode IN ({placeholders})
          UNION ALL
          SELECT trade_date FROM fund_daily_bars WHERE thscode IN ({placeholders})
        )
        """,
        codes + codes,
    ).fetchone()
    if row is None or row[0] is None:
        raise ValueError("no fixed-watchlist data exists in DuckDB")
    return row[0]


def _calendar(connection, trade_date: date) -> TradingCalendar:
    rows = connection.execute(
        """
        SELECT DISTINCT trade_date
        FROM (
          SELECT trade_date FROM daily_bars WHERE trade_date <= ?
          UNION
          SELECT trade_date FROM fund_daily_bars WHERE trade_date <= ?
        )
        ORDER BY trade_date DESC
        LIMIT 2
        """,
        [trade_date, trade_date],
    ).fetchall()
    if not rows:
        raise ValueError("cannot build trading calendar from DuckDB")
    mapping = {row[0].isoformat(): ("preopen", "intraday", "close") for row in rows}
    return TradingCalendar(mapping)


def _build_audit_time_context(
    *,
    trade_date: date,
    calendar: TradingCalendar,
    facts: list[DailyBarFact],
) -> TimeContext:
    default_as_of = datetime.fromisoformat(f"{trade_date.isoformat()}T15:05:00+08:00")
    default_checked_at = datetime.fromisoformat(
        f"{trade_date.isoformat()}T15:10:00+08:00"
    )
    close_window_end = time(16, 0, 59)
    latest_fact_time = max(
        (
            candidate
            for fact in facts
            for candidate in (fact.as_of, fact.checked_at)
            if candidate is not None
            and candidate.astimezone(MARKET_TZ).date() == trade_date
            and candidate.astimezone(MARKET_TZ).time().replace(tzinfo=None)
            <= close_window_end
        ),
        default=None,
    )
    if latest_fact_time is not None:
        default_as_of = max(default_as_of, latest_fact_time)
        default_checked_at = max(default_checked_at, latest_fact_time)
    return TimeContext(
        trade_date=trade_date,
        session="close",
        as_of=default_as_of,
        checked_at=max(default_checked_at, default_as_of),
        calendar=calendar,
    )


def _database_timestamp(value: Any) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, datetime):
        raise ValueError("persisted provenance timestamp must be a datetime")
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _fact_from_provenance_row(row: tuple[Any, ...]) -> DailyBarFact:
    return DailyBarFact(
        fact_key=str(row[0]),
        thscode=str(row[1]),
        asset_type=str(row[2]),
        data_kind=str(row[3]),
        source=str(row[4]),
        requested_at=_database_timestamp(row[5]),
        checked_at=_database_timestamp(row[6]),
        as_of=_database_timestamp(row[7]),
        data_date=row[8].isoformat() if row[8] is not None else None,
        timezone=str(row[9]),
        requested_adjust=str(row[10]) if row[10] is not None else None,
        effective_adjust=str(row[11]) if row[11] is not None else None,
        raw_path=str(row[12]) if row[12] is not None else None,
        raw_content_hash=str(row[13]) if row[13] is not None else None,
        reason_codes=tuple(json.loads(row[14])),
        open=row[15],
        high=row[16],
        low=row[17],
        close=row[18],
        volume=row[19],
        turnover=row[20],
        timestamp_ms=row[21],
    )


def _raw_artifact_issue(
    fact: DailyBarFact,
    *,
    project_root: Path,
) -> FactValidationIssue | None:
    if fact.raw_path is None or fact.raw_content_hash is None:
        return None
    root = project_root.resolve()
    raw_path = Path(fact.raw_path).expanduser()
    candidate = (
        raw_path.resolve() if raw_path.is_absolute() else (root / raw_path).resolve()
    )
    if not candidate.is_relative_to(root):
        return FactValidationIssue(
            code="raw_path_outside_root",
            message="raw provenance path must remain inside the project root",
            thscode=fact.thscode,
            source=fact.source,
        )
    try:
        content = candidate.read_bytes()
    except OSError:
        return FactValidationIssue(
            code="raw_path_unreadable",
            message="raw provenance artifact is missing or unreadable",
            thscode=fact.thscode,
            source=fact.source,
        )
    actual_hash = "sha256:" + hashlib.sha256(content).hexdigest()
    if actual_hash != fact.raw_content_hash:
        return FactValidationIssue(
            code="raw_content_hash_mismatch",
            message="raw provenance artifact does not match its persisted hash",
            thscode=fact.thscode,
            source=fact.source,
        )
    try:
        envelope = json.loads(content)
        requested_at = datetime.fromisoformat(
            str(envelope["requested_at"]).replace("Z", "+00:00")
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        envelope = None
        requested_at = None
    request_key = envelope.get("request_key") if isinstance(envelope, dict) else None
    command = (
        str(envelope.get("command", "")).lower() if isinstance(envelope, dict) else ""
    )
    dates = (
        [date.fromisoformat(value) for value in ISO_DATE_PATTERN.findall(request_key)]
        if isinstance(request_key, str)
        else []
    )
    data_date = date.fromisoformat(fact.data_date) if fact.data_date else None
    covers_date = bool(
        data_date is not None and dates and min(dates) <= data_date <= max(dates)
    )
    if (
        not isinstance(envelope, dict)
        or envelope.get("ok") is not True
        or str(envelope.get("source", "")).lower() != fact.source
        or not _command_matches_data_kind(command, fact.data_kind)
        or not isinstance(request_key, str)
        or fact.thscode not in request_key
        or not covers_date
        or requested_at is None
        or requested_at.tzinfo is None
        or requested_at.utcoffset() is None
    ):
        return FactValidationIssue(
            code="raw_envelope_mismatch",
            message="raw envelope does not prove the persisted fact identity and date",
            thscode=fact.thscode,
            source=fact.source,
        )
    return None


def load_persisted_audit_facts(
    connection: Any,
    *,
    symbols: list[Any],
    trade_date: date,
    project_root: Path,
) -> tuple[list[DailyBarFact], tuple[FactValidationIssue, ...]]:
    expected_codes = {symbol.thscode for symbol in symbols}
    rows = connection.execute(
        """SELECT fact_key, thscode, asset_type, data_kind, source,
                  requested_at, checked_at, as_of, data_date, timezone,
                  requested_adjust, effective_adjust, raw_path, raw_content_hash,
                  reason_codes_json, open, high, low, close, volume, turnover,
                  timestamp_ms
           FROM fact_provenance
           WHERE data_date = ? AND data_kind = 'daily_history'
           ORDER BY created_at DESC, run_id DESC, fact_key ASC""",
        [trade_date],
    ).fetchall()
    if not rows:
        return [], tuple(
            FactValidationIssue(
                code="missing_persisted_fact",
                message="no immutable fact provenance run exists for the requested date",
                thscode=code,
            )
            for code in sorted(expected_codes)
        )
    selected_by_fact_key: dict[str, DailyBarFact] = {}
    for row in rows:
        if str(row[1]) not in expected_codes:
            continue
        fact = _fact_from_provenance_row(row)
        selected_by_fact_key.setdefault(fact.fact_key, fact)
    facts = sorted(selected_by_fact_key.values(), key=lambda fact: fact.fact_key)
    present_codes = {fact.thscode for fact in facts}
    issues = [
        FactValidationIssue(
            code="missing_persisted_fact",
            message="aggregated immutable provenance does not cover the watchlist symbol",
            thscode=code,
        )
        for code in sorted(expected_codes - present_codes)
    ]
    issues.extend(
        issue
        for fact in facts
        if (issue := _raw_artifact_issue(fact, project_root=project_root)) is not None
    )
    return facts, tuple(issues)


def _json_issue(issue: FactValidationIssue) -> dict[str, Any]:
    return {
        "code": issue.code,
        "message": issue.message,
        "thscode": issue.thscode,
        "source": issue.source,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument(
        "--db", default=None, help="DuckDB path; defaults to project config"
    )
    parser.add_argument("--date", "--trade-date", dest="trade_date", default=None)
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=("json", "markdown"),
        default="json",
    )
    parser.add_argument("--json-out", default=None)
    parser.add_argument("--markdown-out", default=None)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    config = load_config(args.root)
    database = Path(args.db).expanduser() if args.db else config.storage.database
    if not database.is_absolute():
        database = (config.root / database).resolve()
    watchlist = load_watchlist(root=config.root)
    catalog = SymbolCatalog.from_watchlist(watchlist)
    fixed_watchlist = _fixed_watchlist(catalog)
    with open_read_connection(database) as connection:
        trade_date = (
            date.fromisoformat(args.trade_date)
            if args.trade_date
            else _discover_trade_date(connection, fixed_watchlist)
        )
        calendar = _calendar(connection, trade_date)
        facts, persisted_issues = load_persisted_audit_facts(
            connection,
            symbols=fixed_watchlist,
            trade_date=trade_date,
            project_root=config.root,
        )
        context = _build_audit_time_context(
            trade_date=trade_date,
            calendar=calendar,
            facts=facts,
        )

    issues = persisted_issues + validate_daily_bar_facts(facts, time_context=context)
    report = {
        "database": str(database),
        "trade_date": trade_date.isoformat(),
        "facts": [
            {
                "fact_key": fact.fact_key,
                "thscode": fact.thscode,
                "asset_type": fact.asset_type,
                "source": fact.source,
                "data_date": fact.data_date,
                "volume": fact.volume,
                "requested_at": fact.requested_at.isoformat()
                if fact.requested_at
                else None,
                "checked_at": fact.checked_at.isoformat() if fact.checked_at else None,
                "as_of": fact.as_of.isoformat() if fact.as_of else None,
                "raw_path": fact.raw_path,
                "raw_content_hash": fact.raw_content_hash,
            }
            for fact in facts
        ],
        "issues": [_json_issue(issue) for issue in issues],
    }
    json_path = (
        Path(args.json_out)
        if args.json_out
        else config.storage.reports_directory
        / f"facts-audit-{trade_date.isoformat()}.json"
    )
    markdown_path = (
        Path(args.markdown_out)
        if args.markdown_out
        else config.storage.reports_directory
        / f"facts-audit-{trade_date.isoformat()}.md"
    )
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    lines = [
        "# Panfeng Facts Audit",
        "",
        f"- Database: `{database}`",
        f"- Trade date: `{trade_date.isoformat()}`",
        f"- Fact rows: {len(facts)}",
        f"- Issues: {len(issues)}",
        "",
        "## Issues",
        "",
    ]
    if issues:
        lines.extend(
            f"- `{issue.code}` `{issue.thscode or 'n/a'}` `{issue.source or 'n/a'}`: {issue.message}"
            for issue in issues
        )
    else:
        lines.append("- none")
    markdown = "\n".join(lines) + "\n"
    markdown_path.write_text(markdown, encoding="utf-8")
    if args.output_format == "markdown":
        print(markdown, end="")
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
