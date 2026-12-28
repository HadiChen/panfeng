#!/usr/bin/env python
"""质量/成长因子横截面分档预检（信号族研究第四族 probe，族 4a）。

目的：检验 ``fundamentals_snapshots`` 的三个 PIT 财务因子（ROE 加权、净利润
增速、营收增速）在库内全市场横截面上是否存在可用的单调结构。负结果可直接
毙掉该方向；正结果**不可直接采信**（见偏差声明）。

判据（预注册于 signal-family-evaluation-plan.md §9，全达标才「建」）：
1. tile5（因子最大档）扣费净 ≥ +1%（T+20 或 T+60 任一窗口）；
2. tile5 逐年净收益 ≥ 4/5 年非负；
3. Q5−Q1 毛 spread ≥ +1%（分层有效性）；
4. 分档单调相关 ≥ +0.5（因子方向稳定）。

偏差性质（写死，不许忘）：
- 幸存者偏差方向与动量族**相反**：退市股集中在低质量端，``fundamentals_snapshots``
  对 196 只退市股覆盖为 0，缺失使**低质量档收益被高估 → 质量价差被低估**。
  负结果（不达标）→ 真值只会更差，毙案方向保守正确；正结果达标 → 不能直接
  建，须先补退市股财务数据债再复核。
- ``as_of_date`` = 法定最晚披露日（hithink 重述数打最晚戳）→ 无前视，但比真实
  知悉时点晚（保守方向）。
- 2026 年财务抓取不完整（2026-2 仅 2 行）→ 2026 年样本自动回退用 2025 年报
  （``as_of <= t`` 保证无前视，新鲜度下降）。

口径：
- 月度再平衡：每月首个有 bar 的交易日；取 ``as_of_date <= t`` 的最新
  ``report_period`` 快照（同 period 重述取最新 ``as_of_date``）。
- 持有：T+20 / T+60 收盘对收盘，round-trip 0.276%（与族 3 同费率）。
- 分档：五档 NTILE（ASC，tile5 = 因子最大档），**前瞻无效行不参与分档**
  （族 3 NTILE 教训：样本末端/停牌断档行先分档会挤占名额）。
- 停牌容差：max(40, holding*2) 自然日；北交所（92 前缀）剔除；
  ST/低价/涨跌停不可执行未建模（无名称与盘口数据）。
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import date
from pathlib import Path
from typing import Any

HOLDING_DAYS_DEFAULT = (20, 60)
ROUND_TRIP_COST = 0.00276
FACTORS_DEFAULT = ("roe_weighted", "net_profit_yoy", "revenue_yoy")

QUANTILES = 5
BEST_TILE_NET_THRESHOLD = 0.01
SPREAD_THRESHOLD = 0.01
MONOTONIC_CORRELATION_THRESHOLD = 0.5
MIN_YEARS_NONNEGATIVE = 4
GAP_TOLERANCE_DAYS_MIN = 40


def _gap_tolerance(holding: int) -> int:
    return max(GAP_TOLERANCE_DAYS_MIN, holding * 2)


def _fetch_tiles(
    connection: Any,
    start: date,
    end: date,
    holding: int,
    factors: tuple[str, ...],
    include_debug: bool = False,
) -> tuple[dict[str, list[tuple[str, int, float | None]]], dict[str, dict[str, Any]]]:
    """返回 ({factor: [(year, tile, fwd_ret), ...]}, debug)。

    每因子独立分档（因子值 NULL 的行不参与该因子分档——NTILE 的 NULLS LAST
    会把 NULL 票挤进尾档污染分档）；前瞻无效行（T+N 缺失/断档）不参与分档。
    ``debug``（仅 include_debug）含 signal_dates / codes_by_month / tile_of。
    """
    tolerance = _gap_tolerance(holding)
    factor_cols = ", ".join(factors)
    union_parts: list[str] = []
    for factor in factors:
        union_parts.append(
            f"""
        SELECT '{factor}' AS factor,
               strftime(t, '%Y') AS yr,
               NTILE({QUANTILES}) OVER (
                   PARTITION BY t ORDER BY {factor} ASC, p.thscode
               ) AS tile,
               p.close_fwd / p.close - 1.0 AS fwd_ret,
               p.t AS trade_date,
               p.thscode
        FROM ranked p
        WHERE {factor} IS NOT NULL
        """
        )
    union_sql = " UNION ALL ".join(union_parts)
    rows = connection.execute(
        f"""
        WITH bars AS (
            SELECT thscode, trade_date, close
            FROM daily_bars
            WHERE adjust = 'forward' AND source = 'hithink'
              AND thscode NOT LIKE '92%'
        ),
        win AS (
            SELECT thscode,
                   trade_date,
                   close,
                   LEAD(close, {holding}) OVER w AS close_fwd,
                   LEAD(trade_date, {holding}) OVER w AS date_fwd
            FROM bars
            WHERE trade_date BETWEEN ? AND ?
            WINDOW w AS (PARTITION BY thscode ORDER BY trade_date)
        ),
        rebal AS (
            -- 月度再平衡：每月首个有 bar 的交易日
            SELECT min(trade_date) AS t
            FROM win
            GROUP BY date_trunc('month', trade_date)
        ),
        sig_price AS (
            SELECT win.thscode,
                   win.trade_date AS t,
                   win.close,
                   win.close_fwd,
                   win.date_fwd
            FROM win JOIN rebal ON win.trade_date = rebal.t
            WHERE win.close > 0
        ),
        joined AS (
            -- PIT 因子：as_of_date <= t 才可见；最新 report_period 优先；
            -- 同 period 重述取最新 as_of_date
            SELECT p.t,
                   p.thscode,
                   p.close,
                   p.close_fwd,
                   p.date_fwd,
                   f.{factor_cols},
                   row_number() OVER (
                       PARTITION BY p.t, p.thscode
                       ORDER BY f.report_period DESC, f.as_of_date DESC
                   ) AS rn
            FROM sig_price p
            JOIN fundamentals_snapshots f
              ON f.thscode = p.thscode AND f.as_of_date <= p.t
        ),
        latest AS (
            SELECT * EXCLUDE (rn) FROM joined WHERE rn = 1
        ),
        -- 前瞻无效行不参与分档（挤占名额污染 NTILE）
        ranked AS (
            SELECT * FROM latest
            WHERE close_fwd IS NOT NULL
              AND date_fwd <= t + INTERVAL {tolerance} DAY
        )
        {union_sql}
        ORDER BY factor, yr, tile
        """,
        [start, end],
    ).fetchall()
    out: dict[str, list[tuple[str, int, float | None]]] = {f: [] for f in factors}
    debug: dict[str, dict[str, Any]] = {
        f: {"signal_dates": [], "codes_by_month": {}, "tile_of": {}} for f in factors
    }
    for row in rows:
        factor, yr, tile, fwd_ret, t, thscode = (
            str(row[0]),
            str(row[1]),
            int(row[2]),
            None if row[3] is None else float(row[3]),
            str(row[4]),
            str(row[5]),
        )
        out[factor].append((yr, tile, fwd_ret))
        if include_debug:
            month = t[:7]
            d = debug[factor]
            if t not in d["signal_dates"]:
                d["signal_dates"].append(t)
            d["codes_by_month"].setdefault(month, []).append(thscode)
            d["tile_of"].setdefault(month, {})[thscode] = tile
    if include_debug:
        for factor in factors:
            d = debug[factor]
            d["codes_by_month"] = {m: sorted(c) for m, c in d["codes_by_month"].items()}
    return out, debug


def _tile_stats(
    rows: list[tuple[str, int, float | None]],
) -> dict[str, dict[str, float]]:
    stats: dict[str, dict[str, float]] = {}
    for tile in range(1, QUANTILES + 1):
        returns = [r for _, t, r in rows if t == tile and r is not None]
        count = len(returns)
        if count == 0:
            stats[str(tile)] = {
                "count": 0,
                "gross_mean": 0.0,
                "net_mean": 0.0,
                "win_rate": 0.0,
            }
            continue
        gross = sum(returns) / count
        stats[str(tile)] = {
            "count": count,
            "gross_mean": gross,
            "net_mean": gross - ROUND_TRIP_COST,
            "win_rate": sum(1 for r in returns if r > 0) / count,
        }
    return stats


def _pearson(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    if var_x == 0 or var_y == 0:
        return 0.0
    return cov / math.sqrt(var_x * var_y)


def _judge(
    all_period: dict[str, dict[str, float]],
    yearly: dict[str, dict[str, dict[str, float]]],
) -> dict[str, Any]:
    tiles = [str(t) for t in range(1, QUANTILES + 1)]
    gross = [all_period[t]["gross_mean"] for t in tiles]
    spread = gross[-1] - gross[0]
    correlation = _pearson([float(t) for t in tiles], gross)
    best_net = all_period[tiles[-1]]["net_mean"]
    best_yearly_net = {
        yr: yearly[yr][tiles[-1]]["net_mean"]
        for yr in yearly
        if yearly[yr][tiles[-1]]["count"] > 0
    }
    nonnegative = sum(1 for v in best_yearly_net.values() if v >= 0)
    passed = (
        best_net >= BEST_TILE_NET_THRESHOLD
        and spread >= SPREAD_THRESHOLD
        and correlation >= MONOTONIC_CORRELATION_THRESHOLD
        and nonnegative >= MIN_YEARS_NONNEGATIVE
    )
    return {
        "best_tile_net_mean": best_net,
        "q5_q1_gross_spread": spread,
        "tile_monotonic_correlation": correlation,
        "best_tile_yearly_net": best_yearly_net,
        "years_nonnegative": nonnegative,
        "passed": passed,
    }


def probe(
    connection: Any,
    start: date | str,
    end: date | str,
    holdings: tuple[int, ...] = HOLDING_DAYS_DEFAULT,
    factors: tuple[str, ...] = FACTORS_DEFAULT,
    include_debug: bool = False,
) -> dict[str, Any]:
    if isinstance(start, str):
        start = date.fromisoformat(start)
    if isinstance(end, str):
        end = date.fromisoformat(end)
    covered = connection.execute(
        """
        SELECT count(DISTINCT thscode) FROM fundamentals_snapshots
        WHERE thscode NOT LIKE '92%'
        """
    ).fetchone()[0]
    result: dict[str, Any] = {
        "schema_version": 1,
        "metadata": {
            "kind": "quality_factor_probe",
            "start": start.isoformat(),
            "end": end.isoformat(),
            "holdings": list(holdings),
            "factors": list(factors),
            "rebalance": "monthly (first trading day with bars)",
            "fundamental_symbols_covered": covered,
            "round_trip_cost": ROUND_TRIP_COST,
            "quantiles": QUANTILES,
            "gap_tolerance_days": "max(40, holding * 2)",
            "excluded": ["92-prefix (BSE)"],
            "bias_note": (
                "fundamentals_snapshots 对退市股覆盖为 0（现存名单抓取）——"
                "退市股集中在低质量端，缺失使低质量档收益被高估、质量价差被"
                "低估：负结果（不达标）毙案方向保守正确；正结果达标不能直接"
                "建，须先补退市股财务数据债复核。as_of_date=法定最晚披露日"
                "（无前视但晚于真实知悉时点）。2026 年财务不完整（2026-2 仅"
                "2 行），2026 样本回退用 2025 年报。"
            ),
        },
        "holdings": {},
    }
    for holding in holdings:
        tiles_by_factor, debug = _fetch_tiles(
            connection, start, end, holding, factors, include_debug=include_debug
        )
        windows: dict[str, Any] = {}
        for factor, rows in tiles_by_factor.items():
            all_period = _tile_stats(rows)
            years = sorted({yr for yr, _, _ in rows})
            yearly = {
                yr: _tile_stats([(yr2, t, r) for yr2, t, r in rows if yr2 == yr])
                for yr in years
            }
            windows[factor] = {
                "all_period": all_period,
                "yearly": yearly,
                "verdict": _judge(all_period, yearly),
            }
            if include_debug:
                windows[factor]["_debug"] = debug[factor]
        result["holdings"][str(holding)] = windows
    result["probe_passed"] = any(
        w["verdict"]["passed"]
        for holding in result["holdings"].values()
        for w in holding.values()
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/panfeng.duckdb")
    parser.add_argument("--start", default="2022-01-04")
    parser.add_argument("--end", default="2026-12-25")
    parser.add_argument(
        "--holding",
        type=int,
        nargs="*",
        default=list(HOLDING_DAYS_DEFAULT),
        help="持有期（交易日），默认 20 与 60 各跑一遍",
    )
    parser.add_argument(
        "--factor",
        nargs="*",
        default=list(FACTORS_DEFAULT),
        help="fundamentals_snapshots 因子列，默认三个全部",
    )
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    from panfeng.storage.duckdb_store import DuckDBStore

    with DuckDBStore(args.db, read_only=True) as store:
        result = probe(
            store.connection,
            start=date.fromisoformat(args.start),
            end=date.fromisoformat(args.end),
            holdings=tuple(args.holding),
            factors=tuple(args.factor),
        )
    text = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    print(text)
    return 0 if result["probe_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
