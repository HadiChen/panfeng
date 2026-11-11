"""Cross-day trading anomaly detection over persisted v2 close reports.

P2-7 TODO 683 行的 8 条规则。纯函数、只读：消费 ``report.json`` 形状的映射序列，
输出结构化异常事件，从不修改输入、从不参与决策链（诊断层，非门禁层）。

词汇表全部来自既有契约，不在本模块发明新语义：

- ``ActionType``（``panfeng/contracts.py``）划分买入类/卖出类；
- ``SIGNAL_CLASSIFICATIONS``（``panfeng/reports/signal_candidate.py``）划分可行动/反事实；
- 结构阶段取值来自真实工件观测（breakdown / downtrend / prelaunch_turn /
  trend_extension / trend_reclaim / unknown）。

fail-closed 口径：字段缺失或 None 视为"该日该键不可评估"，跳过而不猜测；
类型错误一律抛 ``ValueError``。规则 4 需要账本输入（``lots_by_code``），
未提供时该规则整体停用并在结果中如实标注——绝不假设账本为空。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from panfeng.reports.signal_candidate import NON_ACTIONABLE_SIGNAL_CLASSIFICATIONS
from panfeng.contracts import (
    BUY_DIRECTION_ACTIONS,
    ActionType,
    SELL_DIRECTION_ACTIONS,
)

ANOMALY_RULES: frozenset[str] = frozenset(
    {
        "duplicate_round_trip",
        "state_jitter",
        "same_day_conflicting_actions",
        "today_buy_marked_sellable",
        "missing_data_as_signal",
        "correlated_indicator_double_count",
        "condition_overload_no_signal",
        "stale_narrative_vs_price",
    }
)

#: ``ActionType`` 的买卖分组（contracts.ActionType，T 腿按其主腿方向归组）。
BUY_ACTION_TYPES: frozenset[str] = BUY_DIRECTION_ACTIONS
# temporary_exit_watch is an observation posture, presented on the sell
# side here; the direction subsets themselves live in contracts.
SELL_ACTION_TYPES: frozenset[str] = SELL_DIRECTION_ACTIONS | {
    ActionType.TEMPORARY_EXIT_WATCH
}

#: 观测到的结构阶段里的"多头叙事"阶段：价格跌破失效位时这些阶段不应维持。
CONSTRUCTIVE_STAGES: frozenset[str] = frozenset(
    {"prelaunch_turn", "trend_extension", "trend_reclaim", "trend_pullback"}
)

_REASON_PREFIX = "condition_failed:"


def detect_anomalies(
    reports: Sequence[Mapping[str, Any]],
    *,
    lots_by_code: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    stale_narrative_days: int = 2,
    no_signal_min_days: int = 5,
    condition_overload_min_conditions: int = 4,
) -> dict[str, Any]:
    """Scan ordered close reports and return structured anomaly events."""
    days = _validated_reports(reports)
    if stale_narrative_days < 1:
        raise ValueError("stale_narrative_days must be >= 1")
    if no_signal_min_days < 1:
        raise ValueError("no_signal_min_days must be >= 1")
    if condition_overload_min_conditions < 1:
        raise ValueError("condition_overload_min_conditions must be >= 1")
    if lots_by_code is not None:
        _validated_lots(lots_by_code)

    anomalies: list[dict[str, Any]] = []
    anomalies.extend(_rule_duplicate_round_trip(days))
    anomalies.extend(_rule_state_jitter(days))
    anomalies.extend(_rule_same_day_conflicting_actions(days))
    if lots_by_code is not None:
        anomalies.extend(
            _rule_today_buy_marked_sellable(days, lots_by_code=lots_by_code)
        )
    anomalies.extend(_rule_missing_data_as_signal(days))
    anomalies.extend(_rule_correlated_indicator_double_count(days))
    anomalies.extend(
        _rule_condition_overload_no_signal(
            days,
            min_days=no_signal_min_days,
            min_conditions=condition_overload_min_conditions,
        )
    )
    anomalies.extend(
        _rule_stale_narrative_vs_price(days, min_days=stale_narrative_days)
    )

    anomalies.sort(key=lambda row: (row["rule_id"], row["code"], row["trade_date"]))
    return {
        "schema_version": 1,
        "report_type": "anomaly_scan",
        "research_only": True,
        "scan_date": days[-1]["trade_date"],
        "reports_scanned": len(days),
        "rules_enabled": sorted(
            ANOMALY_RULES
            - (set() if lots_by_code is not None else {"today_buy_marked_sellable"})
        ),
        "anomalies": anomalies,
        "summary": {rule: 0 for rule in sorted(ANOMALY_RULES)}
        | _count_by_rule(anomalies),
    }


# ---------------------------------------------------------------------------
# 规则实现
# ---------------------------------------------------------------------------


def _rule_duplicate_round_trip(
    days: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """同一标的 buy -> sell -> buy：至少两次开仓周期。"""
    sequence_by_code = _action_sequence_by_code(days)
    anomalies: list[dict[str, Any]] = []
    for code, sequence in sorted(sequence_by_code.items()):
        seen_sell = False
        involved: list[str] = []
        detected = False
        for trade_date, action_type in sequence:
            involved.append(trade_date)
            if action_type in BUY_ACTION_TYPES:
                if seen_sell:
                    detected = True
            elif action_type in SELL_ACTION_TYPES:
                seen_sell = True
        if detected:
            anomalies.append(
                _event(
                    "duplicate_round_trip",
                    code=code,
                    trade_date=sequence[-1][0],
                    observed_dates=involved,
                    detail={
                        "sequence": [
                            {"trade_date": d, "action_type": a} for d, a in sequence
                        ]
                    },
                )
            )
    return anomalies


def _rule_state_jitter(days: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """同一 (code, strategy_id) 的 structure_stage 在相邻三次观测中 A->B->A。"""
    series_by_key = _stage_series_by_key(days)
    anomalies: list[dict[str, Any]] = []
    for (code, strategy_id), series in sorted(series_by_key.items()):
        for index in range(2, len(series)):
            first, middle, last = series[index - 2 : index + 1]
            if first[1] == last[1] and middle[1] != first[1]:
                anomalies.append(
                    _event(
                        "state_jitter",
                        code=code,
                        strategy_id=strategy_id,
                        trade_date=last[0],
                        observed_dates=[first[0], middle[0], last[0]],
                        detail={
                            "field": "structure_stage",
                            "sequence": [
                                {"trade_date": d, "structure_stage": s}
                                for d, s in series
                            ],
                        },
                    )
                )
                break
    return anomalies


def _rule_same_day_conflicting_actions(
    days: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """同日同标的同时出现买入类与卖出类可执行动作。"""
    anomalies: list[dict[str, Any]] = []
    for day in days:
        grouped: dict[str, set[str]] = {}
        for action in day["position_actions"]:
            if action.get("executable") is not True:
                continue
            action_type = action["action_type"]
            if action_type in BUY_ACTION_TYPES:
                grouped.setdefault(action["code"], set()).add(action_type)
            elif action_type in SELL_ACTION_TYPES:
                grouped.setdefault(action["code"], set()).add(action_type)
        for code, types in sorted(grouped.items()):
            buys = sorted(types & BUY_ACTION_TYPES)
            sells = sorted(types & SELL_ACTION_TYPES)
            if buys and sells:
                anomalies.append(
                    _event(
                        "same_day_conflicting_actions",
                        code=code,
                        trade_date=day["trade_date"],
                        observed_dates=[day["trade_date"]],
                        detail={"buy_types": buys, "sell_types": sells},
                    )
                )
    return anomalies


def _rule_today_buy_marked_sellable(
    days: Sequence[Mapping[str, Any]],
    *,
    lots_by_code: Mapping[str, Sequence[Mapping[str, Any]]],
) -> list[dict[str, Any]]:
    """可卖数量没有账本里的既有（T-1 前）批次支撑。"""
    anomalies: list[dict[str, Any]] = []
    for day in days:
        day_date = _parse_date(day["trade_date"])
        for action in day["position_actions"]:
            if action.get("executable") is not True:
                continue
            if action["action_type"] not in BUY_ACTION_TYPES:
                continue
            sellable = action.get("sellable_quantity")
            if (
                sellable is None
                or not isinstance(sellable, (int, float))
                or isinstance(sellable, bool)
            ):
                continue
            if sellable <= 0:
                continue
            code = action["code"]
            lots = lots_by_code.get(code, ())
            prior = sum(
                _lot_quantity(lot)
                for lot in lots
                if _parse_date(lot["trade_date"]) < day_date
            )
            if prior < sellable:
                anomalies.append(
                    _event(
                        "today_buy_marked_sellable",
                        code=code,
                        trade_date=day["trade_date"],
                        observed_dates=[day["trade_date"]],
                        detail={
                            "action_type": action["action_type"],
                            "sellable_quantity": float(sellable),
                            "prior_lots_quantity": float(prior),
                            "ledger_present": code in lots_by_code,
                        },
                    )
                )
    return anomalies


def _rule_missing_data_as_signal(
    days: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """候选被标为 today_actionable，但其证据存在非 available 状态。"""
    anomalies: list[dict[str, Any]] = []
    for day in days:
        for candidate in day["strategy_candidates"]:
            if candidate.get("classification") != "today_actionable":
                continue
            blocked = [
                item["evidence_id"]
                for item in candidate["evidence"]
                if item.get("status") is not None and item.get("status") != "available"
            ]
            if blocked:
                anomalies.append(
                    _event(
                        "missing_data_as_signal",
                        code=candidate["code"],
                        strategy_id=_optional_strategy_id(candidate),
                        trade_date=day["trade_date"],
                        observed_dates=[day["trade_date"]],
                        detail={"blocked_evidence_ids": sorted(blocked)},
                    )
                )
    return anomalies


def _rule_correlated_indicator_double_count(
    days: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """同一候选内相同 (kind, source) 的证据条目重复计入。

    注意：不同 kind 的证据共享 fact/probe/raw 溯源引用是工件设计使然
    （多族证据锚定同一事实文档），不算重复计入；判据只看证据族本身重复。
    """
    anomalies: list[dict[str, Any]] = []
    for day in days:
        for candidate in day["strategy_candidates"]:
            grouped: dict[tuple[str, str], list[str]] = {}
            for item in candidate["evidence"]:
                kind = item.get("kind")
                source = item.get("source")
                if not isinstance(kind, str) or not kind.strip():
                    continue
                grouped.setdefault(
                    (kind, source if isinstance(source, str) else ""), []
                ).append(item["evidence_id"])
            duplicated = sorted(
                f"{kind}:{source or '-'}"
                for (kind, source), ids in grouped.items()
                if len(ids) > 1
            )
            if duplicated:
                anomalies.append(
                    _event(
                        "correlated_indicator_double_count",
                        code=candidate["code"],
                        strategy_id=_optional_strategy_id(candidate),
                        trade_date=day["trade_date"],
                        observed_dates=[day["trade_date"]],
                        detail={"duplicated_families": duplicated},
                    )
                )
    return anomalies


def _rule_condition_overload_no_signal(
    days: Sequence[Mapping[str, Any]],
    *,
    min_days: int,
    min_conditions: int,
) -> list[dict[str, Any]]:
    """同一策略连续多日全量候选因 condition_failed 落空且失败条件数过多。"""
    streaks: dict[str, list[list[tuple[str, str, int]]]] = {}
    for day in days:
        by_strategy: dict[str, list[Mapping[str, Any]]] = {}
        for candidate in day["strategy_candidates"]:
            strategy_id = candidate.get("strategy_id")
            if not isinstance(strategy_id, str) or not strategy_id.strip():
                continue
            by_strategy.setdefault(strategy_id, []).append(candidate)
        for strategy_id in sorted(by_strategy):
            candidates = by_strategy[strategy_id]
            overloaded = [
                (
                    candidate["code"],
                    day["trade_date"],
                    len(
                        {
                            code
                            for code in candidate["reason_codes"]
                            if code.startswith(_REASON_PREFIX)
                        }
                    ),
                )
                for candidate in candidates
            ]
            day_overloaded = all(
                classification
                for classification in (
                    candidate.get("classification")
                    in NON_ACTIONABLE_SIGNAL_CLASSIFICATIONS
                    for candidate in candidates
                )
            ) and any(count >= min_conditions for _, _, count in overloaded)
            if day_overloaded:
                streaks.setdefault(strategy_id, []).append(overloaded)
            else:
                streaks[strategy_id] = []
    anomalies: list[dict[str, Any]] = []
    for strategy_id, streak in sorted(streaks.items()):
        if len(streak) < min_days:
            continue
        dates = [rows[0][1] for rows in streak]
        anomalies.append(
            _event(
                "condition_overload_no_signal",
                code=streak[0][0][0],
                strategy_id=strategy_id,
                trade_date=dates[-1],
                observed_dates=dates,
                detail={
                    "streak_days": len(streak),
                    "min_conditions": min_conditions,
                },
            )
        )
    return anomalies


def _rule_stale_narrative_vs_price(
    days: Sequence[Mapping[str, Any]],
    *,
    min_days: int,
) -> list[dict[str, Any]]:
    """价格已跌破失效位但 structure_stage 仍维持多头叙事连续多日。"""
    series_by_key = _stage_series_by_key(days, with_prices=True)
    anomalies: list[dict[str, Any]] = []
    for (code, strategy_id), series in sorted(series_by_key.items()):
        streak: list[tuple[str, str, float, float]] = []
        best: list[tuple[str, str, float, float]] = []
        for trade_date, stage, price, invalidation in series:
            broke = (
                price is not None and invalidation is not None and price < invalidation
            )
            if broke and stage in CONSTRUCTIVE_STAGES:
                streak.append((trade_date, stage, price, invalidation))
                if len(streak) > len(best):
                    best = list(streak)
            else:
                streak = []
        if len(best) >= min_days:
            anomalies.append(
                _event(
                    "stale_narrative_vs_price",
                    code=code,
                    strategy_id=strategy_id,
                    trade_date=best[-1][0],
                    observed_dates=[row[0] for row in best],
                    detail={
                        "stages": [row[1] for row in best],
                        "last_price": best[-1][2],
                        "invalidation_price": best[-1][3],
                    },
                )
            )
    return anomalies


# ---------------------------------------------------------------------------
# 输入解析与校验（fail-closed：类型错抛错，字段缺失跳过）
# ---------------------------------------------------------------------------


def _resolve_report_trade_date(raw: Mapping[str, Any], *, index: int) -> str:
    """报告交易日身份：顶层 ``trade_date`` 优先，否则 ``source_dates.signal``。

    真实 v2 收盘工件把日期标在 ``source_dates``（candidate 各自带同一日期），
    两个来源都缺失时拒绝扫描——不猜。
    """
    top_level = raw.get("trade_date")
    if top_level is not None:
        if not isinstance(top_level, str):
            raise ValueError(f"reports[{index}] trade_date must be an ISO date string")
        return top_level
    source_dates = raw.get("source_dates")
    if isinstance(source_dates, Mapping):
        signal_date = source_dates.get("signal")
        if isinstance(signal_date, str) and signal_date.strip():
            return signal_date
    raise ValueError(f"reports[{index}] must carry trade_date or source_dates.signal")


def _validated_reports(reports: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(reports, Sequence) or isinstance(reports, (str, bytes)):
        raise ValueError("reports must be a sequence")
    if len(reports) == 0:
        raise ValueError("reports must not be empty")
    days: list[dict[str, Any]] = []
    previous: date | None = None
    for index, raw in enumerate(reports):
        if not isinstance(raw, Mapping):
            raise ValueError(f"reports[{index}] must be a mapping")
        trade_date = _resolve_report_trade_date(raw, index=index)
        parsed = _parse_date(trade_date)
        if previous is not None and parsed <= previous:
            raise ValueError(
                "reports trade_date must be strictly increasing and unique"
            )
        previous = parsed
        candidates_raw = raw.get("strategy_candidates", [])
        actions_raw = raw.get("position_actions", [])
        if not isinstance(candidates_raw, Sequence) or isinstance(
            candidates_raw, (str, bytes)
        ):
            raise ValueError(f"reports[{index}] strategy_candidates must be a sequence")
        if not isinstance(actions_raw, Sequence) or isinstance(
            actions_raw, (str, bytes)
        ):
            raise ValueError(f"reports[{index}] position_actions must be a sequence")
        candidates = [
            _validated_candidate(item, index=idx)
            for idx, item in enumerate(candidates_raw)
        ]
        actions = [
            normalized
            for idx, item in enumerate(actions_raw)
            if (normalized := _validated_action(item, index=idx)) is not None
        ]
        days.append(
            {
                "trade_date": trade_date,
                "strategy_candidates": candidates,
                "position_actions": actions,
            }
        )
    return days


def _validated_candidate(item: Any, *, index: int) -> Mapping[str, Any]:
    if not isinstance(item, Mapping):
        raise ValueError(f"strategy_candidates[{index}] must be a mapping")
    _require_non_empty_str(item, "code", f"strategy_candidates[{index}]")
    # strategy_id 可选：老 schema 工件没有该字段。按策略分组的规则对缺失者
    # 跳过（避免跨 schema 混组产生假抖动），按候选本身的规则照常运行。
    classification = item.get("classification")
    if classification is not None and not isinstance(classification, str):
        raise ValueError(
            f"strategy_candidates[{index}] classification must be a string"
        )
    evidence_raw = item.get("evidence", [])
    if not isinstance(evidence_raw, Sequence) or isinstance(evidence_raw, (str, bytes)):
        raise ValueError(f"strategy_candidates[{index}] evidence must be a sequence")
    evidence = []
    for e_index, e_raw in enumerate(evidence_raw):
        if not isinstance(e_raw, Mapping):
            raise ValueError(
                f"strategy_candidates[{index}] evidence[{e_index}] must be a mapping"
            )
        _require_non_empty_str(
            e_raw, "evidence_id", f"strategy_candidates[{index}] evidence[{e_index}]"
        )
        refs_raw = e_raw.get("evidence_refs", [])
        if not isinstance(refs_raw, Sequence) or isinstance(refs_raw, (str, bytes)):
            raise ValueError(
                f"strategy_candidates[{index}] evidence[{e_index}] evidence_refs must be a sequence"
            )
        refs = []
        for ref in refs_raw:
            if not isinstance(ref, str) or not ref.strip():
                raise ValueError(
                    f"strategy_candidates[{index}] evidence[{e_index}] evidence_refs must be non-empty strings"
                )
            refs.append(ref)
        evidence.append({**e_raw, "evidence_refs": refs})
    return {**item, "evidence": evidence}


def _validated_action(item: Any, *, index: int) -> Mapping[str, Any] | None:
    """归一化 action 的标的身份；无法归属的非交易行返回 None 被跳过。

    真实工件的 position_action 不带 code，标的身份在 candidate_id 首段
    （格式 `{code}:{trade_date}:{slug}`）；账户级汇总行 candidate_id 为 None。
    无身份的 no_action/hold 行不可归属也无信号可检，跳过；无身份的
    买卖类行是结构残缺，拒绝。
    """
    if not isinstance(item, Mapping):
        raise ValueError(f"position_actions[{index}] must be a mapping")
    _require_non_empty_str(item, "action_type", f"position_actions[{index}]")
    action_type = item["action_type"]
    if isinstance(item.get("code"), str) and item["code"].strip():
        return item
    candidate_id = item.get("candidate_id")
    if isinstance(candidate_id, str) and candidate_id.strip():
        code = candidate_id.split(":", 1)[0]
        if code.strip():
            return {**item, "code": code}
    if action_type in BUY_ACTION_TYPES or action_type in SELL_ACTION_TYPES:
        raise ValueError(
            f"position_actions[{index}] trading action must carry code or candidate_id"
        )
    return None


def _validated_lots(lots_by_code: Mapping[str, Sequence[Mapping[str, Any]]]) -> None:
    if not isinstance(lots_by_code, Mapping):
        raise ValueError("lots_by_code must be a mapping")
    for code, lots in lots_by_code.items():
        if not isinstance(lots, Sequence) or isinstance(lots, (str, bytes)):
            raise ValueError(f"lots_by_code[{code}] must be a sequence")
        for lot in lots:
            if not isinstance(lot, Mapping):
                raise ValueError(f"lots_by_code[{code}] entries must be mappings")
            if not isinstance(lot.get("trade_date"), str):
                raise ValueError(
                    f"lots_by_code[{code}] trade_date must be an ISO date string"
                )
            _parse_date(lot["trade_date"])
            _lot_quantity(lot)


def _lot_quantity(lot: Mapping[str, Any]) -> float:
    quantity = lot.get("quantity")
    if (
        not isinstance(quantity, (int, float))
        or isinstance(quantity, bool)
        or quantity <= 0
    ):
        raise ValueError("lot quantity must be a positive number")
    return float(quantity)


def _action_sequence_by_code(
    days: Sequence[Mapping[str, Any]],
) -> dict[str, list[tuple[str, str]]]:
    sequence: dict[str, list[tuple[str, str]]] = {}
    for day in days:
        for action in day["position_actions"]:
            if action.get("executable") is not True:
                continue
            action_type = action["action_type"]
            if action_type in BUY_ACTION_TYPES or action_type in SELL_ACTION_TYPES:
                sequence.setdefault(action["code"], []).append(
                    (day["trade_date"], action_type)
                )
    return sequence


def _stage_series_by_key(
    days: Sequence[Mapping[str, Any]],
    *,
    with_prices: bool = False,
) -> dict[tuple[str, str], list[tuple[Any, ...]]]:
    series: dict[tuple[str, str], list[tuple[Any, ...]]] = {}
    for day in days:
        for candidate in day["strategy_candidates"]:
            stage = candidate.get("structure_stage")
            if not isinstance(stage, str) or not stage.strip():
                continue
            strategy_id = candidate.get("strategy_id")
            if not isinstance(strategy_id, str) or not strategy_id.strip():
                continue
            key = (candidate["code"], strategy_id)
            if with_prices:
                series.setdefault(key, []).append(
                    (
                        day["trade_date"],
                        stage,
                        candidate.get("current_price"),
                        candidate.get("invalidation_price"),
                    )
                )
            else:
                series.setdefault(key, []).append((day["trade_date"], stage))
    return series


def _require_non_empty_str(mapping: Mapping[str, Any], key: str, field: str) -> None:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} {key} must be a non-empty string")


def _parse_date(value: str) -> date:
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"invalid ISO date: {value!r}") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"invalid ISO date: {value!r}")
    return parsed


def _optional_strategy_id(candidate: Mapping[str, Any]) -> str | None:
    strategy_id = candidate.get("strategy_id")
    if isinstance(strategy_id, str) and strategy_id.strip():
        return strategy_id
    return None


def _event(
    rule_id: str,
    *,
    code: str,
    trade_date: str,
    observed_dates: list[str],
    detail: dict[str, Any],
    strategy_id: str | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "rule_id": rule_id,
        "code": code,
        "trade_date": trade_date,
        "observed_dates": list(observed_dates),
        "detail": detail,
    }
    if strategy_id is not None:
        row["strategy_id"] = strategy_id
    return row


def _count_by_rule(anomalies: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in anomalies:
        counts[row["rule_id"]] = counts.get(row["rule_id"], 0) + 1
    return counts


__all__ = ["ANOMALY_RULES", "detect_anomalies"]
