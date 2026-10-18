"""Pure daily decision-report DTO construction."""

from __future__ import annotations

from copy import deepcopy
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from panfeng.data.source_status import source_gate_from_dict, source_gate_to_dict
from panfeng.reports.artifact_header import build_artifact_header
from panfeng.reports.signal_candidate import SIGNAL_ACTION_TYPES
from panfeng.reports.snapshot import ReportSnapshot


REPORT_TYPE = "daily_decision_report"
# 词表单点化（P0-3 批次②）：classification 词表与动作映射由
# reports.signal_candidate 统一定义，此处保留原名向后兼容。
ACTION_TYPES = SIGNAL_ACTION_TYPES
MAX_FINAL_ACTIONS = 3
MAX_EXECUTABLE_ACTIONS = 2


def build_daily_report(
    snapshot: ReportSnapshot,
    *,
    report_id: str,
    session: str,
    run_id: str | None = None,
    upstream: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    if not isinstance(snapshot, ReportSnapshot):
        raise ValueError("snapshot must be a ReportSnapshot")
    if not isinstance(report_id, str) or not report_id.strip():
        raise ValueError("report_id must be a non-empty string")
    if session not in {"preopen", "intraday", "close"}:
        raise ValueError("session must be one of preopen, intraday, or close")

    report = snapshot.to_dict()
    report["generated_at"] = _validated_generated_at(snapshot.generated_at)
    opportunity_pool = report.get("opportunity_pool", {})
    data_integrity = report.get("data_integrity", {})
    trade_date = str(report.get("trade_date"))

    candidate_actions = [
        _build_candidate_action(candidate, index=index, trade_date=trade_date)
        for index, candidate in enumerate(_candidate_rows(opportunity_pool))
        if _action_type_for(str(candidate.get("classification", ""))) is not None
    ]
    has_executable = any(action["executable"] for action in candidate_actions)
    has_blocking_candidate = any(
        action["blocked_by_source"] for action in candidate_actions
    )
    decision_status = _decision_status(
        str(data_integrity.get("status", "ready")),
        has_executable=has_executable,
        has_blocking_candidate=has_blocking_candidate,
    )

    report.update(
        {
            "report_type": REPORT_TYPE,
            "research_only": True,
            "offline": True,
            "report_id": report_id,
            "session": session,
            "decision_status": decision_status,
            "final_actions": _final_actions(
                report, candidate_actions, decision_status=decision_status
            ),
            "warnings": [],
        }
    )
    # 公共头（P3-2 / TODO:761）：schema_version/run_id/上游/算法版本/created_at/
    # 状态/错误。run_id 缺省取 report_id（v1 报告路径中两者同为该次运行身份）。
    report["artifact_header"] = build_artifact_header(
        schema_version=report["schema_version"],
        run_id=run_id or report_id,
        upstream=upstream,
        created_at=datetime.fromisoformat(
            _validated_generated_at(snapshot.generated_at).replace("Z", "+00:00")
        ),
        status=decision_status,
        errors=tuple(report.get("warnings", ())),
    )
    return report


def _candidate_rows(opportunity_pool: Mapping[str, Any]) -> Sequence[Mapping[str, Any]]:
    candidates = opportunity_pool.get("candidates", [])
    if not isinstance(candidates, Sequence):
        return ()
    return tuple(
        candidate for candidate in candidates if isinstance(candidate, Mapping)
    )


def _action_type_for(classification: str) -> str | None:
    return ACTION_TYPES.get(classification)


def _decision_status(
    data_integrity_status: str,
    *,
    has_executable: bool,
    has_blocking_candidate: bool,
) -> str:
    if data_integrity_status == "blocked":
        return "blocked"
    if has_executable:
        if data_integrity_status == "partial" or has_blocking_candidate:
            return "partial"
        return "ready"
    if has_blocking_candidate:
        return "blocked"
    if data_integrity_status == "partial":
        return "partial"
    return "ready"


def _build_candidate_action(
    candidate: Mapping[str, Any],
    *,
    index: int,
    trade_date: str,
) -> dict[str, Any]:
    classification = str(candidate.get("classification", ""))
    action_type = _action_type_for(classification)
    if action_type is None:
        raise ValueError("unsupported candidate classification")

    source_status = _candidate_source_status(candidate)
    daily_allowed = _gate_allowed(
        source_status.get("daily"),
        required_sources=_daily_required_sources(source_status.get("daily")),
        expected_data_date=trade_date,
    )
    intraday_allowed = _gate_allowed(
        source_status.get("intraday"),
        required_sources=frozenset({"tencent", "akshare"}),
        expected_data_date=trade_date,
    )
    blocked_by_source = classification in {
        "today_actionable",
        "tomorrow_confirm",
    } and not (daily_allowed and intraday_allowed)
    executable = (
        classification == "today_actionable" and daily_allowed and intraday_allowed
    )
    reason_codes = _unique_codes(*_reason_codes(candidate))
    return {
        "index": index,
        "code": candidate.get("code"),
        "classification": classification,
        "action_type": action_type,
        "executable": executable,
        "blocked_by_source": blocked_by_source,
        "reason_codes": reason_codes,
        "candidate": candidate,
    }


def _gate_allowed(
    raw_gate: Any,
    *,
    required_sources: frozenset[str],
    expected_data_date: str,
) -> bool:
    if raw_gate is None:
        return False
    try:
        gate = source_gate_from_dict(raw_gate)
    except ValueError:
        return False
    if gate is None:
        return False
    try:
        normalized = source_gate_to_dict(
            gate,
            required_sources=required_sources,
            expected_data_date=expected_data_date,
        )
    except ValueError:
        return False
    return bool(normalized["allowed"])


def _candidate_source_status(candidate: Mapping[str, Any]) -> Mapping[str, Any]:
    value = candidate.get("source_status")
    if not isinstance(value, Mapping):
        raise ValueError("candidate source_status must be an object")
    return value


def _daily_required_sources(raw_gate: Any) -> frozenset[str]:
    """Require the provider that supplied the candidate's daily bars."""

    if not isinstance(raw_gate, Mapping):
        return frozenset({"hithink"})
    observations = raw_gate.get("observations")
    if not isinstance(observations, Sequence):
        return frozenset({"hithink"})
    available = {
        str(item.get("source", "")).strip().lower()
        for item in observations
        if isinstance(item, Mapping) and item.get("status") == "available"
    }
    if "hithink" in available:
        return frozenset({"hithink"})
    if "akshare" in available:
        return frozenset({"akshare"})
    return frozenset({"hithink"})


def _reason_codes(candidate: Mapping[str, Any]) -> Sequence[str]:
    value = candidate.get("reason_codes", ())
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return tuple(str(item) for item in value)
    return ()


def _final_actions(
    report: Mapping[str, Any],
    candidate_actions: Sequence[Mapping[str, Any]],
    *,
    decision_status: str,
) -> list[dict[str, Any]]:
    selected = _selected_actions(candidate_actions)
    if not any(action["executable"] for action in selected):
        return [_no_action(report, candidate_actions, decision_status=decision_status)]

    actions: list[dict[str, Any]] = []
    executable_count = 0
    for rank, action in enumerate(selected[:MAX_FINAL_ACTIONS], start=1):
        executable = (
            bool(action["executable"]) and executable_count < MAX_EXECUTABLE_ACTIONS
        )
        if executable:
            executable_count += 1
        actions.append(_format_action(action, rank=rank, executable=executable))
    return actions


def _selected_actions(
    candidate_actions: Sequence[Mapping[str, Any]],
) -> list[Mapping[str, Any]]:
    selected: list[Mapping[str, Any]] = []
    for action in candidate_actions:
        if action["classification"] != "today_actionable":
            continue
        selected.append(action)
        if len(selected) >= MAX_FINAL_ACTIONS:
            return selected[:MAX_FINAL_ACTIONS]
    if len(selected) < MAX_FINAL_ACTIONS:
        for action in candidate_actions:
            if action["classification"] not in {"tomorrow_confirm", "watch_only"}:
                continue
            selected.append(action)
            if len(selected) >= MAX_FINAL_ACTIONS:
                break
    return selected[:MAX_FINAL_ACTIONS]


def _format_action(
    action: Mapping[str, Any],
    *,
    rank: int,
    executable: bool,
) -> dict[str, Any]:
    candidate = action["candidate"]
    payload = {
        "rank": rank,
        "action_type": action["action_type"],
        "code": candidate.get("code"),
        "classification": action["classification"],
        "executable": executable,
        "summary": _action_summary(
            action["classification"],
            executable=executable,
            blocked_by_source=bool(action["blocked_by_source"]),
        ),
        "reason_codes": list(action["reason_codes"]),
        "evidence_refs": _evidence_refs(
            action["classification"], action["index"], executable=executable
        ),
    }
    if executable:
        payload["entry_band"] = deepcopy(candidate.get("entry_band"))
        payload["t1_plan"] = deepcopy(candidate.get("t1_plan"))
    return payload


def _action_summary(
    classification: str, *, executable: bool, blocked_by_source: bool
) -> str:
    if classification == "today_actionable":
        if executable:
            return "可执行：保留买入候选，按现有 entry_band 与 T+1 计划执行。"
        if blocked_by_source:
            return "不可执行：源门未通过，暂不形成买入动作。"
        return "不可执行：暂不形成买入动作。"
    if classification == "tomorrow_confirm":
        return "等待确认：暂不买入。"
    return "继续观察：暂不买入。"


def _evidence_refs(classification: str, index: int, *, executable: bool) -> list[str]:
    base = f"#/opportunity_pool/candidates/{index}"
    if classification == "today_actionable" and executable:
        return [base, f"{base}/source_status/daily", f"{base}/source_status/intraday"]
    return [base]


def _no_action(
    report: Mapping[str, Any],
    candidate_actions: Sequence[Mapping[str, Any]],
    *,
    decision_status: str,
) -> dict[str, Any]:
    if decision_status == "ready":
        return {
            "rank": 1,
            "action_type": "no_action",
            "code": None,
            "classification": "no_eligible_action",
            "executable": False,
            "summary": "今日无可执行买入候选，继续观察。",
            "reason_codes": ["no_eligible_action"],
            "evidence_refs": ["#/opportunity_pool"],
        }

    reason_codes = _blocked_reason_codes(report, candidate_actions)
    summary = "数据或证据未满足门槛，当前不建议买入。"
    if decision_status == "partial":
        summary = "部分证据未满足门槛，当前不建议买入。"
    return {
        "rank": 1,
        "action_type": "no_action",
        "code": None,
        "classification": "blocked_summary",
        "executable": False,
        "summary": summary,
        "reason_codes": list(reason_codes or ("blocked_summary",)),
        "evidence_refs": ["#/data_integrity", "#/opportunity_pool"],
    }


def _validated_generated_at(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("generated_at must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("generated_at must be an ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("generated_at must be timezone-aware")
    return parsed.isoformat()


def _blocked_reason_codes(
    report: Mapping[str, Any], candidate_actions: Sequence[Mapping[str, Any]]
) -> tuple[str, ...]:
    codes: list[str] = []
    data_integrity = report.get("data_integrity", {})
    codes.extend(_reason_codes_from_value(data_integrity.get("reason_codes")))
    for action in candidate_actions:
        if action["blocked_by_source"]:
            codes.extend(action["reason_codes"])
    return _unique_codes(*codes)


def _reason_codes_from_value(value: Any) -> Sequence[str]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return tuple(str(item) for item in value)
    return ()


def _unique_codes(*groups: Sequence[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    for group in groups:
        if isinstance(group, (str, bytes)):
            items: tuple[str, ...] = (group,)
        else:
            items = tuple(group)
        for code in items:
            if code not in seen:
                seen.add(code)
                ordered.append(code)
    return tuple(ordered)
