"""Paper observations derived only from immutable v2 decision bundles."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date, datetime
import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Any

from panfeng.contracts import (
    BUY_DIRECTION_ACTIONS,
    SELL_DIRECTION_ACTIONS,
    StrategyCandidate,
)
from panfeng.reports.decision_bundle import (
    DecisionBundle,
    build_decision_bundle,
)
from panfeng.reports.artifacts import validate_report_id, validate_review_id

from .artifacts import (
    artifact_digest_matches,
    artifact_reference,
    finalize_artifact,
    json_payload,
)
from .preregistration import load_preregistration_binding


FORWARD_FREEZE_DATE = date(2026, 9, 2)
_TRADE_ACTIONS = BUY_DIRECTION_ACTIONS | SELL_DIRECTION_ACTIONS
_VALID_OUTCOMES = frozenset(
    {"profitable", "loss", "false_positive", "missed", "ambiguous"}
)
_PROMOTION_OUTCOMES = frozenset({"profitable", "loss", "false_positive"})
_REVIEW_OUTCOMES = {
    "confirmed": "profitable",
    "false_positive": "false_positive",
    "ambiguous": "ambiguous",
}


def build_paper_report_from_decision_reports(
    reports: Sequence[Mapping[str, object]],
    *,
    settlement_reports: Sequence[Mapping[str, object]] = (),
) -> dict[str, object]:
    """Derive a deterministic paper artifact without accepting manual orders."""

    source_bundles = tuple(_validated_bundle(report) for report in reports)
    if not source_bundles:
        raise ValueError("at least one decision report is required")

    ordered = tuple(
        sorted(source_bundles, key=lambda item: (item.report_id, item.digest()))
    )
    report_digests: dict[str, str] = {}
    for bundle in ordered:
        digest = bundle.digest()
        existing = report_digests.get(bundle.report_id)
        if existing is not None:
            if existing == digest:
                raise ValueError("duplicate decision report evidence")
            raise ValueError("decision report ID has conflicting content")
        report_digests[bundle.report_id] = digest

    settlements = _settlement_index(settlement_reports)
    observations = [_observation(bundle, settlements) for bundle in ordered]
    strategy_identities = {
        _strategy_key(identity)
        for observation in observations
        if (identity := _mapping(observation.get("strategy_identity")))
    }
    if len(strategy_identities) > 1:
        raise ValueError("paper decisions must share one strategy identity")
    strategy_identity = (
        _strategy_identity_dict(next(iter(strategy_identities)))
        if strategy_identities
        else None
    )
    lifecycle_scopes = {
        _lifecycle_scope_key(scope)
        for observation in observations
        if (scope := _mapping(observation.get("lifecycle_scope")))
    }
    if len(lifecycle_scopes) > 1:
        raise ValueError("paper decisions must share one lifecycle scope")
    lifecycle_scope = (
        _lifecycle_scope_dict(next(iter(lifecycle_scopes)))
        if lifecycle_scopes
        else None
    )
    preregistration_artifact = _common_preregistration_binding(ordered)
    source_refs = [_source_decision_reference(bundle) for bundle in ordered]
    settlement_refs = sorted(
        (
            artifact_reference(report)
            for report in settlement_reports
            if artifact_digest_matches(report)
        ),
        key=lambda item: (
            item["report_id"],
            item["artifact_digest"],
            item["input_manifest_hash"],
        ),
    )
    source_decision_artifacts = [bundle.to_dict() for bundle in ordered]
    settlement_evidence_artifacts = sorted(
        (json_payload(report) for report in settlement_reports),
        key=lambda item: (
            str(item.get("report_id", "")),
            str(item.get("artifact_digest", "")),
            str(item.get("input_manifest_hash", "")),
        ),
    )
    input_manifest_hash = _canonical_manifest_hash(
        {
            "source_decisions": source_refs,
            "settlement_artifacts": settlement_refs,
        }
    )
    classifications = Counter(
        str(observation["classification"]) for observation in observations
    )
    settled = sum(
        observation["promotion_eligible"] is True for observation in observations
    )
    payload: dict[str, object] = {
        "report_id": f"paper:{input_manifest_hash[7:23]}",
        "input_manifest_hash": input_manifest_hash,
        "research_only": True,
        "offline": True,
        "schema_version": 2,
        "producer": "tools.paper_report",
        "mode": "paper",
        "strategy_identity": strategy_identity,
        "lifecycle_scope": lifecycle_scope,
        "source_decisions": source_refs,
        "settlement_artifacts": settlement_refs,
        "source_decision_artifacts": source_decision_artifacts,
        "settlement_evidence_artifacts": settlement_evidence_artifacts,
        "observations": observations,
        "classification_counts": dict(sorted(classifications.items())),
        "promotion_paper_trade_count": settled,
        "false_positive": sum(
            _mapping(observation.get("forward_window")).get("outcome")
            == "false_positive"
            for observation in observations
            if observation["promotion_eligible"] is True
        ),
    }
    if preregistration_artifact is not None:
        payload["preregistration_artifact"] = preregistration_artifact
    return finalize_artifact(payload)


def revalidate_decision_preregistration_bindings(
    reports: Sequence[Mapping[str, object]],
    *,
    preregistration_path: str | Path | None,
    project_root: str | Path,
) -> dict[str, object] | None:
    """Bind all registered decisions to one freshly read preregistration artifact."""

    bindings = [
        _decision_preregistration_binding(_validated_bundle(report).to_dict())
        for report in reports
    ]
    present = [binding for binding in bindings if binding is not None]
    if not present:
        if preregistration_path is not None:
            raise ValueError("legacy decisions cannot bind preregistration")
        return None
    if len(present) != len(bindings) or any(
        binding != present[0] for binding in present
    ):
        raise ValueError("preregistration binding mismatch")
    if preregistration_path is None:
        raise ValueError("bound decision evidence requires --preregistration-artifact")
    actual = load_preregistration_binding(
        preregistration_path,
        project_root=project_root,
        expected_sha256=_text(
            present[0].get("sha256"), "preregistration_artifact.sha256"
        ),
    ).reference()
    if actual != present[0]:
        raise ValueError("preregistration binding mismatch")
    return actual


def paper_report_source_chain_valid(report: Mapping[str, object]) -> bool:
    """Revalidate the complete decision and settlement chain embedded in paper evidence."""

    try:
        payload = json_payload(report)
        observations = _strict_mapping_sequence(
            payload.get("observations"), "observations"
        )
        decision_artifacts = _strict_mapping_sequence(
            payload.get("source_decision_artifacts"),
            "source_decision_artifacts",
        )
        settlement_artifacts = _strict_mapping_sequence(
            payload.get("settlement_evidence_artifacts"),
            "settlement_evidence_artifacts",
        )
        bundles = tuple(_validated_bundle(item) for item in decision_artifacts)
        if len({bundle.report_id for bundle in bundles}) != len(bundles):
            return False
        inventory_scope = _mapping(payload.get("paper_evidence_scope")) == {
            "kind": "system_daily_report_inventory",
            "strategy_attribution": "unavailable",
        }
        if inventory_scope and not bundles:
            preregistration_artifact = (
                _decision_preregistration_binding(payload)
                if payload.get("preregistration_artifact") is not None
                else None
            )
        else:
            preregistration_artifact = _common_preregistration_binding(bundles)
        source_refs = [_source_decision_reference(bundle) for bundle in bundles]
        declared_source_refs = list(
            _strict_mapping_sequence(
                payload.get("source_decisions"), "source_decisions"
            )
        )
        if declared_source_refs != source_refs:
            return False
        if _optional_mapping(payload.get("preregistration_artifact")) != (
            preregistration_artifact
        ):
            return False
        scopes = {
            _lifecycle_scope_key(scope)
            for bundle in bundles
            if (scope := _decision_lifecycle_scope(bundle.to_dict())) is not None
        }
        if bundles and (
            len(scopes) != 1
            or _mapping(payload.get("lifecycle_scope"))
            != _lifecycle_scope_dict(next(iter(scopes)))
        ):
            return False

        settlement_index = _settlement_index(settlement_artifacts)
        settlement_refs = sorted(
            (artifact_reference(item) for item in settlement_artifacts),
            key=lambda item: (
                item["report_id"],
                item["artifact_digest"],
                item["input_manifest_hash"],
            ),
        )
        declared_settlement_refs = list(
            _strict_mapping_sequence(
                payload.get("settlement_artifacts"), "settlement_artifacts"
            )
        )
        if declared_settlement_refs != settlement_refs:
            return False
        input_manifest_hash = _sha256_text(payload.get("input_manifest_hash"))
        report_id = _text(payload.get("report_id"), "report_id")
        report_prefix = "paper-empty" if inventory_scope else "paper"
        if report_id != f"{report_prefix}:{input_manifest_hash[7:23]}":
            return False
        if not inventory_scope and input_manifest_hash != _canonical_manifest_hash(
            {
                "source_decisions": source_refs,
                "settlement_artifacts": settlement_refs,
            }
        ):
            return False
        if len(observations) != len(bundles):
            return False

        expected_sources = {
            (
                bundle.report_id,
                f"sha256:{bundle.digest()}",
                bundle.input_manifest_hash,
            )
            for bundle in bundles
        }
        observed_sources: set[tuple[str, str, str]] = set()
        used_settlements: set[tuple[str, str, str, str, int]] = set()
        for observation in observations:
            source = _mapping(observation.get("source_decision"))
            source_key = (
                _text(source.get("report_id"), "source_decision.report_id"),
                _text(
                    source.get("decision_bundle_digest"),
                    "source_decision.decision_bundle_digest",
                ),
                _text(
                    source.get("input_manifest_hash"),
                    "source_decision.input_manifest_hash",
                ),
            )
            if source_key in observed_sources:
                return False
            observed_sources.add(source_key)
            if observation.get("settlement_status") != "settled":
                if observation.get("settlement_artifact_digest") is not None:
                    return False
                continue
            identity = _mapping(observation.get("action_plan_identity"))
            settlement_key = _settlement_key_from_values(source, identity)
            settlement = settlement_index.get(settlement_key)
            if settlement is None:
                return False
            if (
                observation.get("settlement_artifact_digest")
                != settlement.get("settlement_artifact_digest")
                or observation.get("signal_at") != settlement.get("signal_at")
                or _mapping(observation.get("forward_window"))
                != _mapping(settlement.get("forward_window"))
                or _mapping(observation.get("market_data_evidence"))
                != _mapping(settlement.get("market_data_evidence"))
                or _mapping(observation.get("strategy_identity"))
                != _mapping(settlement.get("strategy_identity"))
                or _mapping(observation.get("lifecycle_scope"))
                != _mapping(settlement.get("lifecycle_scope"))
                or _optional_mapping(observation.get("preregistration_artifact"))
                != _optional_mapping(settlement.get("preregistration_artifact"))
            ):
                return False
            used_settlements.add(settlement_key)
        return observed_sources == expected_sources and used_settlements == set(
            settlement_index
        )
    except (TypeError, ValueError):
        return False


def validate_persisted_paper_review_chain(
    report: Mapping[str, object],
    *,
    project_root: str | Path,
    expected_preregistration_artifact: Mapping[str, object] | None = None,
) -> None:
    """Re-read every review behind a persisted paper report."""

    payload = json_payload(report)
    if not artifact_digest_matches(payload) or not paper_report_source_chain_valid(
        payload
    ):
        raise ValueError("paper source chain is invalid")
    if expected_preregistration_artifact is not None and _optional_mapping(
        payload.get("preregistration_artifact")
    ) != _mapping(expected_preregistration_artifact):
        raise ValueError("paper preregistration binding mismatch")
    settlements = _strict_mapping_sequence(
        payload.get("settlement_evidence_artifacts"),
        "settlement_evidence_artifacts",
    )
    decisions = _strict_mapping_sequence(
        payload.get("source_decision_artifacts"),
        "source_decision_artifacts",
    )
    for settlement in settlements:
        validate_persisted_settlement_review(
            settlement,
            project_root=project_root,
            source_decisions=decisions,
        )


def validate_persisted_settlement_review(
    settlement_report: Mapping[str, object],
    *,
    project_root: str | Path,
    source_decisions: Sequence[Mapping[str, object]],
) -> None:
    """Validate a settlement against its immutable review bundle on disk."""

    payload = json_payload(settlement_report)
    _settlement_index((payload,))
    market_data_evidence = _market_data_evidence(payload.get("market_data_evidence"))
    review_artifact = _settlement_review_artifact(
        payload.get("review_artifact"),
        market_data_evidence=market_data_evidence,
    )
    root = Path(project_root).resolve()
    daily_root = (root / "data" / "reports" / "daily").resolve()
    review_path = (root / review_artifact["path"]).resolve()
    try:
        review_path.relative_to(daily_root)
    except ValueError as exc:
        raise ValueError(
            "review artifact must be inside the daily report root"
        ) from exc
    if not review_path.is_file():
        raise ValueError("review artifact is missing")
    raw = review_path.read_bytes()
    actual_digest = f"sha256:{hashlib.sha256(raw).hexdigest()}"
    if actual_digest != review_artifact["artifact_digest"]:
        raise ValueError("review artifact digest mismatch")
    markdown_path = review_path.with_suffix(".md")
    if not markdown_path.is_file():
        raise ValueError("review artifact markdown sibling is missing")
    _require_inside_daily_root(markdown_path, daily_root=daily_root)

    try:
        review = json_payload(json.loads(raw.decode("utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("review artifact must be valid UTF-8 JSON") from exc
    if (
        review.get("schema_version") != 1
        or review.get("report_type") != "signal_review"
        or review.get("research_only") is not True
    ):
        raise ValueError("review artifact schema is invalid")
    review_id = _text(review.get("review_id"), "review_id")
    if review_id != review_artifact["review_id"]:
        raise ValueError("review artifact ID mismatch")
    report_id = _text(review.get("report_id"), "review report_id")
    signal_trade_date = _date_text(
        review.get("signal_trade_date"),
        "review signal_trade_date",
    )
    review_date = _date_text(review.get("review_date"), "review_date")
    horizon = _positive_int(
        review.get("evaluation_horizon_trading_days"),
        "evaluation_horizon_trading_days",
    )
    validate_review_id(
        review_id,
        report_id=report_id,
        review_date=review_date,
        evaluation_horizon_trading_days=horizon,
    )
    session = _report_session(report_id, trade_date=signal_trade_date)
    validate_report_id(report_id, trade_date=signal_trade_date, session=session)
    relative = PurePosixPath(review_artifact["path"])
    if relative.parts[3:] != (
        signal_trade_date.isoformat(),
        report_id,
        "reviews",
        f"{review_id}.json",
    ):
        raise ValueError("review artifact path does not match its identity")

    daily_report_path = review_path.parent.parent / "report.json"
    _require_inside_daily_root(daily_report_path, daily_root=daily_root)
    daily_report = _read_json_object(daily_report_path, label="parent daily report")
    _validate_parent_daily_report(
        daily_report,
        report_id=report_id,
        trade_date=signal_trade_date,
        session=session,
    )
    _validate_review_window_binding(
        payload,
        review,
        daily_report=daily_report,
        signal_trade_date=signal_trade_date,
        review_date=review_date,
        market_data_evidence=market_data_evidence,
        source_decisions=source_decisions,
    )


def _validate_review_window_binding(
    settlement: Mapping[str, object],
    review: Mapping[str, object],
    *,
    daily_report: Mapping[str, object],
    signal_trade_date: date,
    review_date: date,
    market_data_evidence: Mapping[str, str],
    source_decisions: Sequence[Mapping[str, object]],
) -> None:
    settled_at = _timestamp(settlement.get("settled_at"))
    if settled_at != _timestamp(review.get("generated_at")):
        raise ValueError("settlement review timestamp mismatch")
    review_window_start = _date_text(review.get("window_start"), "window_start")
    review_window_end = _date_text(review.get("window_end"), "window_end")
    if (
        review_window_start <= signal_trade_date
        or review_window_end < review_window_start
        or review_date < review_window_end
    ):
        raise ValueError("review evaluation window is invalid")
    source_status = _mapping(review.get("source_status"))
    if _mapping(source_status.get("report")).get("status") != "available":
        raise ValueError("review source evidence is blocked")
    review_rows = _strict_mapping_sequence(
        review.get("reviewed_signals"),
        "reviewed_signals",
    )
    daily_actions = _strict_mapping_sequence(
        daily_report.get("final_actions"),
        "parent daily report final_actions",
    )
    for record in _strict_mapping_sequence(
        settlement.get("settlements"), "settlements"
    ):
        signal_at = _timestamp(record.get("signal_at"))
        window = _mapping(record.get("forward_window"))
        start = _date_text(window.get("start"), "forward_window.start")
        end = _date_text(window.get("end"), "forward_window.end")
        identity = _mapping(record.get("action_plan_identity"))
        symbol = _text(identity.get("symbol"), "action_plan_identity.symbol")
        action_type = _settlement_source_action_type(
            record,
            source_decisions=source_decisions,
        )
        if signal_at.date() != signal_trade_date or start != signal_trade_date:
            raise ValueError("settlement signal date mismatch")
        if end != review_window_end:
            raise ValueError("settlement review window mismatch")
        matching_actions = [
            action
            for action in daily_actions
            if action.get("code") == symbol and action.get("executable") is True
        ]
        if len(matching_actions) != 1:
            raise ValueError(
                "settlement action is not unique in the parent daily report"
            )
        rows = [
            row
            for row in review_rows
            if row.get("code") == symbol and row.get("was_final_action") is True
        ]
        if len(rows) != 1:
            raise ValueError("review artifact does not identify one final action")
        row = rows[0]
        review_reason_codes = _string_list(row.get("review_reason_codes"))
        outcome = _text(window.get("outcome"), "forward_window.outcome")
        review_result = _text(row.get("review_result"), "review_result")
        expected_outcome = _REVIEW_OUTCOMES.get(review_result)
        if expected_outcome is None:
            raise ValueError("review outcome is not settled")
        if action_type in {"open", "add"}:
            unfilled = {
                "review_gap_above_entry",
                "review_never_reached_entry",
            }.intersection(review_reason_codes)
            if unfilled:
                expected_outcome = "missed"
                if outcome != expected_outcome:
                    raise ValueError("unfilled review must settle as missed")
            elif (
                expected_outcome in _PROMOTION_OUTCOMES
                and "review_touched_entry" not in review_reason_codes
            ):
                raise ValueError("review fill evidence is missing")
        if outcome != expected_outcome:
            raise ValueError("settlement outcome does not match review")
        evaluation = _mapping(row.get("evaluation_window"))
        target_end = _date_text(
            evaluation.get("target_end_date"),
            "evaluation_window.target_end_date",
        )
        observed_through = _date_text(
            evaluation.get("observed_through_date"),
            "evaluation_window.observed_through_date",
        )
        if (
            evaluation.get("complete") is not True
            or target_end != end
            or observed_through < end
            or observed_through.isoformat() != market_data_evidence["data_date"]
        ):
            raise ValueError("settlement review evaluation window mismatch")
        if record.get("review_result") != review_result:
            raise ValueError("settlement review result mismatch")
        if _string_list(record.get("review_reason_codes")) != _string_list(
            row.get("review_reason_codes")
        ):
            raise ValueError("settlement review reason codes mismatch")
        if _string_list(record.get("review_evidence_refs")) != _string_list(
            row.get("evidence_refs")
        ):
            raise ValueError("settlement review evidence refs mismatch")


def _settlement_source_action_type(
    settlement: Mapping[str, object],
    *,
    source_decisions: Sequence[Mapping[str, object]],
) -> str:
    source = _mapping(settlement.get("source_decision"))
    identity = _mapping(settlement.get("action_plan_identity"))
    candidates: list[dict[str, object]] = []
    for decision in source_decisions:
        bundle = _validated_bundle(decision)
        if (
            bundle.report_id != source.get("report_id")
            or f"sha256:{bundle.digest()}" != source.get("decision_bundle_digest")
            or bundle.input_manifest_hash != source.get("input_manifest_hash")
        ):
            continue
        payload = bundle.to_dict()
        decision_identity = _action_plan_identity(payload.get("canonical_objects"))
        if decision_identity != identity:
            continue
        execution_plan = _mapping(payload.get("execution_plan"))
        if execution_plan.get("executable") is not True:
            continue
        candidates.append(execution_plan)
    if len(candidates) != 1:
        raise ValueError("settlement source decision is missing or ambiguous")
    return _text(candidates[0].get("action_type"), "execution_plan.action_type")


def _require_inside_daily_root(path: Path, *, daily_root: Path) -> None:
    try:
        path.resolve().relative_to(daily_root)
    except ValueError as exc:
        raise ValueError("review bundle escapes the daily report root") from exc


def _read_json_object(path: Path, *, label: str) -> dict[str, object]:
    if not path.is_file():
        raise ValueError(f"{label} is missing")
    try:
        return json_payload(json.loads(path.read_text(encoding="utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} must be valid UTF-8 JSON") from exc


def _validate_parent_daily_report(
    report: Mapping[str, object],
    *,
    report_id: str,
    trade_date: date,
    session: str,
) -> None:
    if (
        report.get("schema_version") != 1
        or report.get("report_type") != "daily_decision_report"
    ):
        raise ValueError("parent daily report schema is invalid")
    if report.get("research_only") is not True or report.get("offline") is not True:
        raise ValueError("parent daily report safety flags are invalid")
    if report.get("report_id") != report_id:
        raise ValueError("parent daily report ID mismatch")
    if report.get("trade_date") != trade_date.isoformat():
        raise ValueError("parent daily report trade date mismatch")
    if "session" in report and report.get("session") != session:
        raise ValueError("parent daily report session mismatch")
    if report.get("decision_status") not in {"ready", "partial", "blocked"}:
        raise ValueError("parent daily report decision status is invalid")


def _report_session(report_id: str, *, trade_date: date) -> str:
    for session in ("preopen", "intraday", "close"):
        if report_id.startswith(f"{trade_date.isoformat()}-{session}-"):
            return session
    raise ValueError("review report_id must identify a daily report session")


def build_paper_settlement_from_review(
    decision_report: Mapping[str, object],
    review_report: Mapping[str, object],
    *,
    review_artifact_path: str,
    review_artifact_digest: str,
) -> dict[str, object]:
    """Derive settlement evidence from a persisted signal review artifact."""

    bundle = _validated_bundle(decision_report)
    payload = bundle.to_dict()
    execution_plan = _mapping(payload.get("execution_plan"))
    action_identity = _action_plan_identity(payload.get("canonical_objects"))
    strategy_identity = _decision_strategy_identity(payload)
    lifecycle_scope = _decision_lifecycle_scope(payload)
    preregistration_artifact = _decision_preregistration_binding(payload)
    signal_at, forward_window, temporal_error = _forward_evidence(
        payload.get("review_hooks"),
        preregistration_artifact=preregistration_artifact,
    )
    if (
        bundle.status != "ready"
        or execution_plan.get("executable") is not True
        or action_identity is None
        or strategy_identity is None
        or lifecycle_scope is None
        or signal_at is None
        or temporal_error is not None
        or forward_window.get("status") != "pending"
    ):
        raise ValueError("decision is not eligible for paper settlement")
    symbol = _text(action_identity.get("symbol"), "action_plan_identity.symbol")

    review = json_payload(review_report)
    if (
        review.get("report_type") != "signal_review"
        or review.get("research_only") is not True
    ):
        raise ValueError("review artifact schema is invalid")
    review_source_id = _text(review.get("report_id"), "review report_id")
    if f"report:{review_source_id}" not in _string_list(payload.get("evidence_refs")):
        raise ValueError("review artifact is not linked to the decision")
    source_status = _mapping(review.get("source_status"))
    report_status = _mapping(source_status.get("report"))
    if report_status.get("status") != "available":
        raise ValueError("review source evidence is blocked")

    review_id = _text(review.get("review_id"), "review_id")
    review_date = _date_text(review.get("review_date"), "review_date")
    generated_at = _timestamp(review.get("generated_at"))
    window_end = _date_text(review.get("window_end"), "window_end")
    target_end = _date_text(forward_window.get("end"), "forward_window.end")
    rows = [
        row
        for row in _mapping_sequence(review.get("reviewed_signals"))
        if row.get("code") == symbol and row.get("was_final_action") is True
    ]
    if len(rows) != 1:
        raise ValueError("review artifact does not identify one final action")
    row = rows[0]
    evaluation_window = _mapping(row.get("evaluation_window"))
    review_result = _text(row.get("review_result"), "review_result")
    outcome = _REVIEW_OUTCOMES.get(review_result)
    if evaluation_window.get("complete") is not True or outcome is None:
        raise ValueError("review outcome is not settled")
    observed_through = _date_text(
        evaluation_window.get("observed_through_date"),
        "evaluation_window.observed_through_date",
    )
    if (
        review_date < target_end
        or window_end < target_end
        or observed_through < target_end
        or generated_at.date() < target_end
    ):
        raise ValueError("review outcome is not settled")
    source_digest = _sha256_text(review_artifact_digest)
    review_reason_codes = _string_list(row.get("review_reason_codes"))
    action_type = _text(execution_plan.get("action_type"), "execution_plan.action_type")
    if action_type in {"open", "add"}:
        if {"review_gap_above_entry", "review_never_reached_entry"}.intersection(
            review_reason_codes
        ):
            outcome = "missed"
        elif (
            outcome in _PROMOTION_OUTCOMES
            and "review_touched_entry" not in review_reason_codes
        ):
            raise ValueError("review fill evidence is missing")
    review_artifact = {
        "path": _review_artifact_path(review_artifact_path, review_id=review_id),
        "artifact_digest": source_digest,
        "review_id": review_id,
    }
    source_decision = _source_decision_reference(bundle)
    market_data_evidence = {
        "report_id": review_id,
        "data_date": observed_through.isoformat(),
        "input_manifest_hash": source_digest,
        "artifact_digest": source_digest,
    }
    input_manifest_hash = _canonical_manifest_hash(
        {
            "source_decision": source_decision,
            "action_plan_identity": action_identity,
            "review_artifact": review_artifact,
        }
    )
    settlement_payload: dict[str, object] = {
        "schema_version": 2,
        "producer": "tools.paper_settlement",
        "mode": "paper_settlement",
        "report_id": f"paper-settlement:{input_manifest_hash[7:23]}",
        "input_manifest_hash": input_manifest_hash,
        "research_only": True,
        "offline": True,
        "strategy_identity": strategy_identity,
        "lifecycle_scope": lifecycle_scope,
        "settled_at": generated_at.isoformat(),
        "market_data_evidence": market_data_evidence,
        "review_artifact": review_artifact,
        "settlements": [
            {
                "source_decision": source_decision,
                "action_plan_identity": action_identity,
                "signal_at": signal_at,
                "forward_window": {
                    "start": forward_window["start"],
                    "end": forward_window["end"],
                    "status": "settled",
                    "outcome": outcome,
                },
                "review_result": review_result,
                "review_reason_codes": review_reason_codes,
                "review_evidence_refs": _string_list(row.get("evidence_refs")),
            }
        ],
    }
    if preregistration_artifact is not None:
        settlement_payload["preregistration_artifact"] = preregistration_artifact
    return finalize_artifact(settlement_payload)


def build_empty_paper_report_from_manifest(
    manifest: Mapping[str, object],
    *,
    input_manifest_hash: str,
    preregistration_artifact: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Record a frozen no-order monitoring cohort without fabricating trades."""

    payload = json_payload(manifest)
    orders = payload.get("orders")
    if not isinstance(orders, Sequence) or isinstance(orders, (str, bytes)) or orders:
        raise ValueError("empty paper manifest cannot contain orders")
    config = _mapping(payload.get("config"))
    config_strategy_id = _text(config.get("strategy_id"), "config.strategy_id")
    config_strategy_version = _text(
        config.get("strategy_version"), "config.strategy_version"
    )
    config_freeze_date = _date_text(config.get("freeze_date"), "config.freeze_date")
    strategy_identity: dict[str, str] | None = None
    lifecycle_scope: dict[str, str] | None = None
    normalized_preregistration: dict[str, object] | None = None
    if preregistration_artifact is None:
        if config_freeze_date != FORWARD_FREEZE_DATE:
            raise ValueError("empty paper manifest must use the frozen forward date")
    else:
        artifact = _mapping(preregistration_artifact)
        strategy_identity = _strategy_identity_from_mapping(artifact)
        lifecycle_scope = _strategy_scope_from_mapping(artifact.get("lifecycle_scope"))
        if strategy_identity is None or lifecycle_scope is None:
            raise ValueError("empty paper preregistration binding mismatch")
        normalized_preregistration = _decision_preregistration_binding(
            {
                "strategy_identity": strategy_identity,
                "lifecycle_scope": lifecycle_scope,
                "preregistration_artifact": artifact,
            }
        )
        if normalized_preregistration is None:
            raise ValueError("empty paper preregistration binding mismatch")
        if (
            strategy_identity
            != {
                "strategy_id": config_strategy_id,
                "strategy_version": config_strategy_version,
            }
            or _date_text(
                normalized_preregistration.get("freeze_date"),
                "preregistration_artifact.freeze_date",
            )
            != config_freeze_date
        ):
            raise ValueError("empty paper preregistration binding mismatch")
    # 边界从 config 的冻结日取值：有预注册绑定时它已被强校验为绑定的
    # freeze_date，没有绑定时必须等于旧版兼容的 FORWARD_FREEZE_DATE ——
    # 两种路径都不再依赖硬编码日期。
    inventory = _source_inventory(
        payload.get("source_inventory"), boundary=config_freeze_date
    )
    normalized_hash = _sha256_text(input_manifest_hash)
    report: dict[str, object] = {
        "schema_version": 2,
        "producer": "tools.paper_report",
        "mode": "paper",
        "report_id": f"paper-empty:{normalized_hash[7:23]}",
        "input_manifest_hash": normalized_hash,
        "research_only": True,
        "offline": True,
        "paper_evidence_scope": {
            "kind": "system_daily_report_inventory",
            "strategy_attribution": "unavailable",
        },
        "strategy_identity": strategy_identity,
        "lifecycle_scope": lifecycle_scope,
        "source_inventory": inventory,
        "source_decisions": [],
        "settlement_artifacts": [],
        "source_decision_artifacts": [],
        "settlement_evidence_artifacts": [],
        "observations": [],
        "classification_counts": {},
        "promotion_paper_trade_count": 0,
        "false_positive": 0,
    }
    if normalized_preregistration is not None:
        report["preregistration_artifact"] = normalized_preregistration
    return finalize_artifact(report)


def _validated_bundle(report: Mapping[str, object]) -> DecisionBundle:
    raw = json_payload(report)
    payload = raw.get("payload")
    if not isinstance(payload, Mapping):
        raise ValueError("decision artifact payload must be an object")
    bundle = build_decision_bundle(
        report_id=_text(raw.get("report_id"), "report_id"),
        input_manifest_hash=_text(
            raw.get("input_manifest_hash"), "input_manifest_hash"
        ),
        status=_text(raw.get("status"), "status"),
        payload=payload,
        strategy_identity=_optional_mapping(raw.get("strategy_identity")),
        lifecycle_scope=_optional_mapping(raw.get("lifecycle_scope")),
        preregistration_artifact=_optional_mapping(raw.get("preregistration_artifact")),
        schema_version=_positive_int(raw.get("schema_version"), "schema_version"),
        research_only=_bool(raw.get("research_only"), "research_only"),
        offline=_bool(raw.get("offline"), "offline"),
    )
    # 存量工件是 envelope + payload + 顶层平铺段；新工件只有 payload。
    # 两种落盘形状都必须校验为原样，避免把合法新工件误判成篡改。
    if raw not in (bundle.to_dict(), bundle.to_storage_dict()):
        raise ValueError("decision artifact content mismatch")
    return bundle


def _source_decision_reference(bundle: DecisionBundle) -> dict[str, object]:
    payload = bundle.to_dict()
    reference: dict[str, object] = {
        "report_id": bundle.report_id,
        "decision_bundle_digest": f"sha256:{bundle.digest()}",
        "input_manifest_hash": bundle.input_manifest_hash,
        "strategy_identity": _decision_strategy_identity(payload),
        "lifecycle_scope": _decision_lifecycle_scope(payload),
    }
    preregistration_artifact = _decision_preregistration_binding(payload)
    if preregistration_artifact is not None:
        reference["preregistration_artifact"] = preregistration_artifact
    return reference


def _common_preregistration_binding(
    bundles: Sequence[DecisionBundle],
) -> dict[str, object] | None:
    bindings = [
        _decision_preregistration_binding(bundle.to_dict()) for bundle in bundles
    ]
    present = [binding for binding in bindings if binding is not None]
    if not present:
        return None
    if len(present) != len(bindings) or any(
        binding != present[0] for binding in present
    ):
        raise ValueError("preregistration binding mismatch")
    return present[0]


def _decision_preregistration_binding(
    payload: Mapping[str, object],
) -> dict[str, object] | None:
    raw = payload.get("preregistration_artifact")
    if raw is None:
        return None
    artifact = _mapping(raw)
    if not artifact:
        raise ValueError("preregistration binding mismatch")
    strategy_identity = _strategy_identity_from_mapping(
        payload.get("strategy_identity")
    )
    lifecycle_scope = _strategy_scope_from_mapping(payload.get("lifecycle_scope"))
    reference_identity = _strategy_identity_from_mapping(artifact)
    reference_scope = _strategy_scope_from_mapping(artifact.get("lifecycle_scope"))
    if (
        strategy_identity is None
        or lifecycle_scope is None
        or reference_identity is None
        or reference_scope is None
        or reference_identity != strategy_identity
        or reference_scope != lifecycle_scope
    ):
        raise ValueError("preregistration binding mismatch")
    required = (
        "path",
        "sha256",
        "strategy_id",
        "strategy_version",
        "registration_date",
        "freeze_date",
        "forward_start_after",
        "lifecycle_scope",
    )
    if any(key not in artifact for key in required):
        raise ValueError("preregistration binding mismatch")
    path = _text(artifact.get("path"), "preregistration_artifact.path")
    relative = PurePosixPath(path)
    sha256 = _text(artifact.get("sha256"), "preregistration_artifact.sha256")
    if (
        relative.is_absolute()
        or path != relative.as_posix()
        or any(part in {"", ".", ".."} for part in relative.parts)
        or len(sha256) != 64
        or any(char not in "0123456789abcdef" for char in sha256)
    ):
        raise ValueError("preregistration binding mismatch")
    registration_date = _date_text(
        artifact.get("registration_date"),
        "preregistration_artifact.registration_date",
    )
    freeze_date = _date_text(
        artifact.get("freeze_date"), "preregistration_artifact.freeze_date"
    )
    forward_start_after = _date_text(
        artifact.get("forward_start_after"),
        "preregistration_artifact.forward_start_after",
    )
    if registration_date > freeze_date or forward_start_after != freeze_date:
        raise ValueError("preregistration binding mismatch")
    git_sha = artifact.get("git_commit_sha")
    git_time = artifact.get("git_commit_time")
    if (git_sha is None) != (git_time is None):
        raise ValueError("preregistration binding mismatch")
    normalized: dict[str, object] = {
        "path": path,
        "sha256": sha256,
        "strategy_id": strategy_identity["strategy_id"],
        "strategy_version": strategy_identity["strategy_version"],
        "registration_date": registration_date.isoformat(),
        "freeze_date": freeze_date.isoformat(),
        "forward_start_after": forward_start_after.isoformat(),
        "lifecycle_scope": lifecycle_scope,
    }
    if git_sha is not None:
        normalized["git_commit_sha"] = _text(
            git_sha, "preregistration_artifact.git_commit_sha"
        )
        git_timestamp = _timestamp(git_time)
        normalized["git_commit_time"] = git_timestamp.isoformat()
    return normalized


def _observation(
    bundle: DecisionBundle,
    settlements: Mapping[tuple[str, str, str, str, int], Mapping[str, object]],
) -> dict[str, object]:
    payload = bundle.to_dict()
    execution_plan = _mapping(payload.get("execution_plan"))
    action = _optional_text(execution_plan.get("action_type"))
    executable = execution_plan.get("executable") is True
    action_identity = _action_plan_identity(payload.get("canonical_objects"))
    strategy_identity = _decision_strategy_identity(payload)
    lifecycle_scope = _decision_lifecycle_scope(payload)
    preregistration_artifact = _decision_preregistration_binding(payload)
    evidence_refs = _string_list(payload.get("evidence_refs"))
    integrity = _mapping(payload.get("data_integrity"))
    integrity_status = _optional_text(integrity.get("status")) or "unknown"
    signal_at, forward_window, temporal_error = _forward_evidence(
        payload.get("review_hooks"),
        preregistration_artifact=preregistration_artifact,
    )
    reasons: list[str] = []
    classification = "paper_trade"

    if bundle.status != "ready" or integrity_status != "ready":
        classification = "data_blocked"
        reasons.append("source_gate_or_data_integrity_blocked")
    elif not executable or action not in _TRADE_ACTIONS:
        classification = "monitored_no_signal"
        reasons.append("canonical_action_not_executable")
    elif strategy_identity is None:
        classification = "invalid"
        reasons.append("strategy_identity_missing")
    elif lifecycle_scope is None:
        classification = "invalid"
        reasons.append("lifecycle_scope_missing")
    elif action_identity is None:
        classification = "invalid"
        reasons.append("canonical_action_plan_missing")
    elif not evidence_refs:
        classification = "invalid"
        reasons.append("evidence_chain_missing")
    elif temporal_error is not None:
        classification = "invalid"
        reasons.append(temporal_error)

    settlement = (
        settlements.get(
            _settlement_key(
                bundle,
                action_identity,
            )
        )
        if action_identity is not None
        else None
    )
    if settlement is not None:
        if _mapping(settlement.get("strategy_identity")) != _mapping(strategy_identity):
            raise ValueError("settlement strategy identity mismatch")
        if _mapping(settlement.get("lifecycle_scope")) != _mapping(lifecycle_scope):
            raise ValueError("settlement lifecycle scope mismatch")
        if _optional_mapping(settlement.get("preregistration_artifact")) != (
            preregistration_artifact
        ):
            raise ValueError("settlement preregistration binding mismatch")
        settled_window = settlement.get("forward_window")
        if isinstance(settled_window, Mapping):
            forward_window = _mapping(settled_window)
        if settlement.get("signal_at") != signal_at:
            temporal_error = "settlement_signal_mismatch"
            if classification == "paper_trade":
                classification = "invalid"
                reasons.append(temporal_error)
    settlement_artifact_digest = (
        settlement.get("settlement_artifact_digest") if settlement is not None else None
    )
    market_data_evidence = (
        settlement.get("market_data_evidence") if settlement is not None else None
    )
    settlement_status = str(forward_window.get("status", "not_applicable"))
    promotion_eligible = (
        classification == "paper_trade"
        and settlement_status == "settled"
        and forward_window.get("outcome") in _PROMOTION_OUTCOMES
    )
    if classification == "paper_trade" and settlement_status not in {
        "pending",
        "settled",
    }:
        classification = "invalid"
        promotion_eligible = False
        reasons.append("forward_window_status_invalid")
    if settlement_status == "settled":
        if forward_window.get("outcome") not in _VALID_OUTCOMES:
            classification = "invalid"
            promotion_eligible = False
            reasons.append("forward_window_outcome_invalid")

    canonical_action = {
        "action_type": action or "no_action",
        "executable": executable,
        "size": execution_plan.get("size"),
        "trigger_price": execution_plan.get("trigger_price"),
    }
    return {
        "classification": classification,
        "promotion_eligible": promotion_eligible,
        "settlement_status": settlement_status,
        "reason_codes": reasons,
        "source_decision": _source_decision_reference(bundle),
        "settlement_artifact_digest": settlement_artifact_digest,
        "market_data_evidence": market_data_evidence,
        "strategy_identity": strategy_identity,
        "lifecycle_scope": lifecycle_scope,
        "preregistration_artifact": preregistration_artifact,
        "canonical_action": canonical_action,
        "action_plan_identity": action_identity,
        "evidence_refs": evidence_refs,
        "source_gate_status": bundle.status,
        "data_integrity_status": integrity_status,
        "signal_at": signal_at,
        "forward_window": forward_window,
        "live_order_calls": 0,
    }


def _forward_evidence(
    value: object,
    *,
    preregistration_artifact: Mapping[str, object] | None = None,
) -> tuple[str | None, dict[str, object], str | None]:
    boundary = (
        _date_text(
            preregistration_artifact.get("forward_start_after"),
            "preregistration_artifact.forward_start_after",
        )
        if preregistration_artifact is not None
        else FORWARD_FREEZE_DATE
    )
    for hook in _mapping_sequence(value):
        if "signal_at" not in hook or "forward_window" not in hook:
            continue
        try:
            signal_at = _timestamp(hook.get("signal_at"))
            window = _mapping(hook.get("forward_window"))
            start = _date_text(window.get("start"), "forward_window.start")
            end = _date_text(window.get("end"), "forward_window.end")
            status = _text(window.get("status"), "forward_window.status")
        except ValueError:
            return None, {}, "forward_window_invalid"
        if signal_at.date() <= boundary or start <= boundary:
            return (
                signal_at.isoformat(),
                {
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "status": status,
                    "outcome": window.get("outcome"),
                },
                "forward_window_before_freeze",
            )
        if start < signal_at.date() or end < start:
            return (
                signal_at.isoformat(),
                {
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "status": status,
                    "outcome": window.get("outcome"),
                },
                "forward_window_invalid",
            )
        return (
            signal_at.isoformat(),
            {
                "start": start.isoformat(),
                "end": end.isoformat(),
                "status": status,
                "outcome": None,
            },
            None,
        )
    return None, {}, "forward_window_missing"


def _settlement_index(
    reports: Sequence[Mapping[str, object]],
) -> dict[tuple[str, str, str, str, int], Mapping[str, object]]:
    index: dict[tuple[str, str, str, str, int], Mapping[str, object]] = {}
    report_ids: set[str] = set()
    for report in reports:
        payload = json_payload(report)
        if payload.get("mode") != "paper_settlement":
            raise ValueError("settlement artifact mode must be paper_settlement")
        strategy_identity = _strategy_identity_from_mapping(
            payload.get("strategy_identity")
        )
        lifecycle_scope = _strategy_scope_from_mapping(payload.get("lifecycle_scope"))
        preregistration_artifact = _decision_preregistration_binding(payload)
        if (
            payload.get("schema_version") != 2
            or payload.get("producer") != "tools.paper_settlement"
            or strategy_identity is None
            or lifecycle_scope is None
        ):
            raise ValueError("settlement artifact schema is invalid")
        if (
            payload.get("research_only") is not True
            or payload.get("offline") is not True
        ):
            raise ValueError("settlement artifact safety flags are invalid")
        if not artifact_digest_matches(payload):
            raise ValueError("settlement artifact digest mismatch")
        reference = artifact_reference(payload)
        report_id = reference["report_id"]
        input_manifest_hash = reference["input_manifest_hash"]
        settled_at = _timestamp(payload.get("settled_at"))
        market_data_evidence = _market_data_evidence(
            payload.get("market_data_evidence")
        )
        settlement_artifact_digest = _text(
            payload.get("artifact_digest"), "artifact_digest"
        )
        records = payload.get("settlements")
        if (
            not isinstance(records, Sequence)
            or isinstance(records, (str, bytes))
            or len(records) != 1
        ):
            raise ValueError("settlement artifact must contain exactly one settlement")
        review_artifact = _settlement_review_artifact(
            payload.get("review_artifact"),
            market_data_evidence=market_data_evidence,
        )
        first_record = records[0]
        if not isinstance(first_record, Mapping):
            raise ValueError("settlements must contain objects")
        first = _mapping(first_record)
        source = _mapping(first.get("source_decision"))
        identity = _mapping(first.get("action_plan_identity"))
        if _decision_preregistration_binding(source) != preregistration_artifact:
            raise ValueError("settlement preregistration binding mismatch")
        expected_input_manifest_hash = _canonical_manifest_hash(
            {
                "source_decision": source,
                "action_plan_identity": identity,
                "review_artifact": review_artifact,
            }
        )
        if input_manifest_hash != expected_input_manifest_hash:
            raise ValueError("settlement input manifest hash mismatch")
        if report_id != f"paper-settlement:{input_manifest_hash[7:23]}":
            raise ValueError("settlement report ID mismatch")
        if report_id in report_ids:
            raise ValueError("duplicate settlement report ID")
        report_ids.add(report_id)
        for item in records:
            if not isinstance(item, Mapping):
                raise ValueError("settlements must contain objects")
            record = _mapping(item)
            source = _mapping(record.get("source_decision"))
            identity = _mapping(record.get("action_plan_identity"))
            key = _settlement_key_from_values(source, identity)
            signal_at = _timestamp(record.get("signal_at"))
            window = _mapping(record.get("forward_window"))
            start = _date_text(window.get("start"), "forward_window.start")
            end = _date_text(window.get("end"), "forward_window.end")
            status = _text(window.get("status"), "forward_window.status")
            outcome = window.get("outcome")
            boundary = (
                _date_text(
                    preregistration_artifact.get("forward_start_after"),
                    "preregistration_artifact.forward_start_after",
                )
                if preregistration_artifact is not None
                else FORWARD_FREEZE_DATE
            )
            if (
                signal_at.date() <= boundary
                or start <= boundary
                or start < signal_at.date()
                or end < start
                or settled_at.date() < end
                or date.fromisoformat(market_data_evidence["data_date"]) < end
                or status != "settled"
                or outcome not in _VALID_OUTCOMES
            ):
                raise ValueError("settlement forward evidence is invalid")
            if key in index:
                raise ValueError("duplicate settlement evidence")
            index[key] = {
                "strategy_identity": strategy_identity,
                "lifecycle_scope": lifecycle_scope,
                "preregistration_artifact": preregistration_artifact,
                "signal_at": signal_at.isoformat(),
                "settlement_artifact_digest": settlement_artifact_digest,
                "settled_at": settled_at.isoformat(),
                "market_data_evidence": market_data_evidence,
                "forward_window": {
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "status": status,
                    "outcome": outcome,
                },
            }
    return index


def _canonical_manifest_hash(payload: Mapping[str, object]) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


def _settlement_key(
    bundle: DecisionBundle, action_identity: Mapping[str, object]
) -> tuple[str, str, str, str, int]:
    return (
        bundle.report_id,
        f"sha256:{bundle.digest()}",
        bundle.input_manifest_hash,
        _text(action_identity.get("object_id"), "action_plan_identity.object_id"),
        _positive_int(action_identity.get("version"), "action_plan_identity.version"),
    )


def _settlement_key_from_values(
    source: Mapping[str, object], identity: Mapping[str, object]
) -> tuple[str, str, str, str, int]:
    return (
        _text(source.get("report_id"), "source_decision.report_id"),
        _text(
            source.get("decision_bundle_digest"),
            "source_decision.decision_bundle_digest",
        ),
        _text(source.get("input_manifest_hash"), "source_decision.input_manifest_hash"),
        _text(identity.get("object_id"), "action_plan_identity.object_id"),
        _positive_int(identity.get("version"), "action_plan_identity.version"),
    )


def _action_plan_identity(value: object) -> dict[str, object] | None:
    identities: list[dict[str, object]] = []
    for item in _mapping_sequence(value):
        if item.get("object_type") != "action_plan":
            continue
        object_id = _optional_text(item.get("object_id"))
        version = item.get("version")
        if (
            object_id is None
            or isinstance(version, bool)
            or not isinstance(version, int)
        ):
            return None
        identity: dict[str, object] = {"object_id": object_id, "version": version}
        symbol = _optional_text(item.get("symbol"))
        if symbol is not None:
            identity["symbol"] = symbol
        identities.append(identity)
    return identities[0] if len(identities) == 1 else None


def _decision_strategy_identity(payload: Mapping[str, object]) -> dict[str, str] | None:
    registered = _strategy_identity_from_mapping(payload.get("strategy_identity"))
    if registered is not None:
        return registered
    candidate = _decision_candidate(payload)
    if candidate is None:
        return None
    # P2-1c batch 3: canonical candidates first, legacy flat keys as fallback
    # for artifacts produced before the candidate DTO wiring.
    dto = _canonical_candidate(candidate)
    if dto is not None:
        return {
            "strategy_id": dto.strategy_id,
            "strategy_version": dto.strategy_version,
        }
    strategy_id = _optional_text(candidate.get("strategy_id"))
    strategy_version = _optional_text(candidate.get("strategy_version"))
    if strategy_id is None or strategy_version is None:
        return None
    return {
        "strategy_id": strategy_id,
        "strategy_version": strategy_version,
    }


def _canonical_candidate(candidate: Mapping[str, object]) -> Any:
    """Parse a candidate dict into a canonical StrategyCandidate, or None.

    Artifacts produced before the P2-1c wiring (no ``object_type`` / ``setup``
    mapping) are read through the legacy flat-key path instead.
    """
    try:
        return StrategyCandidate.from_dict(candidate)
    except (TypeError, ValueError):
        return None


def _decision_lifecycle_scope(payload: Mapping[str, object]) -> dict[str, str] | None:
    registered = _strategy_scope_from_mapping(payload.get("lifecycle_scope"))
    if registered is not None:
        return registered
    candidate = _decision_candidate(payload)
    return _strategy_scope_from_mapping(candidate)


def _decision_candidate(payload: Mapping[str, object]) -> dict[str, object] | None:
    candidates = _mapping_sequence(payload.get("strategy_candidates"))
    evidence_refs = _string_list(payload.get("evidence_refs"))
    indexes: set[int] = set()
    prefix = "#/strategy_candidates/"
    for reference in evidence_refs:
        if not reference.startswith(prefix):
            continue
        suffix = reference[len(prefix) :]
        if suffix.isdigit():
            indexes.add(int(suffix))
    if not indexes and len(candidates) == 1:
        indexes.add(0)
    if len(indexes) != 1:
        return None
    index = next(iter(indexes))
    return candidates[index] if index < len(candidates) else None


def _strategy_key(identity: Mapping[str, object]) -> tuple[str, str]:
    return (
        _text(identity.get("strategy_id"), "strategy_identity.strategy_id"),
        _text(
            identity.get("strategy_version"),
            "strategy_identity.strategy_version",
        ),
    )


def _strategy_identity_dict(identity: tuple[str, str]) -> dict[str, str]:
    return {"strategy_id": identity[0], "strategy_version": identity[1]}


def _strategy_identity_from_mapping(value: object) -> dict[str, str] | None:
    identity = _mapping(value)
    strategy_id = _optional_text(identity.get("strategy_id"))
    strategy_version = _optional_text(identity.get("strategy_version"))
    if strategy_id is None or strategy_version is None:
        return None
    return {
        "strategy_id": strategy_id,
        "strategy_version": strategy_version,
    }


def _strategy_scope_from_mapping(value: object) -> dict[str, str] | None:
    scope = _mapping(value)
    fields = ("market_regime", "sector_stage", "setup", "position")
    values: list[str | None] = []
    for field in fields:
        item = scope.get(field)
        if field == "setup" and isinstance(item, Mapping):
            # Canonical StrategyCandidate.setup is a mapping; the scope names
            # the setup via its ``setup_type``.
            item = item.get("setup_type")
        values.append(_optional_text(item))
    if any(item is None for item in values):
        return None
    return dict(zip(fields, (str(item) for item in values), strict=True))


def _lifecycle_scope_key(scope: Mapping[str, object]) -> tuple[str, str, str, str]:
    validated = _strategy_scope_from_mapping(scope)
    if validated is None:
        raise ValueError("lifecycle scope is incomplete")
    return (
        validated["market_regime"],
        validated["sector_stage"],
        validated["setup"],
        validated["position"],
    )


def _lifecycle_scope_dict(scope: tuple[str, str, str, str]) -> dict[str, str]:
    return {
        "market_regime": scope[0],
        "sector_stage": scope[1],
        "setup": scope[2],
        "position": scope[3],
    }


def _market_data_evidence(value: object) -> dict[str, str]:
    evidence = _mapping(value)
    data_date = _date_text(evidence.get("data_date"), "market_data_evidence.data_date")
    return {
        "report_id": _text(evidence.get("report_id"), "market_data_evidence.report_id"),
        "data_date": data_date.isoformat(),
        "input_manifest_hash": _text(
            evidence.get("input_manifest_hash"),
            "market_data_evidence.input_manifest_hash",
        ),
        "artifact_digest": _text(
            evidence.get("artifact_digest"), "market_data_evidence.artifact_digest"
        ),
    }


def _settlement_review_artifact(
    value: object,
    *,
    market_data_evidence: Mapping[str, str],
) -> dict[str, str]:
    artifact = _mapping(value)
    if not artifact:
        raise ValueError("settlement review artifact metadata is invalid")
    review_id = _text(artifact.get("review_id"), "review_artifact.review_id")
    digest = _sha256_text(artifact.get("artifact_digest"))
    path = _review_artifact_path(artifact.get("path"), review_id=review_id)
    if (
        review_id != market_data_evidence["report_id"]
        or digest != market_data_evidence["artifact_digest"]
        or digest != market_data_evidence["input_manifest_hash"]
    ):
        raise ValueError("settlement review artifact metadata is invalid")
    return {
        "path": path,
        "artifact_digest": digest,
        "review_id": review_id,
    }


def _review_artifact_path(value: object, *, review_id: str) -> str:
    text = _text(value, "review_artifact.path")
    candidate = PurePosixPath(text)
    if (
        candidate.is_absolute()
        or text != candidate.as_posix()
        or any(part in {"", ".", ".."} for part in candidate.parts)
        or len(candidate.parts) != 7
        or candidate.parts[:3] != ("data", "reports", "daily")
        or candidate.parts[-2] != "reviews"
        or candidate.parts[-1] != f"{review_id}.json"
    ):
        raise ValueError("review artifact path is invalid")
    return text


def _source_inventory(value: object, *, boundary: date) -> list[dict[str, str]]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise ValueError("source_inventory must be a sequence")
    result: list[dict[str, str]] = []
    report_ids: set[str] = set()
    allowed = {"monitored_no_signal", "data_blocked"}
    for item in value:
        if not isinstance(item, Mapping):
            raise ValueError("source_inventory must contain objects")
        row = _mapping(item)
        trade_date = _date_text(row.get("trade_date"), "source_inventory.trade_date")
        classification = _text(
            row.get("classification"), "source_inventory.classification"
        )
        # 边界由调用方传入（绑定冻结日或旧版兼容日）：新证据从预注册绑定
        # 动态取得冻结日，而不是锚死旧日期。
        if trade_date <= boundary or classification not in allowed:
            raise ValueError(
                "source_inventory must contain post-freeze non-trade evidence"
            )
        report_id = _text(row.get("report_id"), "source_inventory.report_id")
        if report_id in report_ids:
            raise ValueError("source_inventory must contain unique monitored reports")
        report_ids.add(report_id)
        normalized = {
            "report_id": report_id,
            "trade_date": trade_date.isoformat(),
            "artifact_digest": _sha256_text(row.get("artifact_digest")),
            "classification": classification,
        }
        source_path = row.get("source_path")
        if source_path is not None:
            normalized["source_path"] = _text(
                source_path, "source_inventory.source_path"
            )
        result.append(normalized)
    if not result:
        raise ValueError("source_inventory must contain unique monitored reports")
    return sorted(result, key=lambda row: (row["trade_date"], row["report_id"]))


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _optional_mapping(value: object) -> dict[str, object] | None:
    if value is None:
        return None
    mapped = _mapping(value)
    return mapped if mapped else None


def _mapping_sequence(value: object) -> tuple[dict[str, object], ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return ()
    result: list[dict[str, object]] = []
    for item in value:
        if isinstance(item, Mapping):
            result.append(_mapping(item))
    return tuple(result)


def _strict_mapping_sequence(
    value: object, field: str
) -> tuple[dict[str, object], ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise ValueError(f"{field} must be a sequence")
    result: list[dict[str, object]] = []
    for item in value:
        if not isinstance(item, Mapping):
            raise ValueError(f"{field} must contain objects")
        result.append(_mapping(item))
    return tuple(result)


def _string_list(value: object) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("signal_at must be an ISO timestamp")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("signal_at must be timezone-aware")
    return parsed


def _date_text(value: object, field: str) -> date:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO date")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError(f"{field} must be an ISO date")
    return parsed


def _text(value: Any, field: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise ValueError(f"{field} must be a non-empty string")


def _optional_text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _positive_int(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field} must be a positive integer")
    return value


def _bool(value: object, field: str) -> bool:
    if isinstance(value, bool):
        return value
    raise ValueError(f"{field} must be boolean")


def _sha256_text(value: object) -> str:
    text = _text(value, "review_artifact_digest")
    normalized = text if text.startswith("sha256:") else f"sha256:{text}"
    digest = normalized[7:]
    if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
        raise ValueError("review_artifact_digest must be sha256")
    return normalized


__all__ = [
    "FORWARD_FREEZE_DATE",
    "build_paper_report_from_decision_reports",
    "build_paper_settlement_from_review",
    "build_empty_paper_report_from_manifest",
    "revalidate_decision_preregistration_bindings",
    "paper_report_source_chain_valid",
    "validate_persisted_paper_review_chain",
    "validate_persisted_settlement_review",
]
