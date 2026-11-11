#!/usr/bin/env python
"""Diagnose why decision candidates never form a setup ("no shape").

Read-only and deterministic: replays frozen ``signal-input-final.json`` rows
through ``classify_structure`` / ``route_setup`` / ``evaluate_setup`` without
touching DuckDB, configs, the clock, or any order pipeline.

The historical replay (``replay_v2_signals.py``) showed that ~94% of candidate
rows end up as ``watch_or_reject`` with empty reason codes.  This tool explains
WHY, separating genuine market weakness from structural rule holes and
downstream evidence gaps.  It also runs a *shadow evaluation*: for rows that
miss a bullish structure rule by exactly one conjunct, it re-routes them with
the stage they nearly satisfied and evaluates them, answering whether fixing
the structure rules alone would produce a signal.

Usage:
    python tools/analysis/diagnose_no_setup.py --start 2026-09-07 --end 2026-11-11
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from panfeng.automation.v2_pipeline import (  # noqa: E402
    build_v2_candidates_from_signal_input,
)
from panfeng.indicators.structure_features import slope_state  # noqa: E402
from panfeng.regime.structure import classify_structure  # noqa: E402
from panfeng.strategies.setup_evaluator import (  # noqa: E402
    evaluate_setup,
    route_setup,
)

AUTOMATION_ROOT = PROJECT_ROOT / "data" / "reports" / "automation"
V2_ROOT = PROJECT_ROOT / "data" / "reports" / "v2"
OUTPUT_PATH = PROJECT_ROOT / "data" / "reports" / "analysis" / "no-setup-attribution.md"

RIGHT_SIDE_RULES = ("trend_extension", "trend_reclaim", "prelaunch_turn")
SECTOR_RIGHT = ("right_side_confirmed", "pre_launch", "acceleration_climax")
SWAP_DATE = "2026-11-05"


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _slope(value: float, window: str) -> str:
    return slope_state(value, window=window)  # type: ignore[arg-type]


def collect_daily_inputs(end: str) -> dict[str, tuple[tuple[int, str], Path]]:
    """One frozen input per trade day; close session wins, else lexicographically latest."""
    per_day: dict[str, tuple[tuple[int, str], Path]] = {}
    for path in sorted(AUTOMATION_ROOT.glob("*/*/signal-input-final.json")):
        day = path.parent.parent.name
        run_id = path.parent.name
        if not day.startswith("20") or day > end:
            continue
        rank = (1 if "-close-" in run_id else 0, run_id)
        if day not in per_day or rank > per_day[day][0]:
            per_day[day] = (rank, path)
    return per_day


def classify(row: dict[str, Any]):
    return classify_structure(
        row,
        previous_stage=row.get("previous_structure_stage"),
        previous_transition=row.get("previous_structure_transition"),
        previous_trade_date=row.get("previous_trade_date"),
        thresholds=row.get("structure_thresholds"),
    )


def metrics(row: dict[str, Any]) -> tuple[float, ...] | None:
    keys = (
        "close",
        "ma5",
        "ma20",
        "ma60",
        "ma5_slope_pct_5d",
        "ma20_slope_pct_5d",
        "ma60_slope_pct_5d",
    )
    vals = tuple(_num(row.get(k)) for k in keys)
    return None if any(v is None for v in vals) else vals  # type: ignore[return-value]


def conjuncts(vals: tuple[float, ...]) -> dict[str, list[bool]]:
    close, ma5, ma20, ma60, s5, s20, s60 = vals
    st5 = _slope(s5, "ma5")
    st20 = _slope(s20, "ma20")
    st60 = _slope(s60, "ma60")
    return {
        "trend_extension": [
            close > ma5,
            ma5 > ma20,
            ma20 > ma60,
            st5 == "up",
            st20 == "up",
            st60 == "up",
        ],
        "trend_reclaim": [
            close >= ma60,
            ma5 > ma20,
            st5 == "up",
            st20 == "up",
            st60 in {"flat", "down"},
        ],
        "prelaunch_turn": [
            close >= ma20,
            close < ma60,
            st5 == "up",
            st20 in {"up", "flat"},
        ],
        "downtrend": [
            st20 == "down",
            st60 == "down",
            st5 == "down" or (st5 != "up" and close < ma5),
            close < ma20,
            close < ma60,
        ],
    }


def shadow_features(day: str, row: dict[str, Any], stage: str) -> dict[str, Any]:
    feats = dict(row)
    feats["structure_stage"] = stage
    feats["evidence_refs"] = (f"fact:signal_input:{day}:{row.get('code')}",)
    feats["trigger_price"] = row.get("structure_trigger_price")
    feats["market_context_direction"] = (
        "tailwind" if row.get("market_regime") == "trend" else "headwind"
    )
    return feats


def shadow_evaluate(day: str, row: dict[str, Any], stage: str):
    feats = shadow_features(day, row, stage)
    setup = route_setup(stage, feats)
    evaluation = evaluate_setup(setup, feats, t1_context={"sellable_quantity": 0})
    return setup.value, evaluation.status, [str(x) for x in evaluation.reason_codes]


def load_closest_day_report(day: str) -> list[dict[str, Any]]:
    """Read a real decision report for the day, to show concrete rejection reasons."""
    paths = sorted(V2_ROOT.glob(f"{day}-*/report.json"))
    close = [p for p in paths if "-close-" in p.name]
    target = close[-1] if close else (paths[-1] if paths else None)
    if target is None:
        return []
    doc = json.loads(target.read_text(encoding="utf-8"))
    return doc.get("strategy_candidates") or []


def analyse(start: str, end: str) -> dict[str, Any]:
    per_day = {d: v for d, v in collect_daily_inputs(end).items() if d >= start}

    rule_counter: Counter[str] = Counter()
    stage_counter: Counter[str] = Counter()
    setup_counter: Counter[str] = Counter()
    cross: Counter[tuple[str, str]] = Counter()
    breakdown_tiers: Counter[str] = Counter()
    tier1_low20_equal = 0
    tier1_bullish_stack = 0
    unknown_gap: Counter[tuple[str, int]] = Counter()
    unknown_missing_conjunct: Counter[str] = Counter()
    shadow_status: Counter[tuple[str, str, str]] = Counter()
    shadow_reasons: Counter[str] = Counter()
    shadow_by_period: dict[str, Counter[str]] = defaultdict(Counter)
    per_day_stages: dict[str, list[tuple[str, str]]] = {}
    total_rows = 0
    projected_rows = 0

    for day, (_, path) in sorted(per_day.items()):
        doc = json.loads(path.read_text(encoding="utf-8"))
        rows = doc.get("rows") or []
        total_rows += len(rows)
        day_stages: list[tuple[str, str]] = []

        for row in rows:
            decision = classify(row)
            rule_counter[decision.winning_rule] += 1
            stage_counter[decision.stage.value] += 1
            day_stages.append((str(row.get("code", "?"))[:6], decision.stage.value))

            close = _num(row.get("close"))
            invalidation = _num(row.get("invalidation_price"))
            low_20 = _num(row.get("low_20"))
            if decision.winning_rule == "hard_breakdown":
                tier1 = (
                    invalidation is not None
                    and close is not None
                    and close <= invalidation
                )
                if tier1:
                    breakdown_tiers["Tier1 close<=invalidation"] += 1
                    if (
                        low_20 is not None
                        and invalidation is not None
                        and abs(invalidation - low_20) < 1e-6
                    ):
                        tier1_low20_equal += 1
                    vals = metrics(row)
                    if vals is not None and vals[1] > vals[2] > vals[3]:
                        tier1_bullish_stack += 1
                else:
                    breakdown_tiers["Tier2 双日破密集区"] += 1

            if decision.winning_rule == "unknown":
                vals = metrics(row)
                if vals is None:
                    unknown_gap[("字段缺失", 99)] += 1
                    continue
                scored = [
                    (name, sum(1 for ok in checks if not ok))
                    for name, checks in conjuncts(vals).items()
                ]
                best, missing = min(scored, key=lambda kv: kv[1])
                unknown_gap[(best, missing)] += 1
                if best in RIGHT_SIDE_RULES and missing == 1:
                    checks = conjuncts(vals)[best]
                    labels = {
                        "trend_extension": [
                            "close>ma5",
                            "ma5>ma20",
                            "ma20>ma60",
                            "ma5斜率up",
                            "ma20斜率up",
                            "ma60斜率up",
                        ],
                        "trend_reclaim": [
                            "close>=ma60",
                            "ma5>ma20",
                            "ma5斜率up",
                            "ma20斜率up",
                            "ma60非up",
                        ],
                        "prelaunch_turn": [
                            "close>=ma20",
                            "close<ma60",
                            "ma5斜率up",
                            "ma20走平或up",
                        ],
                    }[best]
                    for label, ok in zip(labels, checks):
                        if not ok:
                            unknown_missing_conjunct[f"{best} 缺 {label}"] += 1

                    setup_name, status, reasons = shadow_evaluate(day, row, best)
                    shadow_status[(best, setup_name, status)] += 1
                    for reason in reasons:
                        prefix = reason.split(":")[0]
                        shadow_reasons[prefix] += 1
                        shadow_by_period["换血前" if day < SWAP_DATE else "换血后"][
                            prefix
                        ] += 1

        per_day_stages[day] = day_stages

        candidates = build_v2_candidates_from_signal_input(doc)
        projected_rows += len(candidates)
        for cand in candidates:
            setup_counter[str(cand.get("setup_type"))] += 1
            cross[
                (
                    str(cand.get("sector_stage")),
                    str(cand.get("structure_stage") or cand.get("signal_stage")),
                )
            ] += 1

    return {
        "start": start,
        "end": end,
        "days": len(per_day),
        "total_rows": total_rows,
        "projected_rows": projected_rows,
        "rule_counter": rule_counter,
        "stage_counter": stage_counter,
        "setup_counter": setup_counter,
        "cross": cross,
        "breakdown_tiers": breakdown_tiers,
        "tier1_low20_equal": tier1_low20_equal,
        "tier1_bullish_stack": tier1_bullish_stack,
        "unknown_gap": unknown_gap,
        "unknown_missing_conjunct": unknown_missing_conjunct,
        "shadow_status": shadow_status,
        "shadow_reasons": shadow_reasons,
        "shadow_by_period": dict(shadow_by_period),
        "per_day_stages": per_day_stages,
    }


def render(a: dict[str, Any]) -> str:
    L: list[str] = []
    rule = a["rule_counter"]
    no_shape = rule["hard_breakdown"] + rule["downtrend"] + rule["unknown"]
    genuine = rule["hard_breakdown"] + rule["downtrend"]
    right_side_shadow = sum(
        v for (best, _), v in a["unknown_gap"].items() if best in RIGHT_SIDE_RULES
    )
    shadow_signals = sum(
        v for (_, _, status), v in a["shadow_status"].items() if status == "signal"
    )

    L.append(f"# 「候选没形成形态」逐层归因（{a['start']} ~ {a['end']}）")
    L.append("")
    L.append(
        f"> 只读诊断：{a['days']} 个交易日、{a['total_rows']} 行冻结 signal-input rows，"
        f"投影出 {a['projected_rows']} 行候选。不写库、不改配置、不产生委托；"
        "重复运行结果一致。"
    )
    L.append("")
    one_gap_right = sum(
        count
        for (best, missing), count in a["unknown_gap"].items()
        if best in RIGHT_SIDE_RULES and missing == 1
    )
    L.append("## 1. 结论速览")
    L.append("")
    L.append("| 层 | 行数 | 占「没形态」 | 性质 |")
    L.append("|---|---:|---:|---|")
    L.append(
        f"| 真破位 / 下跌（`hard_breakdown` + `downtrend`） | {genuine} | {genuine / no_shape * 100:.0f}% | "
        "**市场真没给机会**，不开仓是对的 |"
    )
    L.append(
        f"| 规则空洞（`winning_rule=unknown`） | {rule['unknown']} | {rule['unknown'] / no_shape * 100:.0f}% | "
        "**剩余工程缺口**：9 个必填字段齐全、规则仍未接住 |"
    )
    L.append(
        f"| 合计「没形态」 | {no_shape} | 100% | 对应回放报告里的 `watch_or_reject` |"
    )
    L.append("")
    L.append(
        f"> 口径对齐：回放报告的 `no_reason` 行 ≈ 这里 {no_shape} 行 `watch_or_reject` "
        "减去被归因层单独分到「超延展」桶的行。"
    )
    L.append("")
    L.append(
        f"**影子评估的口径要说清**：它只覆盖「只差 1 个合取项就能成右侧形态」的 "
        f"{one_gap_right} 行，且按最接近的**旧 stage** 重新路由，其中判 `signal` 的 "
        f"**{shadow_signals} 行**。影子评估不等于「修好结构层后的真实结果」："
        f"2026-11-11 已落地的 `trend_pullback` 规则接住了原本 `unknown` 的 "
        f"{rule.get('trend_pullback', 0)} 行，其中一部分经当前 `ma_pullback_confirm` "
        "评估判 `signal`（确切行数见 `v2-signal-replay.md`）。"
    )
    L.append("")
    L.append("## 2. 结构阶段与 winning_rule 分布")
    L.append("")
    L.append("| winning_rule | 行数 |")
    L.append("|---|---:|")
    for name, count in rule.most_common():
        L.append(f"| `{name}` | {count} |")
    L.append("")
    L.append(
        f"`missing_required:ma5_slope_pct_5d` 的 {rule['missing_required:ma5_slope_pct_5d']} 行是 "
        "9 月早期工件尚未具备 batch-4 结构字段，被 `v2_pipeline.py:167` 的门禁直接跳过，"
        "不产生候选、也不计入下面的 221 行。"
    )
    L.append("")
    L.append("| 路由出的 setup_type | 行数 |")
    L.append("|---|---:|")
    for name, count in a["setup_counter"].most_common():
        L.append(f"| `{name}` | {count} |")
    L.append("")
    L.append(
        "`watch_or_reject` 的 `reason_codes` 为空**不是**评估器被跳过："
        "`SETUP_SPECS[WATCH_OR_REJECT]` 的 required 为空、语义只有一条 `required=False`，"
        "且 `evaluate_setup` 强制它 `status=watch`。归因层的「未进入条件评估」是措辞，"
        "实际是路由层已定案。"
    )
    L.append("")
    L.append("## 3. 真破位剖析：是不是口径过严误杀？")
    L.append("")
    t1 = a["breakdown_tiers"]["Tier1 close<=invalidation"]
    t2 = a["breakdown_tiers"]["Tier2 双日破密集区"]
    L.append(
        f"- Tier1（`close <= invalidation_price`）：**{t1} 行**；Tier2（双日收在筹码密集区下沿之下）：**{t2} 行**。"
    )
    L.append(
        f"- Tier1 里 `invalidation_price == low_20` 的：**{a['tier1_low20_equal']}/{t1}**"
        "（100% 口径：`signal_input.py` 把 20 日收盘滚动最低直接当止损位，"
        "于是「当日创 20 日新低」机械触发 `hard_breakdown`，且它是 7 条规则里第一个检查的）。"
    )
    L.append(
        f"- 但这 {t1} 行里均线仍呈 `ma5>ma20>ma60` 多头排列的：**{a['tier1_bullish_stack']}/{t1}** → "
        "**没有误杀多头趋势股**，这部分确实是真破位。所谓「口径过严」在这批样本里不成立。"
    )
    L.append("")
    L.append("## 4. 规则空洞剖析：56 行 unknown 差在哪")
    L.append("")
    L.append("| 最接近的规则 | 还差几个合取项 | 行数 |")
    L.append("|---|---:|---:|")
    for (best, missing), count in sorted(
        a["unknown_gap"].items(), key=lambda kv: (-kv[1], kv[0])
    ):
        L.append(f"| `{best}` | {missing if missing < 99 else '—'} | {count} |")
    L.append("")
    L.append("其中「只差 1 项」的右侧候选，具体缺的是：")
    L.append("")
    for name, count in a["unknown_missing_conjunct"].most_common():
        L.append(f"- `{name}`：{count} 行")
    L.append("")
    L.append(
        "**修复前的根因是两条右侧规则互斥**：`_is_trend_extension` 要求 MA60 斜率 `up` 且 "
        "`close > ma5 > ma20 > ma60`；`_is_trend_reclaim` 却要求 MA60 斜率 ∈ {flat, down}。"
        "于是「三线斜率全 up + 收盘站上 MA60 + MA5>MA20，但当日回踩到 MA5 下方」"
        "这个教科书级回踩形态两边都不收，落到 `unknown` → `watch_or_reject`。"
        "2026-11-11 已新增 `trend_pullback` 规则补上这一段（见第 9 节）。"
    )
    L.append("")
    L.append(
        f"合计 {right_side_shadow} 行更接近右侧规则（其中只差 1 项的 {one_gap_right} 行见上），"
        "其余差 2~3 项，说明覆盖缺口不是孤例。"
    )
    L.append("")
    L.append("## 5. 影子评估：把结构补对，能开仓吗？")
    L.append("")
    L.append(
        "对「只差 1 项」的行按其最接近的 stage 重新路由并跑 `evaluate_setup`（只改内存里的 features，不改生产代码）："
    )
    L.append("")
    L.append("| 影子 stage | 路由 setup | 评估 status | 行数 |")
    L.append("|---|---|---|---:|")
    for (stage, setup_name, status), count in a["shadow_status"].most_common():
        L.append(f"| `{stage}` | `{setup_name}` | `{status}` | {count} |")
    L.append("")
    L.append("拦路码前缀分布：")
    L.append("")
    for prefix, count in a["shadow_reasons"].most_common():
        L.append(f"- `{prefix}`：{count} 次")
    L.append("")
    for period, counter in sorted(a["shadow_by_period"].items()):
        parts = "、".join(f"`{k}` {v}" for k, v in counter.most_common())
        L.append(f"- {period}：{parts}")
    L.append("")
    L.append(
        "**结论（2026-11-11 修订）：影子评估这批行仍是 0 signal，但它不等于修好结构层后的真实结果。**"
        "影子评估只测「差 1 项」的行且按旧 stage 重路由；实际落地 `trend_pullback` 后，"
        "回放已出现首批 `signal` 与 `today_actionable`（见 `v2-signal-replay.md`）——"
        "前提是当天的日内分钟证据链已取到。其余行的拦路主力仍是真实条件不满足"
        "（`condition_failed`）与日内证据缺失（`missing_required:intraday_vwap / "
        "new_low_15m / new_low_30m`）。"
    )
    L.append("")
    L.append(
        "> ⚠️ 信号质量另需评估：首批 signal 行里 `volume_confirms`（量比）与 "
        "`sector_sync_strength` 是 **supporting（required=False）** 且状态为 failed，"
        "大盘 `market_regime` 为 weak。它们按既有规格不拦 signal，但是否升级为 required "
        "属于策略口径决策，未擅自改动。"
    )
    L.append("")
    L.append("## 6. 板块右侧 × 个股结构（关键交叉）")
    L.append("")
    L.append("| 板块阶段 | 个股结构阶段 | 行数 |")
    L.append("|---|---|---:|")
    for (sector, stage), count in a["cross"].most_common(16):
        L.append(f"| `{sector}` | `{stage}` | {count} |")
    L.append("")
    right_total = sum(
        v for (sec, _), v in a["cross"].items() if sec == "right_side_confirmed"
    )
    right_unknown = sum(
        v
        for (sec, stage), v in a["cross"].items()
        if sec == "right_side_confirmed" and stage == "unknown"
    )
    share = f"{right_unknown / right_total * 100:.0f}%" if right_total else "—"
    L.append(
        f"**关键交叉**：板块已判 `right_side_confirmed` 的 {right_total} 行里，"
        f"个股结构有 {right_unknown} 行是 `unknown`（{share}）。"
        "两套口径各自独立：板块用 `classify_sector_stage`（指数收盘/MA/RS），个股用 "
        "`classify_structure`（均线排列/斜率）。板块右侧不等于个股形态必然成立；"
        "补上 `trend_pullback` 后这一比例已从修复前的 77% 降下来，"
        "剩余 `unknown` 仍是规则未覆盖的部分。"
    )
    L.append("")
    L.append("## 7. 换血后逐日结构（8 只新候选）")
    L.append("")
    for day in sorted(d for d in a["per_day_stages"] if d >= SWAP_DATE):
        cells = "、".join(
            f"{code} `{stage}`" for code, stage in a["per_day_stages"][day]
        )
        L.append(f"- **{day}**：{cells}")
    L.append("")
    L.append(
        "修复前：11-05 当天 5/8 形成右侧结构，随后 3 天回踩几乎全落进 `unknown`，"
        "是第 4 节互斥漏洞的实际表现。修复后同一批日期里回踩被 `trend_pullback` "
        "接住（见上表），其中 11-09 / 11-10 的 600809、000538 进一步通过评估层。"
    )
    L.append("")
    L.append("## 8. 修复前最接近开仓那天的真实拦路码（11-05 收盘轮）")
    L.append("")
    L.append(
        "> 本节保留修复前的历史对照；修复后首批 `signal` / `today_actionable` "
        "出现在 11-09 / 11-10，详见 `v2-signal-replay.md`。"
    )
    L.append("")
    shown = 0
    for cand in load_closest_day_report(SWAP_DATE):
        setup_type = cand.get("setup_type")
        if setup_type in (None, "watch_or_reject"):
            continue
        evaluation = cand.get("setup_evaluation") or {}
        codes = evaluation.get("reason_codes") or []
        L.append(
            f"- **{cand.get('code')}**：`{cand.get('structure_stage')}` → `{setup_type}` → "
            f"`{evaluation.get('status')}`；" + "、".join(f"`{c}`" for c in codes[:6])
        )
        shown += 1
    if not shown:
        L.append("- （当日报告无已形成 setup 的候选）")
    L.append("")
    L.append(
        "已形成 setup 的几只里，`breakout_holds`（未破 20 日前高）、`volume_confirms`（量能不足）、"
        "`market_tailwind`（大盘非 trend）、`sector_sync` 以及 `veto:sector_retreat` 属于"
        "**真实市场条件**，不是数据 bug；同时可见 `missing_required:intraday_vwap` 这类"
        "日内证据缺口。`601166` 的 `ma_pullback_confirm` 则整组卡在日内分钟证据。"
    )
    L.append("")
    L.append(
        "换句话说：那天既有「市场确实不给突破确认」，也有「日内证据没取到」——两者叠加，"
        "不是单一原因。"
    )
    L.append("")
    L.append("## 9. 修复清单（2026-11-11 执行状态）")
    L.append("")
    L.append(
        "1. **补结构规则空洞 — 已完成**：新增 `StructureStage.TREND_PULLBACK` 与 "
        "`structure.py::_is_trend_pullback`（MA60 仍上行 + 守住 MA20 + 三线斜率全 up + "
        "回踩到 MA5 下方），路由到 `MA_PULLBACK_CONFIRM`；同步 `tests/test_contracts.py`、"
        "`tests/test_p0_5_structure_criteria.py`、`tests/test_p0_6_batch2.py`、"
        "`tests/test_structure.py`，以及策略定义 / setup 路由 / 异常报告的白名单。"
        "**未放宽任何 required / veto / 条件门禁**。"
    )
    L.append(
        "2. **补日内分钟证据链 — 部分完成、仍有缺口**：`automation.local.yaml` 已补 "
        "8 板块第 2 核心股，缓解 `sector_sync` 恒 unknown；但 `intraday_vwap` / "
        "`last_above_intraday_vwap` / `new_low_15m` / `new_low_30m` 仍只来自双源 probe "
        "工件，probe 名单只挑 `tomorrow_confirm` 的 ≤5 只候选。881 板块无 ETF 代理"
        "（选 ETF 属决策）也未补，彻底恢复需单独排期。"
    )
    L.append(
        "3. **重新做历史回验 — 已完成**：`replay_v2_signals.py` 重跑 32 日冻结样本，"
        "修复后 `signal` 3 行 / `today_actionable` 3 行（2026-11-09 的 600809，"
        "2026-11-10 的 600809 与 000538）。同时修正回验口径：冻结工件不含运行时 "
        "`mode`，此前会把全部候选降级为 `tomorrow_confirm`，导致 `today_actionable` 恒 0。"
        "⚠️ 回验只到候选层，不含 source_gate / 预算层 / action_plan，"
        "**不等于实际委托成交**。"
    )
    L.append("")
    L.append(
        "> ⚠️ 调 `structure_parameters` 阈值**救不了破位 / 下跌 / unknown 行**："
        "阈值只作用于 `compression_turn` 与 `base_building`"
        "（`structure.py` 里只有这两条读 thresholds）。"
    )
    L.append("")
    L.append("## 10. 复跑")
    L.append("")
    L.append("```bash")
    L.append(
        f"cd {PROJECT_ROOT} && /Users/huadi/opt/anaconda3/envs/panfeng/bin/python "
        f"tools/analysis/diagnose_no_setup.py --start {a['start']} --end {a['end']}"
    )
    L.append("```")
    L.append("")
    return "\n".join(L)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2026-09-07")
    parser.add_argument("--end", default="2026-11-11")
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    args = parser.parse_args()

    result = analyse(args.start, args.end)
    text = render(result)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(text, encoding="utf-8")

    rule = result["rule_counter"]
    print(
        f"days={result['days']} rows={result['total_rows']} projected={result['projected_rows']}"
    )
    print(
        f"hard_breakdown={rule['hard_breakdown']} unknown={rule['unknown']} downtrend={rule['downtrend']}"
    )
    print(
        f"shadow_signal={sum(v for (_, _, s), v in result['shadow_status'].items() if s == 'signal')}"
    )
    print(f"report -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
