#!/usr/bin/env python3
"""盘前取证预扫 CLI：从预计算特征行排定 probe 取证名单，不产生交易动作。

产物 ``signal-scan-pre.json`` 的文件名沿用历史名称以保持心跳与历史工件兼容；
它只决定盘中取证对象，最终决策唯一来源是决策引擎。
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.data.source_status import (
    SourceGateVerdict,
    SourceObservation,
    SourceStatus,
)
from panfeng.strategies.rules import scan_records


def _gate(value: Any) -> SourceGateVerdict | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError("source gate must be an object")
    status = cast(SourceStatus, str(value.get("status", "unavailable")))
    if status not in {"available", "stale", "unavailable", "conflict", "single_source"}:
        raise ValueError(f"unsupported source gate status: {status}")
    if status == "available" and "allowed" not in value:
        raise ValueError("source gate allowed is required for available status")
    allowed_value = value.get("allowed", False)
    if not isinstance(allowed_value, bool):
        raise ValueError("source gate allowed must be boolean")
    allowed = allowed_value and status == "available"
    reason = str(value.get("reason", "input source status"))
    raw_observations = value.get("observations", [])
    if not isinstance(raw_observations, list):
        raise ValueError("source gate observations must be a list")
    observations = tuple(_observation(item) for item in raw_observations)
    return SourceGateVerdict(status, allowed, reason, observations)


def _observation(value: Any) -> SourceObservation:
    if not isinstance(value, Mapping):
        raise ValueError("source observation must be an object")
    status = cast(SourceStatus, str(value.get("status", "unavailable")))
    if status not in {"available", "stale", "unavailable", "conflict", "single_source"}:
        raise ValueError(f"unsupported source observation status: {status}")
    checked_at = _datetime(value.get("checked_at"), "checked_at")
    last_success = value.get("last_success_at")
    last_success_at = (
        _datetime(last_success, "last_success_at") if last_success is not None else None
    )
    if status == "available" and last_success_at is None:
        raise ValueError(
            "source observation last_success_at is required for available status"
        )
    if last_success_at is not None and last_success_at > checked_at:
        raise ValueError(
            "source observation last_success_at cannot be after checked_at"
        )
    if (
        status == "available"
        and last_success_at is not None
        and checked_at - last_success_at > timedelta(days=1)
    ):
        raise ValueError(
            "available source observation last_success_at is older than one day"
        )
    error = str(value["error"]) if value.get("error") is not None else None
    requested_adjust = (
        str(value["requested_adjust"])
        if value.get("requested_adjust") is not None
        else None
    )
    effective_adjust = (
        str(value["effective_adjust"])
        if value.get("effective_adjust") is not None
        else None
    )
    data_date = value.get("data_date")
    if data_date is not None:
        if not isinstance(data_date, str):
            raise ValueError("source observation data_date must be an ISO date")
        try:
            parsed_data_date = date.fromisoformat(data_date)
        except ValueError as exc:
            raise ValueError(
                "source observation data_date must be an ISO date"
            ) from exc
        if parsed_data_date.isoformat() != data_date:
            raise ValueError("source observation data_date must be an ISO date")
    if status == "available" and error:
        raise ValueError("available source observation cannot include an error")
    if requested_adjust is not None and effective_adjust is None:
        raise ValueError(
            "source observation effective_adjust is required when requested_adjust is set"
        )
    if (
        requested_adjust is not None
        and effective_adjust is not None
        and requested_adjust.lower() != effective_adjust.lower()
    ):
        raise ValueError(
            "source observation requested and effective adjustments must match"
        )
    return SourceObservation(
        source=str(value.get("source") or "unknown"),
        status=status,
        checked_at=checked_at,
        last_success_at=last_success_at,
        provider=str(value["provider"]) if value.get("provider") is not None else None,
        requested_adjust=requested_adjust,
        effective_adjust=effective_adjust,
        error_message=error,
        data_date=data_date,
    )


def _datetime(value: Any, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"source observation {field} must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(
            f"source observation {field} must be an ISO timestamp"
        ) from exc
    if parsed.tzinfo is None:
        raise ValueError(f"source observation {field} must include a timezone")
    return parsed


def load_input(
    path: str | Path,
) -> tuple[list[dict[str, Any]], SourceGateVerdict | None, SourceGateVerdict | None]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(payload, list):
        rows = payload
        gates: Mapping[str, Any] = {}
    elif isinstance(payload, Mapping):
        rows = payload.get("rows", [])
        gates = payload.get("gates", {})
    else:
        raise ValueError("signal input must be a list or object with rows")
    if not isinstance(rows, list) or not all(isinstance(row, Mapping) for row in rows):
        raise ValueError("signal input rows must be a list of objects")
    if not isinstance(gates, Mapping):
        raise ValueError("signal input gates must be an object")
    normalized_rows = []
    for row in rows:
        normalized = dict(row)
        row_gates = normalized.pop("gates", {})
        if not isinstance(row_gates, Mapping):
            raise ValueError("row gates must be an object")
        if "daily" in row_gates:
            normalized["daily_gate"] = _gate(row_gates["daily"])
        if "intraday" in row_gates:
            normalized["intraday_gate"] = _gate(row_gates["intraday"])
        normalized_rows.append(normalized)
    return normalized_rows, _gate(gates.get("daily")), _gate(gates.get("intraday"))


def render_markdown(report: Mapping[str, Any]) -> str:
    def cell(value: Any) -> str:
        escaped = html.escape(str(value), quote=False)
        return (
            escaped.replace("\r\n", "\n")
            .replace("\r", "\n")
            .replace("\n", "<br>")
            .replace("|", "\\|")
            .replace("`", "\\`")
        )

    lines = [
        "# Panfeng 非执行型信号候选",
        "",
        f"候选数：`{report['candidate_count']}`",
        f"可执行候选数：`{report['actionable_count']}`（仅表示规则层分类，不代表下单）",
        f"数据阻断数：`{report['blocked_count']}`",
        "",
        "| 代码 | 名称 | 分类 | 阶段 | 动作 | 市场 | 板块 | 禁追 | 数据源 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for item in report["candidates"]:
        daily = item["source_status"]["daily"]["status"]
        intraday = item["source_status"]["intraday"]["status"]
        lines.append(
            f"| {cell(item['code'])} | {cell(item['name'])} | {cell(item['classification'])} | "
            f"{cell(item['signal_stage'])} | {cell(item['action_strength'])} | {cell(item['market_regime'])} | "
            f"{cell(item['sector_stage'])} | {cell(item['no_chase'])} | "
            f"daily={cell(daily)}; intraday={cell(intraday)} |"
        )
    lines.extend(
        ["", "> 本报告不包含订单接口；可执行分类仍必须同时通过日线和盘中 source gate。"]
    )
    return "\n".join(lines) + "\n"


def _iso_trade_date(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("signal artifact trade_date must be an ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("signal artifact trade_date must be an ISO date") from exc
    if parsed.isoformat() != value:
        raise ValueError("signal artifact trade_date must be an ISO date")
    return value


def derive_trade_date(rows: Sequence[Mapping[str, Any]]) -> str:
    if not rows:
        raise ValueError(
            "signal artifact requires a single ISO trade_date across input rows"
        )
    trade_dates = {_iso_trade_date(row.get("trade_date")) for row in rows}
    if len(trade_dates) != 1:
        raise ValueError(
            "signal artifact requires a single ISO trade_date across input rows"
        )
    return next(iter(trade_dates))


def build_signal_artifact(
    scan_report: Mapping[str, Any], *, trade_date: str
) -> dict[str, Any]:
    if not isinstance(scan_report, Mapping):
        raise ValueError("scan_report must be an object")
    normalized_trade_date = _iso_trade_date(trade_date)
    candidates = scan_report.get("candidates")
    if not isinstance(candidates, list):
        raise ValueError("scan_report candidates must be a list")
    artifact = dict(scan_report)
    artifact["schema_version"] = 1
    artifact["artifact_type"] = "signal_scan"
    artifact["trade_date"] = normalized_trade_date
    return artifact


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", required=True, help="JSON file containing rows and optional gates"
    )
    parser.add_argument("--output-json", default=None)
    parser.add_argument("--output-markdown", default=None)
    args = parser.parse_args()

    rows, daily_gate, intraday_gate = load_input(args.input)
    report = scan_records(rows, daily_gate=daily_gate, intraday_gate=intraday_gate)
    artifact = build_signal_artifact(report, trade_date=derive_trade_date(rows))
    markdown = render_markdown(report)
    if args.output_json:
        output = Path(args.output_json)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    if args.output_markdown:
        output = Path(args.output_markdown)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(markdown, encoding="utf-8")
    print(json.dumps(artifact, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
