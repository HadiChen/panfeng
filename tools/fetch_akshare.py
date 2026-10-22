#!/usr/bin/env python3
"""Fetch supplementary daily bars from AKShare without inventing missing data."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config, load_watchlist
from panfeng.data.chip_source_akshare import (
    fetch_chip_source,
    to_observation_row,
)
from panfeng.data.fact_provenance import (
    daily_bar_facts_from_frame,
    freeze_fetch_manifest,
    symbol_manifest_entries,
)
from panfeng.data.normalize import normalize_akshare
from panfeng.data.raw_cache import RawCache
from panfeng.data.source_status import observe
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease
from panfeng.symbols import flatten_watchlist


def parse_date(value: str) -> date:
    return date.fromisoformat(value)


def _cache_akshare_failure(
    raw_cache: RawCache, request_key: str, exc: Exception, *, upstream_written: bool
):
    # Never replace a successful upstream payload with a post-processing error.
    failure_key = (
        f"{request_key}:postprocess-error" if upstream_written else request_key
    )
    return raw_cache.write(
        "akshare",
        "daily_history",
        failure_key,
        {"error": str(exc)},
        ok=False,
        error_message=str(exc),
    )


def _successful_source_observation(frame, *, requested_adjust: str, data_date: str):
    """Build an available gate even when the adapter used its fallback provider."""

    effective_adjust = frame.attrs.get("effective_adjust", requested_adjust)
    return observe(
        "akshare",
        ok=True,
        provider=frame.attrs.get("provider"),
        # Source-gate adjustments describe the bars that were actually stored;
        # the raw envelope retains the original request when a fallback changes it.
        requested_adjust=effective_adjust,
        effective_adjust=effective_adjust,
        data_date=data_date,
    )


def fetch_frame(symbol: str, start: str, end: str, adjust: str) -> "pd.DataFrame":
    try:
        import akshare as ak
    except ImportError as exc:
        raise RuntimeError(
            "AKShare is not installed in the active panfeng environment"
        ) from exc
    if symbol.endswith((".SH", ".SZ")) and symbol[:6].startswith(("5", "15")):
        try:
            frame = ak.fund_etf_hist_em(
                symbol=symbol[:6],
                period="daily",
                start_date=start.replace("-", ""),
                end_date=end.replace("-", ""),
                adjust=adjust,
            )
            if frame is None or frame.empty:
                raise RuntimeError("fund_etf_hist_em returned no rows")
            frame.attrs["provider"] = "fund_etf_hist_em"
            frame.attrs["effective_adjust"] = adjust
            return cast("pd.DataFrame", frame)
        except Exception as primary_error:
            # Eastmoney is occasionally blocked; Sina provides a public full-history fallback.
            sina_code = ("sh" if symbol.endswith(".SH") else "sz") + symbol[:6]
            frame = ak.fund_etf_hist_sina(symbol=sina_code)
            frame["date"] = frame["date"].astype(str)
            frame = frame[(frame["date"] >= start) & (frame["date"] <= end)].copy()
            if frame.empty:
                raise RuntimeError("fund_etf_hist_sina returned no rows")
            frame.attrs["provider"] = "fund_etf_hist_sina"
            frame.attrs["effective_adjust"] = "none"
            frame.attrs["fallback_reason"] = str(primary_error)
            return cast("pd.DataFrame", frame)
    if symbol.endswith((".SH", ".SZ")):
        try:
            frame = ak.stock_zh_a_hist(
                symbol=symbol[:6],
                period="daily",
                start_date=start.replace("-", ""),
                end_date=end.replace("-", ""),
                adjust=adjust,
            )
            if frame is None or frame.empty:
                raise RuntimeError("stock_zh_a_hist returned no rows")
            frame.attrs["provider"] = "stock_zh_a_hist"
            frame.attrs["effective_adjust"] = adjust
            return frame
        except Exception as primary_error:
            market_code = ("sh" if symbol.endswith(".SH") else "sz") + symbol[:6]
            frame = ak.stock_zh_a_hist_tx(
                symbol=market_code,
                start_date=start.replace("-", ""),
                end_date=end.replace("-", ""),
                adjust=adjust,
            )
            if frame is None or frame.empty:
                raise RuntimeError("stock_zh_a_hist_tx returned no rows")
            frame.attrs["provider"] = "stock_zh_a_hist_tx"
            frame.attrs["effective_adjust"] = adjust
            frame.attrs["fallback_reason"] = str(primary_error)
            return frame
    raise RuntimeError(
        f"AKShare daily adapter does not support sector/index symbol {symbol}; use hithink index history"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", required=True, type=parse_date)
    parser.add_argument("--end", required=True, type=parse_date)
    parser.add_argument("--watchlist", default=None)
    parser.add_argument("--root", default=None)
    parser.add_argument("--adjust", default=None)
    parser.add_argument("--asset-type", choices=("all", "stock", "etf"), default="all")
    args = parser.parse_args()
    config = load_config(args.root)
    config.storage.ensure()
    adjust = args.adjust or config.akshare_adjust
    allowed_asset_types = (
        {"stock", "etf"} if args.asset_type == "all" else {args.asset_type}
    )
    symbols = [
        symbol
        for symbol in flatten_watchlist(load_watchlist(args.watchlist, config.root))
        if symbol.asset_type in allowed_asset_types
    ]
    manifest = freeze_fetch_manifest(
        tool_name="fetch_akshare",
        started_at=datetime.now(timezone.utc),
        payload={
            "source": "akshare",
            "start_date": args.start.isoformat(),
            "end_date": args.end.isoformat(),
            "watchlist": args.watchlist,
            "asset_type": args.asset_type,
            "requested_adjust": adjust,
            "symbols": symbol_manifest_entries(symbols),
        },
    )
    raw_cache = RawCache(config.storage.raw_directory)
    errors: list[str] = []
    rows_written = 0
    chip_records = 0
    chip_errors: list[str] = []
    with (
        writer_lease(config.storage.database, owner="fetch_akshare"),
        DuckDBStore(config.storage.database) as store,
    ):
        store.upsert_symbols(symbols, source="watchlist")
        for symbol in symbols:
            request_key = f"akshare:{symbol.thscode}:{args.start.isoformat()}:{args.end.isoformat()}:{adjust}"
            try:
                frame = fetch_frame(
                    symbol.thscode, args.start.isoformat(), args.end.isoformat(), adjust
                )
            except Exception as exc:
                raw_path = _cache_akshare_failure(
                    raw_cache,
                    request_key,
                    exc,
                    upstream_written=False,
                )
                store.record_raw_ingestion(
                    str(raw_path), "akshare", "daily_history", False, str(exc)
                )
                store.write_source_status(
                    symbol.thscode,
                    "daily_history",
                    observe(
                        "akshare",
                        ok=False,
                        provider=None,
                        requested_adjust=adjust,
                        error_message=str(exc),
                    ),
                )
                errors.append(f"{symbol.thscode}: {exc}")
                continue
            upstream_path = None
            try:
                effective_adjust = frame.attrs.get("effective_adjust", adjust)
                upstream_path = raw_cache.write(
                    "akshare",
                    "daily_history",
                    request_key,
                    {
                        "provider": frame.attrs.get("provider"),
                        "requested_adjust": adjust,
                        "effective_adjust": effective_adjust,
                        "fallback_reason": frame.attrs.get("fallback_reason"),
                        "columns": list(frame.columns),
                        "records": frame.to_dict(orient="records"),
                    },
                    ok=True,
                )
                normalized = normalize_akshare(
                    frame, symbol.thscode, "akshare", effective_adjust
                )
                table = (
                    "fund_daily_bars" if symbol.asset_type == "etf" else "daily_bars"
                )
                rows_written += store.write_dataframe(
                    table, normalized, ["thscode", "trade_date", "source", "adjust"]
                )
                store.write_fact_provenance(
                    manifest,
                    daily_bar_facts_from_frame(
                        normalized,
                        symbol=symbol,
                        data_kind="daily_history",
                        raw_path=upstream_path,
                    ),
                )
                store.record_raw_ingestion(
                    str(upstream_path), "akshare", "daily_history", True
                )
                store.write_source_status(
                    symbol.thscode,
                    "daily_history",
                    _successful_source_observation(
                        frame,
                        requested_adjust=adjust,
                        data_date=max(normalized["trade_date"]).isoformat(),
                    ),
                )
            except Exception as exc:
                raw_path = _cache_akshare_failure(
                    raw_cache,
                    request_key,
                    exc,
                    upstream_written=upstream_path is not None,
                )
                store.record_raw_ingestion(
                    str(raw_path), "akshare", "daily_history", False, str(exc)
                )
                raise
            if symbol.asset_type != "stock":
                continue
            # P2-3：stock_cyq_em 筹码观测（辅助来源，原始响应先落盘）。
            # 筹码接口失败不拖垮日线抓取：失败也作为一条 error 观测留痕。
            try:
                chip_record = fetch_chip_source(
                    symbol.thscode,
                    adjust=adjust,
                    raw_cache=raw_cache,
                    store=store,
                )
                store.record_chip_source_observations([to_observation_row(chip_record)])
                if chip_record.status == "ok":
                    chip_records += 1
                else:
                    chip_errors.append(f"{symbol.thscode}: {chip_record.error}")
            except Exception as exc:
                chip_errors.append(f"{symbol.thscode}: {exc}")
    result = {
        "symbols": len(symbols),
        "rows_written": rows_written,
        "chip_observations": chip_records,
        "chip_errors": chip_errors,
        "errors": errors,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
