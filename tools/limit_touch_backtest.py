#!/usr/bin/env python
"""Historical replay of the v2 limit-touch rule over past close-session plans.

Read-only validation for the limit-order-pricing branch (plan v2 §3.2): every
frozen ``<date>-close`` report's executable buy plans are re-priced with the
production formula (``panfeng.reports.execution_plan._limit_order_terms``) and
matched against the NEXT trading day's real daily bar under the three-state
touch rule.  The legacy benchmark fill (next open x (1 + slippage), always
fills) is computed alongside so the two pricing regimes can be compared on the
same sample.

What this answers:
  * how often the limit order would actually fill (gap / touched) vs miss;
  * what a fill costs under the limit regime vs the legacy benchmark;
  * whether a miss (``limit_not_touched``) skips bad trades or good ones --
    the next-day return of missed symbols versus filled symbols.

Usage:
    python tools/limit_touch_backtest.py [--database PATH] [--reports-root PATH]
        [--start YYYY-MM-DD] [--end YYYY-MM-DD] [--out PATH]

Read-only: opens DuckDB in read-only mode and never writes the ledger.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.reports.execution_plan import _limit_order_terms  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "panfeng.duckdb"
DEFAULT_REPORTS = ROOT / "data" / "reports" / "v2"
DEFAULT_REPLAY_MD = ROOT / "data" / "reports" / "analysis" / "v2-signal-replay.md"
DEFAULT_OUT = ROOT / "data" / "reports" / "analysis"
#: A plan price that lands outside this multiple of the matching day's bar
#: range is a adjustment/regime mismatch (ex-date drift on the qfq series),
#: not a real touch judgment -- count it and skip it rather than pretend.
SANITY_LOW = Decimal("0.80")
SANITY_HIGH = Decimal("1.20")
SLIPPAGE = Decimal("0.001")


def _base_report(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    """Unwrap the payload envelope when the frozen report uses one."""

    inner = payload.get("payload")
    return inner if isinstance(inner, Mapping) else payload


def _signal_lines(replay_md: Path) -> list[tuple[date, list[str]]]:
    """``(decision_date, codes)`` parsed from the frozen v2-signal-replay.md.

    That artifact is the PIT projection of every close report through current
    code (68 trading days); its ``signal`` lines are the strategy's ideal
    openable entries.  Reusing the frozen list keeps this replay consistent
    with the published backtest instead of re-deriving signals here.
    """

    days: list[tuple[date, list[str]]] = []
    inside = False
    for line in replay_md.read_text(encoding="utf-8").splitlines():
        if line.startswith("**有可开仓信号的交易日"):
            inside = True
            continue
        if inside:
            if not line.startswith("- "):
                break
            body = line[2:].strip()
            raw_day, _, rest = body.partition(" ")
            try:
                day = date.fromisoformat(raw_day)
            except ValueError:
                continue
            codes = [
                token.strip().rstrip(").,")
                for token in rest.strip("()").split(",")
                if token.strip()
            ]
            days.append((day, codes))
    return days


def _candidate_current_price(payload: Mapping[str, Any], symbol: str) -> Any:
    for candidate in payload.get("strategy_candidates") or []:
        if isinstance(candidate, Mapping) and candidate.get("code") == symbol:
            return candidate.get("current_price")
    return None


def _candidate_band(
    payload: Mapping[str, Any], symbol: str
) -> tuple[float, float] | None:
    for candidate in payload.get("strategy_candidates") or []:
        if isinstance(candidate, Mapping) and candidate.get("code") == symbol:
            band = candidate.get("entry_band")
            if isinstance(band, Mapping) and band.get("low") and band.get("high"):
                return (float(band["low"]), float(band["high"]))
            if isinstance(band, Sequence) and len(band) == 2:
                return (float(band[0]), float(band[1]))
            break
    return None


def _next_bar_date(connection: Any, symbol: str, after: date) -> date | None:
    row = connection.execute(
        """SELECT min(trade_date) FROM daily_bars
           WHERE thscode = ? AND trade_date > ? AND close > 0""",
        [symbol, after],
    ).fetchone()
    return row[0] if row and row[0] else None


def _bar(connection: Any, symbol: str, day: date) -> tuple[Decimal, ...] | None:
    row = connection.execute(
        """SELECT open, high, low, close FROM daily_bars
           WHERE thscode = ? AND trade_date = ?
             AND open > 0 AND high > 0 AND low > 0 AND close > 0
           ORDER BY ingested_at DESC LIMIT 1""",
        [symbol, day],
    ).fetchone()
    if row is None:
        return None
    return tuple(Decimal(str(value)) for value in row)


def _touch_buy(
    order_price: Decimal, bar: tuple[Decimal, ...]
) -> tuple[str, Decimal | None]:
    """v2 touch rule for a buy limit (plan v2 §3.2), on a real (o,h,l,c) bar."""

    bar_open, _high, bar_low, _close = bar
    if bar_open <= order_price:
        return "gap_open", bar_open
    if bar_low <= order_price:
        return "touched", order_price
    return "not_touched", None


def _pct_change(price: Decimal, base: Decimal) -> float:
    if not base:
        return 0.0
    return float((price - base) / base * 100)


def _report_day(name: str) -> date | None:
    """Decision date from a report dir name ``<date>-<session>-<stamp>``."""

    raw_day = "-".join(name.split("-", 3)[:3])
    try:
        return date.fromisoformat(raw_day)
    except ValueError:
        return None


def _close_report_by_day(reports_root: Path) -> dict[date, Path]:
    """``decision_date -> report.json`` for band/current-price lookup.

    Close sessions are preferred (T-1 evening decisions); days where the
    signal came from an intraday/preopen session (12-17 / 12-21 booked fills
    came from intraday reports) fall back to that day's latest same-day
    report.  Every source is same-day frozen data, so the lookup stays PIT.
    """

    close: dict[date, Path] = {}
    other: dict[date, Path] = {}
    for path in sorted(reports_root.glob("*/report.json")):
        day = _report_day(path.parent.name)
        if day is None:
            continue
        target = close if "-close-" in path.parent.name else other
        # Sorted iteration: the latest stamp of each day wins.
        target[day] = path
    return {**other, **close}


def _forward_close(connection: Any, symbol: str, after: date, n: int) -> date | None:
    """The close price n trading days after ``after`` (data-driven, no calendar)."""

    rows = connection.execute(
        """SELECT trade_date, close FROM daily_bars
           WHERE thscode = ? AND trade_date > ? AND close > 0
           ORDER BY trade_date LIMIT ?""",
        [symbol, after, n],
    ).fetchall()
    if len(rows) < n:
        return None
    return rows[-1][0]


def _collect_rows(
    connection: Any,
    reports_root: Path,
    replay_md: Path,
    *,
    start: date,
    end: date,
) -> tuple[list[dict[str, Any]], list[str]]:
    rows: list[dict[str, Any]] = []
    skipped: list[str] = []
    reports = _close_report_by_day(reports_root)
    report_cache: dict[date, Mapping[str, Any]] = {}
    for decision_day, codes in _signal_lines(replay_md):
        if not (start <= decision_day <= end):
            continue
        path = reports.get(decision_day)
        if path is None:
            skipped.append(f"{decision_day}: no close report for band lookup")
            continue
        if decision_day not in report_cache:
            try:
                report_cache[decision_day] = json.loads(
                    path.read_text(encoding="utf-8")
                )
            except (OSError, json.JSONDecodeError) as error:
                report_cache[decision_day] = {}
                skipped.append(f"{decision_day}: unreadable report ({error})")
        inner = _base_report(report_cache[decision_day])
        for symbol in codes:
            band = _candidate_band(inner, str(symbol))
            if band is None:
                skipped.append(f"{decision_day} {symbol}: candidate has no entry band")
                continue
            current_price = _candidate_current_price(inner, str(symbol))
            current = float(current_price) if current_price is not None else None
            order_price, order_style = _limit_order_terms(
                "open", None, current, band, None
            )
            if order_style != "limit" or order_price is None:
                skipped.append(
                    f"{decision_day} {symbol}: no limit price (style={order_style})"
                )
                continue
            limit = Decimal(str(order_price)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            next_day = _next_bar_date(connection, str(symbol), decision_day)
            if next_day is None:
                skipped.append(f"{decision_day} {symbol}: no next trading bar")
                continue
            bar = _bar(connection, str(symbol), next_day)
            if bar is None:
                skipped.append(f"{decision_day} {symbol}: bar missing on {next_day}")
                continue
            bar_open, bar_high, bar_low, bar_close = bar
            # Qfq adjustment sanity: the plan price must sit in the same price
            # regime as the matching bar, or the touch judgment is fiction.
            if not (bar_low * SANITY_LOW <= limit <= bar_high * SANITY_HIGH):
                skipped.append(
                    f"{decision_day} {symbol}: price regime mismatch "
                    f"(limit={limit} bar=[{bar_low},{bar_high}])"
                )
                continue
            touch, fill_price = _touch_buy(limit, bar)
            legacy_price = (bar_open * (Decimal("1") + SLIPPAGE)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            t5 = _forward_close(connection, str(symbol), next_day, 5)
            t5_bar = _bar(connection, str(symbol), t5) if t5 else None
            t5_close = t5_bar[3] if t5_bar is not None else None
            rows.append(
                {
                    "decision_day": decision_day.isoformat(),
                    "match_day": next_day.isoformat(),
                    "symbol": str(symbol),
                    "order_price": limit,
                    "touch": touch,
                    "fill_price": fill_price,
                    "legacy_price": legacy_price,
                    "bar_open": bar_open,
                    "bar_close": bar_close,
                    "next_day_ret_vs_open": _pct_change(bar_close, bar_open),
                    "fill_day_ret": (
                        _pct_change(bar_close, fill_price)
                        if fill_price is not None
                        else None
                    ),
                    "t5_ret_limit": (
                        _pct_change(t5_close, fill_price)
                        if t5_close is not None and fill_price is not None
                        else None
                    ),
                    "t5_ret_legacy": (
                        _pct_change(t5_close, legacy_price)
                        if t5_close is not None
                        else None
                    ),
                    "missed_close_ret_vs_limit": (
                        _pct_change(bar_close, limit)
                        if touch == "not_touched"
                        else None
                    ),
                }
            )
    return rows, skipped


def _dist(values: Sequence[float]) -> tuple[float, float, float]:
    if not values:
        return (float("nan"), float("nan"), float("nan"))
    return (
        statistics.mean(values),
        statistics.median(values),
        100.0 * sum(1 for v in values if v > 0) / len(values),
    )


def render_markdown(
    rows: list[dict[str, Any]], skipped: list[str], *, start: date, end: date
) -> str:
    filled = [r for r in rows if r["touch"] in {"gap_open", "touched"}]
    gaps = [r for r in rows if r["touch"] == "gap_open"]
    touched = [r for r in rows if r["touch"] == "touched"]
    missed = [r for r in rows if r["touch"] == "not_touched"]

    lines = [
        "# 限价触达口径历史回放验证(只读,plan v2 §3.2)",
        "",
        f"> 生成于 {date.today().isoformat()};样本窗口 {start} ~ {end}(决策日)。",
        "> 样本:远近法则(v2 执行链)的**信号级 PIT 回放**全部 38 个 signal 行"
        "(来自冻结工件 v2-signal-replay.md,68 交易日逐日投影),逐笔用生产定价"
        "公式(`_limit_order_terms`,委托价 = current_price 夹进 tick 安全带)重算,"
        "对**下一交易日**真实日线按三态判定(开盘≤限价按开盘 / 盘中 low≤限价"
        "按限价 / 否则流单);对照口径为现行 legacy(次日开盘 × 1.001 恒成交)。"
        "band 与 current_price 取自决策日 close 报告的候选层(point-in-time,"
        "无前视);价格与匹配日线量级错位 >20% 的样本(除权漂移)剔除并计数。",
        "",
    ]
    total = len(rows)
    lines.append("## 1. 三态分布与成交率")
    lines.append("")
    lines.append("| 指标 | 值 |")
    lines.append("|---|---|")
    lines.append(f"| 可回放样本(signal 行) | {total} |")
    if total:
        lines.append(
            f"| 跳空让利成交 gap_open | {len(gaps)} ({len(gaps) / total:.1%}) |"
        )
        lines.append(
            f"| 盘中触达成交 touched | {len(touched)} ({len(touched) / total:.1%}) |"
        )
        lines.append(
            f"| 流单 not_touched | {len(missed)} ({len(missed) / total:.1%}) |"
        )
        lines.append(
            f"| **限价口径成交率** | **{len(filled) / total:.1%}**(legacy 恒 100%) |"
        )
    lines.append("")
    lines.append("## 2. 成交价对比:限价 vs legacy 基准")
    lines.append("")
    if filled:
        per_share = [float(r["legacy_price"] - r["fill_price"]) for r in filled]
        pct = [
            float((r["legacy_price"] - r["fill_price"]) / r["legacy_price"] * 100)
            for r in filled
        ]
        cheaper = sum(1 for v in per_share if v > 0)
        lines.append(
            f"- {len(filled)} 笔成交中,限价口径**更便宜**的 {cheaper} 笔"
            f"({cheaper / len(filled):.0%});"
            f"平均每股省 {statistics.mean(per_share):+.4f} 元"
            f"(均价 {statistics.mean(pct):+.2f}%)。"
        )
        gap_avg = (
            statistics.mean(
                float(r["fill_price"] / r["legacy_price"] * 100 - 100) for r in gaps
            )
            if gaps
            else 0.0
        )
        lines.append(
            f"- gap_open 的让利来自跳空:此 {len(gaps)} 笔平均比 legacy 成交价"
            f"低 {gap_avg:.2f}%(开盘即低于限价,按开盘成交);"
            f"touched 的 {len(touched)} 笔按委托价成交,无滑点。"
        )
    else:
        lines.append("- 无成交样本。")
    lines.append("")
    lines.append("## 3. 流单拦掉的是坏行情还是好行情")
    lines.append("")
    if missed and filled:
        miss_day = _dist([r["next_day_ret_vs_open"] for r in missed])
        fill_day = _dist([r["next_day_ret_vs_open"] for r in filled])
        lines.append("| 组 | 样本 | 次日(open→close)均值 | 中位数 | 上涨占比 |")
        lines.append("|---|---|---|---|---|")
        lines.append(
            f"| 流单未成交 | {len(missed)} | {miss_day[0]:+.2f}% "
            f"| {miss_day[1]:+.2f}% | {miss_day[2]:.0f}% |"
        )
        lines.append(
            f"| 限价成交 | {len(filled)} | {fill_day[0]:+.2f}% "
            f"| {fill_day[1]:+.2f}% | {fill_day[2]:.0f}% |"
        )
        deeper = sum(
            1
            for r in missed
            if r["bar_open"] > r["order_price"] and float(r["next_day_ret_vs_open"]) < 0
        )
        lines.append(
            f"- 流单 {len(missed)} 笔中,次日收跌的高开样本 {deeper} 笔"
            f"(高开未回补→尾盘走弱,限价单避开了追高);"
            f"其余为次日走强被限价挡在门外。"
        )
    else:
        lines.append("- 样本不足,不构成对比结论。")
    lines.append("")
    lines.append("## 4. T+5 收益对照(限价成交 vs 假想 legacy 成交)")
    lines.append("")
    t5_limit = [
        r["t5_ret_limit"] for r in filled if isinstance(r.get("t5_ret_limit"), float)
    ]
    t5_legacy = [
        r["t5_ret_legacy"]
        for r in rows
        if r["touch"] in {"gap_open", "touched"}
        and isinstance(r.get("t5_ret_legacy"), float)
    ]
    if t5_limit and t5_legacy:
        d5l = _dist(t5_limit)
        d5g = _dist(t5_legacy)
        lines.append("| 组 | 样本 | T+5 均值 | 中位数 | 为正占比 |")
        lines.append("|---|---|---|---|---|")
        lines.append(
            f"| 限价口径成交 | {len(t5_limit)} | {d5l[0]:+.2f}% "
            f"| {d5l[1]:+.2f}% | {d5l[2]:.0f}% |"
        )
        lines.append(
            f"| legacy 口径成交 | {len(t5_legacy)} | {d5g[0]:+.2f}% "
            f"| {d5g[1]:+.2f}% | {d5g[2]:.0f}% |"
        )
        lines.append(
            "- 两组的标的完全相同(同一批信号,仅成交价不同):差异纯粹来自"
            "入场成本(限价=委托价/跳空开盘,legacy=开盘×1.001)与流单剔除。"
        )
    else:
        lines.append("- T+5 未满样本不足,不构成对比结论。")
    lines.append("")
    lines.append("## 5. 逐笔明细")
    lines.append("")
    lines.append(
        "| 决策日 | 撮合日 | 代码 | 委托价 | 结果 | 成交价 | legacy 价 |"
        " 次日 open→close | T+5(限价) |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|")
    touch_cn = {
        "gap_open": "跳空成交",
        "touched": "触达成交",
        "not_touched": "流单",
    }
    for r in rows:
        fill = r["fill_price"]
        t5l = r.get("t5_ret_limit")
        lines.append(
            f"| {r['decision_day']} | {r['match_day']} | {r['symbol']} "
            f"| {r['order_price']} | {touch_cn[r['touch']]} "
            f"| {fill if fill is not None else '—'} | {r['legacy_price']} "
            f"| {r['next_day_ret_vs_open']:+.2f}% | "
            f"{f'{t5l:+.2f}%' if isinstance(t5l, float) else '—'} |"
        )
    lines.append("")
    if skipped:
        lines.append(f"## 附:剔除/跳过样本({len(skipped)} 条)")
        lines.append("")
        for line in skipped:
            lines.append(f"- {line}")
        lines.append("")
    lines.append(
        "## 结论口径\n\n本表是**历史验证**:用真实日线对生产触达规则做全样本"
        "重放,检验三态判定、让利方向与流单分布是否与设计预期一致;不构成对"
        "未来收益的承诺,也不改动任何账本。"
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DB)
    parser.add_argument("--reports-root", type=Path, default=DEFAULT_REPORTS)
    parser.add_argument("--replay-md", type=Path, default=DEFAULT_REPLAY_MD)
    parser.add_argument("--start", default="2026-09-07")
    parser.add_argument("--end", default="2026-12-31")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    if not args.database.is_file():
        print(f"database not found: {args.database}", file=sys.stderr)
        return 1
    import duckdb

    connection = duckdb.connect(str(args.database), read_only=True)
    try:
        rows, skipped = _collect_rows(
            connection,
            args.reports_root,
            args.replay_md,
            start=date.fromisoformat(args.start),
            end=date.fromisoformat(args.end),
        )
    finally:
        connection.close()

    out = args.out or (
        DEFAULT_OUT / f"limit-touch-backtest-{date.today().strftime('%Y%m%d')}.md"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        render_markdown(
            rows,
            skipped,
            start=date.fromisoformat(args.start),
            end=date.fromisoformat(args.end),
        ),
        encoding="utf-8",
    )
    kinds = [r["touch"] for r in rows]
    print(f"WROTE: {out}")
    print(
        f"rows={len(rows)} gap={kinds.count('gap_open')} "
        f"touched={kinds.count('touched')} missed={kinds.count('not_touched')} "
        f"skipped={len(skipped)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
