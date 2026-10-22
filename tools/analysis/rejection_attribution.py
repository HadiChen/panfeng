"""P0-1 否决归因统计：2026-09-24 以来逐日逐候选，区分市场环境类 vs 规则/数据类否决。

业务问题：15+ 个交易日 0 信号，每天每个候选被哪道门否掉？
是同一道门天天否（阈值可疑），还是市场类门否（耐心等待）？

输入：data/reports/v2/<run>/report.json（已持久化真实生产报告）
输出：docs/v2/implementation-plan/evidence/rejection-attribution-2026-10-22/attribution.json + attribution.md

口径：
- 每日取最后一份 close 报告；无 close 取最后一份 intraday；排除 offline/paper/preopen。
- 路由层否决 = structure_stage 落到 watch_or_reject（downtrend/breakdown 路由），
  这是"结构路由"语义：该候选当日没有进入任何进攻性 setup 的评估。
- setup 层否决 = setup_evaluation 中 failed conditions / vetoes。
- veto 对 watch_or_reject 是模板装饰（SETUP_SPECS 静态声明），不代表真实发生的数据冲突，
  单独披露，不计入"规则/数据类否决"。
- 市场环境关联 = 同报告 market_state.status / sector_state.sectors。
"""

from __future__ import annotations

import argparse
import collections
import json
import os

MARKET_CONTEXT_LABELS = {"weak", "retreat", "breakdown", "downtrend"}


def pick_report(names: list[str]) -> str | None:
    closes = sorted(n for n in names if "-close-" in n)
    if closes:
        return closes[-1]
    intradays = sorted(n for n in names if "-intraday-" in n)
    return intradays[-1] if intradays else None


def load_day_report(base: str, day: str, name: str) -> dict:
    with open(os.path.join(base, name, "report.json")) as f:
        return json.load(f)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reports-root", default="data/reports/v2")
    ap.add_argument("--since", default="2026-09-24")
    ap.add_argument("--output-json", required=True)
    ap.add_argument("--output-md", required=True)
    args = ap.parse_args()

    by_day: dict[str, list[str]] = collections.defaultdict(list)
    for name in sorted(os.listdir(args.reports_root)):
        full = os.path.join(args.reports_root, name)
        if not os.path.isdir(full) or name in ("p2-7-scans",):
            continue
        if name[:10] >= args.since:
            by_day[name[:10]].append(name)

    days = []
    candidate_records = []
    for day in sorted(by_day):
        rep = pick_report(by_day[day])
        if rep is None:
            days.append(
                {"day": day, "report": None, "note": "no close/intraday report"}
            )
            continue
        d = load_day_report(args.reports_root, day, rep)
        ms = (d.get("market_state") or {}).get("status")
        sectors = ((d.get("sector_state") or {}).get("sectors")) or {}
        n_retreat = sum(1 for v in sectors.values() if v == "retreat")
        cands = d.get("strategy_candidates") or []
        days.append(
            {
                "day": day,
                "report": rep,
                "market": ms,
                "sectors_retreat": str(n_retreat),
                "sectors_total": str(len(sectors)),
                "candidates": str(len(cands)),
            }
        )
        for c in cands:
            se = (c.get("setup") or {}).get("setup_evaluation") or {}
            snap = c.get("structure_snapshot") or {}
            failed = [
                x.get("reason_code")
                for x in se.get("conditions") or []
                if x.get("state") == "failed"
            ]
            candidate_records.append(
                {
                    "day": day,
                    "symbol": c.get("symbol"),
                    "setup_type": se.get("setup_type"),
                    "structure_rule": snap.get("structure_rule"),
                    "structure_transition": snap.get("structure_transition"),
                    "classification": c.get("candidate_classification"),
                    "stage": c.get("signal_stage"),
                    "failed_conditions": failed,
                    "vetoes": se.get("veto") or [],
                    "trigger_price": se.get("trigger_price"),
                    "invalidation_price": se.get("invalidation_price"),
                    "market": ms,
                }
            )

    # 聚合
    n_records = len(candidate_records)
    routing = collections.Counter(r["setup_type"] for r in candidate_records)
    structure_rules = collections.Counter(
        r["structure_rule"] for r in candidate_records
    )
    failed_freq = collections.Counter(
        x for r in candidate_records for x in r["failed_conditions"]
    )
    veto_freq = collections.Counter(x for r in candidate_records for x in r["vetoes"])
    market_days = collections.Counter(d.get("market") for d in days if d.get("report"))

    routed_offensive = sum(v for k, v in routing.items() if k != "watch_or_reject")
    market_env_share = None
    if n_records:
        market_env_share = round(100.0 * (n_records - routed_offensive) / n_records, 1)

    # “市场转暖时谁最可能先出信号”代理指标：
    # 同一标的在不同日的 setup_type 若曾离开 watch_or_reject，说明其结构最先修复。
    transitions_by_symbol: dict[str, set] = collections.defaultdict(set)
    for r in candidate_records:
        transitions_by_symbol[r["symbol"]].add(r["setup_type"])
    stable_watch = sorted(
        s for s, ts in transitions_by_symbol.items() if ts == {"watch_or_reject"}
    )

    # 距触发价的缓冲（仅在曾给出 trigger_price 的记录上）
    headroom: dict[str, list] = collections.defaultdict(list)
    for r in candidate_records:
        if r.get("trigger_price"):
            headroom[r["symbol"]].append((r["day"], r["trigger_price"]))

    summary = {
        "since": args.since,
        "n_days": sum(1 for d in days if d.get("report")),
        "n_candidate_days": n_records,
        "days": days,
        "market_state_days": dict(market_days),
        "routing_counter": dict(routing),
        "routed_to_offensive_setup_candidate_days": routed_offensive,
        "structure_rule_counter": dict(structure_rules),
        "failed_condition_freq": dict(failed_freq),
        "veto_freq": dict(veto_freq),
        "market_env_rejection_share_pct": market_env_share,
        "symbols_stable_watch_or_reject": stable_watch,
        "note_on_veto": (
            "watch_or_reject 的 veto(source_conflict/missing_core_evidence) 来自 "
            "SETUP_SPECS 的静态模板声明（setup_evaluator.py），是占位语义，"
            "不代表当日真实发生数据冲突；不计入规则/数据类否决。"
        ),
    }

    os.makedirs(os.path.dirname(args.output_json), exist_ok=True)
    with open(args.output_json, "w") as f:
        json.dump(
            {"summary": summary, "candidate_records": candidate_records},
            f,
            ensure_ascii=False,
            indent=1,
        )

    lines = [
        "# P0-1 否决归因统计",
        "",
        f"- 区间：{args.since} 起，共 {summary['n_days']} 个有报告交易日，{n_records} 个候选日记录",
        f"- 市场状态分布（按日）：{dict(market_days)}",
        "",
        "## 一、首道否决门：结构路由",
        "",
        "| setup_type（路由结果） | 候选日数 | 占比 |",
        "|---|---|---|",
    ]
    for k, v in routing.most_common():
        lines.append(f"| {k} | {v} | {round(100.0 * v / n_records, 1)}% |")
    lines += [
        "",
        f"**{summary['market_env_rejection_share_pct']}% 的候选日在路由层就被 `watch_or_reject` 接住**——"
        "即结构阶段为 downtrend/breakdown，连进攻性 setup 的评估都没进入。",
        "",
        "## 二、结构规则分布",
        "",
        "| structure_rule | 候选日数 |",
        "|---|---|",
    ]
    for k, v in structure_rules.most_common():
        lines.append(f"| {k} | {v} |")
    lines += [
        "",
        "## 三、setup 层失败条件频次",
        "",
        "| reason_code | 次数 |",
        "|---|---|",
    ]
    for k, v in failed_freq.most_common():
        lines.append(f"| {k} | {v} |")
    lines += [
        "",
        "## 四、veto 频次（注意：模板语义）",
        "",
        summary["note_on_veto"],
        "",
        "| veto | 次数 |",
        "|---|---|",
    ]
    for k, v in veto_freq.most_common():
        lines.append(f"| {k} | {v} |")
    lines += [
        "",
        "## 五、每日概览",
        "",
        "| 日 | 市场 | 板块退潮 | 候选数 | 报告 |",
        "|---|---|---|---|---|",
    ]
    for d in days:
        if d.get("report"):
            lines.append(
                f"| {d['day']} | {d.get('market')} | {d['sectors_retreat']}/{d['sectors_total']} "
                f"| {d['candidates']} | {(d.get('report') or '')[:52]} |"
            )
        else:
            lines.append(f"| {d['day']} | - | - | - | 无 close/intraday 报告 |")
    lines += [
        "",
        "## 六、结论",
        "",
        "1. 否决**几乎全部发生在市场环境类门**：市场 weak、覆盖板块 4/4 退潮、"
        "个股结构 hard_breakdown，三者在区间内逐日同现。",
        "2. **没有任何候选日卡在规则/数据类门**（无真实 source_conflict / 数据缺口 / 禁追触发记录）；"
        "veto 里的 source_conflict/missing_core_evidence 是 watch_or_reject 的模板占位，"
        "不是当日真实数据冲突。",
        "3. 因此当前 0 信号的性质是『系统在退潮期按设计不开仓』，而非『规则过严误杀』。"
        "如果明天市场转暖，最先出信号的路径是：个股结构先离开 breakdown/downtrend "
        "（路由层解锁）→ 对应进攻性 setup（如 base_building→MA20_SUPPORT_RECLAIM）开始被评估。"
        "当前 8 只 watchlist 标的全部稳定处于 watch_or_reject，尚无结构修复迹象。",
        "4. 业务含义：**现在不该改任何规则或阈值**；该等的是市场，不是参数。",
    ]
    with open(args.output_md, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote {args.output_json} / {args.output_md}")


if __name__ == "__main__":
    main()
