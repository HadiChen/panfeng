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
from panfeng.data.facts import (
    ASSET_TYPES,
    DailyBarFact,
    FrozenRunInputManifest,
    FrozenV2FactInput,
    daily_bar_fact_from_dict,
    daily_bar_fact_to_dict,
    validate_daily_bar_facts,
)
from panfeng.data.fact_provenance import validate_daily_bar_fact_raw
from panfeng.data.source_status import SourceObservation, source_observation_from_dict
from panfeng.data.time_context import TimeContext, TradingCalendar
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


def freeze_v2_fact_input(
    *,
    run_id: str,
    trade_date: str,
    time_context: TimeContext,
    universe_manifest: FrozenRunInputManifest,
    facts: Sequence[DailyBarFact],
    history_slices: Mapping[str, object] | None = None,
    source_gate: SourceGate | None = None,
    source_observations: Sequence[Mapping[str, object]] | None = None,
    project_root: str | Path,
    mode: str = "close",
) -> FrozenV2FactInput:
    """Validate and freeze the only market facts a v2 run may consume."""

    identity = _identifier(run_id, "run_id")
    data_date = _iso_date(trade_date)
    if not isinstance(time_context, TimeContext):
        raise ValueError("time_context must be a TimeContext")
    if time_context.trade_date.isoformat() != data_date:
        raise ValueError("time_context trade_date does not match frozen trade_date")
    if not isinstance(universe_manifest, FrozenRunInputManifest):
        raise ValueError("universe_manifest must be a FrozenRunInputManifest")
    if mode not in _MODES:
        raise ValueError("mode must be offline, preopen, intraday, close, or review")
    frozen_facts = tuple(facts)
    if not frozen_facts:
        raise ValueError("frozen fact input requires at least one fact")
    if any(not isinstance(fact, DailyBarFact) for fact in frozen_facts):
        raise ValueError("facts must contain DailyBarFact items")

    expected_members = _active_universe_members(
        universe_manifest=universe_manifest,
        trade_date=data_date,
    )
    _validate_fact_membership(facts=frozen_facts, expected_members=expected_members)
    normalized_history_slices = _validated_history_slices(
        history_slices,
        facts=frozen_facts,
        expected_members=expected_members,
    )
    issues = validate_daily_bar_facts(frozen_facts, time_context=time_context)
    if issues:
        codes = tuple(issue.code for issue in issues)
        if any(
            code in {"future_requested_at", "future_checked_at", "future_as_of"}
            for code in codes
        ):
            raise ValueError("fact exceeds the point-in-time audit cutoff")
        raise ValueError(
            f"frozen fact completeness validation failed: {', '.join(codes)}"
        )
    raw_requests = _validate_raw_provenance(
        facts=frozen_facts,
        project_root=project_root,
    )

    base_evidence_refs = _frozen_fact_evidence_refs(
        facts=frozen_facts,
        input_manifest=None,
        universe_manifest=universe_manifest,
    )
    serialized_observations = [dict(item) for item in source_observations or ()]
    derived_gate = (
        source_gate_from_fact_observations(
            facts=frozen_facts,
            observations=serialized_observations,
            trade_date=data_date,
            mode=mode,
            checked_at=time_context.checked_at,
        )
        if serialized_observations
        else _source_gate_from_facts(
            facts=frozen_facts,
            trade_date=data_date,
            mode=mode,
            input_manifest=None,
            universe_manifest=universe_manifest,
        )
    )
    if (
        source_gate is not None
        and serialized_observations
        and not _same_gate_semantics(source_gate, derived_gate)
    ):
        raise ValueError("source gate does not match frozen source observations")
    base_gate = _source_gate_with_evidence(
        source_gate
        if source_gate is not None and not serialized_observations
        else derived_gate,
        base_evidence_refs,
    )
    input_payload = {
        "schema_version": 1,
        "artifact_type": "v2_frozen_fact_input",
        "run_id": identity,
        "trade_date": data_date,
        "mode": mode,
        "time_context": _time_context_to_dict(time_context),
        "universe_manifest": universe_manifest.to_dict(),
        "facts": [daily_bar_fact_to_dict(fact) for fact in frozen_facts],
        "history_slices": normalized_history_slices,
        "raw_requests": raw_requests,
        "source_observations": serialized_observations,
        "source_gate": base_gate.to_dict(),
    }
    input_manifest = FrozenRunInputManifest.freeze(
        run_id=f"{identity}:fact-input",
        payload=input_payload,
    )
    resolved_source_gate = _source_gate_with_evidence(
        base_gate,
        (f"fact-input-manifest:{input_manifest.digest}",),
    )
    evidence_refs = _frozen_fact_evidence_refs(
        facts=frozen_facts,
        input_manifest=input_manifest,
        universe_manifest=universe_manifest,
    )
    return FrozenV2FactInput(
        run_id=identity,
        trade_date=data_date,
        mode=mode,
        time_context=time_context,
        universe_manifest=universe_manifest,
        facts=frozen_facts,
        input_manifest=input_manifest,
        source_gate=resolved_source_gate,
        evidence_refs=evidence_refs,
        source_observations=tuple(serialized_observations),
    )


def frozen_v2_fact_input_from_payload(
    payload: Mapping[str, object],
    *,
    project_root: str | Path,
    mode: str,
) -> FrozenV2FactInput:
    """Rebuild a frozen fact input from persisted JSON and revalidate its raw data."""

    if not isinstance(payload, Mapping):
        raise ValueError("frozen fact input payload must be a mapping")
    serialized = payload.get("fact_input", payload)
    if not isinstance(serialized, Mapping):
        raise ValueError("fact_input must be a mapping")
    declared_manifest = FrozenRunInputManifest.from_dict(serialized)
    candidate = declared_manifest.payload
    if (
        candidate.get("schema_version") != 1
        or candidate.get("artifact_type") != "v2_frozen_fact_input"
    ):
        raise ValueError("frozen fact input identity mismatch")
    payload_mode = candidate.get("mode")
    if payload_mode != mode:
        raise ValueError("frozen fact input mode does not match runtime mode")
    raw_time_context = candidate.get("time_context")
    raw_universe = candidate.get("universe_manifest")
    raw_facts = candidate.get("facts")
    raw_history_slices = candidate.get("history_slices")
    raw_source_observations = candidate.get("source_observations")
    raw_source_gate = candidate.get("source_gate")
    if not isinstance(raw_time_context, Mapping):
        raise ValueError("frozen fact input time_context is missing")
    if not isinstance(raw_universe, Mapping):
        raise ValueError("frozen fact input universe_manifest is missing")
    if not isinstance(raw_facts, (list, tuple)):
        raise ValueError("frozen fact input facts are missing")
    if not isinstance(raw_history_slices, Mapping):
        raise ValueError("frozen fact input history_slices are missing")
    if not isinstance(raw_source_observations, (list, tuple)):
        raise ValueError("frozen fact input source_observations are missing")
    if not isinstance(raw_source_gate, Mapping):
        raise ValueError("frozen fact input source_gate is missing")
    rebuilt = freeze_v2_fact_input(
        run_id=_identifier(candidate.get("run_id"), "run_id"),
        trade_date=_iso_date(candidate.get("trade_date")),
        time_context=_time_context_from_dict(raw_time_context),
        universe_manifest=FrozenRunInputManifest.from_dict(raw_universe),
        facts=tuple(
            daily_bar_fact_from_dict(item)
            if isinstance(item, Mapping)
            else _raise_invalid_fact_payload()
            for item in raw_facts
        ),
        history_slices=raw_history_slices,
        source_gate=_canonical_source_gate_from_dict(raw_source_gate),
        source_observations=tuple(
            item
            if isinstance(item, Mapping)
            else _raise_invalid_source_observation_payload()
            for item in raw_source_observations
        ),
        project_root=project_root,
        mode=mode,
    )
    if rebuilt.input_manifest.to_dict() != declared_manifest.to_dict():
        raise ValueError("frozen fact input manifest mismatch")
    return rebuilt


def run_frozen_v2_pipeline(
    *,
    frozen_input: FrozenV2FactInput,
    generated_at: datetime,
    output_dir: str | Path,
    candidate_provider: Callable[[], Sequence[object]],
) -> MinimalV2PipelineResult:
    """Run the existing v2 slice using only a validated frozen fact input."""

    if not isinstance(frozen_input, FrozenV2FactInput):
        raise ValueError("frozen_input must be a FrozenV2FactInput")
    facts_integrity = frozen_input.facts_integrity_dict()
    items = facts_integrity.get("items")
    if not isinstance(items, list) or len(items) != len(frozen_input.facts):
        raise ValueError("frozen fact integrity projection is invalid")
    for item, fact in zip(items, frozen_input.facts, strict=True):
        if not isinstance(item, dict):
            raise ValueError("frozen fact integrity item is invalid")
        item["raw_metadata"] = validate_daily_bar_fact_raw(fact)
    return run_minimal_v2_pipeline(
        run_id=frozen_input.run_id,
        trade_date=frozen_input.trade_date,
        generated_at=generated_at,
        input_manifest_hash=frozen_input.input_manifest.digest,
        source_gate=frozen_input.source_gate,
        output_dir=output_dir,
        candidate_provider=candidate_provider,
        mode=frozen_input.mode,
        facts_integrity=facts_integrity,
        additional_evidence_refs=frozen_input.evidence_refs,
    )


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
    facts_integrity: Mapping[str, object] | None = None,
    additional_evidence_refs: Sequence[str] = (),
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
    if facts_integrity is not None and not isinstance(facts_integrity, Mapping):
        raise ValueError("facts_integrity must be a mapping")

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
        facts_integrity=facts_integrity,
        additional_evidence_refs=additional_evidence_refs,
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
    facts_integrity: Mapping[str, object] | None = None,
    additional_evidence_refs: Sequence[str] = (),
) -> dict[str, object]:
    evidence_refs = _unique_strings(
        (*source_gate.evidence_refs, *additional_evidence_refs),
        field_name="additional_evidence_refs",
    )
    data_integrity: dict[str, object] = {
        "status": status.value,
        "reason_codes": list(reason_codes),
        "source_gates": {source_gate.gate_id: source_gate.to_dict()},
    }
    if facts_integrity is not None:
        data_integrity["facts"] = dict(facts_integrity)
    return {
        "run_id": run_id,
        "mode": mode,
        "pipeline_stage": stage,
        "data_integrity": data_integrity,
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
        "evidence_refs": list(evidence_refs),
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


def _active_universe_members(
    *,
    universe_manifest: FrozenRunInputManifest,
    trade_date: str,
) -> dict[str, str]:
    payload = universe_manifest.payload
    if (
        payload.get("schema_version") != 1
        or payload.get("artifact_type") != "point_in_time_universe"
        or payload.get("as_of") != trade_date
    ):
        raise ValueError("point-in-time universe manifest identity mismatch")
    watchlist = payload.get("watchlist")
    if not isinstance(watchlist, Mapping):
        raise ValueError("point-in-time universe manifest watchlist is missing")
    if not isinstance(watchlist.get("version"), str) or not isinstance(
        watchlist.get("path"), str
    ):
        raise ValueError("point-in-time universe manifest watchlist is invalid")
    members = payload.get("members")
    if not isinstance(members, (list, tuple)):
        raise ValueError("point-in-time universe manifest members are missing")

    target_date = date.fromisoformat(trade_date)
    active: dict[str, str] = {}
    all_symbols: set[str] = set()
    for member in members:
        if not isinstance(member, Mapping):
            raise ValueError("point-in-time universe member is invalid")
        symbol = _universe_symbol(member.get("thscode"))
        if symbol in all_symbols:
            raise ValueError("point-in-time universe contains duplicate members")
        all_symbols.add(symbol)
        asset_type = member.get("asset_type")
        if asset_type not in ASSET_TYPES:
            raise ValueError("point-in-time universe member asset type is invalid")
        listed = member.get("listed")
        if not isinstance(listed, bool):
            raise ValueError("point-in-time universe member listed flag is invalid")
        valid_from = _universe_date(member.get("valid_from"), "valid_from")
        valid_to_value = member.get("valid_to")
        valid_to = (
            None
            if valid_to_value is None
            else _universe_date(valid_to_value, "valid_to")
        )
        if valid_to is not None and valid_to < valid_from:
            raise ValueError("point-in-time universe member validity range is invalid")
        if (
            listed
            and valid_from <= target_date
            and (valid_to is None or target_date <= valid_to)
        ):
            active[symbol] = str(asset_type)
    if not active:
        raise ValueError("point-in-time universe has no active members")
    return active


def _validate_fact_membership(
    *,
    facts: Sequence[DailyBarFact],
    expected_members: Mapping[str, str],
) -> None:
    represented: set[str] = set()
    for fact in facts:
        expected_asset_type = expected_members.get(fact.thscode)
        if expected_asset_type is None:
            raise ValueError("fact is not a point-in-time universe member")
        if fact.asset_type != expected_asset_type:
            raise ValueError("fact asset type does not match point-in-time universe")
        represented.add(fact.thscode)
    missing = sorted(set(expected_members).difference(represented))
    if missing:
        raise ValueError(
            "frozen facts are missing point-in-time universe members: "
            + ", ".join(missing)
        )


def _validated_history_slices(
    value: Mapping[str, object] | None,
    *,
    facts: Sequence[DailyBarFact],
    expected_members: Mapping[str, str],
) -> dict[str, object]:
    if value is None:
        generated: dict[str, object] = {}
        for fact in facts:
            row = daily_bar_fact_to_dict(fact)
            canonical = json.dumps(
                row,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            generated[fact.thscode] = {
                "row_count": 1,
                "start": fact.data_date,
                "end": fact.data_date,
                "source": fact.source,
                "adjust": fact.effective_adjust,
                "sha256": "sha256:" + hashlib.sha256(canonical).hexdigest(),
            }
        return generated
    normalized = {str(key).upper(): item for key, item in value.items()}
    if set(normalized) != set(expected_members):
        raise ValueError("history slices do not match point-in-time universe")
    for symbol, item in normalized.items():
        if not isinstance(item, Mapping):
            raise ValueError("history slice must be a mapping")
        if (
            not isinstance(item.get("row_count"), int)
            or int(item["row_count"]) <= 0
            or not isinstance(item.get("sha256"), str)
            or not str(item["sha256"]).startswith("sha256:")
            or item.get("end") is None
        ):
            raise ValueError(f"history slice is invalid for {symbol}")
    return normalized


def _validate_raw_provenance(
    *,
    facts: Sequence[DailyBarFact],
    project_root: str | Path,
) -> list[dict[str, object]]:
    root = Path(project_root).resolve()
    if not root.is_dir():
        raise ValueError("project_root must be an existing directory")
    requests: list[dict[str, object]] = []
    for fact in facts:
        if fact.raw_path is None or fact.raw_content_hash is None:
            raise ValueError("fact raw provenance is missing")
        raw_path = Path(fact.raw_path)
        resolved = (
            raw_path.resolve()
            if raw_path.is_absolute()
            else (root / raw_path).resolve()
        )
        try:
            resolved.relative_to(root)
        except ValueError as exc:
            raise ValueError("fact raw path must remain within project_root") from exc
        if not resolved.is_file():
            raise ValueError("fact raw path does not exist")
        actual_hash = "sha256:" + hashlib.sha256(resolved.read_bytes()).hexdigest()
        if actual_hash != fact.raw_content_hash:
            raise ValueError("fact raw content hash does not match raw file")
        metadata = validate_daily_bar_fact_raw(fact, raw_path=resolved)
        requests.append({"fact_key": fact.fact_key, **metadata})
    return requests


def _source_gate_from_facts(
    *,
    facts: Sequence[DailyBarFact],
    trade_date: str,
    mode: str,
    input_manifest: FrozenRunInputManifest | None,
    universe_manifest: FrozenRunInputManifest,
) -> SourceGate:
    source_identity = tuple(
        sorted({f"{fact.source}:{fact.data_kind}" for fact in facts})
    )
    adjustment_modes = {
        fact.effective_adjust for fact in facts if fact.effective_adjust is not None
    }
    success_times = [fact.checked_at for fact in facts if fact.checked_at is not None]
    evidence_refs = _frozen_fact_evidence_refs(
        facts=facts,
        input_manifest=input_manifest,
        universe_manifest=universe_manifest,
    )
    return SourceGate(
        gate_id=f"v2-frozen-facts:{trade_date}:{mode}",
        status=EvidenceStatus.AVAILABLE,
        reason="frozen facts and raw provenance are complete",
        evidence_refs=evidence_refs,
        source_identity=source_identity,
        last_success_at=max(success_times) if success_times else None,
        data_date=trade_date,
        adjustment_mode=(
            next(iter(adjustment_modes)) if len(adjustment_modes) == 1 else None
        ),
    )


def source_gate_from_fact_observations(
    *,
    facts: Sequence[DailyBarFact],
    observations: Sequence[Mapping[str, object]],
    trade_date: str,
    mode: str,
    checked_at: datetime | None = None,
) -> SourceGate:
    priority = {
        EvidenceStatus.AVAILABLE: 0,
        EvidenceStatus.SINGLE_SOURCE: 1,
        EvidenceStatus.UNKNOWN: 2,
        EvidenceStatus.STALE: 3,
        EvidenceStatus.UNAVAILABLE: 4,
        EvidenceStatus.DIVERGED: 5,
        EvidenceStatus.CONFLICT: 6,
    }
    indexed: dict[tuple[str, str, str], object] = {}
    for row in observations:
        symbol = _identifier(row.get("thscode"), "source observation thscode").upper()
        data_kind = _identifier(row.get("data_kind"), "source observation data_kind")
        parsed = source_observation_from_dict(row)
        if checked_at is not None and (
            parsed.checked_at > checked_at
            or (
                parsed.last_success_at is not None
                and parsed.last_success_at > checked_at
            )
            or (parsed.data_date is not None and parsed.data_date > trade_date)
        ):
            raise ValueError("source observation exceeds point-in-time cutoff")
        key = (symbol, data_kind, parsed.source)
        if key in indexed:
            raise ValueError("duplicate frozen source observation")
        indexed[key] = parsed

    statuses: list[EvidenceStatus] = []
    identities: set[str] = set()
    evidence_refs: list[str] = []
    error_refs: list[str] = []
    success_times: list[datetime] = []
    adjustment_modes: set[str] = set()
    reason_codes: list[str] = []
    for fact in facts:
        raw_observation = indexed.get((fact.thscode, fact.data_kind, fact.source))
        observation = (
            raw_observation if isinstance(raw_observation, SourceObservation) else None
        )
        if observation is None:
            status = EvidenceStatus.UNAVAILABLE
            provider = "unknown"
            success_at = None
            checked_at = None
            reason_codes.append("source_history_missing")
        else:
            status = EvidenceStatus(observation.status)
            provider = observation.provider or "unknown"
            success_at = observation.last_success_at
            checked_at = observation.checked_at
            if status is EvidenceStatus.AVAILABLE and (
                not observation.provider
                or observation.data_date != fact.data_date
                or observation.effective_adjust != fact.effective_adjust
                or (
                    observation.content_hash is not None
                    and observation.content_hash != fact.raw_content_hash
                )
            ):
                status = EvidenceStatus.CONFLICT
                reason_codes.append("source_fact_identity_conflict")
            if observation.error_message:
                error_refs.append(
                    f"source-error:{fact.thscode}:{fact.source}:{observation.checked_at.isoformat()}"
                )
        statuses.append(status)
        identities.add(f"{fact.source}:{provider}:{fact.effective_adjust or 'unknown'}")
        if success_at is not None:
            success_times.append(success_at)
        if fact.effective_adjust is not None:
            adjustment_modes.add(fact.effective_adjust)
        observation_suffix = (
            checked_at.isoformat() if checked_at is not None else "missing"
        )
        evidence_refs.append(
            f"source-history:{fact.thscode}:{fact.source}:{observation_suffix}"
        )
    resolved = max(statuses, key=priority.__getitem__)
    if resolved is not EvidenceStatus.AVAILABLE:
        reason_codes.append(f"source_gate_{resolved.value}")
    return SourceGate(
        gate_id=f"v2-point-in-time-source:{trade_date}:{mode}",
        status=resolved,
        reason=(
            "point-in-time source observations and facts are available"
            if resolved is EvidenceStatus.AVAILABLE
            else f"point-in-time source status is {resolved.value}"
        ),
        evidence_refs=tuple(evidence_refs),
        reason_codes=tuple(dict.fromkeys(reason_codes)),
        source_identity=tuple(sorted(identities)),
        last_success_at=max(success_times) if success_times else None,
        data_date=trade_date,
        adjustment_mode=(
            next(iter(adjustment_modes)) if len(adjustment_modes) == 1 else None
        ),
        error_refs=tuple(error_refs),
    )


def _source_gate_with_evidence(
    gate: SourceGate,
    evidence_refs: Sequence[str],
) -> SourceGate:
    if not isinstance(gate, SourceGate):
        raise ValueError("source_gate must be a SourceGate")
    return SourceGate(
        gate_id=gate.gate_id,
        status=gate.status,
        reason=gate.reason,
        evidence_refs=_unique_strings(
            (*gate.evidence_refs, *evidence_refs),
            field_name="source gate evidence refs",
        ),
        reason_codes=gate.reason_codes,
        source_identity=gate.source_identity,
        last_success_at=gate.last_success_at,
        data_date=gate.data_date,
        adjustment_mode=gate.adjustment_mode,
        error_refs=gate.error_refs,
    )


def _same_gate_semantics(left: SourceGate, right: SourceGate) -> bool:
    return (
        left.gate_id == right.gate_id
        and left.status == right.status
        and left.reason == right.reason
        and left.reason_codes == right.reason_codes
        and left.source_identity == right.source_identity
        and left.last_success_at == right.last_success_at
        and left.data_date == right.data_date
        and left.adjustment_mode == right.adjustment_mode
        and left.error_refs == right.error_refs
    )


def _canonical_source_gate_from_dict(value: Mapping[str, object]) -> SourceGate:
    status = value.get("status")
    try:
        evidence_status = EvidenceStatus(str(status))
    except ValueError as exc:
        raise ValueError("frozen fact input source gate status is invalid") from exc
    last_success_at = value.get("last_success_at")
    return SourceGate(
        gate_id=_identifier(value.get("gate_id"), "gate_id"),
        status=evidence_status,
        reason=_identifier(value.get("reason"), "reason"),
        evidence_refs=_string_sequence(value.get("evidence_refs"), "evidence_refs"),
        reason_codes=_string_sequence(value.get("reason_codes"), "reason_codes"),
        source_identity=_string_sequence(
            value.get("source_identity"), "source_identity"
        ),
        last_success_at=(
            None
            if last_success_at is None
            else _json_timestamp(last_success_at, "last_success_at")
        ),
        data_date=(
            None
            if value.get("data_date") is None
            else _iso_date(value.get("data_date"))
        ),
        adjustment_mode=(
            None
            if value.get("adjustment_mode") is None
            else _identifier(value.get("adjustment_mode"), "adjustment_mode")
        ),
        error_refs=_string_sequence(value.get("error_refs"), "error_refs"),
    )


def _string_sequence(value: object, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{field_name} must be a list")
    return _unique_strings(tuple(value), field_name=field_name)


def _frozen_fact_evidence_refs(
    *,
    facts: Sequence[DailyBarFact],
    input_manifest: FrozenRunInputManifest | None,
    universe_manifest: FrozenRunInputManifest,
) -> tuple[str, ...]:
    refs: list[str] = [f"universe-manifest:{universe_manifest.digest}"]
    if input_manifest is not None:
        refs.append(f"fact-input-manifest:{input_manifest.digest}")
    for fact in facts:
        refs.append(f"fact:{fact.fact_key}")
        assert fact.raw_content_hash is not None
        refs.append(f"raw:{fact.raw_content_hash}")
    return _unique_strings(refs, field_name="frozen fact evidence refs")


def _time_context_to_dict(time_context: TimeContext) -> dict[str, object]:
    return {
        "trade_date": time_context.trade_date.isoformat(),
        "session": time_context.session,
        "as_of": time_context.as_of.isoformat(),
        "checked_at": time_context.checked_at.isoformat(),
        "timezone": time_context.timezone,
        "calendar": {
            key: list(value)
            for key, value in sorted(time_context.calendar.sessions_by_date.items())
        },
    }


def _time_context_from_dict(value: Mapping[str, object]) -> TimeContext:
    raw_calendar = value.get("calendar")
    if not isinstance(raw_calendar, Mapping):
        raise ValueError("frozen fact input calendar is missing")
    calendar: dict[str, Sequence[str]] = {}
    for raw_date, sessions in raw_calendar.items():
        if not isinstance(raw_date, str) or not isinstance(sessions, (list, tuple)):
            raise ValueError("frozen fact input calendar is invalid")
        if any(not isinstance(session, str) for session in sessions):
            raise ValueError("frozen fact input calendar is invalid")
        calendar[raw_date] = tuple(sessions)
    timezone = value.get("timezone")
    if timezone != "Asia/Shanghai":
        raise ValueError("frozen fact input timezone must be Asia/Shanghai")
    return TimeContext(
        trade_date=date.fromisoformat(_iso_date(value.get("trade_date"))),
        session=_identifier(value.get("session"), "session"),
        as_of=_json_timestamp(value.get("as_of"), "as_of"),
        checked_at=_json_timestamp(value.get("checked_at"), "checked_at"),
        calendar=TradingCalendar(calendar),
        timezone="Asia/Shanghai",
    )


def _json_timestamp(value: object, field_name: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO timestamp") from exc
    return _aware_timestamp(parsed)


def _universe_date(value: object, field_name: str) -> date:
    if not isinstance(value, str):
        raise ValueError(f"point-in-time universe {field_name} is invalid")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"point-in-time universe {field_name} is invalid") from exc


def _universe_symbol(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("point-in-time universe member thscode is invalid")
    return value.strip().upper()


def _unique_strings(values: Sequence[str], *, field_name: str) -> tuple[str, ...]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field_name} must contain non-empty strings")
        if value not in seen:
            seen.add(value)
            result.append(value)
    return tuple(result)


def _raise_invalid_fact_payload() -> DailyBarFact:
    raise ValueError("frozen fact input item is invalid")


def _raise_invalid_source_observation_payload() -> Mapping[str, object]:
    raise ValueError("frozen source observation item is invalid")


__all__ = [
    "freeze_v2_fact_input",
    "frozen_v2_fact_input_from_payload",
    "MinimalV2PipelineResult",
    "run_frozen_v2_pipeline",
    "run_minimal_v2_pipeline",
    "source_gate_from_signal_input",
]
