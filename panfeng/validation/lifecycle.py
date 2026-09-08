from __future__ import annotations

from dataclasses import dataclass
import math
from collections.abc import Mapping, Sequence

from .artifacts import artifact_digest_matches, artifact_reference, json_payload
from .paper_evidence import paper_report_source_chain_valid


@dataclass(frozen=True)
class LifecyclePolicy:
    min_backtest_trades: int = 50
    min_oos_trades: int = 20
    min_paper_trades: int = 10
    min_profitable_samples: int = 2
    active_drawdown_limit: float = -0.10
    downgrade_drawdown_limit: float = -0.20
    pause_drawdown_limit: float = -0.30
    retire_drawdown_limit: float = -0.50
    retire_false_positive_rate: float = 0.60


@dataclass(frozen=True)
class LifecycleDecision:
    status: str
    reason_codes: tuple[str, ...]
    strategy_id: str | None = None
    strategy_version: str | None = None
    market_regime: str | None = None
    sector_stage: str | None = None
    setup: str | None = None
    position: str | None = None


@dataclass(frozen=True)
class ArtifactLifecycleDecision:
    """Lifecycle decision derived only from immutable evidence artifacts."""

    status: str
    reason_codes: tuple[str, ...]
    metrics: Mapping[str, int | float]
    source_artifacts: tuple[Mapping[str, str], ...]
    strategy_identity: Mapping[str, str] | None = None
    lifecycle_scope: Mapping[str, str] | None = None


def score_lifecycle(
    *,
    trades: int,
    oos_trades: int,
    max_drawdown: float,
    paper_trades: int = 0,
    profitable_samples: int = 0,
    false_positive_rate: float = 0.0,
    strategy_id: str | None = None,
    strategy_version: str | None = None,
    market_regime: str | None = None,
    sector_stage: str | None = None,
    setup: str | None = None,
    position: str | None = None,
    policy: LifecyclePolicy | None = None,
) -> LifecycleDecision:
    policy = policy or LifecyclePolicy()
    counts = (trades, oos_trades, paper_trades, profitable_samples)
    if any(
        isinstance(value, bool) or not isinstance(value, int) or value < 0
        for value in counts
    ):
        raise ValueError("trade counts must be non-negative")
    if not math.isfinite(max_drawdown) or max_drawdown > 0:
        raise ValueError("max_drawdown must be finite and non-positive")
    if (
        not math.isfinite(false_positive_rate)
        or false_positive_rate < 0
        or false_positive_rate > 1
    ):
        raise ValueError("false_positive_rate must be between 0 and 1")
    _validate_policy(policy)

    insufficient: list[str] = []
    if trades < policy.min_backtest_trades:
        insufficient.append("backtest_evidence")
    if oos_trades < policy.min_oos_trades:
        insufficient.append("oos_evidence")
    if paper_trades < policy.min_paper_trades:
        insufficient.append("paper_evidence")
    if profitable_samples < policy.min_profitable_samples:
        insufficient.append("profitable_samples")
    if insufficient:
        return LifecycleDecision(
            "candidate",
            tuple(insufficient),
            strategy_id=strategy_id,
            strategy_version=strategy_version,
            market_regime=market_regime,
            sector_stage=sector_stage,
            setup=setup,
            position=position,
        )

    if (
        false_positive_rate >= policy.retire_false_positive_rate
        or max_drawdown <= policy.retire_drawdown_limit
    ):
        return _decision(
            "retired",
            ("retirement_triggered",),
            strategy_id,
            strategy_version,
            market_regime,
            sector_stage,
            setup,
            position,
        )
    if max_drawdown <= policy.pause_drawdown_limit:
        return _decision(
            "paused",
            ("drawdown_limit",),
            strategy_id,
            strategy_version,
            market_regime,
            sector_stage,
            setup,
            position,
        )
    if max_drawdown <= policy.downgrade_drawdown_limit:
        return _decision(
            "downgraded",
            ("drawdown_warning",),
            strategy_id,
            strategy_version,
            market_regime,
            sector_stage,
            setup,
            position,
        )
    if max_drawdown <= policy.active_drawdown_limit:
        return _decision(
            "downgraded",
            ("drawdown_warning",),
            strategy_id,
            strategy_version,
            market_regime,
            sector_stage,
            setup,
            position,
        )
    return _decision(
        "active",
        (),
        strategy_id,
        strategy_version,
        market_regime,
        sector_stage,
        setup,
        position,
    )


def evaluate_lifecycle_artifacts(
    *,
    backtest_report: Mapping[str, object],
    oos_report: Mapping[str, object],
    paper_report: Mapping[str, object],
    policy: LifecyclePolicy | None = None,
) -> ArtifactLifecycleDecision:
    """Diagnose mappings without treating caller-signed values as promotable."""

    decision = _evaluate_verified_lifecycle_artifacts(
        backtest_report=backtest_report,
        oos_report=oos_report,
        paper_report=paper_report,
        policy=policy,
    )
    return ArtifactLifecycleDecision(
        status="candidate",
        reason_codes=tuple(
            _unique_reason_codes(
                (*decision.reason_codes, "persisted_artifact_validation_required")
            )
        ),
        metrics=decision.metrics,
        source_artifacts=decision.source_artifacts,
        strategy_identity=decision.strategy_identity,
        lifecycle_scope=decision.lifecycle_scope,
    )


def _evaluate_verified_lifecycle_artifacts(
    *,
    backtest_report: Mapping[str, object],
    oos_report: Mapping[str, object],
    paper_report: Mapping[str, object],
    policy: LifecyclePolicy | None = None,
    require_paper_preregistration_binding: bool = False,
    expected_paper_preregistration_artifact: Mapping[str, object] | None = None,
) -> ArtifactLifecycleDecision:
    """Score only after the lifecycle CLI has verified persisted paths."""

    policy = policy or LifecyclePolicy()
    backtest = _evaluation_artifact(backtest_report, "backtest")
    oos = _evaluation_artifact(oos_report, "oos")
    paper = _paper_artifact(
        paper_report,
        require_preregistration_binding=require_paper_preregistration_binding,
        expected_preregistration_artifact=expected_paper_preregistration_artifact,
    )
    evidence_reason_codes = [
        *backtest.reason_codes,
        *oos.reason_codes,
        *paper.reason_codes,
    ]
    strategy_identity = _common_strategy_identity(backtest, oos, paper)
    if strategy_identity is None:
        evidence_reason_codes.append("strategy_identity_mismatch")
    lifecycle_scope = _common_lifecycle_scope(backtest, oos, paper)
    if lifecycle_scope is None:
        evidence_reason_codes.append("lifecycle_scope_mismatch")
    metrics = {
        "trades": backtest.trades,
        "oos_trades": oos.trades,
        "paper_trades": paper.trades,
        "profitable_samples": (
            backtest.profitable_samples
            + oos.profitable_samples
            + paper.profitable_samples
        ),
        "max_drawdown": min(
            backtest.max_drawdown, oos.max_drawdown, paper.max_drawdown
        ),
        "false_positive_rate": max(
            backtest.false_positive_rate,
            oos.false_positive_rate,
            paper.false_positive_rate,
        ),
        "paper_inventory": paper.paper_inventory_count,
        "paper_pending": paper.paper_pending_count,
        "paper_ambiguous": paper.paper_ambiguous_count,
        "paper_missed": paper.paper_missed_count,
        "paper_blocked": paper.paper_blocked_count,
        "paper_invalid": paper.paper_invalid_count,
    }
    scored = score_lifecycle(
        trades=backtest.trades,
        oos_trades=oos.trades,
        paper_trades=paper.trades,
        profitable_samples=int(metrics["profitable_samples"]),
        max_drawdown=float(metrics["max_drawdown"]),
        false_positive_rate=float(metrics["false_positive_rate"]),
        strategy_id=(strategy_identity or {}).get("strategy_id"),
        strategy_version=(strategy_identity or {}).get("strategy_version"),
        market_regime=(lifecycle_scope or {}).get("market_regime"),
        sector_stage=(lifecycle_scope or {}).get("sector_stage"),
        setup=(lifecycle_scope or {}).get("setup"),
        position=(lifecycle_scope or {}).get("position"),
        policy=policy,
    )
    if paper.unsettled_count:
        evidence_reason_codes.append("unsettled_paper_evidence")
    if evidence_reason_codes:
        return ArtifactLifecycleDecision(
            status="candidate",
            reason_codes=tuple(
                _unique_reason_codes((*evidence_reason_codes, *scored.reason_codes))
            ),
            metrics=metrics,
            source_artifacts=tuple(
                item
                for item in (backtest.reference, oos.reference, paper.reference)
                if item is not None
            ),
            strategy_identity=strategy_identity,
            lifecycle_scope=lifecycle_scope,
        )
    return ArtifactLifecycleDecision(
        status=scored.status,
        reason_codes=scored.reason_codes,
        metrics=metrics,
        source_artifacts=tuple(
            item
            for item in (backtest.reference, oos.reference, paper.reference)
            if item is not None
        ),
        strategy_identity=strategy_identity,
        lifecycle_scope=lifecycle_scope,
    )


@dataclass(frozen=True)
class _ArtifactMetrics:
    trades: int = 0
    profitable_samples: int = 0
    max_drawdown: float = 0.0
    false_positive_count: int = 0
    false_positive_rate: float = 0.0
    unsettled_count: int = 0
    paper_inventory_count: int = 0
    paper_pending_count: int = 0
    paper_ambiguous_count: int = 0
    paper_missed_count: int = 0
    paper_blocked_count: int = 0
    paper_invalid_count: int = 0
    reason_codes: tuple[str, ...] = ()
    reference: Mapping[str, str] | None = None
    strategy_identity: Mapping[str, str] | None = None
    lifecycle_scope: Mapping[str, str] | None = None


def _evaluation_artifact(
    report: Mapping[str, object], expected_mode: str
) -> _ArtifactMetrics:
    payload, reason, reference = _verified_artifact(report, expected_mode)
    if payload is None:
        return _ArtifactMetrics(reason_codes=(reason,))
    if _integrity_status(payload) != "ready":
        return _ArtifactMetrics(
            reason_codes=(f"{expected_mode}_data_integrity_blocked",),
            reference=reference,
        )
    strategy_identity = _artifact_strategy_identity(payload)
    if strategy_identity is None:
        return _ArtifactMetrics(
            reason_codes=(f"{expected_mode}_strategy_identity_missing",),
            reference=reference,
        )
    lifecycle_scope = _artifact_lifecycle_scope(payload)
    aggregate_scope = _aggregate_scope_not_promotable(payload)
    evaluation = (
        {}
        if payload.get("source_mode") == "split"
        else _mapping(payload.get("evaluation"))
    )
    legacy_performance = _legacy_performance(payload, expected_mode)
    if not evaluation and not legacy_performance:
        return _ArtifactMetrics(
            reason_codes=(f"{expected_mode}_evaluation_missing",),
            reference=reference,
        )
    try:
        trades = _non_negative_int(
            evaluation.get("trades", legacy_performance.get("trade_count")),
            "evaluation.trades",
        )
        profitable_samples = _non_negative_int(
            evaluation.get("profitable_samples", 0), "evaluation.profitable_samples"
        )
        max_drawdown = _drawdown(
            evaluation.get(
                "max_drawdown",
                _legacy_drawdown(legacy_performance.get("max_drawdown_pct", 0.0)),
            )
        )
        false_positive_count = _non_negative_int(
            evaluation.get(
                "false_positive_count",
                _mapping(payload.get("outcome_counts")).get("false_positive", 0),
            ),
            "evaluation.false_positive_count",
        )
        false_positive_rate = _stage_false_positive_rate(
            evaluation.get("false_positive_rate"),
            false_positive_count=false_positive_count,
            trades=trades,
        )
    except ValueError:
        return _ArtifactMetrics(
            reason_codes=(f"{expected_mode}_evaluation_invalid",),
            reference=reference,
        )
    return _ArtifactMetrics(
        trades=trades,
        profitable_samples=profitable_samples,
        max_drawdown=max_drawdown,
        false_positive_count=false_positive_count,
        false_positive_rate=false_positive_rate,
        reason_codes=(
            (
                "aggregate_lifecycle_scope_not_promotable",
                f"{expected_mode}_lifecycle_scope_missing",
            )
            if aggregate_scope
            else (f"{expected_mode}_lifecycle_scope_missing",)
            if lifecycle_scope is None
            else ()
        ),
        reference=reference,
        strategy_identity=strategy_identity,
        lifecycle_scope=lifecycle_scope,
    )


def _paper_artifact(
    report: Mapping[str, object],
    *,
    require_preregistration_binding: bool = False,
    expected_preregistration_artifact: Mapping[str, object] | None = None,
) -> _ArtifactMetrics:
    payload, reason, reference = _verified_artifact(report, "paper")
    if payload is None:
        return _ArtifactMetrics(reason_codes=(reason,))
    inventory_count = _system_daily_inventory_count(payload)
    if inventory_count is not None:
        return _ArtifactMetrics(
            paper_inventory_count=inventory_count,
            reason_codes=("paper_system_inventory_not_strategy_attributed",),
            reference=reference,
        )
    observations = payload.get("observations")
    if not isinstance(observations, Sequence) or isinstance(observations, (str, bytes)):
        return _ArtifactMetrics(
            reason_codes=("paper_observations_missing",), reference=reference
        )
    strategy_identity = _artifact_strategy_identity(payload)
    lifecycle_scope = _artifact_lifecycle_scope(payload)
    source_decisions = _paper_source_decisions(payload.get("source_decisions"))
    settlement_digests = _paper_settlement_digests(payload.get("settlement_artifacts"))
    provenance_valid = (
        payload.get("schema_version") == 2
        and payload.get("producer") == "tools.paper_report"
        and strategy_identity is not None
        and source_decisions is not None
        and settlement_digests is not None
        and (
            not require_preregistration_binding
            or _paper_preregistration_binding(payload)
            == _mapping(expected_preregistration_artifact)
        )
        and paper_report_source_chain_valid(payload)
    )
    trades = 0
    profitable_samples = 0
    false_positive_count = 0
    unsettled_count = 0
    invalid_count = 0
    blocked_count = 0
    pending_count = 0
    ambiguous_count = 0
    missed_count = 0
    provenance_error = not provenance_valid
    for observation in observations:
        if not isinstance(observation, Mapping):
            invalid_count += 1
            continue
        classification = observation.get("classification")
        outcome = _mapping(observation.get("forward_window")).get("outcome")
        if classification == "data_blocked":
            blocked_count += 1
        elif classification == "invalid":
            invalid_count += 1
        elif classification == "paper_trade":
            if observation.get("settlement_status") == "pending":
                pending_count += 1
            elif outcome == "ambiguous":
                ambiguous_count += 1
            elif outcome == "missed":
                missed_count += 1
        if not provenance_valid or not _paper_observation_provenance_valid(
            observation,
            source_decisions or set(),
            settlement_digests or set(),
            strategy_identity,
            lifecycle_scope,
        ):
            invalid_count += 1
            provenance_error = True
            continue
        if classification == "data_blocked":
            continue
        if classification == "invalid":
            continue
        if classification != "paper_trade":
            continue
        if not _linked_paper_observation(observation):
            invalid_count += 1
            continue
        settlement_status = observation.get("settlement_status")
        if settlement_status == "pending":
            unsettled_count += 1
            continue
        if settlement_status != "settled":
            invalid_count += 1
            continue
        if observation.get("promotion_eligible") is not True:
            if (
                _mapping(observation.get("forward_window")).get("outcome")
                == "ambiguous"
            ):
                unsettled_count += 1
            continue
        trades += 1
        forward_window = _mapping(observation.get("forward_window"))
        outcome = forward_window.get("outcome")
        if outcome == "profitable":
            profitable_samples += 1
        elif outcome == "false_positive":
            false_positive_count += 1
    reasons: list[str] = []
    if provenance_error:
        reasons.append("paper_provenance_invalid")
    if invalid_count:
        reasons.append("unlinked_or_invalid_paper_evidence")
    if blocked_count:
        reasons.append("blocked_paper_evidence")
    if lifecycle_scope is None:
        reasons.append("paper_lifecycle_scope_missing")
    return _ArtifactMetrics(
        trades=trades,
        profitable_samples=profitable_samples,
        false_positive_count=false_positive_count,
        false_positive_rate=_false_positive_rate(false_positive_count, trades),
        unsettled_count=unsettled_count,
        paper_pending_count=pending_count,
        paper_ambiguous_count=ambiguous_count,
        paper_missed_count=missed_count,
        paper_blocked_count=blocked_count,
        paper_invalid_count=invalid_count,
        reason_codes=tuple(reasons),
        reference=reference,
        strategy_identity=strategy_identity,
        lifecycle_scope=lifecycle_scope,
    )


def _verified_artifact(
    report: Mapping[str, object], expected_mode: str
) -> tuple[dict[str, object] | None, str, Mapping[str, str] | None]:
    try:
        payload = json_payload(report)
        if payload.get("mode") != expected_mode:
            return None, f"{expected_mode}_artifact_mode_mismatch", None
        if (
            payload.get("research_only") is not True
            or payload.get("offline") is not True
        ):
            return None, f"{expected_mode}_artifact_safety_flags_invalid", None
        reference = artifact_reference(payload)
        if not artifact_digest_matches(payload):
            return None, "artifact_digest_mismatch", reference
    except ValueError:
        return None, f"{expected_mode}_artifact_invalid", None
    return payload, "", reference


def _linked_paper_observation(observation: Mapping[str, object]) -> bool:
    source = _mapping(observation.get("source_decision"))
    action = _mapping(observation.get("canonical_action"))
    identity = _mapping(observation.get("action_plan_identity"))
    evidence_refs = observation.get("evidence_refs")
    forward_window = _mapping(observation.get("forward_window"))
    signal_at = observation.get("signal_at")
    return (
        _non_empty_text(source.get("report_id"))
        and _non_empty_text(source.get("decision_bundle_digest"))
        and _non_empty_text(source.get("input_manifest_hash"))
        and _non_empty_text(action.get("action_type"))
        and _non_empty_text(identity.get("object_id"))
        and isinstance(identity.get("version"), int)
        and not isinstance(identity.get("version"), bool)
        and isinstance(evidence_refs, Sequence)
        and not isinstance(evidence_refs, (str, bytes))
        and any(_non_empty_text(item) for item in evidence_refs)
        and observation.get("source_gate_status") == "ready"
        and observation.get("data_integrity_status") == "ready"
        and _non_empty_text(signal_at)
        and forward_window.get("status") == observation.get("settlement_status")
        and forward_window.get("start") is not None
        and forward_window.get("end") is not None
        and observation.get("live_order_calls") == 0
    )


def _paper_source_decisions(
    value: object,
) -> set[tuple[str, str, str, str, str]] | None:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return None
    result: set[tuple[str, str, str, str, str]] = set()
    for item in value:
        if not isinstance(item, Mapping):
            return None
        source = _mapping(item)
        identity = _mapping(source.get("strategy_identity"))
        try:
            key = (
                _required_text(source.get("report_id"), "report_id"),
                _required_text(
                    source.get("decision_bundle_digest"),
                    "decision_bundle_digest",
                ),
                _required_text(
                    source.get("input_manifest_hash"), "input_manifest_hash"
                ),
                _required_text(identity.get("strategy_id"), "strategy_id"),
                _required_text(identity.get("strategy_version"), "strategy_version"),
            )
        except ValueError:
            return None
        if key in result:
            return None
        result.add(key)
    return result


def _paper_settlement_digests(value: object) -> set[str] | None:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return None
    result: set[str] = set()
    for item in value:
        if not isinstance(item, Mapping):
            return None
        digest = item.get("artifact_digest")
        if not _non_empty_text(digest) or digest in result:
            return None
        result.add(str(digest))
    return result


def _paper_preregistration_binding(
    payload: Mapping[str, object],
) -> Mapping[str, object] | None:
    binding = _mapping(payload.get("preregistration_artifact"))
    if not binding:
        return None
    source_decisions = payload.get("source_decisions")
    if not isinstance(source_decisions, Sequence) or isinstance(
        source_decisions, (str, bytes)
    ):
        return None
    if not source_decisions:
        return None
    for source in source_decisions:
        if not isinstance(source, Mapping):
            return None
        if _mapping(source.get("preregistration_artifact")) != binding:
            return None
    return binding


def _paper_observation_provenance_valid(
    observation: Mapping[str, object],
    source_decisions: set[tuple[str, str, str, str, str]],
    settlement_digests: set[str],
    strategy_identity: Mapping[str, str] | None,
    lifecycle_scope: Mapping[str, str] | None,
) -> bool:
    if strategy_identity is None or lifecycle_scope is None:
        return False
    source = _mapping(observation.get("source_decision"))
    observation_identity = _mapping(observation.get("strategy_identity"))
    try:
        source_key = (
            _required_text(source.get("report_id"), "report_id"),
            _required_text(
                source.get("decision_bundle_digest"), "decision_bundle_digest"
            ),
            _required_text(source.get("input_manifest_hash"), "input_manifest_hash"),
            _required_text(observation_identity.get("strategy_id"), "strategy_id"),
            _required_text(
                observation_identity.get("strategy_version"), "strategy_version"
            ),
        )
    except ValueError:
        return False
    if source_key not in source_decisions:
        return False
    if dict(observation_identity) != dict(strategy_identity):
        return False
    if _mapping(observation.get("lifecycle_scope")) != dict(lifecycle_scope):
        return False
    if observation.get("settlement_status") == "settled":
        digest = observation.get("settlement_artifact_digest")
        if not isinstance(digest, str) or digest not in settlement_digests:
            return False
    return True


def _artifact_strategy_identity(
    payload: Mapping[str, object],
) -> dict[str, str] | None:
    identity = _mapping(payload.get("strategy_identity"))
    strategy_id = identity.get("strategy_id")
    strategy_version = identity.get("strategy_version")
    if not _non_empty_text(strategy_id) or not _non_empty_text(strategy_version):
        return None
    return {
        "strategy_id": str(strategy_id).strip(),
        "strategy_version": str(strategy_version).strip(),
    }


def _artifact_lifecycle_scope(
    payload: Mapping[str, object],
) -> dict[str, str] | None:
    scope = _mapping(payload.get("lifecycle_scope"))
    fields = ("market_regime", "sector_stage", "setup", "position")
    if any(not _non_empty_text(scope.get(field)) for field in fields):
        return None
    return {field: str(scope[field]).strip() for field in fields}


def _aggregate_scope_not_promotable(payload: Mapping[str, object]) -> bool:
    scope = _mapping(payload.get("validation_scope"))
    return scope.get("kind") == "aggregate" and scope.get("promotion_eligible") is False


def _system_daily_inventory_count(payload: Mapping[str, object]) -> int | None:
    scope = _mapping(payload.get("paper_evidence_scope"))
    if scope != {
        "kind": "system_daily_report_inventory",
        "strategy_attribution": "unavailable",
    }:
        return None
    inventory = payload.get("source_inventory")
    if not isinstance(inventory, Sequence) or isinstance(inventory, (str, bytes)):
        return 0
    return len(inventory)


def _common_strategy_identity(
    *artifacts: _ArtifactMetrics,
) -> dict[str, str] | None:
    identities = [artifact.strategy_identity for artifact in artifacts]
    if any(identity is None for identity in identities):
        return None
    keys = {
        (
            identity["strategy_id"],
            identity["strategy_version"],
        )
        for identity in identities
        if identity is not None
    }
    if len(keys) != 1:
        return None
    strategy_id, strategy_version = next(iter(keys))
    return {
        "strategy_id": strategy_id,
        "strategy_version": strategy_version,
    }


def _common_lifecycle_scope(
    *artifacts: _ArtifactMetrics,
) -> dict[str, str] | None:
    scopes = [artifact.lifecycle_scope for artifact in artifacts]
    if any(scope is None for scope in scopes):
        return None
    keys = {
        (
            scope["market_regime"],
            scope["sector_stage"],
            scope["setup"],
            scope["position"],
        )
        for scope in scopes
        if scope is not None
    }
    if len(keys) != 1:
        return None
    market_regime, sector_stage, setup, position = next(iter(keys))
    return {
        "market_regime": market_regime,
        "sector_stage": sector_stage,
        "setup": setup,
        "position": position,
    }


def _integrity_status(payload: Mapping[str, object]) -> str:
    status = _mapping(payload.get("data_integrity")).get("status")
    if isinstance(status, str):
        return status
    return "ready" if "source_content_digest" in payload else "unknown"


def _legacy_performance(
    payload: Mapping[str, object], expected_mode: str
) -> dict[str, object]:
    direct = (
        {}
        if payload.get("source_mode") == "split"
        else _mapping(payload.get("performance"))
    )
    if direct:
        return direct
    segments = payload.get("segments")
    if not isinstance(segments, Sequence) or isinstance(segments, (str, bytes)):
        return {}
    expected_label = "in_sample" if expected_mode == "backtest" else "out_of_sample"
    candidates = [
        _mapping(item)
        for item in segments
        if isinstance(item, Mapping) and item.get("label") == expected_label
    ]
    if not candidates:
        return {}
    performances = [_mapping(item.get("performance")) for item in candidates]
    if not all(performances):
        return {}
    if expected_mode == "oos":
        return performances[0]
    trade_count = sum(
        _non_negative_int(item.get("trade_count"), "performance.trade_count")
        for item in performances
    )
    drawdown_values = [
        _legacy_drawdown(item.get("max_drawdown_pct", 0.0)) for item in performances
    ]
    return {
        "trade_count": trade_count,
        "max_drawdown_pct": -min(drawdown_values) * 100.0,
    }


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _non_negative_int(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _drawdown(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("max_drawdown must be a finite number")
    result = float(value)
    if not math.isfinite(result) or result > 0:
        raise ValueError("max_drawdown must be finite and non-positive")
    return result


def _legacy_drawdown(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("max_drawdown_pct must be a finite number")
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError("max_drawdown_pct must be finite and non-negative")
    return -result / 100.0


def _false_positive_rate(false_positives: int, trades: int) -> float:
    return false_positives / trades if trades else 0.0


def _stage_false_positive_rate(
    value: object, *, false_positive_count: int, trades: int
) -> float:
    if value is None:
        return _false_positive_rate(false_positive_count, trades)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("false_positive_rate must be numeric")
    result = float(value)
    if not math.isfinite(result) or not 0 <= result <= 1:
        raise ValueError("false_positive_rate must be between 0 and 1")
    derived = _false_positive_rate(false_positive_count, trades)
    return max(result, derived)


def _non_empty_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _required_text(value: object, field: str) -> str:
    if not _non_empty_text(value):
        raise ValueError(f"{field} must be a non-empty string")
    return str(value).strip()


def _unique_reason_codes(values: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))


def _validate_policy(policy: LifecyclePolicy) -> None:
    count_thresholds = (
        policy.min_backtest_trades,
        policy.min_oos_trades,
        policy.min_paper_trades,
        policy.min_profitable_samples,
    )
    if any(
        isinstance(value, bool) or not isinstance(value, int) or value < 0
        for value in count_thresholds
    ):
        raise ValueError("policy trade thresholds must be non-negative integers")
    drawdown_thresholds = (
        policy.retire_drawdown_limit,
        policy.pause_drawdown_limit,
        policy.downgrade_drawdown_limit,
        policy.active_drawdown_limit,
    )
    if any(not math.isfinite(value) or value > 0 for value in drawdown_thresholds):
        raise ValueError("policy drawdown limits must be finite and non-positive")
    if drawdown_thresholds != tuple(sorted(drawdown_thresholds)):
        raise ValueError("policy drawdown limits must be ordered")
    if (
        not math.isfinite(policy.retire_false_positive_rate)
        or not 0 <= policy.retire_false_positive_rate <= 1
    ):
        raise ValueError("policy false-positive threshold must be between 0 and 1")


def _decision(
    status: str,
    reason_codes: tuple[str, ...],
    strategy_id: str | None,
    strategy_version: str | None,
    market_regime: str | None,
    sector_stage: str | None,
    setup: str | None,
    position: str | None,
) -> LifecycleDecision:
    return LifecycleDecision(
        status,
        reason_codes,
        strategy_id=strategy_id,
        strategy_version=strategy_version,
        market_regime=market_regime,
        sector_stage=sector_stage,
        setup=setup,
        position=position,
    )
