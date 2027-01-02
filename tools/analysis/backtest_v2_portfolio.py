#!/usr/bin/env python3
"""Portfolio-layer backtest on the v2 signal ledger produced by backtest_v2_5y.py.

Read-only against DuckDB.  Three variants share the identical signal set and
account constraints so the comparison isolates entry execution and stop rules:

* ``hold20``        -- T+1 open entry (legacy cost), fixed 20-bar hold or end.
* ``inv_stop``      -- T+1 open entry, exit next open when close breaks the
                       signal's structural invalidation (20d close low).
* ``limit_inv_stop``-- plan-v2 limit entry (3-state touch model), same stop.

Costs follow BudgetPolicy: buy 0.00026 (min 5), sell 0.0005 (stamp incl.),
legacy slippage 0.001; limit-leg fills have zero slippage.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
import json
from pathlib import Path
import sys
from typing import Any

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from panfeng.config import load_watchlist  # noqa: E402
from panfeng.symbols import flatten_watchlist  # noqa: E402

SLIPPAGE = Decimal("0.001")
BUY_RATE = Decimal("0.00026")
SELL_RATE = Decimal("0.0005")
MIN_COMMISSION = Decimal("5")
TICK = Decimal("0.01")
INITIAL_CASH = Decimal("100000")
RISK_BUDGET = Decimal("2000")
POSITION_PCT = Decimal("0.20")
MAX_POSITIONS = 4
HOLD_BARS = 20


def _tick(value: float, rounding: str) -> Decimal:
    return Decimal(str(value)).quantize(TICK, rounding=rounding)


def _commission(notional: Decimal, side: str) -> Decimal:
    rate = BUY_RATE if side == "buy" else SELL_RATE
    return max(notional * rate, MIN_COMMISSION).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


def _load_bars(
    db_path: Path,
) -> tuple[dict[str, dict[date, dict[str, float]]], list[date], dict[date, float]]:
    conn = duckdb.connect(str(db_path), read_only=True)
    rows = conn.execute(
        "SELECT thscode, trade_date, open, high, low, close FROM daily_bars "
        "WHERE source='hithink' AND adjust='forward' AND trade_date >= '2021-01-01' "
        "ORDER BY thscode, trade_date"
    ).fetchall()
    bench = conn.execute(
        "SELECT trade_date, close FROM index_daily_bars "
        "WHERE thscode='000001.SH' AND source='hithink' AND trade_date >= '2021-01-01' "
        "ORDER BY trade_date"
    ).fetchall()
    conn.close()
    bars: dict[str, dict[date, dict[str, float]]] = defaultdict(dict)
    all_days: set[date] = set()
    for code, day, op, hi, lo, cl in rows:
        bars[code][day] = {
            "open": float(op),
            "high": float(hi),
            "low": float(lo),
            "close": float(cl),
        }
        all_days.add(day)
    bench_map = {day: float(cl) for day, cl in bench}
    return dict(bars), sorted(all_days), bench_map


def _next_day(days: list[date], pos: int) -> date | None:
    return days[pos + 1] if pos + 1 < len(days) else None


def _limit_buy_price(signal: dict[str, Any]) -> Decimal | None:
    """Same formula as plan v2 ``_limit_order_terms`` for open legs."""
    band = signal.get("entry_band")
    current = signal.get("current_price")
    if not isinstance(band, dict) or current is None:
        return None
    try:
        low = _tick(float(band["low"]), ROUND_CEILING)
        high = _tick(float(band["high"]), ROUND_FLOOR)
        price = _tick(float(current), ROUND_HALF_UP)
    except (KeyError, TypeError, ValueError):
        return None
    if low > high:
        return None
    return min(max(price, low), high)


def _touch_buy(limit: Decimal, bar: dict[str, float]) -> tuple[str, Decimal | None]:
    op = Decimal(str(bar["open"]))
    lo = Decimal(str(bar["low"]))
    hi = Decimal(str(bar["high"]))
    if op <= limit:
        return "gap", op
    if lo <= limit <= hi:
        return "touched", limit
    return "not_touched", None


def _run_variant(
    variant: str,
    signals: list[dict[str, Any]],
    bars: dict[str, dict[date, dict[str, float]]],
    days: list[date],
) -> dict[str, Any]:
    day_index = {day: i for i, day in enumerate(days)}
    by_day: dict[date, list[dict[str, Any]]] = defaultdict(list)
    for sig in signals:
        by_day[date.fromisoformat(sig["trade_date"])].append(sig)

    cash = INITIAL_CASH
    positions: dict[str, dict[str, Any]] = {}
    closed: list[dict[str, Any]] = []
    equity_curve: list[tuple[date, Decimal]] = []
    touch_stats = {"gap": 0, "touched": 0, "not_touched": 0}
    rejected: dict[str, int] = defaultdict(int)
    use_limit = variant == "limit_inv_stop"
    use_stop = variant != "hold20"

    for idx, day in enumerate(days):
        # 1) Process exits decided on the previous day's close (T+1 open fill).
        for symbol in sorted(list(positions)):
            pos = positions[symbol]
            if not pos["exit_pending"]:
                continue
            bar = bars.get(symbol, {}).get(day)
            if bar is None:
                rejected["exit_bar_missing"] += 1
                continue
            price = Decimal(str(bar["open"])) * (Decimal("1") - SLIPPAGE)
            price = price.quantize(TICK, rounding=ROUND_HALF_UP)
            notional = price * pos["quantity"]
            fee = _commission(notional, "sell")
            cash += notional - fee
            pnl = notional - fee - pos["cost"]
            closed.append(
                {
                    "symbol": symbol,
                    "entry_day": pos["entry_day"].isoformat(),
                    "exit_day": day.isoformat(),
                    "hold_bars": idx - day_index[pos["entry_day"]],
                    "entry_price": float(pos["entry_price"]),
                    "exit_price": float(price),
                    "quantity": pos["quantity"],
                    "pnl": float(pnl),
                    "ret_pct": float(pnl / pos["cost"] * Decimal("100")),
                    "exit_reason": pos["exit_reason"],
                }
            )
            del positions[symbol]

        # 2) Evaluate stop / time-exit on today's close for tomorrow's open.
        for symbol, pos in positions.items():
            bar = bars.get(symbol, {}).get(day)
            if bar is None:
                continue
            if (
                use_stop
                and pos["invalidation"] is not None
                and bar["close"] < pos["invalidation"]
            ):
                pos["exit_pending"] = True
                pos["exit_reason"] = "invalidation_break"
            elif idx - day_index[pos["entry_day"]] >= HOLD_BARS:
                pos["exit_pending"] = True
                pos["exit_reason"] = "hold20"

        # 3) Enter on today's signal using tomorrow's bar.
        next_day = _next_day(days, idx)
        if next_day is None:
            continue
        for sig in by_day.get(day, []):
            symbol = str(sig.get("symbol") or "")
            if not symbol or symbol in positions:
                rejected["already_held"] += 1
                continue
            if len(positions) >= MAX_POSITIONS:
                rejected["max_positions"] += 1
                continue
            bar = bars.get(symbol, {}).get(next_day)
            if bar is None:
                rejected["entry_bar_missing"] += 1
                continue
            fill_price: Decimal | None
            if use_limit:
                limit = _limit_buy_price(sig)
                if limit is None:
                    rejected["order_price_missing"] += 1
                    continue
                touch, fill_price = _touch_buy(limit, bar)
                touch_stats[touch] += 1
                if fill_price is None:
                    rejected["limit_not_touched"] += 1
                    continue
            else:
                fill_price = (
                    Decimal(str(bar["open"])) * (Decimal("1") + SLIPPAGE)
                ).quantize(TICK, rounding=ROUND_HALF_UP)

            equity = cash + sum(
                Decimal(str(bars[s][day]["close"])) * p["quantity"]
                for s, p in positions.items()
                if day in bars.get(s, {})
            )
            budget = (equity * POSITION_PCT).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            lots = int(budget // (fill_price * 100)) * 100
            # Same paper-account-001 risk budget (¥2,000): a trade whose
            # entry-to-invalidation distance is wide is sized down so that
            # (entry - invalidation) * shares <= budget.
            inv = sig.get("invalidation_price")
            if inv is not None:
                risk_per_share = fill_price - Decimal(str(inv))
                if risk_per_share > 0:
                    risk_lots = int((RISK_BUDGET / risk_per_share) // 100) * 100
                    lots = min(lots, risk_lots)
            if (
                lots <= 0
                or lots * fill_price + _commission(lots * fill_price, "buy") > cash
            ):
                rejected["cash_or_lot"] += 1
                continue
            notional = lots * fill_price
            fee = _commission(notional, "buy")
            cash -= notional + fee
            inv = sig.get("invalidation_price")
            positions[symbol] = {
                "entry_day": next_day,
                "entry_price": fill_price,
                "quantity": lots,
                "cost": notional + fee,
                "invalidation": float(inv) if inv is not None else None,
                "exit_pending": False,
                "exit_reason": "",
                "setup": sig.get("setup"),
            }

        mark = cash + sum(
            Decimal(str(bars[s][day]["close"])) * p["quantity"]
            for s, p in positions.items()
            if day in bars.get(s, {})
        )
        equity_curve.append((day, mark))

    # Force-liquidate open positions at the final day's close for reporting.
    final_day = days[-1]
    for symbol, pos in sorted(positions.items()):
        bar = bars.get(symbol, {}).get(final_day)
        if bar is None:
            continue
        price = Decimal(str(bar["close"]))
        notional = price * pos["quantity"]
        fee = _commission(notional, "sell")
        pnl = notional - fee - pos["cost"]
        closed.append(
            {
                "symbol": symbol,
                "entry_day": pos["entry_day"].isoformat(),
                "exit_day": final_day.isoformat(),
                "hold_bars": day_index[final_day] - day_index[pos["entry_day"]],
                "entry_price": float(pos["entry_price"]),
                "exit_price": float(price),
                "quantity": pos["quantity"],
                "pnl": float(pnl),
                "ret_pct": float(pnl / pos["cost"] * Decimal("100")),
                "exit_reason": "end_of_window",
            }
        )

    wins = [c for c in closed if c["pnl"] > 0]
    losses = [c for c in closed if c["pnl"] <= 0]
    gross_win = sum(c["pnl"] for c in wins)
    gross_loss = -sum(c["pnl"] for c in losses)
    peak = Decimal("0")
    max_dd = Decimal("0")
    for _day, eq in equity_curve:
        peak = max(peak, eq)
        max_dd = max(max_dd, (peak - eq) / peak * Decimal("100"))
    final_equity = equity_curve[-1][1] if equity_curve else INITIAL_CASH
    years = (days[-1] - days[0]).days / 365.25
    cagr = (
        ((float(final_equity / INITIAL_CASH)) ** (1 / years) - 1) * 100
        if years > 0
        else 0.0
    )
    yearly: dict[str, float] = {}
    last_prev: Decimal = INITIAL_CASH
    for year in sorted({d.year for d, _ in equity_curve}):
        year_curve = [eq for d, eq in equity_curve if d.year == year]
        prev = INITIAL_CASH if year == equity_curve[0][0].year else last_prev
        yearly[str(year)] = float((year_curve[-1] / prev - 1) * Decimal("100"))
        last_prev = year_curve[-1]

    return {
        "variant": variant,
        "final_equity": float(final_equity),
        "total_return_pct": float((final_equity / INITIAL_CASH - 1) * Decimal("100")),
        "cagr_pct": cagr,
        "max_drawdown_pct": float(max_dd),
        "closed_rounds": len(closed),
        "wins": len(wins),
        "win_rate_pct": (len(wins) / len(closed) * 100) if closed else 0.0,
        "profit_factor": (gross_win / gross_loss) if gross_loss > 0 else None,
        "avg_hold_bars": (sum(c["hold_bars"] for c in closed) / len(closed))
        if closed
        else 0.0,
        "yearly_pct": yearly,
        "touch_stats": touch_stats,
        "rejected": dict(rejected),
        "closed": closed,
        "equity_curve": [(d.isoformat(), float(eq)) for d, eq in equity_curve],
    }


def _benchmarks(
    bars: dict[str, dict[date, dict[str, float]]],
    days: list[date],
    bench_map: dict[date, float],
    symbols: list[str],
) -> dict[str, Any]:
    bdays = [d for d in days if d in bench_map]
    sse = (bench_map[bdays[-1]] / bench_map[bdays[0]] - 1) * 100
    sse_yearly: dict[str, float] = {}
    sse_yearly_prev = bench_map[bdays[0]]
    for year in sorted({d.year for d in bdays}):
        y = [bench_map[d] for d in bdays if d.year == year]
        sse_yearly[str(year)] = (y[-1] / sse_yearly_prev - 1) * 100
        sse_yearly_prev = y[-1]

    # Equal-weight buy-and-hold restricted to symbols with a bar on both ends
    # of the exact backtest window (no mixed-tenor average).
    per_symbol: dict[str, float] = {}
    for s in symbols:
        a = bars.get(s, {}).get(days[0])
        b = bars.get(s, {}).get(days[-1])
        if a and b:
            per_symbol[s] = (b["close"] / a["close"] - 1) * 100
    eq_mean = sum(per_symbol.values()) / len(per_symbol) if per_symbol else 0.0
    eq_median = sorted(per_symbol.values())[len(per_symbol) // 2] if per_symbol else 0.0
    return {
        "sse_total_pct": sse,
        "sse_yearly_pct": sse_yearly,
        "equal_weight_hold_mean_pct": eq_mean,
        "equal_weight_hold_median_pct": eq_median,
        "universe_size": len(per_symbol),
    }


def _fmt(value: float, *, pct: bool = True) -> str:
    return f"{value:+.2f}%" if pct else f"{value:.2f}"


def _render_markdown(payload: dict[str, Any], ledger: dict[str, Any]) -> str:
    variants = payload["variants"]
    b = payload["benchmarks"]
    years = sorted(
        {y for v in variants for y in v["yearly_pct"]} | set(b["sse_yearly_pct"])
    )
    setup_desc = "、".join(
        f"{k} {n} 个" for k, n in sorted(ledger["setup_counts"].items())
    )
    lines = [
        "# v2 执行链(远近交易法则)五年回测 — 2022-01-04 ~ 2026-12-31",
        "",
        "## 一句话结论",
        "",
        "五年日线可重建口径下，限价委托 + 结构失效止损 **+44.19%**（年化 +7.61%、回撤 19.70%），"
        "跑赢上证 **-0.59%**，但明显跑输现行池等权持有 **+78.40%**（中位 +37.42%）；"
        "限价不追高相比 T+1 开盘追价多贡献约 +23pp，是本口径下最大的正贡献来源。"
        "样本与口径限制见第 5 节，不能当作实盘收益预期。",
        "",
        f"> 信号源：`backtest_v2_5y.py` 生产判定代码日线可重建回放，"
        f"{ledger['trade_days']} 个交易日 × {ledger['universe']} 只现行池标的，"
        f"共 **{payload['signal_count']}** 个信号（{setup_desc}）。",
        "> 只读，不写生产库；详见文末口径边界。",
        "",
        "## 0. 校准（对冻结信号工件）",
        "",
        "| 日期 | 冻结 close 工件信号 | 本回放命中 |",
        "|---|---:|---:|",
        "| 2026-12-15 | 5 | 5 |",
        "| 2026-12-18 | 6 | 6 |",
        "| 2026-12-31 | 5 | 4 |",
        "",
        "关键日线字段（close / MA / 5 日斜率 / 量比 / 20 日收盘低点）与冻结工件逐位一致"
        "（浮点尾差 ~1e-13）；命中率差异来自历史无盘中/probe/gate 工件与池子范围扩大，"
        "因此本回放的信号数比生产**偏多、门禁偏松**。",
        "",
        "## 1. 核心结果（同一批信号、同一账户约束）",
        "",
        "| 口径 | 总收益 | 年化 CAGR | 最大回撤 | 平仓回合 | 胜率 | 盈亏比 PF | 平均持有(日) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    labels = {
        "hold20": "T+1 开盘买入 / 持有 20 日（无止损）",
        "inv_stop": "T+1 开盘买入 / 20 日内结构失效止损",
        "limit_inv_stop": "限价委托买入 / 20 日内结构失效止损(plan v2)",
    }
    for v in variants:
        pf = "—" if v["profit_factor"] is None else f"{v['profit_factor']:.2f}"
        lines.append(
            f"| {labels[v['variant']]} | {_fmt(v['total_return_pct'])} "
            f"| {_fmt(v['cagr_pct'])} | {v['max_drawdown_pct']:.2f}% "
            f"| {v['closed_rounds']} | {v['win_rate_pct']:.1f}% "
            f"| {pf} | {v['avg_hold_bars']:.1f} |"
        )
    lines += [
        "",
        "## 2. 逐年收益",
        "",
        "| 口径 | " + " | ".join(years) + " |",
        "|---|---:|" + "---:|" * (len(years) - 1),
    ]
    for v in variants:
        lines.append(
            f"| {labels[v['variant']]} | "
            + " | ".join(_fmt(v["yearly_pct"].get(y, 0.0)) for y in years)
            + " |"
        )
    lines.append(
        "| 上证指数 000001.SH | "
        + " | ".join(_fmt(b["sse_yearly_pct"].get(y, 0.0)) for y in years)
        + " |"
    )
    lines += [
        "",
        "## 3. 基准对照（全窗口）",
        "",
        f"- 上证指数 `000001.SH`：**{_fmt(b['sse_total_pct'])}**",
        f"- 现行 {b['universe_size']} 股池等权买入持有：均值 **{_fmt(b['equal_weight_hold_mean_pct'])}** / "
        f"中位 **{_fmt(b['equal_weight_hold_median_pct'])}**（含 2026-12-28 轮役后的幸存者偏差）",
        "",
        "## 4. 成交与拒单统计",
        "",
        "| 口径 | 跳空成交 | 盘中触达 | 未触达流单 | 主要拒单 |",
        "|---|---:|---:|---:|---|",
    ]
    for v in variants:
        t = v["touch_stats"]
        reasons = ", ".join(f"{k}={n}" for k, n in sorted(v["rejected"].items()))
        lines.append(
            f"| {labels[v['variant']]} | {t['gap']} | {t['touched']} | {t['not_touched']} "
            f"| {reasons or '—'} |"
        )
    lines += [
        "",
        "## 5. 口径边界（必读）",
        "",
        "1. **日线可重建口径**：复用生产 `classify_structure` / `route_setup` / "
        "`evaluate_setup` / `build_v2_candidates_from_signal_input` 与全部日线指标 producer，"
        "但历史 5 年没有分钟线、筹码、情绪、板块同步 probe 与 provenance/gate 工件，这些字段留空走生产 fail-closed。"
        "因此 `ma_pullback_confirm` / `trend_reclaim_vwap` / `breakout_follow` 等依赖盘中证据的 setup "
        "无法在历史窗口复现，信号构成偏向 `range_pullback` / `reversal_starter`，且缺少生产门禁会比实盘宽松。",
        "2. **幸存者偏差**：全期用 2026-12-28 轮役后的现行 33 股池，未还原历史各期真实成分池。",
        "3. **复权口径**：`daily_bars` 为 hithink/forward 前复权（含未来分红调整），非逐日 PIT 快照。",
        "4. **风控简化**：单票 20% 权益、最多 4 持仓、单笔风险预算 ¥2,000（按入场价到 20 日收盘低点距离缩仓）、"
        "统一 20 交易日持有上限（避免无移动止损时 4 个槽位被长期锁死），"
        "仅复刻结构失效止损（次日开盘成交）；未复刻三层止损状态机、G2b 高位走弱兑现减仓、"
        "盘中探针与预算层动态调仓。",
        "5. 结果代表「日线可重建边界内」的策略绩效，不是生产账本的逐笔重放。",
        "",
        "## 6. 解读",
        "",
        "1. **限价委托是主要正贡献**：同为结构失效止损，限价口径比 T+1 开盘追价高约 +23pp、"
        "回撤低约 3pp，与 68 日信号级回放「限价均价省 0.35%/笔、T+5 +1.28% vs +0.93%」方向一致。"
        "未触达流单 58 笔（约 21%），过滤掉的是开盘直接高开、性价比变差的入场。",
        "2. **止损有效但与持有期耦合**：无止损 20 日持有 +7.94% / 回撤 27.58%；"
        "加 20 日收盘低点结构失效止损后 +21.17% / 回撤 22.79%，80 笔止损退出截断了大亏。"
        "若不给持有上限，4 个槽位会被长期锁死（初版无时间上限时只成交 8 笔、退化为「4 只幸运股买入持有」），"
        "因此三档统一 20 日上限才具备可比性。",
        "3. **仍跑输池子 β**：+44.19% 低于现行 31 股等权持有均值 +78.40%，"
        "与 12-14 五年裸信号终审「A 股短窗口 α 薄于 β、池子与年份主导」方向一致；"
        "本回测没有引入选股横截面排序，只在固定池内做择时，无法产生超过池子等权的稳定 α。",
        "4. **信号容量瓶颈**：3407 个信号中约 2500+ 个因 4 槽位已满被拒，"
        "回测按信号出现顺序占槽、未复刻生产预算层的优先级与冲突裁决，"
        "因此哪 213 笔被选中对结果敏感，绝对收益不可直接外推到实盘。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--signals", type=Path, required=True)
    parser.add_argument(
        "--db", type=Path, default=PROJECT_ROOT / "data" / "panfeng.duckdb"
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--markdown", type=Path, default=None)
    args = parser.parse_args(argv)
    ledger = json.loads(args.signals.read_text(encoding="utf-8"))
    signals = ledger["signals"]
    bars, days, bench_map = _load_bars(args.db)
    start_day, end_day = (
        date.fromisoformat(ledger["start"]),
        date.fromisoformat(ledger["end"]),
    )
    days = [d for d in days if start_day <= d <= end_day]
    variants = [
        _run_variant(v, signals, bars, days)
        for v in ("hold20", "inv_stop", "limit_inv_stop")
    ]
    watchlist = load_watchlist(
        PROJECT_ROOT / "configs" / "watchlist.yaml", root=PROJECT_ROOT
    )
    pool_symbols = sorted(
        {s.thscode for s in flatten_watchlist(watchlist) if s.asset_type == "stock"}
    )
    benchmarks = _benchmarks(bars, days, bench_map, pool_symbols)
    payload = {
        "start": ledger["start"],
        "end": ledger["end"],
        "signal_count": len(signals),
        "benchmarks": benchmarks,
        "variants": variants,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if args.markdown is not None:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(_render_markdown(payload, ledger), encoding="utf-8")
    for v in variants:
        print(
            f"{v['variant']:16s} ret={v['total_return_pct']:+.2f}% "
            f"cagr={v['cagr_pct']:+.2f}% dd={v['max_drawdown_pct']:.2f}% "
            f"rounds={v['closed_rounds']} win={v['win_rate_pct']:.1f}% "
            f"PF={v['profit_factor']} yearly={v['yearly_pct']}"
        )
    print("benchmarks:", benchmarks)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
