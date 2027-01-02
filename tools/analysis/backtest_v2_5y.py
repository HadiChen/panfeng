#!/usr/bin/env python3
"""Multi-year, read-only daily-reconstructible replay of the v2 signal layer.

Calls the production decision code unchanged: ``classify_structure``,
``route_setup``, ``evaluate_setup``, ``build_v2_candidates_from_signal_input``
and the production indicator producers.  It does **not** call
``build_signal_input``'s provenance/gate wrapper, because ``fact_provenance``
and ``source_status`` only start in 2026-09 and the wrapper is deliberately
fail-closed on missing provenance; synthesising historical provenance rows
would be fabricating audit evidence.  Instead every daily feature that can be
derived from the real 2022-2026 OHLCV history is computed with the production
formulas, and intraday / chip / sentiment / probe fields are left absent so
the production fail-closed semantics apply unchanged.

Calibration: on 2026-12-31 the reconstructed daily fields match the frozen
``signal-input-final.json`` (MA/slope to ~1e-13, close/volume/invalidation
exactly); the residual signal difference is quantified in the report.

Outputs a JSON ledger of ``setup_status == 'signal'`` rows plus coverage.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, time
import json
from pathlib import Path
import sys
from typing import Any

import duckdb
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from panfeng.automation.signal_input import (  # noqa: E402
    _extended_indicator_fields,
    _volume_price_state,
    load_automation_config,
)
from panfeng.automation.v2_pipeline import build_v2_candidates_from_signal_input  # noqa: E402
from panfeng.config import load_watchlist  # noqa: E402
from panfeng.data.time_context import MARKET_TZ  # noqa: E402
from panfeng.indicators.features import build_features  # noqa: E402
from panfeng.indicators.ma import (  # noqa: E402
    convergence_score,
    moving_average_slopes,
    moving_averages,
)
from panfeng.indicators.structure_features import cross_state_fact  # noqa: E402
from panfeng.regime.market_benchmark import market_benchmark_for  # noqa: E402
from panfeng.regime.market_regime import market_regime  # noqa: E402
from panfeng.regime.sector_stage import sector_stage  # noqa: E402
from panfeng.symbols import flatten_watchlist  # noqa: E402

_COLS = "thscode, trade_date, open, high, low, close, volume, turnover"
_HISTORY_BARS = 200


def _num(value: object) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _fact_value(fact: Any) -> float | str | None:
    value = getattr(fact, "value", fact)
    if isinstance(value, str) and value == "unknown":
        return None
    return value


def _load_tables(
    db_path: Path,
) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame]]:
    conn = duckdb.connect(str(db_path), read_only=True)
    daily = {}
    for code, group in (
        conn.execute(
            f"SELECT {_COLS} FROM daily_bars WHERE source='hithink' AND adjust='forward' "
            "AND trade_date >= '2021-01-01' ORDER BY thscode, trade_date"
        )
        .fetchdf()
        .groupby("thscode", sort=False)
    ):
        daily[code] = _normalize_dates(group)
    index = {}
    for code, group in (
        conn.execute(
            f"SELECT {_COLS} FROM index_daily_bars WHERE source='hithink' "
            "AND trade_date >= '2021-01-01' ORDER BY thscode, trade_date"
        )
        .fetchdf()
        .groupby("thscode", sort=False)
    ):
        index[code] = _normalize_dates(group)
    conn.close()
    return daily, index


def _normalize_dates(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.reset_index(drop=True)
    out["trade_date"] = pd.to_datetime(out["trade_date"]).dt.date
    return out


def _benchmark_series(index: dict[str, pd.DataFrame], code: str) -> pd.Series:
    frame = index[code]
    return pd.Series(
        frame["close"].to_numpy(dtype=float),
        index=pd.to_datetime(frame["trade_date"]).dt.date,
        name="benchmark_close",
    )


def _market_regime_by_day(bench: pd.Series) -> dict[date, str]:
    frame = pd.DataFrame({"close": bench})
    mv = moving_averages(frame["close"], windows=(5, 10, 20, 60))
    frame = frame.join(mv)
    return {d: state for d, state in zip(frame.index, market_regime(frame))}


def _sector_stage_by_day(
    sector_frame: pd.DataFrame, bench: pd.Series
) -> dict[date, str]:
    aligned = sector_frame.merge(
        bench.rename("benchmark_close").reset_index(),
        on="trade_date",
        how="left",
    )
    features = build_features(aligned)
    states = sector_stage(features)
    return {
        pd.Timestamp(row["trade_date"]).date(): str(state)
        for row, state in zip(features.to_dict("records"), states)
    }


def _structure_series(frame: pd.DataFrame) -> pd.DataFrame:
    close = pd.to_numeric(frame["close"], errors="coerce")
    moving = moving_averages(close, windows=(5, 10, 20, 60))
    slopes = moving_average_slopes(
        moving, columns=("ma5", "ma10", "ma20", "ma60"), lookback=5
    )
    out = moving.join(slopes)
    out["ma_convergence_score"] = convergence_score(
        close, moving, columns=("ma5", "ma20", "ma60")
    )
    out["ma5_ma20_cross"] = _fact_value(
        cross_state_fact(moving["ma5"], moving["ma20"], provenance=())
    )
    out["ma20_ma60_cross"] = _fact_value(
        cross_state_fact(moving["ma20"], moving["ma60"], provenance=())
    )
    return out


def _build_symbol_rows(
    code: str,
    frame: pd.DataFrame,
    benchmark_close: pd.Series,
    threshold_overrides: dict[str, float],
    *,
    atr_window: int,
    start_day: date,
    end_day: date,
) -> dict[date, dict[str, Any]]:
    aligned = frame.merge(
        benchmark_close.rename("benchmark_close").reset_index(),
        on="trade_date",
        how="left",
    )
    features = build_features(aligned)
    features["prior_high_20"] = (
        pd.to_numeric(features["close"], errors="coerce")
        .shift(1)
        .rolling(20, min_periods=20)
        .max()
    )
    features["low_20_prev"] = (
        pd.to_numeric(features["close"], errors="coerce")
        .shift(1)
        .rolling(20, min_periods=20)
        .min()
    )
    structure = _structure_series(frame)
    result: dict[date, dict[str, Any]] = {}
    dates = [pd.Timestamp(d).date() for d in frame["trade_date"]]
    for i in range(len(frame)):
        day = dates[i]
        if not (start_day <= day <= end_day):
            continue
        hist = frame.iloc[max(0, i - _HISTORY_BARS + 1) : i + 1]
        f = features.iloc[i]
        s = structure.iloc[i]
        ext = _extended_indicator_fields(
            hist,
            code=code,
            data_date=day.isoformat(),
            adjust="forward",
            source="hithink",
            atr_window=atr_window,
            benchmark_close=pd.Series(
                aligned["benchmark_close"]
                .iloc[max(0, i - _HISTORY_BARS + 1) : i + 1]
                .to_numpy(dtype=float)
            ),
            minute_bars=None,
        )
        ma5 = _num(s.get("ma5"))
        ma20 = _num(s.get("ma20"))
        ma60 = _num(s.get("ma60"))
        close = _num(f.get("close"))
        low20 = _num(f.get("low_20"))
        low20_prev = _num(f.get("low_20_prev"))
        prior_high = _num(f.get("prior_high_20"))
        structure_trigger = (
            max(v for v in (ma5, ma20) if v is not None)
            if ma5 is not None or ma20 is not None
            else close
        )
        row: dict[str, Any] = {
            "code": code,
            "name": code,
            "trade_date": day.isoformat(),
            "adjust": "forward",
            "close": close,
            "low": _num(f.get("low")),
            "ma5": ma5,
            "ma10": _num(s.get("ma10")),
            "ma20": ma20,
            "ma60": ma60,
            "rsi6": _num(f.get("rsi6")),
            "rsi14": _num(f.get("rsi14")),
            "ma5_slope_pct_5d": _num(s.get("ma5_slope_pct_5d")),
            "ma10_slope_pct_5d": _num(s.get("ma10_slope_pct_5d")),
            "ma20_slope_pct_5d": _num(s.get("ma20_slope_pct_5d")),
            "ma60_slope_pct_5d": _num(s.get("ma60_slope_pct_5d")),
            "ma60_slope_pct_5d_prev": _num(structure["ma60_slope_pct_5d"].iloc[i - 1])
            if i > 0
            else None,
            "ma_convergence_score": _num(s.get("ma_convergence_score")),
            "ma5_ma20_cross": s.get("ma5_ma20_cross"),
            "ma20_ma60_cross": s.get("ma20_ma60_cross"),
            "volume_ratio_5": _num(f.get("volume_ratio_5")),
            "volume_ma5": _num(f.get("volume_ma5")),
            "volume_5_vs_prev5_ratio": _num(f.get("volume_5_vs_prev5_ratio")),
            "distance_ma5_pct": _num(f.get("distance_ma5_pct")),
            "distance_ma20_pct": _num(f.get("distance_ma20_pct")),
            "high_20": _num(f.get("high_20")),
            "low_20": low20,
            "low_20_prev": low20_prev,
            "prior_high_20": prior_high,
            "relative_strength": _num(f.get("relative_strength")),
            "volume_price_state": _volume_price_state(f.to_dict()),
            "pressure": prior_high,
            "structure_trigger_price": structure_trigger,
            "invalidation_price": low20,
            "invalidation_price_prev": low20_prev,
            "previous_close": _num(f["close"])
            if i == 0
            else _num(features["close"].iloc[i - 1]),
            "structure_thresholds": threshold_overrides,
            **ext,
        }
        result[day] = row
    return result


def _signal_fields(candidate: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    return {
        "trade_date": row["trade_date"],
        "symbol": candidate.get("code"),
        "name": candidate.get("name"),
        "setup": str(candidate.get("setup_type") or ""),
        "structure_stage": str(candidate.get("structure_stage") or ""),
        "market_regime": str(row.get("market_regime") or ""),
        "sector_stage": str(row.get("sector_stage") or ""),
        "current_price": candidate.get("current_price"),
        "trigger_price": candidate.get("trigger_price"),
        "invalidation_price": candidate.get("invalidation_price"),
        "entry_band": candidate.get("entry_band"),
        "pressure": candidate.get("pressure"),
        "action_strength": candidate.get("action_strength"),
        "classification": candidate.get("classification"),
        "candidate_classification": candidate.get("candidate_classification"),
        "chase_probe": candidate.get("chase_probe"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db", type=Path, default=PROJECT_ROOT / "data" / "panfeng.duckdb"
    )
    parser.add_argument("--start", default="2022-01-04")
    parser.add_argument("--end", default="2026-12-31")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    root = PROJECT_ROOT
    watchlist_path = root / "configs" / "watchlist.yaml"
    watchlist = load_watchlist(path=watchlist_path, root=root)
    automation = load_automation_config(
        root / "configs" / "automation.yaml", watchlist=watchlist, project_root=root
    )
    daily, index = _load_tables(args.db)
    symbols = sorted(
        {s.thscode for s in flatten_watchlist(watchlist) if s.asset_type == "stock"}
    )
    if not symbols:
        raise SystemExit("watchlist has no stock symbols")

    benchmarks = {
        code: _benchmark_series(index, code)
        for code in ("000001.SH", "399001.SZ", "000688.SH")
    }
    bench_regimes = {
        code: _market_regime_by_day(series) for code, series in benchmarks.items()
    }
    sector_stages: dict[str, dict[date, str]] = {}
    for sector_code in set(automation.sector_by_symbol.values()):
        if sector_code in index:
            sector_stages[sector_code] = _sector_stage_by_day(
                index[sector_code], benchmarks["000001.SH"]
            )

    start_day, end_day = date.fromisoformat(args.start), date.fromisoformat(args.end)
    symbol_rows: dict[str, dict[date, dict[str, Any]]] = {}
    for symbol in symbols:
        if symbol not in daily:
            continue
        bench_code = market_benchmark_for(symbol)
        symbol_rows[symbol] = _build_symbol_rows(
            symbol,
            daily[symbol],
            benchmarks.get(bench_code, benchmarks["000001.SH"]),
            dict(automation.structure_parameters.thresholds_for(symbol)),
            atr_window=automation.structure_parameters.atr_window,
            start_day=start_day,
            end_day=end_day,
        )

    all_days = sorted(
        {
            pd.Timestamp(d).date()
            for rows in symbol_rows.values()
            for d in rows
            if date.fromisoformat(args.start)
            <= pd.Timestamp(d).date()
            <= date.fromisoformat(args.end)
        }
    )
    signals: list[dict[str, Any]] = []
    prev_stage: dict[str, tuple[str, str, str]] = {}
    setup_counts: dict[str, int] = {}
    for day in all_days:
        generated_at = datetime.combine(day, time(15, 35), tzinfo=MARKET_TZ)
        rows: list[dict[str, Any]] = []
        for symbol, by_day in symbol_rows.items():
            row = by_day.get(day)
            if row is None:
                continue
            row = dict(row)
            bench_code = market_benchmark_for(symbol)
            row["market_benchmark"] = bench_code
            row["market_regime"] = bench_regimes.get(bench_code, {}).get(day)
            mapped_sector = automation.sector_by_symbol.get(symbol)
            row["sector_stage"] = (
                sector_stages.get(mapped_sector, {}).get(day) if mapped_sector else None
            )
            if symbol in prev_stage:
                (
                    row["previous_structure_stage"],
                    row["previous_structure_transition"],
                    row["previous_structure_trade_date"],
                ) = prev_stage[symbol]
            rows.append(row)
        if not rows:
            continue
        payload = {"rows": rows, "trade_date": day.isoformat(), "mode": "close"}
        candidates = build_v2_candidates_from_signal_input(
            payload, mode="close", generated_at=generated_at
        )
        for row, cand in zip(rows, candidates):
            # Carry forward the current day's structure decision for the next
            # day's previous_* inputs (strictly point-in-time).
            status = str(cand.get("setup_status") or "")
            stage = str(cand.get("structure_stage") or "")
            transition = str(cand.get("structure_transition") or "")
            prev_stage[row["code"]] = (stage, transition, row["trade_date"])
            if status != "signal":
                continue
            signals.append(_signal_fields(cand, row))
            setup_key = str(cand.get("setup_type") or "")
            setup_counts[setup_key] = setup_counts.get(setup_key, 0) + 1

    out = {
        "start": args.start,
        "end": args.end,
        "trade_days": len(all_days),
        "universe": len(symbol_rows),
        "signal_count": len(signals),
        "setup_counts": setup_counts,
        "error_days": [],
        "signals": signals,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"days={len(all_days)} universe={len(symbol_rows)} signals={len(signals)} "
        f"setups={setup_counts} -> {args.out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
