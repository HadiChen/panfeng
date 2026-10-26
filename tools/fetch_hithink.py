#!/usr/bin/env python3
"""Fetch the fixed watchlist from hithink-finance and normalize it to DuckDB."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config, load_watchlist
from panfeng.data.fact_provenance import (
    daily_bar_facts_from_frame,
    freeze_fetch_manifest,
    symbol_manifest_entries,
)
from panfeng.data.hithink import DataSourceError, HithinkClient
from panfeng.data.normalize import normalize_history, normalize_snapshot
from panfeng.data.raw_cache import RawCache
from panfeng.data.source_status import observe
from panfeng.data.trading_calendar import TradingCalendarUnavailable, trading_days
from panfeng.storage.duckdb_store import DuckDBStore, _sha256_file
from panfeng.storage.write_coordinator import writer_lease
from panfeng.symbols import Symbol, flatten_watchlist, normalize_thscode


def _record_raw_ingestion(
    store: DuckDBStore,
    raw_path: str,
    command: str,
    ok: bool,
    error_message: str | None = None,
) -> None:
    """Record an ingestion together with the digest the fact layer will cite.

    Every fact cites its raw artifact as ``raw:sha256:<digest>``.  Storing the
    same digest here — computed from the bytes we just wrote, in the same
    spelling — is what turns that citation into a trace.  Recording without it
    ships the index broken and quietly un-traces everything ingested after the
    backfill.
    """
    kwargs: dict[str, str] = {}
    if ok:
        digest = _sha256_file(raw_path)
        if digest is not None:
            kwargs["content_hash"] = digest
    store.record_raw_ingestion(
        raw_path,
        "hithink",
        command,
        ok,
        error_message,
        **kwargs,
    )


TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")
SCOPED_FREEZE_MANIFEST = Path(
    "docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/freeze-manifest.json"
)


def date_ms(value: date) -> int:
    return int(datetime.combine(value, datetime.min.time(), TZ).timestamp() * 1000)


def _pool_items_with_thscode(items: list[dict]) -> list[dict]:
    """Drop pool entries without a ``thscode``.

    Delisted stocks (e.g. 萃华退 002731) come back from the upstream pool
    endpoints with ``thscode: null``.  The ``limit_up_pool`` /
    ``limit_down_pool`` tables declare ``thscode`` NOT NULL, so letting such
    rows through fails the whole fetch with a constraint error.  A row
    without a security code cannot be joined to any symbol anyway.
    """
    return [item for item in items if item.get("thscode")]


def parse_date(value: str) -> date:
    return date.fromisoformat(value)


def _history_default_adjust(symbol: Symbol) -> str | None:
    if symbol.asset_type in {"etf", "index", "sector_index"}:
        return "none"
    return None


def _protected_history_start(
    root: Path,
    symbol: Symbol,
    requested_start: date,
    requested_end: date,
) -> date:
    manifest_path = (root / SCOPED_FREEZE_MANIFEST).resolve()
    if not manifest_path.is_file():
        return requested_start
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (
        not isinstance(payload, dict)
        or payload.get("purpose") != "task7_scoped_promotion_freeze"
        or not isinstance(payload.get("freeze_date"), str)
        or not isinstance(payload.get("benchmark_slice"), dict)
    ):
        raise ValueError("scoped freeze manifest is invalid")
    benchmark_symbols = payload["benchmark_slice"].get("symbols")
    if not isinstance(benchmark_symbols, list) or any(
        not isinstance(item, str) for item in benchmark_symbols
    ):
        raise ValueError("scoped freeze benchmark symbols are invalid")
    if symbol.thscode not in benchmark_symbols:
        return requested_start
    freeze_date = date.fromisoformat(payload["freeze_date"])
    if requested_end <= freeze_date:
        raise ValueError("scoped freeze benchmark history cannot be overwritten")
    return max(requested_start, freeze_date + timedelta(days=1))


def _effective_history_adjust(symbol: Symbol, payload: dict) -> str | None:
    data = payload.get("data") or {}
    adjust = data.get("adjust") if isinstance(data, dict) else None
    return adjust if adjust is not None else _history_default_adjust(symbol)


def _snapshot_fills_missing_history_date(history_frame, snapshot_date: date) -> bool:
    if (
        history_frame is None
        or history_frame.empty
        or "trade_date" not in history_frame
    ):
        return True
    return snapshot_date not in set(history_frame["trade_date"])


def _row_date(value: object) -> date | None:
    """把任意形状的 ``trade_date`` 归一成 ``date``（pandas Timestamp 也算）。"""

    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _drop_non_trading_days(frame, table: str, target: date, errors: list[str]):
    """剔掉落在非交易日的行 —— 占位行唯一的入口就在这里。

    hithink 在休市日拿不到当日行情，会退到快照兜底，把上一交易日的 OHLCV 原样复制成
    "当天"的行。它们会被指标层当真 bar 消费，制造出零波动的假交易日：2026-09-12（周六）
    和 2026-09-25（中秋）各污染了一批，直到 2026-10-09 才清理完。宁可报错也不能落库。
    """

    if frame is None or frame.empty or "trade_date" not in frame:
        return frame, 0
    days = trading_days()
    parsed = frame["trade_date"].map(_row_date)
    keep = parsed.map(lambda value: value is not None and value in days)
    dropped = int((~keep).sum())
    if dropped:
        bad = sorted({str(value) for value in parsed[~keep]})
        errors.append(
            f"{table}: dropped {dropped} row(s) on non-trading day(s) "
            f"{', '.join(bad)} (target={target.isoformat()})"
        )
    return frame.loc[keep].reset_index(drop=True), dropped


def _is_writable_trade_date(value: date, table: str, errors: list[str]) -> bool:
    if value in trading_days():
        return True
    errors.append(
        f"{table}: refusing to write {value.isoformat()} "
        "because it is not a trading day"
    )
    return False


def _guard_target_date(
    target: date, *, allow_non_trading_day: bool
) -> tuple[str | None, bool]:
    """休市日抓取会写占位行，所以默认直接拒。

    返回 ``(错误信息, 是否因非交易日被拒)``。日历拿不到也算失败 —— 那时我们并不知道
    这天能不能抓，而"先抓再说"的代价是把脏数据写进不可变的时点证据链。
    """

    try:
        days = trading_days()
    except TradingCalendarUnavailable as exc:
        return f"trading calendar unavailable: {exc}", False
    if target in days:
        return None, False
    before = max((day for day in days if day < target), default=None)
    after = min((day for day in days if day > target), default=None)
    detail = (
        f"--date {target.isoformat()} is not a trading day "
        f"(previous={before.isoformat() if before else 'none'}, "
        f"next={after.isoformat() if after else 'none'})"
    )
    if allow_non_trading_day:
        return None, False
    return (
        detail + "; refusing to fetch because a holiday run copies the previous "
        "session's bars into this date (see "
        "evidence/holiday-placeholder-cleanup-2026-10-09)"
    ), True


def _is_expected_etf_failure(symbol: Symbol, error: Exception) -> bool:
    return symbol.asset_type == "etf" and "FUYAO_3004" in str(error)


def symbols_for(
    config_root: Path, watchlist_path: str | None, extras: list[str]
) -> list[Symbol]:
    symbols = flatten_watchlist(load_watchlist(watchlist_path, config_root))
    existing = {item.thscode: item for item in symbols}
    for raw in extras:
        item = normalize_thscode(raw, "etf")
        previous = existing.get(item.thscode)
        if previous is not None:
            if previous.asset_type != item.asset_type:
                raise ValueError(
                    f"conflicting asset types for {item.thscode}: "
                    f"{previous.asset_type} vs {item.asset_type}"
                )
            continue
        symbols.append(item)
        existing[item.thscode] = item
    return symbols


def _record_hithink_failure(store, response, command: str, exc: Exception) -> None:
    raw_path = getattr(response, "raw_path", None)
    if not raw_path and "raw=" in str(exc):
        raw_path = str(exc).split("raw=")[-1]
    if raw_path:
        _record_raw_ingestion(store, str(raw_path), command, False, str(exc))


def _write_status(
    store,
    symbol: Symbol,
    data_kind: str,
    *,
    ok: bool,
    error: Exception | None = None,
    adjust: str | None = None,
    data_date: date | str | None = None,
) -> None:
    store.write_source_status(
        symbol.thscode,
        data_kind,
        observe(
            "hithink",
            ok=ok,
            provider="hithink-finance",
            requested_adjust=adjust,
            effective_adjust=adjust,
            error_message=str(error) if error else None,
            data_date=data_date.isoformat()
            if isinstance(data_date, date)
            else data_date,
        ),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--date", required=True, type=parse_date, help="target trading date, YYYY-MM-DD"
    )
    parser.add_argument(
        "--start-date",
        type=parse_date,
        help="history start; defaults to one year before target",
    )
    parser.add_argument("--watchlist", default=None)
    parser.add_argument(
        "--symbol-source",
        default="watchlist",
        help="source label recorded in the symbols table (default: watchlist; "
        "the sector-index backfill passes sector_catalog so the dim table "
        "does not claim catalog indices came from the trading watchlist)",
    )
    parser.add_argument(
        "--extra-etf",
        action="append",
        default=[],
        help="additional ETF for source coverage checks",
    )
    parser.add_argument("--root", default=None)
    parser.add_argument("--no-snapshots", action="store_true")
    parser.add_argument("--no-limit-up-pool", action="store_true")
    parser.add_argument("--no-limit-down-pool", action="store_true")
    parser.add_argument(
        "--allow-non-trading-day",
        action="store_true",
        help="explicitly fetch a non-trading day (debug only; rows that fall on a "
        "non-trading day are still dropped before they reach the database)",
    )
    args = parser.parse_args()

    # 休市日跑抓取会把上一交易日的行复制成"当天"的占位行（2026-09-12、2026-09-25 都
    # 发生过），所以必须先问日历，且在任何写库动作之前就停下来。
    guard_error, non_trading_day = _guard_target_date(
        args.date, allow_non_trading_day=args.allow_non_trading_day
    )
    if guard_error is not None:
        refusal = {
            "coverage": {"history": 0, "snapshot": 0, "limit_up_pool": 0},
            "symbols": 0,
            "errors": [guard_error],
        }
        if non_trading_day:
            refusal["non_trading_day"] = True
        print(json.dumps(refusal, ensure_ascii=False, indent=2))
        return 1

    config = load_config(args.root)
    config.storage.ensure()
    start = args.start_date or (args.date - timedelta(days=365))
    symbols = symbols_for(config.root, args.watchlist, args.extra_etf)
    history_starts = {
        symbol.thscode: _protected_history_start(config.root, symbol, start, args.date)
        for symbol in symbols
    }
    run_started_at = datetime.now(timezone.utc)
    manifest = freeze_fetch_manifest(
        tool_name="fetch_hithink",
        started_at=run_started_at,
        payload={
            "source": "hithink",
            "trade_date": args.date.isoformat(),
            "start_date": start.isoformat(),
            "watchlist": args.watchlist,
            "extra_etf": tuple(sorted(args.extra_etf)),
            "symbols": symbol_manifest_entries(symbols),
            "include_snapshots": not args.no_snapshots,
            "include_limit_up_pool": not args.no_limit_up_pool,
            "include_limit_down_pool": not args.no_limit_down_pool,
            "history_default_adjustments": {
                symbol.thscode: _history_default_adjust(symbol) for symbol in symbols
            },
            "history_start_dates": {
                symbol: value.isoformat() for symbol, value in history_starts.items()
            },
        },
    )
    client = HithinkClient(
        config.hithink_executable,
        RawCache(config.storage.raw_directory),
        config.hithink_timeout_seconds,
        min_interval_seconds=config.hithink_min_interval_seconds,
        max_retries=config.hithink_max_retries,
        backoff_seconds=config.hithink_backoff_seconds,
        index_history_cache_ttl_seconds=config.hithink_index_history_cache_ttl_seconds,
    )
    errors: list[str] = []
    coverage: dict[str, int] = {
        "history": 0,
        "snapshot": 0,
        "limit_up_pool": 0,
        "limit_down_pool": 0,
    }

    with (
        writer_lease(config.storage.database, owner="fetch_hithink"),
        DuckDBStore(config.storage.database) as store,
    ):
        store.upsert_symbols(symbols, source=args.symbol_source)
        for symbol in symbols:
            history_start = history_starts[symbol.thscode]
            command_group = (
                "fund"
                if symbol.asset_type == "etf"
                else (
                    "index"
                    if symbol.asset_type in {"index", "sector_index"}
                    else "market"
                )
            )
            history = None
            history_frame = None
            try:
                history = client.run(
                    [
                        command_group,
                        "history",
                        "--thscode",
                        symbol.thscode,
                        "--start-ms",
                        str(date_ms(history_start)),
                        "--end-ms",
                        str(date_ms(args.date)),
                    ],
                    f"history:{symbol.thscode}:{history_start.isoformat()}:{args.date.isoformat()}",
                )
            except DataSourceError as exc:
                if not _is_expected_etf_failure(symbol, exc):
                    errors.append(f"{symbol.thscode} history: {exc}")
                _record_hithink_failure(store, history, f"{command_group}.history", exc)
                _write_status(store, symbol, "daily_history", ok=False, error=exc)
            else:
                effective_adjust = _effective_history_adjust(symbol, history.payload)
                try:
                    history_frame = normalize_history(
                        history.payload,
                        symbol.thscode,
                        default_adjust=effective_adjust,
                    )
                    if history_frame.empty:
                        raise ValueError(f"{symbol.thscode} history returned no rows")
                    table = (
                        "fund_daily_bars"
                        if symbol.asset_type == "etf"
                        else (
                            "index_daily_bars"
                            if symbol.asset_type in {"index", "sector_index"}
                            else "daily_bars"
                        )
                    )
                    history_frame, _dropped = _drop_non_trading_days(
                        history_frame, table, args.date, errors
                    )
                    if history_frame.empty:
                        errors.append(
                            f"{symbol.thscode} history: every row fell on a "
                            "non-trading day"
                        )
                        continue
                    store.write_dataframe(
                        table,
                        history_frame,
                        ["thscode", "trade_date", "source", "adjust"],
                    )
                    store.write_fact_provenance(
                        manifest,
                        daily_bar_facts_from_frame(
                            history_frame,
                            symbol=symbol,
                            data_kind="daily_history",
                            raw_path=history.raw_path,
                        ),
                    )
                    coverage["history"] += len(history_frame)
                    _record_raw_ingestion(
                        store, history.raw_path, history.command, True
                    )
                    _write_status(
                        store,
                        symbol,
                        "daily_history",
                        ok=True,
                        adjust=effective_adjust,
                        data_date=max(history_frame["trade_date"]),
                    )
                except Exception as exc:
                    _record_hithink_failure(
                        store, history, f"{command_group}.history", exc
                    )
                    raise

            if not args.no_snapshots:
                snapshot = None
                try:
                    snapshot = client.run(
                        [
                            command_group,
                            "snapshot",
                            "--thscode" if command_group == "fund" else "--thscodes",
                            symbol.thscode,
                        ],
                        f"snapshot:{symbol.thscode}:{args.date.isoformat()}",
                    )
                except DataSourceError as exc:
                    if not _is_expected_etf_failure(symbol, exc):
                        errors.append(f"{symbol.thscode} snapshot: {exc}")
                    _record_hithink_failure(
                        store, snapshot, f"{command_group}.snapshot", exc
                    )
                    _write_status(
                        store,
                        symbol,
                        "daily_snapshot",
                        ok=False,
                        error=exc,
                        adjust="none",
                    )
                    continue
                try:
                    data = snapshot.payload.get("data") or {}
                    timestamp = data.get("timestamp")
                    snapshot_date = (
                        datetime.fromtimestamp(float(timestamp) / 1000, TZ).date()
                        if timestamp
                        else args.date
                    )
                    if symbol.asset_type == "sector_index":
                        import pandas as pd

                        rows = [
                            {
                                "thscode": symbol.thscode,
                                "trade_date": snapshot_date,
                                "name": item.get("name"),
                                "last_price": item.get("last_price"),
                                "price_change_ratio_pct": item.get(
                                    "price_change_ratio_pct"
                                ),
                                "source": "hithink",
                                "timestamp": timestamp,
                                "ingested_at": datetime.now(),
                            }
                            for item in data.get("item") or []
                        ]
                        if not rows:
                            raise ValueError(
                                f"{symbol.thscode} snapshot returned no rows"
                            )
                        if _is_writable_trade_date(
                            snapshot_date, "sector_snapshots", errors
                        ):
                            store.write_dataframe(
                                "sector_snapshots",
                                pd.DataFrame(rows),
                                ["thscode", "trade_date", "source"],
                            )
                            coverage["snapshot"] += len(rows)
                    else:
                        snapshot_frame = normalize_snapshot(
                            snapshot.payload, symbol.thscode, snapshot_date
                        )
                        if snapshot_frame.empty:
                            raise ValueError(
                                f"{symbol.thscode} snapshot returned no rows"
                            )
                        if _snapshot_fills_missing_history_date(
                            history_frame, snapshot_date
                        ):
                            table = (
                                "fund_daily_bars"
                                if symbol.asset_type == "etf"
                                else (
                                    "index_daily_bars"
                                    if symbol.asset_type == "index"
                                    else "daily_bars"
                                )
                            )
                            snapshot_frame, _dropped = _drop_non_trading_days(
                                snapshot_frame, table, args.date, errors
                            )
                            if not snapshot_frame.empty:
                                store.write_dataframe(
                                    table,
                                    snapshot_frame,
                                    ["thscode", "trade_date", "source", "adjust"],
                                )
                                store.write_fact_provenance(
                                    manifest,
                                    daily_bar_facts_from_frame(
                                        snapshot_frame,
                                        symbol=symbol,
                                        data_kind="daily_snapshot",
                                        raw_path=snapshot.raw_path,
                                    ),
                                )
                                coverage["snapshot"] += len(snapshot_frame)
                    _record_raw_ingestion(
                        store, snapshot.raw_path, snapshot.command, True
                    )
                    _write_status(
                        store,
                        symbol,
                        "daily_snapshot",
                        ok=True,
                        adjust="none",
                        data_date=snapshot_date,
                    )
                except Exception as exc:
                    _record_hithink_failure(
                        store, snapshot, f"{command_group}.snapshot", exc
                    )
                    raise

        if not args.no_limit_up_pool:
            response = None
            try:
                response = client.run(
                    [
                        "special",
                        "limit-up-pool",
                        "--date-ms",
                        str(date_ms(args.date)),
                        "--page",
                        "1",
                        "--size",
                        "200",
                    ],
                    f"limit-up-pool:{args.date.isoformat()}",
                )
            except DataSourceError as exc:
                errors.append(f"limit_up_pool: {exc}")
                _record_hithink_failure(store, response, "special.limit-up-pool", exc)
                store.write_source_status(
                    "__market__",
                    "limit_up_pool",
                    observe(
                        "hithink",
                        ok=False,
                        provider="hithink-finance",
                        error_message=str(exc),
                    ),
                )
            else:
                data = response.payload.get("data") or {}
                rows = []
                for item in _pool_items_with_thscode(data.get("item") or []):
                    rows.append(
                        {
                            "trade_date": args.date,
                            "thscode": item.get("thscode"),
                            "name": item.get("name"),
                            "last_price": item.get("last_price"),
                            "continue_day_cnt": item.get("continue_day_cnt"),
                            "seal_money": item.get("seal_money"),
                            "limit_up_time": item.get("limit_up_time"),
                            "source": "hithink",
                            "timestamp": (data.get("timestamp")),
                            "ingested_at": datetime.now(),
                        }
                    )
                if rows and _is_writable_trade_date(args.date, "limit_up_pool", errors):
                    import pandas as pd

                    store.write_dataframe(
                        "limit_up_pool",
                        pd.DataFrame(rows),
                        ["trade_date", "thscode", "source"],
                    )
                    coverage["limit_up_pool"] = len(rows)
                _record_raw_ingestion(store, response.raw_path, response.command, True)
                store.write_source_status(
                    "__market__",
                    "limit_up_pool",
                    observe(
                        "hithink",
                        ok=True,
                        provider="hithink-finance",
                        data_date=args.date.isoformat(),
                    ),
                )

        if not args.no_limit_down_pool:
            response = None
            try:
                response = client.run(
                    [
                        "special",
                        "limit-down-pool",
                        "--date-ms",
                        str(date_ms(args.date)),
                        "--page",
                        "1",
                        "--size",
                        "200",
                    ],
                    f"limit-down-pool:{args.date.isoformat()}",
                )
            except DataSourceError as exc:
                errors.append(f"limit_down_pool: {exc}")
                _record_hithink_failure(store, response, "special.limit-down-pool", exc)
                store.write_source_status(
                    "__market__",
                    "limit_down_pool",
                    observe(
                        "hithink",
                        ok=False,
                        provider="hithink-finance",
                        error_message=str(exc),
                    ),
                )
            else:
                data = response.payload.get("data") or {}
                rows = []
                for item in _pool_items_with_thscode(data.get("item") or []):
                    rows.append(
                        {
                            "trade_date": args.date,
                            "thscode": item.get("thscode"),
                            "name": item.get("name"),
                            "last_price": item.get("last_price"),
                            "continue_day_cnt": item.get("continue_day_cnt"),
                            "seal_money": item.get("seal_money"),
                            "limit_down_time": item.get("limit_down_time"),
                            "source": "hithink",
                            "timestamp": (data.get("timestamp")),
                            "ingested_at": datetime.now(),
                        }
                    )
                if rows and _is_writable_trade_date(
                    args.date, "limit_down_pool", errors
                ):
                    import pandas as pd

                    store.write_dataframe(
                        "limit_down_pool",
                        pd.DataFrame(rows),
                        ["trade_date", "thscode", "source"],
                    )
                    coverage["limit_down_pool"] = len(rows)
                _record_raw_ingestion(store, response.raw_path, response.command, True)
                store.write_source_status(
                    "__market__",
                    "limit_down_pool",
                    observe(
                        "hithink",
                        ok=True,
                        provider="hithink-finance",
                        data_date=args.date.isoformat(),
                    ),
                )

    result = {"coverage": coverage, "symbols": len(symbols), "errors": errors}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
