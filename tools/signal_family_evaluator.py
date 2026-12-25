#!/usr/bin/env python3
"""Signal-family evaluator: reproducible, production-caliber event statistics.

Evaluates daily-bar structure signals (MA pullback / breakout) with T+20
forward returns, gross and net of the BudgetPolicy fee/slippage caliber, and
stratified by market context or sector momentum.

Calibers are explicit and auditable:

* ``production`` matches the shipped structure rules:
  - MA pullback: ``ma5 > ma20 > ma60``, ``ma20 < close <= ma5``, and each MA's
    5-day rolling linear-regression slope (pct/day) >= +0.10
    (``panfeng/regime/structure.py:_is_trend_pullback`` +
    ``panfeng/indicators/structure_features.py:SLOPE_THRESHOLDS``).
  - breakout: ``close > prior_high_20`` (prior 20 *closing* highs, shifted) and
    ``trend_extension`` structure (``close > ma5 > ma20 > ma60``, all three
    slopes up) (``panfeng/strategies/setup_evaluator.py:BREAKOUT_FOLLOW``).
* ``simple`` uses 1-day MA direction (``maX[t] > maX[t-1]``) for the same
  ordering/band conditions, as an approximate cross-check against the
  2026-12-14 one-off backtest whose script was not committed.

No look-ahead: signal at T uses bars up to T only; forward return is
``close[T+20] / close[T] - 1``. Pool defaults to the current 8-sector union,
with an optional full-market caliber for survivorship-bias cross-checks.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import statistics
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.storage.duckdb_store import DuckDBStore

SECTOR_CODES = (
    "881133.TI",
    "881273.TI",
    "881141.TI",
    "881162.TI",
    "881105.TI",
    "881155.TI",
    "881148.TI",
    "881166.TI",
)
SHANGHAI_INDEX = "000001.SH"
SLOPE_UP_THRESHOLD = 0.10
BUY_FEE_RATE = 0.00026
SELL_FEE_RATE = 0.0005
SLIPPAGE_RATE = 0.001
ROUND_TRIP_COST = BUY_FEE_RATE + SELL_FEE_RATE + 2 * SLIPPAGE_RATE
HOLDING_DAYS = 20


def _sma(values: list[float], window: int, index: int) -> float | None:
    if index + 1 < window:
        return None
    return sum(values[index + 1 - window : index + 1]) / window


def _slope_pct_5d(values: list[float | None], index: int) -> float | None:
    """Rolling 5-point linear-regression slope as percent of mean per day."""

    if index < 4:
        return None
    raw = values[index - 4 : index + 1]
    if any(value is None or value == 0 for value in raw):
        return None
    numbers = [float(value) for value in raw if value is not None]
    x_values = list(range(5))
    x_sum = sum(x_values)
    y_sum = sum(numbers)
    xy_sum = sum(x * y for x, y in zip(x_values, numbers))
    x2_sum = sum(x * x for x in x_values)
    denominator = 5 * x2_sum - x_sum * x_sum
    if denominator == 0 or y_sum == 0:
        return None
    slope = (5 * xy_sum - x_sum * y_sum) / denominator
    return slope / y_sum * 100.0


def _load_bars(
    store: DuckDBStore,
    *,
    pool: str,
    start: date,
    end: date,
) -> tuple[
    dict[str, list[tuple[date, float, float]]], dict[str, list[tuple[date, float]]]
]:
    connection = store.connection
    sector_filter = (
        "thscode IN (SELECT DISTINCT thscode FROM sector_memberships "
        f"WHERE sector_code IN ({','.join('?' for _ in SECTOR_CODES)}))"
    )
    where_pool = "" if pool == "universe" else f"AND {sector_filter}"
    params: list[Any] = [] if pool == "universe" else list(SECTOR_CODES)
    rows = connection.execute(
        f"""SELECT thscode, trade_date, close, volume
            FROM daily_bars
            WHERE adjust = 'forward' AND source = 'hithink'
              AND trade_date BETWEEN ? AND ? {where_pool}
            ORDER BY thscode, trade_date""",
        [start, end, *params],
    ).fetchall()
    by_symbol: dict[str, list[tuple[date, float, float]]] = defaultdict(list)
    for code, trade_date, close, volume in rows:
        by_symbol[str(code)].append((trade_date, float(close), float(volume)))

    index_codes = (SHANGHAI_INDEX, *SECTOR_CODES)
    index_rows = connection.execute(
        f"""SELECT thscode, trade_date, close
           FROM index_daily_bars
           WHERE trade_date BETWEEN ? AND ?
             AND thscode IN ({",".join("?" for _ in index_codes)})
           ORDER BY thscode, trade_date""",
        [start, end, *index_codes],
    ).fetchall()
    by_index: dict[str, list[tuple[date, float]]] = defaultdict(list)
    for code, trade_date, close in index_rows:
        by_index[str(code)].append((trade_date, float(close)))
    return by_symbol, by_index


def _index_state(
    by_index: dict[str, list[tuple[date, float]]],
) -> dict[str, dict[date, dict[str, Any]]]:
    """Per-index, per-date MA20 / R20 state (T-day close only)."""

    states: dict[str, dict[date, dict[str, Any]]] = {}
    for code, rows in by_index.items():
        closes = [row[1] for row in rows]
        per_day: dict[date, dict[str, Any]] = {}
        for i, (trade_date, close) in enumerate(rows):
            ma20 = _sma(closes, 20, i)
            r20 = close / closes[i - 20] - 1.0 if i >= 20 else None
            per_day[trade_date] = {
                "close": close,
                "above_ma20": None if ma20 is None else close > ma20,
                "r20": r20,
            }
        states[code] = per_day
    return states


def _volume_ratio(volumes: list[float], index: int) -> float | None:
    if index < 20:
        return None
    prior = sum(volumes[index - 20 : index]) / 20
    return None if prior <= 0 else volumes[index] / prior


def _generate_signals(
    by_symbol: dict[str, list[tuple[date, float, float]]],
    *,
    caliber: str,
) -> list[dict[str, Any]]:
    signals: list[dict[str, Any]] = []
    for symbol, rows in by_symbol.items():
        closes = [row[1] for row in rows]
        volumes = [row[2] for row in rows]
        count = len(rows)
        ma5 = [_sma(closes, 5, i) for i in range(count)]
        ma20 = [_sma(closes, 20, i) for i in range(count)]
        ma60 = [_sma(closes, 60, i) for i in range(count)]
        if caliber == "production":
            s5 = [_slope_pct_5d(ma5, i) for i in range(count)]
            s20 = [_slope_pct_5d(ma20, i) for i in range(count)]
            s60 = [_slope_pct_5d(ma60, i) for i in range(count)]
        for i in range(60, count - HOLDING_DAYS):
            m5, m20, m60 = ma5[i], ma20[i], ma60[i]
            if m5 is None or m20 is None or m60 is None:
                continue
            if caliber == "production":
                p5, p20, p60 = s5[i], s20[i], s60[i]
                if p5 is None or p20 is None or p60 is None:
                    continue
                slopes_up = (
                    p5 >= SLOPE_UP_THRESHOLD
                    and p20 >= SLOPE_UP_THRESHOLD
                    and p60 >= SLOPE_UP_THRESHOLD
                )
            else:
                prev5, prev20, prev60 = ma5[i - 1], ma20[i - 1], ma60[i - 1]
                if prev5 is None or prev20 is None or prev60 is None:
                    continue
                slopes_up = m5 > prev5 and m20 > prev20 and m60 > prev60
            close = closes[i]
            gross = closes[i + HOLDING_DAYS] / close - 1.0
            volume_ratio = _volume_ratio(volumes, i)
            base = {
                "symbol": symbol,
                "date": rows[i][0],
                "close": close,
                "gross_return": gross,
                "net_return": gross - ROUND_TRIP_COST,
                "volume_ratio": volume_ratio,
            }
            if slopes_up and m5 > m20 > m60 and m20 < close <= m5:
                signals.append({**base, "setup": "ma_pullback"})
            prior_high_20 = max(closes[i - 20 : i])
            if caliber == "production":
                is_breakout = close > prior_high_20 and slopes_up and close > m5
            else:
                is_breakout = close > prior_high_20
            if is_breakout:
                signals.append({**base, "setup": "breakout"})
    return signals


def _stats(signals: list[dict[str, Any]]) -> dict[str, Any]:
    if not signals:
        return {"count": 0}
    gross = [item["gross_return"] for item in signals]
    net = [item["net_return"] for item in signals]
    return {
        "count": len(signals),
        "win_rate": round(sum(1 for value in gross if value > 0) / len(gross), 4),
        "gross_mean": round(sum(gross) / len(gross), 6),
        "gross_median": round(statistics.median(gross), 6),
        "net_mean": round(sum(net) / len(net), 6),
        "net_median": round(statistics.median(net), 6),
        "per_month": round(len(signals) / 58.0, 2),
    }


def _by_year(signals: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for item in signals:
        grouped[item["date"].year].append(item)
    return {str(year): _stats(grouped[year]) for year in sorted(grouped)}


def _by_bucket(
    signals: list[dict[str, Any]],
    key: str,
    buckets: tuple[tuple[str, Any, Any], ...],
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for name, low, high in buckets:
        subset = [
            item
            for item in signals
            if item[key] is not None and low <= item[key] < high
        ]
        result[name] = _stats(subset)
    return result


def evaluate(
    *,
    db: Path,
    pool: str,
    caliber: str,
    start: date,
    end: date,
    sector_by_symbol: dict[str, str] | None = None,
) -> dict[str, Any]:
    with DuckDBStore(db, read_only=True) as store:
        by_symbol, by_index = _load_bars(store, pool=pool, start=start, end=end)
        if sector_by_symbol is None and pool == "sector8":
            rows = store.connection.execute(
                f"""SELECT thscode, sector_code FROM sector_memberships
                    WHERE sector_code IN ({",".join("?" for _ in SECTOR_CODES)})""",
                list(SECTOR_CODES),
            ).fetchall()
            sector_by_symbol = {str(code): str(sector) for code, sector in rows}
    index_states = _index_state(by_index)
    signals = _generate_signals(by_symbol, caliber=caliber)

    # T-day context: market MA20 and sector momentum (same-day close, no look-ahead).
    for item in signals:
        market = index_states.get(SHANGHAI_INDEX, {}).get(item["date"], {})
        item["market_above_ma20"] = market.get("above_ma20")
        sector = (sector_by_symbol or {}).get(item["symbol"])
        sector_state = index_states.get(sector or "", {}).get(item["date"], {})
        item["sector_code"] = sector
        item["sector_strong"] = (
            None
            if sector_state.get("above_ma20") is None or sector_state.get("r20") is None
            else bool(sector_state["above_ma20"] and sector_state["r20"] > 0)
        )

    pullbacks = [item for item in signals if item["setup"] == "ma_pullback"]
    breakouts = [item for item in signals if item["setup"] == "breakout"]
    volume_buckets = (
        ("<0.5", 0.0, 0.5),
        ("0.5-0.7", 0.5, 0.7),
        ("0.7-0.9", 0.7, 0.9),
        ("0.9-1.2", 0.9, 1.2),
        ("1.2-1.5", 1.2, 1.5),
        (">=1.5", 1.5, 100.0),
    )
    return {
        "metadata": {
            "pool": pool,
            "caliber": caliber,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "symbols_with_bars": len(by_symbol),
            "holding_days": HOLDING_DAYS,
            "round_trip_cost": ROUND_TRIP_COST,
            "slope_up_threshold": SLOPE_UP_THRESHOLD
            if caliber == "production"
            else None,
        },
        "baseline": {
            "ma_pullback": _stats(pullbacks),
            "breakout": _stats(breakouts),
        },
        "sanity_checks": {
            "pullback_market_upper": _stats(
                [item for item in pullbacks if item["market_above_ma20"] is True]
            ),
            "pullback_market_lower": _stats(
                [item for item in pullbacks if item["market_above_ma20"] is False]
            ),
            "pullback_volume_ge_1_2": _stats(
                [item for item in pullbacks if (item["volume_ratio"] or 0) >= 1.2]
            ),
            "pullback_volume_buckets": _by_bucket(
                pullbacks, "volume_ratio", volume_buckets
            ),
        },
        "hypotheses": {
            "h1_market_context": {
                "ma_pullback_upper": _stats(
                    [item for item in pullbacks if item["market_above_ma20"] is True]
                ),
                "ma_pullback_lower": _stats(
                    [item for item in pullbacks if item["market_above_ma20"] is False]
                ),
                "breakout_upper": _stats(
                    [item for item in breakouts if item["market_above_ma20"] is True]
                ),
                "breakout_lower": _stats(
                    [item for item in breakouts if item["market_above_ma20"] is False]
                ),
                "yearly_pullback_upper": _by_year(
                    [item for item in pullbacks if item["market_above_ma20"] is True]
                ),
            },
            "h2_sector_momentum": {
                "ma_pullback_strong": _stats(
                    [item for item in pullbacks if item["sector_strong"] is True]
                ),
                "ma_pullback_weak": _stats(
                    [item for item in pullbacks if item["sector_strong"] is False]
                ),
                "breakout_sector_strong": _stats(
                    [item for item in breakouts if item["sector_strong"] is True]
                ),
                "breakout_sector_weak": _stats(
                    [item for item in breakouts if item["sector_strong"] is False]
                ),
                "yearly_pullback_strong": _by_year(
                    [item for item in pullbacks if item["sector_strong"] is True]
                ),
            },
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/panfeng.duckdb")
    parser.add_argument("--pool", choices=("sector8", "universe"), default="sector8")
    parser.add_argument(
        "--caliber", choices=("production", "simple"), default="production"
    )
    parser.add_argument("--start", default="2022-01-01")
    parser.add_argument("--end", default="2026-12-31")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    result = evaluate(
        db=Path(args.db),
        pool=args.pool,
        caliber=args.caliber,
        start=date.fromisoformat(args.start),
        end=date.fromisoformat(args.end),
    )
    text = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
