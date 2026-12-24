#!/usr/bin/env python3
"""只读影子账本：假设生产 signal 真的成交，看后续价格怎么走。

回答的问题很具体：生产决策报告里判了 ``signal`` 且 ``today_actionable`` 的
候选，如果按 paper 的成交时点原则买入，到最新交易日是赚是亏、有没有被
止损打掉。账本完全旁路：不读预算层结果、不写 paper 账户、不下单、不改配置，
只扫冻结报告 + 只读 DuckDB 日线。

口径（写死，不猜默认值）：
  * 入账条件：``setup_evaluation.status == "signal"`` 且
    ``candidate_classification == "today_actionable"`` 且 trade_date / price /
    invalidation 齐全。老格式空壳行（status=signal 但无价格、setup 为
    watch_or_reject）自动排除。
  * 去重：同一 (trade_date, code) 只留一条，close 会话优先、其次 run_id 最大。
  * 主口径 ``next_open``：决策在收盘后生成，最早次日开盘可成交 —— 与
    ``panfeng.execution`` 的「什么时候知道的」原则一致。
  * 对照口径 ``decision_close``：按报告里的 current_price 成交（等于当日收盘）。
  * 止损：T+1 起，日线 low <= invalidation_price 即视为触发，按 invalidation
    价卖出；不模拟跳空滑点。
  * 影子数量：risk_budget / (entry - invalidation) 向下取整到 100 股，仅用于
    把收益率换算成金额，**不是**生产预算口径（生产还有涨跌停/T+1/分层帽）。
  * 未触发止损的持仓按最新交易日 close 市值计价。

样本极少时如实写少，绝不用回放 signal 充数：回放用 11-11 才落地的规则
重放 11-09/11-10 的冻结输入，带规则前视，只作旁注。

Usage:
    python tools/analysis/shadow_signal_ledger.py
    python tools/analysis/shadow_signal_ledger.py --out /tmp/shadow.md
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parents[2]
V2_ROOT = PROJECT_ROOT / "data" / "reports" / "v2"
DB_PATH = PROJECT_ROOT / "data" / "panfeng.duckdb"
DEFAULT_OUT = PROJECT_ROOT / "data" / "reports" / "analysis" / "shadow-signal-ledger.md"
DEFAULT_JSON = (
    PROJECT_ROOT / "data" / "reports" / "analysis" / "shadow-signal-ledger.json"
)
RISK_BUDGET = 2000.0
LOT_SIZE = 100


@dataclass(frozen=True)
class SignalEntry:
    run_id: str
    trade_date: date
    code: str
    name: str
    setup: str
    stage: str
    decision_price: float
    invalidation: float
    entry_low: float | None
    entry_high: float | None
    session: str

    @property
    def key(self) -> tuple[date, str]:
        return (self.trade_date, self.code)

    @property
    def rank(self) -> tuple[int, str]:
        return (1 if self.session == "close" else 0, self.run_id)


@dataclass(frozen=True)
class Bar:
    trade_date: date
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True)
class Leg:
    code: str
    entry_date: date
    entry_price: float
    invalidation: float
    quantity: int
    exit_date: date | None
    exit_price: float | None
    stop_triggered: bool
    last_date: date
    last_close: float
    pnl: float
    return_pct: float
    peak_close: float
    trough_low: float


def _date(value: Any) -> date | None:
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _price(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if result > 0 else None


def session_of(run_id: str) -> str:
    for marker, name in (
        ("-close-", "close"),
        ("-intraday-", "intraday"),
        ("-preopen-", "preopen"),
    ):
        if marker in run_id:
            return name
    return "unknown"


def collect_signals() -> tuple[list[SignalEntry], list[str]]:
    """扫全部冻结决策报告，返回去重后的生产 signal 与被排除行原因。"""
    found: dict[tuple[date, str], SignalEntry] = {}
    excluded: list[str] = []
    report_count = 0

    for path in sorted(V2_ROOT.glob("20*-*/report.json")):
        report_count += 1
        run_id = path.parent.name
        try:
            payload = json.loads(path.read_text(encoding="utf-8")).get("payload")
        except (json.JSONDecodeError, OSError):
            excluded.append(f"{run_id}: 报告不可读")
            continue
        if not isinstance(payload, dict):
            continue

        for row in payload.get("strategy_candidates") or []:
            if not isinstance(row, dict):
                continue
            code = str(row.get("code") or "")
            status = (row.get("setup_evaluation") or {}).get("status")
            if status != "signal":
                continue
            trade_date = _date(row.get("trade_date"))
            price = _price(row.get("current_price"))
            invalidation = _price(row.get("invalidation_price"))
            if not code or trade_date is None or price is None or invalidation is None:
                excluded.append(f"{run_id}:{code}: 老格式/字段缺失，未入账")
                continue
            if row.get("candidate_classification") != "today_actionable":
                excluded.append(f"{run_id}:{code}: signal 但非 today_actionable")
                continue
            band = row.get("entry_band") or {}
            entry = SignalEntry(
                run_id=run_id,
                trade_date=trade_date,
                code=code,
                name=str(row.get("name") or ""),
                setup=str(row.get("setup_type") or ""),
                stage=str(row.get("structure_stage") or ""),
                decision_price=price,
                invalidation=invalidation,
                entry_low=_price(band.get("low")) if isinstance(band, dict) else None,
                entry_high=_price(band.get("high")) if isinstance(band, dict) else None,
                session=session_of(run_id),
            )
            existing = found.get(entry.key)
            if existing is None or entry.rank > existing.rank:
                found[entry.key] = entry

    excluded.append(f"扫描报告 {report_count} 份")
    return sorted(found.values(), key=lambda e: (e.trade_date, e.code)), excluded


def load_bars(code: str, start: date, end: date) -> list[Bar]:
    """只读日线；同日重复行取 OHLC 完整且 ingested_at 最新的一条。"""
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        rows = con.execute(
            """
            select trade_date, open, high, low, close
            from daily_bars
            where thscode = ? and trade_date between ? and ?
            order by trade_date, (high is null or low is null or open is null),
                     ingested_at desc nulls last
            """,
            [code, start, end],
        ).fetchall()
    finally:
        con.close()

    per_day: dict[date, Bar] = {}
    for raw in rows:
        day = raw[0]
        if isinstance(day, datetime):
            day = day.date()
        if not isinstance(day, date) or day in per_day:
            continue
        if any(v is None for v in raw[1:5]):
            continue
        per_day[day] = Bar(
            day, float(raw[1]), float(raw[2]), float(raw[3]), float(raw[4])
        )
    return [per_day[d] for d in sorted(per_day)]


def build_leg(
    entry: SignalEntry, bars: list[Bar], as_of: date, mode: str
) -> Leg | None:
    if not bars:
        return None
    if mode == "next_open":
        candidates = [b for b in bars if b.trade_date > entry.trade_date]
        if not candidates:
            return None
        entry_bar = candidates[0]
        entry_price = entry_bar.open
    else:
        candidates = [b for b in bars if b.trade_date >= entry.trade_date]
        if not candidates:
            return None
        entry_bar = candidates[0]
        entry_price = entry.decision_price

    risk_per_share = entry_price - entry.invalidation
    if risk_per_share <= 0:
        return None
    quantity = max(LOT_SIZE, int(RISK_BUDGET / risk_per_share // LOT_SIZE) * LOT_SIZE)

    exit_date: date | None = None
    exit_price: float | None = None
    stop_triggered = False
    held: list[Bar] = []
    for bar in candidates:
        held.append(bar)
        if bar.trade_date <= entry_bar.trade_date:
            continue
        if bar.low <= entry.invalidation:
            stop_triggered = True
            exit_date = bar.trade_date
            exit_price = entry.invalidation
            break

    valuation_bar = held[-1]
    mark_price = exit_price if exit_price is not None else valuation_bar.close
    pnl = (mark_price - entry_price) * quantity
    return_pct = (mark_price / entry_price - 1.0) * 100.0
    return Leg(
        code=entry.code,
        entry_date=entry_bar.trade_date,
        entry_price=entry_price,
        invalidation=entry.invalidation,
        quantity=quantity,
        exit_date=exit_date,
        exit_price=exit_price,
        stop_triggered=stop_triggered,
        last_date=valuation_bar.trade_date,
        last_close=valuation_bar.close,
        pnl=pnl,
        return_pct=return_pct,
        peak_close=max(b.close for b in held),
        trough_low=min(b.low for b in held),
    )


def render(
    entries: list[SignalEntry],
    excluded: list[str],
    as_of: date,
    primary: list[tuple[SignalEntry, Leg | None]],
    secondary: list[tuple[SignalEntry, Leg | None]],
) -> str:
    priced = [(e, leg) for e, leg in primary if leg is not None]
    total_pnl = sum(leg.pnl for _, leg in priced)
    total_notional = sum(leg.entry_price * leg.quantity for _, leg in priced)
    total_return = (total_pnl / total_notional * 100.0) if total_notional else 0.0

    lines = [
        "# 影子信号账本（只读 · 不写 paper 账户）",
        "",
        f"> 截至 {as_of.isoformat()}。生产决策报告冻结 signal 的假设成交复盘；",
        "> 不读预算层、不产生委托、不修改任何配置或账户状态，重复运行结果一致。",
        "",
        "## 1. 结论先说",
        "",
        f"- 生产决策报告里符合入账口径的 signal：**{len(entries)} 条**。",
        f"- 按主口径（决策次日开盘成交）估值：合计盈亏 **{total_pnl:+,.0f} 元**，"
        f"加权收益率 **{total_return:+.2f}%**，止损触发 **"
        f"{sum(1 for _, leg in priced if leg.stop_triggered)}** 笔。",
        "- **这不是策略有效性的统计证据**：样本个位数，单票单日还可能重复。",
        "  它的用途是把「如果当时买了会怎样」从口头判断变成可核对的数字。",
        "- 账本里赚了不代表生产会赚：生产当时把这些候选拦在 gate / 风控层之外，"
        "  影子账本刻意绕开这些层，只检验信号之后的价格路径。",
        "",
        "## 2. 口径",
        "",
        "| 项 | 取值 |",
        "|---|---|",
        "| 入账 | `setup_evaluation.status == signal` 且 `today_actionable`，"
        "trade_date / 价格 / 止损价齐全 |",
        "| 去重 | 同 (交易日, 代码) 留一条：close 会话优先，其次 run_id 最大 |",
        "| 主口径成交价 | 决策次日开盘（收盘后生成，最早次日开盘可成交） |",
        "| 对照口径成交价 | 报告里的 current_price（当日收盘） |",
        "| 止损 | T+1 起 `low <= invalidation_price`，按 invalidation 价卖出，不模拟跳空 |",
        "| 影子数量 | risk_budget 2000 / (entry - invalidation) 取整到 100 股，仅换算金额 |",
        "| 未止损估值 | 最新交易日 close 市值 |",
        "",
        "## 3. 逐笔（主口径）",
        "",
    ]

    if not priced:
        lines.append("- 无可入账样本。")
    else:
        lines.extend(
            [
                "| 信号日 | 代码 | 形态 | 成交日 | 成交价 | 止损价 | 股数 | 最新价 | 收益率 | 盈亏 | 止损 |",
                "|---|---|---|---|---:|---:|---:|---:|---:|---:|---|",
            ]
        )
        for entry, leg in priced:
            lines.append(
                f"| {entry.trade_date} | {entry.code} | `{entry.setup}` | "
                f"{leg.entry_date} | {leg.entry_price:.2f} | {leg.invalidation:.2f} | "
                f"{leg.quantity} | {leg.last_close:.2f} | {leg.return_pct:+.2f}% | "
                f"{leg.pnl:+,.0f} | {'是' if leg.stop_triggered else '否'} |"
            )
        lines.extend(
            [
                "",
                "价格路径（主口径逐笔）：",
                "",
            ]
        )
        for entry, leg in priced:
            lines.append(
                f"- **{entry.code} {entry.trade_date}**：进场带 "
                f"[{entry.entry_low or 0:.2f}, {entry.entry_high or 0:.2f}]，"
                f"判定价 {entry.decision_price:.2f}；"
                f"区间最高 {leg.peak_close:.2f} / 最低 {leg.trough_low:.2f}，"
                f"止损 {leg.invalidation:.2f} "
                f"{'已触发于 ' + str(leg.exit_date) if leg.stop_triggered else '未触发'}；"
                f"持有到 {leg.last_date} 收 {leg.last_close:.2f}。"
            )

    lines.extend(["", "## 4. 对照口径（判定价成交）", ""])
    priced_secondary = [(e, leg) for e, leg in secondary if leg is not None]
    if not priced_secondary:
        lines.append("- 无对照样本。")
    else:
        lines.extend(
            [
                "| 信号日 | 代码 | 成交价 | 最新价 | 收益率 | 盈亏 |",
                "|---|---|---:|---:|---:|---:|",
            ]
        )
        for entry, leg in priced_secondary:
            lines.append(
                f"| {entry.trade_date} | {entry.code} | {leg.entry_price:.2f} | "
                f"{leg.last_close:.2f} | {leg.return_pct:+.2f}% | {leg.pnl:+,.0f} |"
            )

    lines.extend(
        [
            "",
            "## 5. 样本边界（必须一起读）",
            "",
            f"- {next((x for x in excluded if x.startswith('扫描报告')), '扫描报告数未知')}；"
            f"入账 {len(entries)} 条。排除明细见同名 JSON 的 `excluded` 字段"
            "（老格式空壳与同日非 actionable 行）。",
            "- 回放报告里的 3 行 signal（11-09 / 11-10）**不计入本账本**：那是"
            "用 11-11 才落地的 `trend_pullback` 规则重放旧输入，带规则前视，"
            "不是当时生产真实做出的判定。",
            "- 影子成交假设没有滑点、手续费、涨跌停封板买不进等摩擦；"
            "生产把这些候选拦下时还给过 `acceleration_risk_suspected` / "
            "`no_chase` / `sector_retreat` 等理由，这些理由是否成立"
            "是策略口径问题，本账本不裁决。",
            "- 样本不足时，「赚了」只能说明这一次信号之后价格确实上行，"
            "不能推出规则整体有效；要统计结论需要足够多的成交样本。",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON)
    parser.add_argument(
        "--as-of", default=None, help="估值截止日，默认取库内最新交易日"
    )
    args = parser.parse_args()

    if args.as_of is None:
        con = duckdb.connect(str(DB_PATH), read_only=True)
        try:
            latest = con.execute("select max(trade_date) from daily_bars").fetchone()
        finally:
            con.close()
        if not latest or latest[0] is None:
            raise SystemExit("库内无交易日数据，请用 --as-of 显式指定")
        raw = latest[0]
        as_of = (
            raw.date() if isinstance(raw, datetime) else date.fromisoformat(str(raw))
        )
    else:
        as_of = date.fromisoformat(args.as_of)
    entries, excluded = collect_signals()
    primary: list[tuple[SignalEntry, Leg | None]] = []
    secondary: list[tuple[SignalEntry, Leg | None]] = []
    for entry in entries:
        bars = load_bars(entry.code, entry.trade_date, as_of)
        primary.append((entry, build_leg(entry, bars, as_of, "next_open")))
        secondary.append((entry, build_leg(entry, bars, as_of, "decision_close")))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        render(entries, excluded, as_of, primary, secondary), encoding="utf-8"
    )
    payload = {
        "as_of": as_of.isoformat(),
        "entries": [
            {
                "trade_date": e.trade_date.isoformat(),
                "run_id": e.run_id,
                "code": e.code,
                "setup": e.setup,
                "decision_price": e.decision_price,
                "invalidation": e.invalidation,
                "entry_band": [e.entry_low, e.entry_high],
                "primary": None
                if p is None
                else vars(p)
                | {
                    "entry_date": p.entry_date.isoformat(),
                    "exit_date": p.exit_date.isoformat() if p.exit_date else None,
                    "last_date": p.last_date.isoformat(),
                },
                "decision_close": None
                if s is None
                else vars(s)
                | {
                    "entry_date": s.entry_date.isoformat(),
                    "exit_date": s.exit_date.isoformat() if s.exit_date else None,
                    "last_date": s.last_date.isoformat(),
                },
            }
            for (e, p), (_, s) in zip(primary, secondary)
        ],
        "excluded": excluded,
    }
    args.json_out.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )

    print(f"signals={len(entries)} as_of={as_of}")
    for entry, leg in primary:
        if leg is None:
            print(f"  {entry.code} {entry.trade_date}: 无后续日线，跳过")
        else:
            print(
                f"  {entry.code} {entry.trade_date}: {leg.entry_date} "
                f"@ {leg.entry_price:.2f} -> {leg.last_date} {leg.last_close:.2f} "
                f"({leg.return_pct:+.2f}%, {leg.pnl:+,.0f}, stop={leg.stop_triggered})"
            )
    print(f"report -> {args.out}")
    print(f"json   -> {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
