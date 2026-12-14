#!/usr/bin/env python3
"""Rule-based watchlist pool screener（规则化选票工具）.

把 watchlist 扩池/换血的"选票"步骤规则化：候选与现池过同一把尺子，
规则可复现、可审计、无人工偏好（2026-12-14 老大口径：选股按逻辑不按偏好）。

规则（三层，全部数据可查证）:

1. 可执行性硬门槛
   - 60 日均成交额 >= ``--min-turnover``（默认 2e8 元）：risk_budget 单笔名义
     <= 2 万，2 亿成交额下参与率 < 0.01%，滑点可控。
   - 在库日线 >= ``--min-bars``（默认 120）：MA60/结构判定需要完整历史，
     数据不足 fail-closed 排除。
   - 剔除 ST/退市（symbols 名称含 "ST"/"退"）。

2. 趋势存在性
   - R60（60 日收益）>= 板块 R60：板块内中期相对强势，与 TREND_PULLBACK /
     BREAKOUT_FOLLOW 的趋势前提对齐。用 60 日不用 20 日：20 日噪音大，
     且回测显示追短期强势（放量桶）负期望。

3. 防延展
   - R20 相对板块超额 <= ``--max-ext20``（默认 25%）：短期不极端，避免
     入池即 price_extended_no_chase。

排序: 板块内按 R60 相对超额降序，取 ``--per-sector``（默认 4）只；
达标不足则全取（宁缺毋滥）。现池个股重评：达标者占板块名额，
不达标者淘汰——规则面前票票平等。

依据（2026-12-14 五年回测，详见 TODO.md P2-4 验收记录与 .workbuddy/memory）:
- 低位抄底（20 日跌幅 P5 以下）T+20 胜率 0% → 池子只做右侧趋势票，不做左侧。
- 信号日放量 1.2x 过滤负贡献（-1.75%）→ 防延展上限防追高。
- 候选池 8 只月均信号量不足 → 每板块 4 只扩到约 32 只。

用法（收盘后跑，或显式传 --as-of 避免盘中半成品 bar 污染窗口）::

    python tools/pool_screener.py --as-of 2026-12-11 \
        --out data/reports/factors/2026-12-14/pool-screener.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import duckdb
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.symbols import normalize_thscode  # noqa: E402

STOCK_GROUPS_EXCLUDED = {"indices", "sector_indices", "etfs"}


def _load_watchlist_stocks(path: Path) -> set[str]:
    """Read configs/watchlist.yaml and return its individual stock codes."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"watchlist must be a mapping: {path}")
    stocks: set[str] = set()
    for group, values in data.items():
        if group in STOCK_GROUPS_EXCLUDED or not isinstance(values, list):
            continue
        for raw in values:
            symbol = normalize_thscode(raw, "stock")
            stocks.add(symbol.thscode)
    return stocks


def _load_target_sectors(path: Path) -> list[str]:
    """Read watchlist.yaml ``sector_indices`` — the sectors the pool serves.

    扫描边界 = 现行 sector_indices（signal_input fail-closed 校验的口径）：
    映射值板块必须在 sector_indices 里，超出它选票没有意义。
    """
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"watchlist must be a mapping: {path}")
    sectors = data.get("sector_indices")
    if not isinstance(sectors, list) or not sectors:
        raise ValueError(f"watchlist missing non-empty sector_indices: {path}")
    return [str(s) for s in sectors]


def _sector_returns(
    con: duckdb.DuckDBPyConnection, code: str, as_of: str, n: int
) -> float | None:
    rows = con.execute(
        """
        SELECT trade_date, close FROM index_daily_bars
        WHERE thscode = ? AND trade_date <= ?
        ORDER BY trade_date DESC LIMIT ?
        """,
        [code, as_of, n],
    ).fetchall()
    if len(rows) < n:
        return None
    first: float = rows[-1][1]
    last: float = rows[0][1]
    if not first:
        return None
    return last / first - 1


def _screen_sector(
    con: duckdb.DuckDBPyConnection,
    sec_code: str,
    sec_name: str,
    as_of: str,
    members: list[str],
    names: dict[str, str],
    current_pool: set[str],
    min_turnover: float,
    min_bars: int,
    max_ext20: float,
    per_sector: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (picked, rejected_watchlist) rows for one sector."""
    sr60 = _sector_returns(con, sec_code, as_of, 61)
    sr20 = _sector_returns(con, sec_code, as_of, 21)
    passed: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for m in members:
        name = names.get(m, "")
        is_current = m in current_pool
        if "ST" in name or "退" in name:
            rejected.append(_row(m, name, is_current, "ST/退市"))
            continue
        bars = con.execute(
            """
            SELECT trade_date, close, turnover FROM daily_bars
            WHERE thscode = ? AND trade_date <= ?
            ORDER BY trade_date DESC LIMIT ?
            """,
            [m, as_of, min_bars + 10],
        ).fetchall()
        bars.reverse()
        if len(bars) < min_bars:
            rejected.append(_row(m, name, is_current, f"在库 {len(bars)} < {min_bars}"))
            continue
        closes = [b[1] for b in bars]
        turnovers = [b[2] or 0.0 for b in bars]
        if not closes[-1] or not closes[-61] or not closes[-21]:
            rejected.append(_row(m, name, is_current, "价格缺失"))
            continue
        avg_turnover = sum(turnovers[-60:]) / 60
        if avg_turnover < min_turnover:
            rejected.append(
                _row(
                    m,
                    name,
                    is_current,
                    f"60日均额 {avg_turnover / 1e8:.1f} 亿 < "
                    f"{min_turnover / 1e8:.0f} 亿",
                )
            )
            continue
        r60 = closes[-1] / closes[-61] - 1
        r20 = closes[-1] / closes[-21] - 1
        if sr60 is not None and r60 < sr60:
            rejected.append(
                _row(
                    m,
                    name,
                    is_current,
                    f"R60 {r60 * 100:+.1f}% < 板块 {sr60 * 100:+.1f}%",
                )
            )
            continue
        ex20 = r20 - (sr20 or 0.0)
        if ex20 > max_ext20:
            rejected.append(
                _row(
                    m,
                    name,
                    is_current,
                    f"R20超额 {ex20 * 100:+.1f}% > {max_ext20 * 100:.0f}% 防延展",
                )
            )
            continue
        passed.append(
            {
                "symbol": m,
                "name": name,
                "sector": sec_code,
                "sector_name": sec_name,
                "r60_excess": round(r60 - (sr60 or 0.0), 6),
                "r20": round(r20, 6),
                "avg_turnover_60d": round(avg_turnover, 2),
                "in_current_watchlist": is_current,
            }
        )
    passed.sort(key=lambda r: -r["r60_excess"])
    picked = passed[:per_sector]
    # 现池票达标但排名未进前 N 同样出局（规则面前票票平等）。
    for row in passed[per_sector:]:
        if row["in_current_watchlist"]:
            rejected.append(_row(row["symbol"], row["name"], True, "达标但排名未进前N"))
    return picked, rejected


def _row(symbol: str, name: str, is_current: bool, reason: str) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "name": name,
        "in_current_watchlist": is_current,
        "reason": reason,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default="data/panfeng.duckdb")
    parser.add_argument(
        "--as-of",
        default=None,
        help="数据截止日（YYYY-MM-DD）。默认 daily_bars 最新日——"
        "盘中跑请显式传上一交易日，避免半成品 bar 污染窗口。",
    )
    parser.add_argument("--min-turnover", type=float, default=2e8)
    parser.add_argument("--min-bars", type=int, default=120)
    parser.add_argument("--max-ext20", type=float, default=0.25)
    parser.add_argument("--per-sector", type=int, default=4)
    parser.add_argument(
        "--watchlist",
        default="configs/watchlist.yaml",
        help="现池配置（重评用）",
    )
    parser.add_argument("--out", default=None, help="JSON 名单输出路径")
    args = parser.parse_args()

    con = duckdb.connect(args.db, read_only=True)
    as_of_row = con.execute("SELECT max(trade_date) FROM daily_bars").fetchone()
    if as_of_row is None or as_of_row[0] is None:
        raise SystemExit("daily_bars 为空，无法确定默认 as-of；请显式传 --as-of")
    as_of = args.as_of or str(as_of_row[0])
    names = {
        r[0]: r[1]
        for r in con.execute("SELECT thscode, name FROM symbols").fetchall()
        if r[1]
    }
    current_pool = _load_watchlist_stocks(Path(args.watchlist))
    target_sectors = set(_load_target_sectors(Path(args.watchlist)))

    sector_rows = con.execute(
        """
        SELECT m.sector_code, m.sector_name, m.thscode
        FROM sector_memberships m
        WHERE m.as_of_date = (
            SELECT max(as_of_date) FROM sector_memberships
        )
        ORDER BY m.sector_code, m.thscode
        """
    ).fetchall()
    members_by_sector: dict[str, list[str]] = defaultdict(list)
    sector_names: dict[str, str] = {}
    for sec_code, sec_name, thscode in sector_rows:
        if sec_code not in target_sectors:
            continue
        members_by_sector[sec_code].append(thscode)
        sector_names[sec_code] = sec_name

    picked_all: list[dict[str, Any]] = []
    rejected_all: list[dict[str, Any]] = []
    for sec_code in sorted(members_by_sector):
        picked, rejected = _screen_sector(
            con,
            sec_code,
            sector_names.get(sec_code, sec_code),
            as_of,
            members_by_sector[sec_code],
            names,
            current_pool,
            args.min_turnover,
            args.min_bars,
            args.max_ext20,
            args.per_sector,
        )
        picked_all.extend(picked)
        rejected_all.extend(rejected)

    kept = [r for r in picked_all if r["in_current_watchlist"]]
    dropped_current = [r for r in rejected_all if r["in_current_watchlist"]]
    new_picks = [r for r in picked_all if not r["in_current_watchlist"]]

    print(
        f"as-of {as_of}  硬门槛: 60日均额>={args.min_turnover / 1e8:.0f}亿, "
        f"在库>={args.min_bars}, R60>=板块, R20超额<={args.max_ext20 * 100:.0f}%"
    )
    print(
        f"新池 {len(picked_all)} 只（现池保留 {len(kept)} / 新进 {len(new_picks)}"
        f" / 现池淘汰 {len(dropped_current)}）\n"
    )
    by_sector: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in picked_all:
        by_sector[r["sector_name"]].append(r)
    for sec_name, rows in by_sector.items():
        print(f"### {sec_name}")
        for r in rows:
            star = " ★现池" if r["in_current_watchlist"] else ""
            print(
                f"  IN  {r['symbol']} {r['name']:<6}"
                f" R60超额{r['r60_excess'] * 100:+6.1f}%"
                f"  R20 {r['r20'] * 100:+6.1f}%"
                f"  60日均额{r['avg_turnover_60d'] / 1e8:5.1f}亿{star}"
            )
        print()

    if dropped_current:
        print("### 现池淘汰")
        for r in dropped_current:
            print(f"  OUT {r['symbol']} {r['name']:<6} {r['reason']}")

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "as_of": as_of,
            "rules": {
                "min_turnover": args.min_turnover,
                "min_bars": args.min_bars,
                "max_ext20": args.max_ext20,
                "per_sector": args.per_sector,
            },
            "picked": picked_all,
            "kept_from_watchlist": [r["symbol"] for r in kept],
            "dropped_from_watchlist": dropped_current,
            "rejected_watchlist_rows": rejected_all,
        }
        out_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"名单已写入 {out_path}")


if __name__ == "__main__":
    main()
