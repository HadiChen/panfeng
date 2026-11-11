#!/usr/bin/env python3
"""Point-in-time replay of the frozen v2 signal inputs.

Read-only: globs the frozen per-day ``signal-input-final.json`` artifacts and
re-projects every day's rows through
``panfeng.automation.v2_pipeline.build_v2_candidates_from_signal_input``.  The
projection is deterministic (no live clock, no probe side-channel), so the
replay answers a single question the daily reports cannot:

    on how many trade dates would the decision chain -- as it stands today,
    including the 2026-11-05 chase-probe ruling and the 2026-11-11 reachability
    fix -- have had an actionable candidate at all?

Three reasons buckets are reported per non-signal row:
  * ``extension_only``  - blocked solely by over-extension; the 11-05 ruling
    turns these into chase-probe starters, i.e. the small-size试错 lane;
  * ``evidence_gap``    - every failing reason is an unknown/missing evidence
    code, so a complete intraday/sector evidence chain could flip the row;
  * ``market_veto``     - at least one veto/condition_failed/structure reason:
    the market itself said no.

This script never writes to DuckDB, never mutates configs, and never creates
orders.  Output: data/reports/analysis/v2-signal-replay.md.

Usage:
    python tools/analysis/replay_v2_signals.py [--start 2026-09-07] [--end 2026-11-11]
"""

from __future__ import annotations

import argparse
import glob
import json
import sys
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from panfeng.automation.v2_pipeline import build_v2_candidates_from_signal_input

PROJECT_ROOT = Path(__file__).resolve().parents[2]
AUTOMATION_ROOT = PROJECT_ROOT / "data" / "reports" / "automation"
DEFAULT_OUT = PROJECT_ROOT / "data" / "reports" / "analysis" / "v2-signal-replay.md"

_EXTENSION_REASONS = frozenset({"no_chase", "price_extended_no_chase"})
_EVIDENCE_PREFIXES = frozenset(
    {"condition_unknown", "missing_required", "condition_missing"}
)


def collect_daily_inputs() -> dict[str, Path]:
    """One frozen signal-input per trade date (close session preferred)."""
    per_day: dict[str, tuple[tuple[int, str], Path]] = {}
    pattern = str(AUTOMATION_ROOT / "*" / "*" / "signal-input-final.json")
    for raw in glob.glob(pattern):
        run_dir = Path(raw).parent
        rid = run_dir.name
        day = rid[:10]
        if len(day) != 10 or not day.startswith("20"):
            continue
        rank = (1 if "-close-" in rid else 0, rid)
        if day not in per_day or rank > per_day[day][0]:
            per_day[day] = (rank, Path(raw))
    return {day: path for day, (_, path) in sorted(per_day.items())}


def mode_from_run_id(run_id: str) -> str | None:
    """从冻结轮次的 run_id 还原运行时 mode（冻结工件本身不存这个键）。

    真实 ``v2_decision`` 在 ``_payload`` 里带 mode，但
    ``signal-input-final.json`` 没有。不还原的话 ``_candidate_time_validity``
    会把所有候选降级为 ``tomorrow_confirm``，``today_actionable`` 恒 0 ——
    那是回放口径的假象，不是决策层拦路。无法识别时返回 None，保持原样。
    """
    for marker, mode in (
        ("-close-", "close"),
        ("-intraday-", "intraday"),
        ("-preopen-", "preopen"),
    ):
        if marker in run_id:
            return mode
    return None


def reason_bucket(codes: list[str]) -> str:
    """Classify why a non-signal row was blocked (priority: market > evidence)."""
    if not codes:
        return "no_reason"
    if all(code in _EXTENSION_REASONS for code in codes):
        return "extension_only"
    heads = {code.split(":", 1)[0] for code in codes}
    if heads <= _EVIDENCE_PREFIXES:
        return "evidence_gap"
    if _EVIDENCE_PREFIXES & heads:
        return "mixed_evidence_and_market"
    return "market_veto"


def replay_day(path: Path) -> dict[str, Any]:
    """Project one frozen payload; returns per-day stats (fail-closed on read)."""
    with open(path, encoding="utf-8") as fh:
        payload = json.load(fh)
    rows = payload.get("rows") or []
    # 只注入内存副本，绝不写回冻结工件。
    mode = mode_from_run_id(path.parent.name)
    projected = dict(payload)
    if mode is not None:
        projected["mode"] = mode
    try:
        candidates = build_v2_candidates_from_signal_input(projected)
    except Exception as exc:  # noqa: BLE001 - keep the replay alive, count it
        return {"error": f"{type(exc).__name__}: {exc}", "rows": len(rows)}

    stats: dict[str, Any] = {
        "rows": len(rows),
        "projected": len(candidates),
        "signal": 0,
        "today_actionable": 0,
        "chase_probe": 0,
        "classification": Counter(),
        "buckets": Counter(),
        "signal_rows": [],
        "errors": [],
        "mode_unresolved": 0 if mode is not None else 1,
    }
    for cand in candidates:
        status = cand.get("setup_status")
        klass = str(cand.get("classification"))
        stats["classification"][klass] += 1
        if cand.get("candidate_classification") == "today_actionable":
            stats["today_actionable"] += 1
        if cand.get("chase_probe") is True:
            stats["chase_probe"] += 1
        if status == "signal":
            stats["signal"] += 1
            stats["signal_rows"].append(str(cand.get("code")))
            continue
        evaluation = cand.get("setup_evaluation")
        raw_codes = (
            list(evaluation.get("reason_codes") or [])
            if isinstance(evaluation, Mapping)
            else []
        )
        codes = [str(x) for x in raw_codes]
        stats["buckets"][reason_bucket(codes)] += 1
    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default=None, help="first trade date YYYY-MM-DD")
    parser.add_argument("--end", default=None, help="last trade date YYYY-MM-DD")
    parser.add_argument("--output", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)

    inputs = collect_daily_inputs()
    if args.start:
        inputs = {d: p for d, p in inputs.items() if d >= args.start}
    if args.end:
        inputs = {d: p for d, p in inputs.items() if d <= args.end}
    if not inputs:
        raise SystemExit("no frozen signal-input artifacts matched the window")

    total: Counter[str] = Counter()
    class_total: Counter[str] = Counter()
    bucket_total: Counter[str] = Counter()
    per_day_lines: list[str] = []
    actionable_days: list[str] = []
    probe_days: list[str] = []
    errors: list[str] = []

    for day, path in inputs.items():
        stats = replay_day(path)
        if "error" in stats:
            errors.append(f"{day}: {stats['error']}")
            continue
        total["rows"] += stats["rows"]
        total["projected"] += stats["projected"]
        total["signal"] += stats["signal"]
        total["today_actionable"] += stats["today_actionable"]
        total["chase_probe"] += stats["chase_probe"]
        total["mode_unresolved"] += stats["mode_unresolved"]
        total["classification"] += sum(stats["classification"].values())
        class_total.update(stats["classification"])
        total["buckets"] += sum(stats["buckets"].values())
        bucket_total.update(stats["buckets"])
        if stats["signal"]:
            actionable_days.append(f"{day} ({', '.join(stats['signal_rows'])})")
        if stats["chase_probe"]:
            probe_days.append(f"{day} ({stats['chase_probe']} 行)")
        per_day_lines.append(
            f"| {day} | {stats['rows']} | {stats['signal']} | "
            f"{stats['today_actionable']} | {stats['chase_probe']} | "
            f"{dict(stats['buckets']) or '—'} |"
        )

    lines: list[str] = []
    lines.append("# v2 信号冻结回放（point-in-time，只读）")
    lines.append("")
    lines.append(
        f"- 覆盖 {len(inputs)} 个交易日（{min(inputs)} ~ {max(inputs)}），"
        "每天取 1 轮（close 会话优先）；投影用**当前代码**（含 11-05 chase probe"
        " 口径与 11-11 可达性修复）重放当时冻结的输入。"
    )
    lines.append(
        f"- 逐行投影 {total['projected']} / {total['rows']} 行"
        "（缺 `ma5_slope_pct_5d` / `ma_convergence_score` 的行会被跳过）。"
    )
    lines.append(
        "- 2026-11-11 口径修正：运行时 `mode` 由 run_id 还原后注入**内存副本**"
        "（冻结工件不含该键），否则时点有效性会把全部候选降级为 "
        "`tomorrow_confirm`、`today_actionable` 恒 0。无法推断的轮次 "
        f"{total['mode_unresolved']} 天，保持冻结原样。"
    )
    lines.append(
        "- 边界：本回放不含 source_gate / 预算层 / action_plan，"
        "所以 `today_actionable` 是**候选层口径**，不等于实际委托成交。"
    )
    lines.append(
        f"- **评估层判 `signal`（理想可开仓）共 {total['signal']} 行、"
        f"{len(actionable_days)} 个交易日**；`today_actionable` "
        f"{total['today_actionable']} 行；chase probe 标记 {total['chase_probe']} 行、"
        f"{len(probe_days)} 个交易日。"
    )
    lines.append("")
    if actionable_days:
        lines.append("**有可开仓信号的交易日**：")
        lines.extend(f"- {item}" for item in actionable_days)
    else:
        lines.append(
            "**没有任何一天出现 `signal`** —— 即使把今天为止的全部口径与修复"
            "带回当时，这批冻结输入里也不存在一个评估层全过的行。"
        )
    lines.append("")
    if probe_days:
        lines.append("**chase probe 试错仓触发日**：" + "、".join(probe_days))
        lines.append("")
    lines.append("## 非信号行的拦路归因（行次）")
    lines.append("")
    lines.append("| 归因 | 行次 | 含义 |")
    lines.append("|---|---|---|")
    bucket_help = {
        "extension_only": "仅超延展（11-05 口径可转小仓试错）",
        "evidence_gap": "全部是证据缺失/未知（补证据链可能翻盘）",
        "mixed_evidence_and_market": "证据缺口与市场否决混合",
        "market_veto": "市场/结构否决（veto、条件未通过等）",
        "no_reason": "形态未形成（setup=watch_or_reject，未进入条件评估）",
    }
    for bucket, count in bucket_total.most_common():
        lines.append(f"| {bucket} | {count} | {bucket_help.get(bucket, '')} |")
    lines.append("")
    lines.append("## 每日明细")
    lines.append("")
    lines.append(
        "| 日期 | 输入行 | signal | today_actionable | chase_probe | 拦路归因 |"
    )
    lines.append("|---|---|---|---|---|---|")
    lines.extend(per_day_lines)
    if errors:
        lines.append("")
        lines.append("## 投影失败（原样保留，不吞错）")
        lines.extend(f"- {item}" for item in errors)

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"WROTE: {out}")
    print(
        f"days={len(inputs)} rows={total['rows']} signal={total['signal']} "
        f"today_actionable={total['today_actionable']} "
        f"chase_probe={total['chase_probe']} errors={len(errors)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
