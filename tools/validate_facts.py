#!/usr/bin/env python3
"""Offline watchlist fact audit for the local DuckDB cache."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config, load_watchlist
from panfeng.data.facts import (
    DailyBarFact,
    FactValidationIssue,
    validate_daily_bar_facts,
)
from panfeng.data.time_context import TimeContext, TradingCalendar
from panfeng.storage.write_coordinator import open_read_connection
from panfeng.symbols import SymbolCatalog


UTC = timezone.utc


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


def _status_map(connection, thscode: str) -> dict[str, tuple[Any, ...]]:
    rows = connection.execute(
        """
        SELECT source, checked_at, requested_adjust, effective_adjust, data_date
        FROM source_status
        WHERE thscode = ? AND data_kind = 'daily_history'
        """,
        [thscode],
    ).fetchall()
    return {str(row[0]).lower(): row for row in rows}


def _build_fact(
    symbol, row: tuple[Any, ...], status_row: tuple[Any, ...] | None
) -> DailyBarFact:
    source = str(row[8]).lower()
    checked_at = (
        status_row[1].replace(tzinfo=UTC)
        if status_row is not None and status_row[1] is not None
        else None
    )
    requested_adjust = (
        str(status_row[2])
        if status_row is not None and status_row[2] is not None
        else None
    )
    effective_adjust = (
        str(status_row[3])
        if status_row is not None and status_row[3] is not None
        else row[9]
    )
    data_date = (
        status_row[4].isoformat()
        if status_row is not None and status_row[4] is not None
        else row[1].isoformat()
    )
    return DailyBarFact(
        fact_key=f"{symbol.thscode}:{source}:{row[1].isoformat()}",
        thscode=symbol.thscode,
        asset_type=symbol.asset_type,
        data_kind="daily_history",
        source=source,
        requested_at=None,
        checked_at=checked_at,
        as_of=checked_at,
        data_date=data_date,
        timezone="Asia/Shanghai",
        requested_adjust=requested_adjust,
        effective_adjust=effective_adjust,
        raw_path=None,
        raw_content_hash=None,
        reason_codes=(),
        open=row[2],
        high=row[3],
        low=row[4],
        close=row[5],
        volume=row[6],
        turnover=row[7],
        timestamp_ms=row[10],
    )


def _json_issue(issue: FactValidationIssue) -> dict[str, Any]:
    return {
        "code": issue.code,
        "message": issue.message,
        "thscode": issue.thscode,
        "source": issue.source,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument("--trade-date", default=None)
    parser.add_argument("--json-out", default=None)
    parser.add_argument("--markdown-out", default=None)
    args = parser.parse_args()

    config = load_config(args.root)
    watchlist = load_watchlist(root=config.root)
    catalog = SymbolCatalog.from_watchlist(watchlist)
    fixed_watchlist = _fixed_watchlist(catalog)
    with open_read_connection(config.storage.database) as connection:
        trade_date = (
            date.fromisoformat(args.trade_date)
            if args.trade_date
            else _discover_trade_date(connection, fixed_watchlist)
        )
        calendar = _calendar(connection, trade_date)
        context = TimeContext(
            trade_date=trade_date,
            session="close",
            as_of=datetime.fromisoformat(f"{trade_date.isoformat()}T15:05:00+08:00"),
            checked_at=datetime.fromisoformat(
                f"{trade_date.isoformat()}T15:10:00+08:00"
            ),
            calendar=calendar,
        )
        facts: list[DailyBarFact] = []
        for symbol in fixed_watchlist:
            table = "fund_daily_bars" if symbol.asset_type == "etf" else "daily_bars"
            rows = connection.execute(
                f"""
                SELECT thscode, trade_date, open, high, low, close, volume, turnover, source, adjust, timestamp
                FROM {table}
                WHERE thscode = ? AND trade_date = ?
                ORDER BY source
                """,
                [symbol.thscode, trade_date],
            ).fetchall()
            status_map = _status_map(connection, symbol.thscode)
            if not rows:
                facts.append(
                    DailyBarFact(
                        fact_key=f"{symbol.thscode}:missing:{trade_date.isoformat()}",
                        thscode=symbol.thscode,
                        asset_type=symbol.asset_type,
                        data_kind="daily_history",
                        source="missing",
                        requested_at=None,
                        checked_at=None,
                        as_of=None,
                        data_date=None,
                        timezone="Asia/Shanghai",
                        reason_codes=("missing_bar",),
                    )
                )
                continue
            for row in rows:
                facts.append(
                    _build_fact(symbol, row, status_map.get(str(row[8]).lower()))
                )

    issues = validate_daily_bar_facts(facts, time_context=context)
    report = {
        "database": str(config.storage.database),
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
        f"- Database: `{config.storage.database}`",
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
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "json": str(json_path),
                "markdown": str(markdown_path),
                "trade_date": trade_date.isoformat(),
                "issues": len(issues),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
