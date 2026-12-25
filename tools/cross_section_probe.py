#!/usr/bin/env python
"""横截面动量分档预检（信号族研究第三族 probe）。

目的：在 MA 结构族之外，检验「过去 N 日收益的横截面排名」在库内数据上
是否存在可用的单调结构。负结果可直接毙掉该方向；正结果**不可直接采信**。

偏差性质（写死，不许忘）：
- 库内 ``daily_bars`` 的 5381 只标的全部存活到 2026-10 之后，是按 2026-12
  现存名单回补的历史快照——同为幸存者池，且不含 2022 年以来退市的 100+ 家。
- 幸存者偏差**高估赢家档（Q5）收益**：本应退市、拉低 Q5 的成员不在库里。
  因此「预检不达标 → 毙」是保守正确的；「预检达标」仅代表值得先补数据债
  ``universe``（含退市股的 point-in-time 全市场）再做终审复核。

判据（全达标才算预检通过）：
1. Q5−Q1 毛 T+20 价差 ≥ +1%；
2. 档均值与档序号的皮尔逊相关 ≥ 0.8（单调）；
3. Q5 扣费净 ≥ 0（买最强档不亏钱）；
4. Q5−Q1 价差在 ≥4/5 个年份非负（分年稳健）。

工程近似（预检级别，声明于报告）：
- 停牌断档过滤：LAG/LEAD 取 N 行后若日期差超 ``GAP_TOLERANCE_DAYS`` 自然日，
  视为跨停牌取价，剔除该行；
- 北交所（92 前缀）剔除：流动性约为主板 1/9 且涨跌停机制不同；
- ST/低价/涨跌停不可交易等执行细节未建模（无名称与盘口数据）；
- 信号日收盘建仓、T+20 收盘对收盘，与 ``signal_family_evaluator`` 同口径。
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import date
from pathlib import Path
from typing import Any

HOLDING_DAYS = 20
ROUND_TRIP_COST = 0.00276
MOMENTUM_WINDOWS = (20, 60)
GAP_TOLERANCE_DAYS = 40  # 最小容差，实际按窗口缩放：max(40, window*2)


def _gap_tolerance(window: int) -> int:
    """停牌断档容差（自然日）：N 个交易日约 1.4N 自然日，取 2 倍窗口宽。"""
    return max(GAP_TOLERANCE_DAYS, window * 2)


QUANTILES = 5
SPREAD_THRESHOLD = 0.01
MONOTONIC_CORRELATION_THRESHOLD = 0.8
MIN_YEARS_NONNEGATIVE = 4


def _bars_union_sql(universe: str) -> str:
    """``snapshot`` = 现存名单回补池；``pit`` = 并入退市股（幸存者修正）。

    PIT 语义：退市股数据天然止于其最后一个交易日，LEAD 越过退市点为
    NULL → 被分档前的完整性过滤排除——退市前最后 ``HOLDING_DAYS`` 个
    交易日的信号无法计算 T+20，真实退市损失发生在窗口内时**不会**被
    计入该信号行，这是口径声明而非缺陷（终审结论按此口径解读）。
    """
    if universe == "snapshot":
        return """
        SELECT thscode, trade_date, close
        FROM daily_bars
        WHERE adjust = 'forward' AND source = 'hithink'
          AND thscode NOT LIKE '92%'
        """
    return """
        SELECT thscode, trade_date, close
        FROM daily_bars
        WHERE adjust = 'forward' AND source = 'hithink'
          AND thscode NOT LIKE '92%'
        UNION ALL
        SELECT thscode, trade_date, close
        FROM delisted_daily_bars
        WHERE adjust = 'qfq'
          AND thscode NOT LIKE '92%'
          AND source IN ('tencent', 'eastmoney')
        """


def _fetch_tiles(
    connection: Any,
    start: date,
    end: date,
    window: int,
    universe: str = "snapshot",
) -> list[tuple[str, int, float | None]]:
    """返回 (year, tile, forward_return) 有效行列表。

    ``forward_return`` 为 ``None`` 的行（T+20 缺失，如样本末端）不参与聚合。
    """
    rows = connection.execute(
        f"""
        WITH all_bars AS (
            {_bars_union_sql(universe)}
        ),
        win AS (
            SELECT thscode,
                   trade_date,
                   close,
                   LAG(close, {window}) OVER w AS close_lag,
                   LAG(trade_date, {window}) OVER w AS date_lag,
                   LEAD(close, {HOLDING_DAYS}) OVER w AS close_fwd,
                   LEAD(trade_date, {HOLDING_DAYS}) OVER w AS date_fwd
            FROM all_bars
            WHERE trade_date BETWEEN ? AND ?
            WINDOW w AS (PARTITION BY thscode ORDER BY trade_date)
        ),
        signals AS (
            -- 分档只对「回看与前瞻都有效」的完整行进行：fwd 无效的行
            -- （样本末端、停牌断档）若先参与 NTILE 会挤占档位名额，
            -- 污染分档后再被聚合排除。
            SELECT trade_date,
                   thscode,
                   close,
                   close_fwd,
                   close / close_lag - 1.0 AS momentum
            FROM win
            WHERE close_lag IS NOT NULL
              AND close_lag > 0
              AND date_lag >= trade_date - INTERVAL {_gap_tolerance(window)} DAY
              AND close > 0
              AND close_fwd IS NOT NULL
              AND date_fwd <= trade_date + INTERVAL {_gap_tolerance(HOLDING_DAYS)} DAY
        ),
        ranked AS (
            SELECT trade_date,
                   thscode,
                   close,
                   close_fwd,
                   -- 升序：tile=1 为动量最弱（Q1），tile=5 为最强（Q5），
                   -- 与判据「Q5−Q1 价差 ≥ +1%」的语义一致。
                   NTILE({QUANTILES}) OVER (
                       PARTITION BY trade_date
                       ORDER BY momentum ASC, thscode
                   ) AS tile
            FROM signals
        )
        SELECT strftime(trade_date, '%Y') AS yr,
               tile,
               close_fwd / close - 1.0 AS fwd_ret
        FROM ranked
        ORDER BY yr, tile
        """,
        [start, end],
    ).fetchall()
    return [
        (str(row[0]), int(row[1]), None if row[2] is None else float(row[2]))
        for row in rows
    ]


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
    q5_net = all_period[tiles[-1]]["net_mean"]
    spreads_by_year = {
        yr: yearly[yr][tiles[-1]]["gross_mean"] - yearly[yr][tiles[0]]["gross_mean"]
        for yr in yearly
        if all(yearly[yr][t]["count"] > 0 for t in tiles)
    }
    nonnegative = sum(1 for s in spreads_by_year.values() if s >= 0)
    passed = (
        spread >= SPREAD_THRESHOLD
        and correlation >= MONOTONIC_CORRELATION_THRESHOLD
        and q5_net >= 0
        and nonnegative >= MIN_YEARS_NONNEGATIVE
    )
    return {
        "q5_q1_gross_spread": spread,
        "tile_monotonic_correlation": correlation,
        "q5_net_mean": q5_net,
        "yearly_spreads": spreads_by_year,
        "years_nonnegative": nonnegative,
        "passed": passed,
    }


def probe(
    connection: Any,
    start: date,
    end: date,
    windows: tuple[int, ...] = MOMENTUM_WINDOWS,
    universe: str = "snapshot",
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "schema_version": 1,
        "metadata": {
            "kind": "cross_section_momentum_probe",
            "universe": universe,
            "pool": (
                "universe_snapshot"
                if universe == "snapshot"
                else "pit_snapshot_plus_delisted"
            ),
            "bias_note": (
                "snapshot：库内 daily_bars 为 2026-12 现存名单回补快照——幸存者池"
                "（5381 只全部存活至 2026-10 后，无退市股）：赢家档收益被高估。"
                "pit：并入 delisted_daily_bars 退市股（腾讯/东财 qfq），窗口内"
                "退市的输家真实进入输家档，是幸存者修正后的终审口径；退市前"
                "最后 HOLDING_DAYS 日的信号因无法计算 T+20 被排除（口径声明，"
                "见 _bars_union_sql）。"
            ),
            "start": start.isoformat(),
            "end": end.isoformat(),
            "holding_days": HOLDING_DAYS,
            "round_trip_cost": ROUND_TRIP_COST,
            "gap_tolerance_days": "max(40, window * 2)",
            "quantiles": QUANTILES,
            "excluded": ["92-prefix (BSE)"],
        },
        "windows": {},
    }
    if universe == "pit":
        result["metadata"]["delisted_symbols"] = connection.execute(
            "SELECT COUNT(DISTINCT thscode) FROM delisted_daily_bars"
        ).fetchone()[0]
        result["metadata"]["delisted_rows"] = connection.execute(
            "SELECT COUNT(*) FROM delisted_daily_bars"
        ).fetchone()[0]
    for window in windows:
        rows = _fetch_tiles(connection, start, end, window, universe=universe)
        all_period = _tile_stats(rows)
        years = sorted({yr for yr, _, _ in rows})
        yearly = {
            yr: _tile_stats([(yr2, t, r) for yr2, t, r in rows if yr2 == yr])
            for yr in years
        }
        verdict = _judge(all_period, yearly)
        result["windows"][str(window)] = {
            "all_period": all_period,
            "yearly": yearly,
            "verdict": verdict,
        }
    result["probe_passed"] = any(
        w["verdict"]["passed"] for w in result["windows"].values()
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/panfeng.duckdb")
    parser.add_argument("--start", default="2022-01-04")
    parser.add_argument("--end", default="2026-12-25")
    parser.add_argument(
        "--window",
        type=int,
        nargs="*",
        default=list(MOMENTUM_WINDOWS),
        help="动量回看窗口（交易日），默认 20 与 60 各跑一遍",
    )
    parser.add_argument("--out", default=None)
    parser.add_argument(
        "--universe",
        choices=("snapshot", "pit"),
        default="snapshot",
        help="snapshot=现存名单回补池；pit=并入退市股（幸存者修正终审口径）",
    )
    args = parser.parse_args(argv)

    from panfeng.storage.duckdb_store import DuckDBStore

    with DuckDBStore(args.db, read_only=True) as store:
        result = probe(
            store.connection,
            start=date.fromisoformat(args.start),
            end=date.fromisoformat(args.end),
            windows=tuple(args.window),
            universe=args.universe,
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
