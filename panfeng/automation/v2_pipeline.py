"""Minimal fail-closed v2 application pipeline.

This first vertical slice deliberately publishes only blocked or no-action
decisions. Candidate-to-action processing is added by later batches.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
import hashlib
import json

from panfeng.contracts import (
    Classification,
    DecisionStatus,
    EvidenceStatus,
    RiskOverlay,
    SetupType,
    SourceGate,
    StructureStage,
)
from panfeng.reports.decision_bundle import (
    DecisionBundle,
    build_decision_bundle,
    write_decision_bundle,
)
from panfeng.risk.action_plan import build_action_plan


_MODES = frozenset({"offline", "preopen", "intraday", "close", "review"})
_SOURCE_STATUS_PRIORITY = {
    EvidenceStatus.AVAILABLE: 0,
    EvidenceStatus.SINGLE_SOURCE: 1,
    EvidenceStatus.UNKNOWN: 2,
    EvidenceStatus.STALE: 3,
    EvidenceStatus.UNAVAILABLE: 4,
    EvidenceStatus.DIVERGED: 5,
    EvidenceStatus.CONFLICT: 6,
}


@dataclass(frozen=True)
class MinimalV2PipelineResult:
    stage: str
    bundle: DecisionBundle
    json_path: Path
    markdown_path: Path
    report_sha256: str
    markdown_sha256: str


def source_gate_from_signal_input(
    path: str | Path,
    *,
    trade_date: str,
    mode: str,
) -> SourceGate:
    data_date = _iso_date(trade_date)
    if mode not in _MODES:
        raise ValueError("mode must be offline, preopen, intraday, close, or review")
    source_path = Path(path)
    try:
        raw = source_path.read_bytes()
        payload = json.loads(
            raw.decode("utf-8"),
            parse_constant=lambda value: (_ for _ in ()).throw(
                ValueError(f"non-finite JSON value: {value}")
            ),
        )
        if not isinstance(payload, Mapping):
            raise ValueError("signal input must be an object")
        if (
            payload.get("schema_version") != 1
            or payload.get("artifact_type") != "signal_input"
            or payload.get("trade_date") != data_date
        ):
            raise ValueError("signal input identity mismatch")
        rows = payload.get("rows")
        if not isinstance(rows, list) or not rows:
            raise ValueError("signal input rows are missing")
        required_gates = ("daily", "intraday") if mode == "intraday" else ("daily",)
        statuses: list[EvidenceStatus] = []
        references: list[str] = []
        source_identities: list[str] = []
        success_times: list[datetime] = []
        adjustment_modes: list[str] = []
        error_refs: list[str] = []
        source_identity_incomplete = False
        supplemental_source_stale = False
        future_source_date = False
        digest = hashlib.sha256(raw).hexdigest()
        for row in rows:
            if not isinstance(row, Mapping):
                raise ValueError("signal input row is invalid")
            code = _identifier(row.get("code"), "signal input code")
            gates = row.get("gates")
            if not isinstance(gates, Mapping):
                raise ValueError("signal input gates are missing")
            for gate_name in required_gates:
                gate = gates.get(gate_name)
                if not isinstance(gate, Mapping):
                    raise ValueError("required signal input gate is missing")
                status = EvidenceStatus(str(gate.get("status")))
                allowed = gate.get("allowed")
                if not isinstance(allowed, bool):
                    raise ValueError("signal input gate allowed flag is invalid")
                if status is EvidenceStatus.AVAILABLE and not allowed:
                    status = EvidenceStatus.UNAVAILABLE
                statuses.append(status)
                references.append(f"signal-input:{digest}:{code}:{gate_name}")
                observations = gate.get("observations", [])
                if not isinstance(observations, list):
                    raise ValueError("signal input gate observations are invalid")
                current_observation_seen = False
                for index, observation in enumerate(observations):
                    if not isinstance(observation, Mapping):
                        raise ValueError("signal input gate observation is invalid")
                    source = observation.get("source")
                    provider = observation.get("provider")
                    adjustment = observation.get("effective_adjust")
                    observation_date = observation.get("data_date")
                    last_success = observation.get("last_success_at")
                    complete_identity = all(
                        isinstance(item, str) and item.strip()
                        for item in (
                            source,
                            provider,
                            adjustment,
                            observation_date,
                            last_success,
                        )
                    )
                    if complete_identity:
                        normalized_date = _iso_date(str(observation_date))
                        if normalized_date < data_date:
                            supplemental_source_stale = True
                        elif normalized_date > data_date:
                            future_source_date = True
                        else:
                            current_observation_seen = True
                            identity = f"{source}:{provider}:{adjustment}"
                            if identity not in source_identities:
                                source_identities.append(identity)
                            adjustment_text = str(adjustment)
                            if adjustment_text not in adjustment_modes:
                                adjustment_modes.append(adjustment_text)
                            parsed_success = datetime.fromisoformat(
                                str(last_success).replace("Z", "+00:00")
                            )
                            if (
                                parsed_success.tzinfo is None
                                or parsed_success.utcoffset() is None
                            ):
                                raise ValueError(
                                    "source success timestamp is not timezone-aware"
                                )
                            success_times.append(parsed_success)
                    elif status is EvidenceStatus.AVAILABLE:
                        source_identity_incomplete = True
                    if observation.get("error") not in (None, ""):
                        error_refs.append(
                            f"signal-input-error:{digest}:{code}:{gate_name}:{index}"
                        )
                if status is EvidenceStatus.AVAILABLE and not current_observation_seen:
                    source_identity_incomplete = True
        resolved = max(statuses, key=_SOURCE_STATUS_PRIORITY.__getitem__)
        identity_reason_codes: list[str] = []
        if source_identity_incomplete:
            resolved = EvidenceStatus.CONFLICT
            identity_reason_codes.append("source_identity_incomplete")
        if future_source_date:
            resolved = EvidenceStatus.CONFLICT
            identity_reason_codes.append("source_date_conflict")
        if len(adjustment_modes) > 1:
            resolved = EvidenceStatus.CONFLICT
            identity_reason_codes.append("adjustment_mode_conflict")
        if supplemental_source_stale:
            identity_reason_codes.append("supplemental_source_stale")
        return SourceGate(
            gate_id=f"v2-core-source:{data_date}:{mode}",
            status=resolved,
            reason=(
                "required frozen source gates are available"
                if resolved is EvidenceStatus.AVAILABLE
                else f"required frozen source gate status is {resolved.value}"
            ),
            evidence_refs=tuple(references),
            reason_codes=tuple(
                identity_reason_codes
                or (
                    []
                    if resolved is EvidenceStatus.AVAILABLE
                    else [f"source_gate_{resolved.value}"]
                )
            ),
            source_identity=tuple(source_identities),
            last_success_at=max(success_times) if success_times else None,
            data_date=data_date if source_identities else None,
            adjustment_mode=(
                adjustment_modes[0] if len(adjustment_modes) == 1 else None
            ),
            error_refs=tuple(error_refs),
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return SourceGate(
            gate_id=f"v2-core-source:{data_date}:{mode}",
            status=EvidenceStatus.UNAVAILABLE,
            reason="frozen signal input is missing or invalid",
            evidence_refs=(f"signal-input-unavailable:{data_date}:{mode}",),
        )


def run_minimal_v2_pipeline(
    *,
    run_id: str,
    trade_date: str,
    generated_at: datetime,
    input_manifest_hash: str,
    source_gate: SourceGate,
    output_dir: str | Path,
    candidate_provider: Callable[[], Sequence[object]],
    mode: str = "close",
) -> MinimalV2PipelineResult:
    identity = _identifier(run_id, "run_id")
    data_date = _iso_date(trade_date)
    timestamp = _aware_timestamp(generated_at)
    manifest_hash = _manifest_hash(input_manifest_hash)
    if not isinstance(source_gate, SourceGate):
        raise ValueError("source_gate must be a SourceGate")
    if not callable(candidate_provider):
        raise ValueError("candidate_provider must be callable")
    if mode not in _MODES:
        raise ValueError("mode must be offline, preopen, intraday, close, or review")

    transitions: list[dict[str, str]] = []
    stage = "created"
    stage = _advance(transitions, stage, "data_checked", timestamp)
    candidates: list[dict[str, Any]] = []
    reason_codes: tuple[str, ...] = ()

    if source_gate.status is not EvidenceStatus.AVAILABLE:
        status = DecisionStatus.BLOCKED
        reason_codes = (f"source_gate_{source_gate.status.value}",)
    else:
        status = DecisionStatus.READY
        stage = _advance(transitions, stage, "features_ready", timestamp)
        try:
            candidates = [_candidate_payload(item) for item in candidate_provider()]
        except Exception:
            status = DecisionStatus.PARTIAL
            reason_codes = ("candidate_stage_failed",)
        else:
            stage = _advance(transitions, stage, "candidates_generated", timestamp)
            if candidates:
                status = DecisionStatus.PARTIAL
                reason_codes = ("candidate_action_processing_not_implemented",)
            else:
                for target in (
                    "risk_covered",
                    "portfolio_resolved",
                    "plan_published",
                    "review_pending",
                ):
                    stage = _advance(transitions, stage, target, timestamp)

    action = build_action_plan(
        action_plan_id=f"{identity}:no-action",
        candidate_id=None,
        action="no_action",
        classification=(
            Classification.WATCH_ONLY.value
            if status is DecisionStatus.READY
            else Classification.REJECT.value
        ),
        decision_status=status,
        structure_stage=StructureStage.UNKNOWN,
        setup_type=SetupType.UNKNOWN,
        risk_overlay=(
            RiskOverlay.NONE
            if status is DecisionStatus.READY
            else RiskOverlay.RISK_VETO
            if status is DecisionStatus.BLOCKED
            else RiskOverlay.UNKNOWN
        ),
        evidence_status=source_gate.status,
        generated_at=timestamp,
        as_of=timestamp,
        source="v2_minimal_pipeline",
        data_date=data_date,
        confidence=1.0 if status is DecisionStatus.READY else 0.0,
        is_hard_constraint=status is DecisionStatus.BLOCKED,
        entry_band=None,
        no_chase=False,
        pressure=None,
        invalidation=None,
        position_precondition="none",
        sellable_quantity=0,
        locked_quantity=0,
        evidence_refs=source_gate.evidence_refs,
        blocking_reasons=reason_codes,
    )
    payload = _payload(
        run_id=identity,
        trade_date=data_date,
        mode=mode,
        status=status,
        stage=stage,
        source_gate=source_gate,
        candidates=candidates,
        action=action.to_dict(),
        transitions=transitions,
        reason_codes=reason_codes,
    )
    bundle = build_decision_bundle(
        report_id=identity,
        input_manifest_hash=manifest_hash,
        status=status.value,
        payload=payload,
    )
    written = write_decision_bundle(output_dir, bundle)
    return MinimalV2PipelineResult(
        stage=stage,
        bundle=bundle,
        json_path=_path(written["report_path"]),
        markdown_path=_path(written["markdown_path"]),
        report_sha256=str(written["report_sha256"]),
        markdown_sha256=str(written["markdown_sha256"]),
    )


def _payload(
    *,
    run_id: str,
    trade_date: str,
    mode: str,
    status: DecisionStatus,
    stage: str,
    source_gate: SourceGate,
    candidates: list[dict[str, Any]],
    action: dict[str, object],
    transitions: list[dict[str, str]],
    reason_codes: tuple[str, ...],
) -> dict[str, object]:
    return {
        "run_id": run_id,
        "mode": mode,
        "pipeline_stage": stage,
        "data_integrity": {
            "status": status.value,
            "reason_codes": list(reason_codes),
            "source_gates": {source_gate.gate_id: source_gate.to_dict()},
        },
        "market_state": {"status": "unknown", "trade_date": trade_date},
        "sector_state": {"status": "unknown", "trade_date": trade_date},
        "strategy_candidates": candidates,
        "position_actions": [action],
        "execution_plan": {
            "action_type": "no_action",
            "entry_band": None,
            "executable": False,
            "reason_codes": list(reason_codes or ("no_candidate",)),
            "research_only": True,
        },
        "t1_plan": {
            "high_open": "no_action",
            "flat_open": "no_action",
            "low_open": "no_action",
        },
        "review_hooks": [
            {
                "status": ("pending" if status is DecisionStatus.READY else "blocked"),
                "reason_codes": list(reason_codes),
            }
        ],
        "canonical_objects": [
            {
                "object_type": "action_plan",
                "object_id": action["action_plan_id"],
                "version": 2,
            }
        ],
        "source_dates": {"facts": trade_date, "signal": trade_date},
        "evidence_refs": list(source_gate.evidence_refs),
        "transition_history": transitions,
        "account_constraints": {
            "cash_available": 0,
            "sellable_quantity": 0,
            "locked_quantity": 0,
        },
    }


def _advance(
    transitions: list[dict[str, str]],
    current: str,
    target: str,
    at: datetime,
) -> str:
    transitions.append({"from": current, "to": target, "at": at.isoformat()})
    return target


def _candidate_payload(value: object) -> dict[str, Any]:
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        converted = to_dict()
    else:
        converted = value
    if not isinstance(converted, Mapping):
        raise ValueError("candidate must be a mapping or provide to_dict")
    result = dict(converted)
    json.dumps(result, allow_nan=False)
    return result


def _identifier(value: object, field: str) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or "/" in value
        or "\\" in value
    ):
        raise ValueError(f"{field} must be a safe non-empty string")
    return value


def _iso_date(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("trade_date must be an ISO date")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("trade_date must be an ISO date")
    return value


def _aware_timestamp(value: object) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError("generated_at must be timezone-aware")
    return value


def _manifest_hash(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value.startswith("sha256:")
        or len(value) != 71
        or any(character not in "0123456789abcdef" for character in value[7:])
    ):
        raise ValueError("input_manifest_hash must be sha256:<64 lowercase hex>")
    return value


def _path(value: object) -> Path:
    if not isinstance(value, Path):
        raise ValueError("decision artifact path is invalid")
    return value


__all__ = [
    "MinimalV2PipelineResult",
    "run_minimal_v2_pipeline",
    "source_gate_from_signal_input",
]
