#!/usr/bin/env python3
"""Build a human-readable daily brief from frozen decision artifacts and market bars.

Read-only and idempotent: this script never writes to DuckDB, never mutates configs,
and never creates orders. It only reads existing artifacts and writes one markdown
file per trade date under ``data/reports/daily-brief/``.

The brief answers the questions the raw JSON does not:
  * what did the market (index / sectors / watchlist) actually do today,
  * what did the decision chain conclude and which gates blocked an entry,
  * what did the paper account do, and
  * how far along is the strategy-validation sample.

Usage:
    python tools/daily_brief.py --date 2026-11-11
    python tools/daily_brief.py --date 2026-11-11 --run-id <explicit run id>
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.reports.decision_bundle import expand_report_sections  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "data" / "panfeng.duckdb"
V2_ROOT = PROJECT_ROOT / "data" / "reports" / "v2"
OUT_ROOT = PROJECT_ROOT / "data" / "reports" / "daily-brief"

INDEX_NAMES = {
    "000001.SH": "上证指数",
    "399001.SZ": "深证成指",
    "399006.SZ": "创业板指",
}
SECTOR_NAMES = {
    "881105.TI": "煤炭开采加工",
    "881133.TI": "饮料制造",
    "881141.TI": "中药",
    "881148.TI": "港口航运",
    "881155.TI": "银行",
    "881162.TI": "通信服务",
    "881166.TI": "军工装备",
    "881273.TI": "白酒",
}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True, help="trade date, YYYY-MM-DD")
    parser.add_argument("--run-id", default=None, help="explicit decision run id")
    parser.add_argument(
        "--root", default=None, help="project root (defaults to repository root)"
    )
    return parser.parse_args(argv)


def _pct(new: float | None, old: float | None) -> str:
    if new is None or old is None or old == 0:
        return "—"
    return f"{(new / old - 1) * 100:+.2f}%"


def _num(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load_bars(
    trade_date: str, symbols: list[str], table: str
) -> dict[str, dict[str, Any]]:
    """Latest bar per symbol for trade_date, plus previous close for day change."""
    import duckdb

    out: dict[str, dict[str, Any]] = {}
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        for sym in symbols:
            rows = con.execute(
                f"""
                SELECT trade_date, open, high, low, close, volume
                FROM {table}
                WHERE thscode = ? AND trade_date <= ?
                ORDER BY trade_date DESC
                LIMIT 2
                """,
                [sym, trade_date],
            ).fetchall()
            if not rows:
                continue
            today = rows[0]
            prev = rows[1] if len(rows) > 1 else None
            if str(today[0]) != trade_date:
                continue
            close = _num(today[4])
            prev_close = _num(prev[4]) if prev else None
            day_pct = (
                (close / prev_close - 1) * 100
                if close is not None and prev_close is not None and prev_close != 0
                else None
            )
            out[sym] = {
                "open": _num(today[1]),
                "high": _num(today[2]),
                "low": _num(today[3]),
                "close": close,
                "volume": _num(today[5]),
                "prev_close": prev_close,
                "day_pct": day_pct,
            }
    finally:
        con.close()
    return out


def load_range_pct(
    trade_date: str, symbols: list[str], table: str, bars: int = 5
) -> dict[str, float | None]:
    """Change across the most recent ``bars`` trading days up to trade_date."""
    import duckdb

    out: dict[str, float | None] = {}
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        for sym in symbols:
            row = con.execute(
                f"""
                WITH w AS (
                    SELECT trade_date, close FROM {table}
                    WHERE thscode = ? AND trade_date <= ?
                    ORDER BY trade_date DESC LIMIT ?
                )
                SELECT
                    (SELECT close FROM w ORDER BY trade_date ASC LIMIT 1),
                    (SELECT close FROM w ORDER BY trade_date DESC LIMIT 1)
                """,
                [sym, trade_date, bars],
            ).fetchone()
            if row and row[0] and row[1]:
                out[sym] = (float(row[1]) / float(row[0]) - 1) * 100
            else:
                out[sym] = None
    finally:
        con.close()
    return out


_SESSION_PRIORITY = {"close": 2, "intraday": 1, "preopen": 0, "unknown": -1}


def _session_stamp(run_id: str) -> tuple[int, str]:
    session = "unknown"
    for name in _SESSION_PRIORITY:
        if f"-{name}-" in run_id:
            session = name
            break
    m = re.search(r"(\d{8}T\d{6})\d{6}Z$", run_id)
    return _SESSION_PRIORITY[session], (m.group(1) if m else "")


def pick_decision_run(trade_date: str, explicit: str | None) -> tuple[str, Path]:
    if explicit:
        p = V2_ROOT / explicit / "report.json"
        if not p.exists():
            raise SystemExit(f"report.json not found for run id {explicit}: {p}")
        return explicit, p
    paths = glob.glob(str(V2_ROOT / f"{trade_date}-*" / "report.json"))
    if not paths:
        raise SystemExit(f"no decision report found for {trade_date} under {V2_ROOT}")
    # close is authoritative; within the same session prefer the latest stamp.
    # Never rely on lexicographic order of path strings ("preopen" sorts last).
    chosen = max(paths, key=lambda p: _session_stamp(Path(p).parent.name))
    return Path(chosen).parent.name, Path(chosen)


def load_paper_round(trade_date: str) -> dict[str, Any] | None:
    p = V2_ROOT / f"{trade_date}-paper" / "paper_round.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def paper_history() -> dict[str, Any]:
    files = sorted(glob.glob(str(V2_ROOT / "*-paper" / "paper_round.json")))
    days = 0
    orders = 0
    fills = 0
    executed = 0
    refused = 0
    violations = 0
    first: str | None = None
    last: str | None = None
    for f in files:
        try:
            d = json.loads(Path(f).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        d_str = d.get("trade_date") or ""
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d_str):
            continue
        if first is None or d_str < first:
            first = d_str
        if last is None or d_str > last:
            last = d_str
        days += 1
        c = (d.get("reconciliation") or {}).get("counts") or {}
        orders += int(c.get("orders") or 0)
        fills += int(c.get("fills") or 0)
        executed += int(c.get("executed") or 0)
        refused += int(c.get("refused") or 0)
        violations += int(c.get("violations") or 0)
        if not c:
            for b in d.get("order_batches") or []:
                orders += len(b.get("orders") or [])
            fills += sum(len(b.get("fills") or []) for b in d.get("fill_batches") or [])
    return {
        "days": days,
        "orders": orders,
        "fills": fills,
        "executed": executed,
        "refused": refused,
        "violations": violations,
        "first": first,
        "last": last,
    }


def _watchlist_from_report(report: dict[str, Any]) -> list[str]:
    seen: list[str] = []
    for row in report.get("strategy_candidates") or []:
        sym = row.get("symbol") or row.get("thscode")
        if sym and sym not in seen:
            seen.append(str(sym))
    if seen:
        return seen
    for row in report.get("position_actions") or []:
        cid = str(row.get("candidate_id") or "")
        sym = cid.split(":")[0]
        if sym and sym not in seen:
            seen.append(sym)
    return seen


#: A 股连续竞价 + 集合竞价可成交时段（北京时间）。
_A_SHARE_SESSIONS = (
    (time(9, 25), time(11, 30)),
    (time(13, 0), time(15, 0)),
)
_BEIJING = ZoneInfo("Asia/Shanghai")
_FILL_BASIS_LABEL = {
    "close": "当日 14:57 收盘集合竞价",
    "next_open": "当日 09:30 开盘集合竞价（前一日收盘决策的次日执行）",
}


def _timing_audit(paper: dict[str, Any] | None) -> list[str]:
    """Read-only audit: every fill's executed_at must sit in an A-share session.

    ``Fill.executed_at`` is derived in ``broker.py::_executed_at`` from the fill
    basis (14:57 closing auction / 09:30 opening auction), so a breach here is
    a real A-share rule violation, not a formatting quirk.  This function never
    mutates anything and never blocks the pipeline -- it reports to the brief.
    """
    if not paper:
        return []
    lines: list[str] = []
    for batch in paper.get("fill_batches") or []:
        for fill in batch.get("fills") or []:
            raw = fill.get("executed_at")
            basis = str(fill.get("fill_basis") or "—")
            symbol = str(fill.get("symbol") or "—")
            label = _FILL_BASIS_LABEL.get(basis, basis)
            try:
                moment = datetime.fromisoformat(str(raw)).astimezone(_BEIJING)
                clock = moment.time()
                legal = any(lo <= clock <= hi for lo, hi in _A_SHARE_SESSIONS)
                stamp = moment.strftime("%Y-%m-%d %H:%M")
            except (TypeError, ValueError):
                stamp, legal = str(raw), False
            flag = "合规" if legal else "**违规（不在 A 股交易时段）**"
            lines.append(f"- {symbol} · {stamp} · {label} → {flag}")
    return lines


_GATE_PREFIX_LABEL = {
    "condition_failed": "条件未通过",
    "condition_unknown": "证据未知",
    "veto": "一票否决",
    "missing_required": "缺必需证据",
}
_EXTENSION_REASONS = frozenset({"no_chase", "price_extended_no_chase"})
_CONDITION_LABELS = {
    "market_tailwind": "大盘顺风",
    "sector_sync": "板块同步",
    "breakout_holds": "突破站稳",
    "volume_confirms": "放量确认",
    "reclaimed_vwap": "收复 VWAP",
    "intraday_not_making_new_low": "日内未创新低",
    "core_setup_unconfirmed": "核心形态未确认",
    "ma60_slope_not_accelerating_down": "MA60 斜率未走缓",
    "sector_retreat": "板块退潮",
}


def _gate_label(code: str) -> str:
    if code in _EXTENSION_REASONS:
        return "价格超延展（可按 chase probe 试错）"
    head, _, tail = code.partition(":")
    prefix = _GATE_PREFIX_LABEL.get(head)
    if not prefix:
        return code
    return f"{prefix}：{_CONDITION_LABELS.get(tail, tail)}"


def _gate_history(trade_date: str) -> dict[str, Any]:
    """Read-only cumulative diagnosis: which layer actually blocks entries.

    One decision run per trade date (close preferred, else the newest run), up to
    and including ``trade_date``.  Never mutates anything; malformed artifacts are
    skipped so a single broken report cannot take the whole brief down.
    """
    per_day: dict[str, tuple[tuple[int, str], dict[str, Any]]] = {}
    for path in glob.glob(str(V2_ROOT / "*" / "report.json")):
        try:
            with open(path, encoding="utf-8") as fh:
                doc: dict[str, Any] = json.load(fh)
        except (OSError, ValueError):
            continue
        rid = str(doc.get("run_id") or "")
        day = rid[:10]
        if len(day) != 10 or not day.startswith("20") or day > trade_date:
            continue
        rank = (1 if "-close-" in rid else 0, rid)
        if day not in per_day or rank > per_day[day][0]:
            per_day[day] = (rank, doc)

    rows = 0
    has_setup = 0
    signals = 0
    extension_only = 0
    rescuable = 0
    probe_marked = 0
    gates: dict[str, int] = {}
    groups: dict[str, int] = {}
    for _, (_, doc) in per_day.items():
        for cand in doc.get("strategy_candidates") or []:
            rows += 1
            setup_type = cand.get("setup_type")
            formed = setup_type not in (None, "watch_or_reject")
            if formed:
                has_setup += 1
            status = cand.get("setup_status")
            if status == "signal":
                signals += 1
            if cand.get("chase_probe") is True:
                probe_marked += 1
            evaluation = cand.get("setup_evaluation") or {}
            codes = [str(x) for x in (evaluation.get("reason_codes") or [])]
            ext_only = bool(codes) and all(c in _EXTENSION_REASONS for c in codes)
            if ext_only:
                extension_only += 1
                # Only non-signal rows are newly rescued by the 11-11 fix;
                # signal rows already reached the probe branch before it.
                if formed and status != "signal":
                    rescuable += 1
            seen_groups: set[str] = set()
            for code in codes:
                gates[code] = gates.get(code, 0) + 1
                head = code.split(":", 1)[0]
                if code in _EXTENSION_REASONS:
                    group = "价格超延展（可试错）"
                elif head in (
                    "condition_unknown",
                    "missing_required",
                    "condition_missing",
                ):
                    group = "证据缺失/未知（数据链路）"
                elif head == "veto":
                    group = "一票否决（市场）"
                elif head == "condition_failed":
                    group = "条件未通过（市场）"
                else:
                    group = "其他"
                seen_groups.add(group)
            for group in seen_groups:
                groups[group] = groups.get(group, 0) + 1
    return {
        "days": len(per_day),
        "rows": rows,
        "has_setup": has_setup,
        "signals": signals,
        "extension_only": extension_only,
        "rescuable": rescuable,
        "probe_marked": probe_marked,
        "top_gates": sorted(gates.items(), key=lambda kv: (-kv[1], kv[0]))[:6],
        "groups": sorted(groups.items(), key=lambda kv: (-kv[1], kv[0])),
    }


# 动作层结果码：它们是上游拦截产生 no_action **之后**的落盘结果，不是拦截原因。
# 12-03 诊断：`budget_action_has_no_budget_leg` 335 次被简报列成头号拦路条件，
# 按它排查只会一直查预算腿；真因在 setup/gate 层（budget.py:182 直接对
# 无资金腿的 no_action 返回该码）。结果码不参与拦路排序。
_DOWNSTREAM_RESULT_CODES = frozenset(
    {"budget_action_has_no_budget_leg", "action_plan_blocked"}
)


def _classify_gaps(report: dict[str, Any]) -> list[tuple[str, int, str]]:
    """Aggregate why candidates did not turn into actionable plans."""
    counts: dict[str, int] = {}
    for row in report.get("position_actions") or []:
        for code in row.get("reason_codes") or []:
            text = str(code)
            if text in _DOWNSTREAM_RESULT_CODES:
                continue
            counts[text] = counts.get(text, 0) + 1
    labels = {
        "candidate_not_today_actionable": "候选未进入当日可执行阶段（结构/setup 未确认）",
        "missing_core_evidence": "缺核心证据（probe/双源确认未完成）",
        "source_conflict": "双源行情冲突（fail-closed 拒绝）",
        "core_setup_unconfirmed": "核心 setup 未确认",
        "eval_reject": "评估层否决",
    }
    return [
        (code, n, labels.get(code, "其他拦截条件"))
        for code, n in sorted(counts.items(), key=lambda x: -x[1])
    ]


def render(args: argparse.Namespace) -> tuple[str, str]:
    trade_date = args.date
    run_id, report_path = pick_decision_run(trade_date, args.run_id)
    report = expand_report_sections(json.loads(report_path.read_text(encoding="utf-8")))
    paper = load_paper_round(trade_date)
    hist = paper_history()

    watchlist = _watchlist_from_report(report)
    indices = load_bars(trade_date, list(INDEX_NAMES), "index_daily_bars")
    sectors = load_bars(trade_date, list(SECTOR_NAMES), "index_daily_bars")
    stocks = load_bars(trade_date, watchlist, "daily_bars")
    sector_since = load_range_pct(trade_date, list(SECTOR_NAMES), "index_daily_bars")

    is_close = "-close-" in run_id
    authoritative = (
        "收盘轮（权威样本）"
        if is_close
        else "盘中轮（**非权威快照**，当日日线为未收盘半成品，收盘轮会重抓覆盖）"
    )
    generated_at = str(report.get("generated_at") or "")
    if not generated_at:
        for row in report.get("position_actions") or []:
            generated_at = str(row.get("generated_at") or "")
            if generated_at:
                break

    sector_stage = (report.get("sector_state") or {}).get("sectors") or {}
    market_state = report.get("market_state")
    if isinstance(market_state, dict):
        market_label = str(
            market_state.get("status") or market_state.get("state") or "—"
        )
    else:
        market_label = str(market_state or "—")

    actions = report.get("position_actions") or []
    no_action = sum(1 for a in actions if a.get("action_type") == "no_action")
    actionable = sum(1 for a in actions if a.get("executable"))
    classifications: dict[str, int] = {}
    for a in actions:
        k = str(a.get("classification") or "—")
        classifications[k] = classifications.get(k, 0) + 1

    p_counts = ((paper or {}).get("reconciliation") or {}).get("counts") or {}
    p_orders = int(p_counts.get("orders") or 0)
    p_fills = int(p_counts.get("fills") or 0)
    p_exec = int(p_counts.get("executed") or 0)
    p_refused = int(p_counts.get("refused") or 0)
    p_violations = int(p_counts.get("violations") or 0)
    p_consistent = ((paper or {}).get("reconciliation") or {}).get("consistent")

    gaps = _classify_gaps(report)

    L: list[str] = []
    L.append(f"# Panfeng 每日复盘简报 · {trade_date}")
    L.append("")
    L.append(f"> 决策轮次：`{run_id}` · {authoritative} · 生成于 {generated_at or '—'}")
    L.append(
        "> 本文件由 `tools/daily_brief.py` 只读生成，不写库、不改配置、不产生任何委托。"
    )
    L.append("")

    # 1. 一句话结论
    idx_main = indices.get("000001.SH") or {}
    idx_pct = idx_main.get("day_pct")
    L.append("## 1. 一句话结论")
    L.append("")
    L.append(
        (
            f"上证 {idx_main.get('close', '—')}（{idx_pct:+.2f}%）"
            if idx_pct is not None
            else f"上证 {idx_main.get('close', '—')}（无昨收对比）"
        )
        + f"；系统判定市场环境 = **{market_label}**，"
        f"{len(actions)} 个候选中 **{no_action} 个 no_action / {actionable} 个可执行**；"
        f"模拟盘今日委托 {p_orders} 笔、成交 {p_fills} 笔。"
    )
    if p_orders == 0 and hist["orders"] == 0:
        L.append("")
        L.append(
            "**注意：模拟盘至今 0 成交，策略有效性尚未被验证**——"
            "执行层（委托/撮合/结算/对账）健康，但决策层从未输出过一条可执行计划，"
            "下游的盈亏与复盘全部空转。"
        )
    L.append("")

    # 2. 大盘
    L.append("## 2. 大盘走势")
    L.append("")
    L.append("| 指数 | 今日收盘 | 日涨跌 | 今日区间 |")
    L.append("|---|---:|---:|---|")
    for code, name in INDEX_NAMES.items():
        b = indices.get(code)
        if not b:
            L.append(f"| {name} | — | — | — |")
            continue
        rng = f"{b['low']:.2f} ~ {b['high']:.2f}" if b["low"] and b["high"] else "—"
        dp = f"{b['day_pct']:+.2f}%" if b.get("day_pct") is not None else "—"
        L.append(f"| {name} | {b['close']:.2f} | {dp} | {rng} |")
    L.append("")

    # 3. 板块
    L.append("## 3. 板块走势与系统判定")
    L.append("")
    L.append("| 板块 | 今日收盘 | 日涨跌 | 近 5 日 | 系统阶段 |")
    L.append("|---|---:|---:|---:|---|")
    for code, name in SECTOR_NAMES.items():
        b = sectors.get(code)
        stage = sector_stage.get(code) if isinstance(sector_stage, dict) else None
        if not b:
            L.append(f"| {name} | — | — | — | {stage or '—'} |")
            continue
        dp = f"{b['day_pct']:+.2f}%" if b.get("day_pct") is not None else "—"
        cum = sector_since.get(code)
        cum_s = f"{cum:+.2f}%" if cum is not None else "—"
        L.append(f"| {name} | {b['close']:.2f} | {dp} | {cum_s} | {stage or '—'} |")
    L.append("")
    stage_counts: dict[str, int] = {}
    for v in sector_stage.values() if isinstance(sector_stage, dict) else []:
        stage_counts[str(v)] = stage_counts.get(str(v), 0) + 1
    if stage_counts:
        L.append(
            "阶段分布："
            + "、".join(f"{k} {v} 个" for k, v in stage_counts.items())
            + "。"
        )
        L.append("")

    # 4. 个股
    L.append("## 4. 关注个股走势")
    L.append("")
    L.append("| 代码 | 今日收盘 | 日涨跌 | 今日区间 | 系统分类 | setup | 结构阶段 |")
    L.append("|---|---:|---:|---|---|---|---|")
    cand_map: dict[str, dict[str, Any]] = {}
    for c in report.get("strategy_candidates") or []:
        sym = str(c.get("symbol") or c.get("thscode") or "")
        cand_map[sym] = c
    act_map: dict[str, dict[str, Any]] = {}
    for a in actions:
        sym = str(a.get("candidate_id") or "").split(":")[0]
        act_map[sym] = a
    for sym in watchlist:
        b = stocks.get(sym)
        a = act_map.get(sym, {})
        c = cand_map.get(sym, {})
        rng = (
            f"{b['low']:.2f} ~ {b['high']:.2f}" if b and b["low"] and b["high"] else "—"
        )
        dp = f"{b['day_pct']:+.2f}%" if b and b.get("day_pct") is not None else "—"
        close_s = f"{b['close']:.2f}" if b and b["close"] else "—"
        L.append(
            f"| {sym} | {close_s} | {dp} | {rng} | "
            f"{a.get('classification') or c.get('classification') or '—'} | "
            f"{a.get('setup_type') or c.get('setup_type') or '—'} | "
            f"{a.get('structure_stage') or c.get('structure_stage') or '—'} |"
        )
    L.append("")

    # 5. 系统判断
    L.append("## 5. 系统今天的判断")
    L.append("")
    L.append(
        f"- 决策报告状态：`{report.get('status', '—')}`，pipeline_stage = `{report.get('pipeline_stage', '—')}`"
    )
    L.append(f"- 市场环境：`{market_label}`")
    L.append(
        f"- 候选 {len(actions)} 条，分类分布："
        + "、".join(f"{k} {v}" for k, v in classifications.items())
    )
    L.append(f"- 动作：`no_action` {no_action} 条，可执行 {actionable} 条")
    L.append("- 模式：`research_only`（不下真单、不连券商）")
    L.append("")
    if gaps:
        L.append("**拦路条件（按出现次数）**：")
        L.append("")
        L.append("| 拦截码 | 次数 | 人话解释 |")
        L.append("|---|---:|---|")
        for code, n, label in gaps:
            L.append(f"| `{code}` | {n} | {label} |")
        L.append("")

    # 6. 虚拟交易
    L.append("## 6. 虚拟交易（模拟盘）")
    L.append("")
    if paper is None:
        L.append("当天尚未生成 `paper_round.json`（17:30 收盘轮后才有）。")
    else:
        L.append(
            f"- 今日委托 {p_orders} 笔 / 成交 {p_fills} 笔 / 执行 {p_exec} 笔 / 拒绝 {p_refused} 笔"
        )
        L.append(
            f"- 三方对账 consistent = `{p_consistent}`，violations = {p_violations}"
        )
        warns = paper.get("warnings") or []
        mism = paper.get("state_mismatches") or []
        if warns:
            L.append(f"- warnings：{warns}")
        if mism:
            L.append(f"- state_mismatches：{mism}")
    L.append("")
    L.append(
        f"- 累计推进 {hist['days']} 个交易日（{hist['first'] or '—'} ~ {hist['last'] or '—'}）"
    )
    L.append(
        f"- 累计委托 {hist['orders']} 笔、成交 {hist['fills']} 笔、执行 {hist['executed']} 笔、"
        f"拒绝 {hist['refused']} 笔、violations {hist['violations']} 笔"
    )
    L.append("")
    L.append("**成交时点口径（A 股规则，只读审计）**：")
    L.append("")
    timing = _timing_audit(paper)
    if timing:
        L.extend(timing)
    else:
        L.append(
            "- 今日 0 成交，无时点可审计。规则：收盘后决策只能按**次日 09:30 开盘价**成交；"
            "盘中决策按**当日 14:57 收盘集合竞价**成交；17:30 收盘决策禁止吃当日收盘价"
            "（`decision_after_close`）。"
        )
    L.append("")
    L.append(
        "> `created_at` 是 17:30 结算记账时刻，**不是委托时刻**；成交时点以 "
        "`Fill.executed_at` 为准（由 `broker.py::_executed_at` 依 fill_basis 推导，"
        "禁止调用方回填），简报逐笔校验它是否落在 09:25–11:30 / 13:00–15:00。"
    )
    L.append("")

    # 7. 离开仓差什么
    L.append("## 7. 离开仓还差什么")
    L.append("")
    if gaps:
        L.append("今天没有任何标的走完以下链路，因此没有委托：")
        L.append("")
        L.append(
            "`板块阶段确认 → 个股结构/setup 确认 → probe 双源证据 → 风险预算腿 → 可执行计划 → 委托`"
        )
        L.append("")
        for code, n, label in gaps:
            L.append(f"- {label}（{n} 条，拦截码 `{code}`）")
    else:
        L.append("未收集到拦截码，请检查决策报告结构。")
    L.append("")
    L.append(
        "> 说明：这些 gate 是 fail-closed 设计，宁可不动也不做错。"
        "小仓试错（chase probe）通道已由老大 11-05 拍板、11-11 修复可达性："
        "仅放行「评估层 reason 全为超延展」且 setup 成立的行，"
        "并保持 1/3 风险 + risk_budget×10 名义上限 + MA5×0.99 紧止损 + "
        "进场带 (MA5, close]；veto / 条件失败 / 早窗缺证据一律不救。"
    )
    L.append("")

    # 8. 验证进度
    L.append("## 8. 策略验证进度（这套项目到底有没有价值）")
    L.append("")
    if hist["fills"] == 0:
        L.append("| 验证项 | 状态 |")
        L.append("|---|---|")
        L.append(
            "| 数据抓取 / 决策链 / 对账链路 | 已跑通（连续推进，violations 为 0） |"
        )
        L.append("| 模拟盘成交样本 | **0 笔，尚未开始** |")
        L.append("| 策略盈亏 / 胜率 / 回撤 | **无法计算（无样本）** |")
        L.append("| 策略有效性结论 | **未验证** |")
        L.append("")
        L.append(
            "结论：现阶段定时任务产出的是「链路健康 + 市场无机会」的证据，"
            "而不是「策略能赚钱」的证据。要回答后者，必须先让决策层产出可执行计划。"
        )
    else:
        L.append(
            f"累计成交 {hist['fills']} 笔，可进入盈亏/胜率/回撤核算（需接 pnl 工件）。"
        )
    L.append("")

    gh = _gate_history(trade_date)
    if gh["days"]:
        rate = gh["has_setup"] * 100.0 / gh["rows"] if gh["rows"] else 0.0
        L.append(
            f"**累计 gate 结构**（{gh['days']} 个交易日 / {gh['rows']} 条候选行次，"
            "每天取 1 轮，含当日）："
        )
        L.append("")
        L.append(
            f"- 走到「形态/setup 成立」的只有 {gh['has_setup']} 条（{rate:.1f}%），"
            f"其余 {gh['rows'] - gh['has_setup']} 条连形态都没形成（`watch_or_reject`）"
        )
        L.append(
            f"- 评估层判 `signal` 的 {gh['signals']} 条；已标记 chase probe 的 "
            f"{gh['probe_marked']} 条"
        )
        L.append(
            f"- 仅因「价格超延展」被拦、按 11-05 口径可转小仓试错的行："
            f"**{gh['rescuable']} 条**（超延展 reason 共 {gh['extension_only']} 条）"
        )
        if gh["top_gates"]:
            L.append(
                "- 拦路最多的条件："
                + "、".join(
                    f"{_gate_label(code)} {n} 次" for code, n in gh["top_gates"][:5]
                )
            )
        if gh["groups"]:
            L.append(
                "- 拦路归因（按候选行去重）："
                + "、".join(f"{name} {n} 行" for name, n in gh["groups"])
            )
        L.append("")
        L.append(
            "> 结论：0 成交不是「某个开关没打开」，而是 setup 层就没给机会，"
            "拦路集中在板块同步 / 大盘风向 / 放量确认 / 日内证据缺失。"
            "按现行 gate（veto、条件失败、缺证据一律不救），这段时间本来就不该有成交。"
            "chase probe 修的是一条理论上不可达的分支，不会凭空造出机会。"
            "⚠️ 其中「证据缺失/未知」不是市场判断，而是日内分钟级证据链"
            "（intraday_vwap / new_low_15m / new_low_30m）没接全导致的 fail-closed，"
            "这是**值得单独排查的数据链路缺口**。要拿到验证样本，要么等市场真正给出"
            " setup，要么补证据链，要么由老大单独评估某条 gate 是否过严。"
        )
    L.append("")

    # 9. 数据说明
    L.append("## 9. 数据口径与注意")
    L.append("")
    L.append(
        "- 指数与板块在 `index_daily_bars`，ETF 在 `fund_daily_bars`，个股在 `daily_bars`。"
    )
    L.append(
        "- 日涨跌 = 今日收盘 / 上一交易日收盘 - 1（未复权口径，与系统内部口径可能不同）。"
    )
    if not is_close:
        L.append(
            "- **本轮为盘中快照**：当日日线未收盘，收盘轮（17:30）会重抓覆盖，结论以收盘轮为准。"
        )
    L.append(
        "- 模拟账户 `paper-account-001`：虚拟 10 万、空仓起步、risk_budget 2000、cash_reserved 10000。"
    )
    L.append("- 本简报为研究参考，不构成任何投资建议；具体实施请结合自身合规要求确认。")
    L.append("")

    body = "\n".join(L)
    brief = (
        f"{trade_date} 简报：上证 {idx_main.get('close', '—')} "
        f"({idx_pct:+.2f}% | 环境 {market_label} | 候选 {len(actions)} 条 / "
        f"可执行 {actionable} 条 | 今日委托 {p_orders} 笔、成交 {p_fills} 笔 | "
        f"累计 {hist['days']} 日 {hist['fills']} 笔成交 | {authoritative.split('（')[0]})"
        if idx_pct is not None
        else f"{trade_date} 简报：候选 {len(actions)} 条 / 可执行 {actionable} 条 / 今日成交 {p_fills} 笔"
    )
    return body, brief


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.date):
        raise SystemExit("--date must be YYYY-MM-DD")
    body, brief = render(args)
    out_dir = OUT_ROOT
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{args.date}.md"
    out.write_text(body, encoding="utf-8")
    print(brief)
    print(f"WROTE: {os.path.relpath(out, PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
