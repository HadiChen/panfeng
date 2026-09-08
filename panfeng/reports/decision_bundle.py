"""Frozen v2 decision bundle DTO and renderer."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import json
from pathlib import PurePosixPath
from typing import Any

from panfeng.contracts import _freeze_value, _jsonable


_ALLOWED_STATUSES = frozenset({"ready", "partial", "blocked"})
_REQUIRED_PAYLOAD_KEYS = frozenset(
    {
        "data_integrity",
        "market_state",
        "sector_state",
        "strategy_candidates",
        "position_actions",
        "execution_plan",
        "t1_plan",
        "review_hooks",
        "canonical_objects",
        "source_dates",
        "evidence_refs",
        "transition_history",
        "account_constraints",
    }
)


@dataclass(frozen=True)
class DecisionBundle:
    report_id: str
    schema_version: int
    input_manifest_hash: str
    status: str
    payload: Mapping[str, Any]
    strategy_identity: Mapping[str, Any] | None = None
    lifecycle_scope: Mapping[str, Any] | None = None
    preregistration_artifact: Mapping[str, Any] | None = None
    research_only: bool = True
    offline: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "report_id", _text(self.report_id, "report_id"))
        object.__setattr__(
            self,
            "input_manifest_hash",
            _text(self.input_manifest_hash, "input_manifest_hash"),
        )
        if isinstance(self.schema_version, bool) or not isinstance(
            self.schema_version, int
        ):
            raise ValueError("schema_version must be a positive integer")
        if self.schema_version != 2:
            raise ValueError("schema_version must be 2")
        if self.status not in _ALLOWED_STATUSES:
            raise ValueError("invalid decision status")
        if not isinstance(self.payload, Mapping):
            raise ValueError("payload must be a mapping")
        frozen_payload = _freeze_value(dict(self.payload))
        object.__setattr__(self, "payload", frozen_payload)
        registered = _registered_metadata(
            self.strategy_identity,
            self.lifecycle_scope,
            self.preregistration_artifact,
            payload=frozen_payload,
        )
        object.__setattr__(self, "strategy_identity", registered[0])
        object.__setattr__(self, "lifecycle_scope", registered[1])
        object.__setattr__(self, "preregistration_artifact", registered[2])
        missing = sorted(
            key for key in _REQUIRED_PAYLOAD_KEYS if key not in frozen_payload
        )
        if missing:
            raise ValueError(f"payload missing required sections: {', '.join(missing)}")
        if self.status in {"partial", "blocked"} and _execution_plan_executable(
            frozen_payload
        ):
            raise ValueError(
                "blocked/partial report cannot contain an executable action"
            )
        if self.research_only is not True:
            raise ValueError("research_only must remain true")
        if self.offline is not True:
            raise ValueError("offline must remain true")
        if registered[2] is not None:
            _validate_forward_boundary(frozen_payload, registered[2])

    def to_dict(self) -> dict[str, Any]:
        payload = _jsonable(self.payload)
        result = {
            "report_id": self.report_id,
            "schema_version": self.schema_version,
            "input_manifest_hash": self.input_manifest_hash,
            "status": self.status,
            "research_only": True,
            "offline": True,
            "payload": payload,
            **payload,
        }
        if self.strategy_identity is not None:
            result["strategy_identity"] = _jsonable(self.strategy_identity)
            result["lifecycle_scope"] = _jsonable(self.lifecycle_scope)
            result["preregistration_artifact"] = _jsonable(
                self.preregistration_artifact
            )
        return result

    def digest(self) -> str:
        body = json.dumps(
            self.to_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        return hashlib.sha256(body.encode("utf-8")).hexdigest()


def build_decision_bundle(
    *,
    report_id: str,
    input_manifest_hash: str,
    status: str,
    payload: Mapping[str, Any],
    strategy_identity: Mapping[str, Any] | None = None,
    lifecycle_scope: Mapping[str, Any] | None = None,
    preregistration_artifact: Mapping[str, Any] | None = None,
    schema_version: int = 2,
    research_only: bool = True,
    offline: bool = True,
) -> DecisionBundle:
    return DecisionBundle(
        report_id=report_id,
        schema_version=schema_version,
        input_manifest_hash=input_manifest_hash,
        status=_text(status, "status"),
        payload=payload,
        strategy_identity=strategy_identity,
        lifecycle_scope=lifecycle_scope,
        preregistration_artifact=preregistration_artifact,
        research_only=research_only,
        offline=offline,
    )


def render_decision_markdown(bundle: DecisionBundle | Mapping[str, Any]) -> str:
    payload = bundle.to_dict() if isinstance(bundle, DecisionBundle) else dict(bundle)
    sections = [
        "# Decision Bundle",
        "",
        "## Overview",
        "",
        _json_block(
            {
                "report_id": payload.get("report_id"),
                "schema_version": payload.get("schema_version"),
                "input_manifest_hash": payload.get("input_manifest_hash"),
                "status": payload.get("status"),
                "research_only": payload.get("research_only"),
                "offline": payload.get("offline"),
                "strategy_identity": payload.get("strategy_identity"),
                "lifecycle_scope": payload.get("lifecycle_scope"),
                "preregistration_artifact": payload.get("preregistration_artifact"),
            }
        ),
        "",
        "## Data Integrity",
        "",
        _json_block(payload.get("data_integrity")),
        "",
        "## Market State",
        "",
        _json_block(payload.get("market_state")),
        "",
        "## Sector State",
        "",
        _json_block(payload.get("sector_state")),
        "",
        "## Strategy Candidates",
        "",
        _json_block(payload.get("strategy_candidates")),
        "",
        "## Position Actions",
        "",
        _json_block(payload.get("position_actions")),
        "",
        "## Execution Plan",
        "",
        _json_block(payload.get("execution_plan")),
        "",
        "## T1 Plan",
        "",
        _json_block(payload.get("t1_plan")),
        "",
        "## Review Hooks",
        "",
        _json_block(payload.get("review_hooks")),
        "",
        "## Canonical Objects",
        "",
        _json_block(payload.get("canonical_objects")),
        "",
        "## Source Dates",
        "",
        _json_block(payload.get("source_dates")),
        "",
        "## Evidence Refs",
        "",
        _json_block(payload.get("evidence_refs")),
        "",
        "## Transition History",
        "",
        _json_block(payload.get("transition_history")),
        "",
        "## Account Constraints",
        "",
        _json_block(payload.get("account_constraints")),
    ]
    return "\n".join(sections)


def _execution_plan_executable(payload: Mapping[str, Any]) -> bool:
    execution_plan = payload.get("execution_plan")
    if isinstance(execution_plan, Mapping):
        return bool(execution_plan.get("executable"))
    return False


def _json_block(value: object) -> str:
    return (
        "```json\n"
        + json.dumps(
            _jsonable(value),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        + "\n```"
    )


def _text(value: object, field_name: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise ValueError(f"{field_name} must be a non-empty string")


def _registered_metadata(
    identity_value: Mapping[str, Any] | None,
    scope_value: Mapping[str, Any] | None,
    artifact_value: Mapping[str, Any] | None,
    *,
    payload: Mapping[str, Any],
) -> tuple[
    Mapping[str, Any] | None,
    Mapping[str, Any] | None,
    Mapping[str, Any] | None,
]:
    values = (identity_value, scope_value, artifact_value)
    if all(value is None for value in values):
        return None, None, None
    if any(value is None or not isinstance(value, Mapping) for value in values):
        raise ValueError("registered decision binding is incomplete")
    assert isinstance(identity_value, Mapping)
    assert isinstance(scope_value, Mapping)
    assert isinstance(artifact_value, Mapping)
    identity = {
        "strategy_id": _text(identity_value.get("strategy_id"), "strategy_id"),
        "strategy_version": _text(
            identity_value.get("strategy_version"), "strategy_version"
        ),
    }
    scope_fields = ("market_regime", "sector_stage", "setup", "position")
    scope = {
        field: _text(scope_value.get(field), f"lifecycle_scope.{field}")
        for field in scope_fields
    }
    artifact = _preregistration_reference(artifact_value)
    if (
        artifact["strategy_id"] != identity["strategy_id"]
        or artifact["strategy_version"] != identity["strategy_version"]
        or artifact["lifecycle_scope"] != scope
    ):
        raise ValueError("preregistration binding mismatch")
    _validate_registered_candidate(
        identity=identity,
        lifecycle_scope=scope,
        payload=payload,
    )
    return _freeze_value(identity), _freeze_value(scope), _freeze_value(artifact)


def _validate_registered_candidate(
    *,
    identity: Mapping[str, str],
    lifecycle_scope: Mapping[str, str],
    payload: Mapping[str, Any],
) -> None:
    candidates = payload.get("strategy_candidates")
    references = payload.get("evidence_refs")
    if (
        not isinstance(candidates, Sequence)
        or isinstance(candidates, (str, bytes))
        or not isinstance(references, Sequence)
        or isinstance(references, (str, bytes))
    ):
        raise ValueError("registered candidate evidence is invalid")
    prefix = "#/strategy_candidates/"
    indexes = {
        int(reference[len(prefix) :])
        for reference in references
        if isinstance(reference, str)
        and reference.startswith(prefix)
        and reference[len(prefix) :].isdigit()
    }
    if len(indexes) != 1:
        raise ValueError("registered candidate evidence must select one candidate")
    index = next(iter(indexes))
    if index >= len(candidates) or not isinstance(candidates[index], Mapping):
        raise ValueError("registered candidate evidence is invalid")
    candidate = candidates[index]
    fields = {
        "strategy_id": identity["strategy_id"],
        "strategy_version": identity["strategy_version"],
        "setup": lifecycle_scope["setup"],
        "position": lifecycle_scope["position"],
    }
    for field, expected in fields.items():
        if _text(candidate.get(field), f"strategy_candidate.{field}") != expected:
            raise ValueError("registered candidate does not match preregistration")


def _preregistration_reference(value: Mapping[str, Any]) -> dict[str, Any]:
    required = {
        "path",
        "sha256",
        "strategy_id",
        "strategy_version",
        "registration_date",
        "freeze_date",
        "forward_start_after",
        "lifecycle_scope",
    }
    optional = {"git_commit_sha", "git_commit_time"}
    if set(value) - required - optional or not required.issubset(value):
        raise ValueError("preregistration binding fields are invalid")
    path = _text(value.get("path"), "preregistration_artifact.path")
    pure_path = PurePosixPath(path)
    if (
        pure_path.is_absolute()
        or path != pure_path.as_posix()
        or any(part in {"", ".", ".."} for part in pure_path.parts)
    ):
        raise ValueError("preregistration binding path is invalid")
    sha256 = _text(value.get("sha256"), "preregistration_artifact.sha256")
    if len(sha256) != 64 or any(char not in "0123456789abcdef" for char in sha256):
        raise ValueError("preregistration binding sha256 is invalid")
    registration_date = _iso_date(
        value.get("registration_date"), "preregistration_artifact.registration_date"
    )
    freeze_date = _iso_date(
        value.get("freeze_date"), "preregistration_artifact.freeze_date"
    )
    forward_start_after = _iso_date(
        value.get("forward_start_after"),
        "preregistration_artifact.forward_start_after",
    )
    if registration_date > freeze_date or forward_start_after != freeze_date:
        raise ValueError("preregistration binding boundary is invalid")
    scope_value = value.get("lifecycle_scope")
    if not isinstance(scope_value, Mapping):
        raise ValueError("preregistration binding lifecycle scope is invalid")
    scope = {
        field: _text(scope_value.get(field), f"preregistration scope.{field}")
        for field in ("market_regime", "sector_stage", "setup", "position")
    }
    result: dict[str, Any] = {
        "path": path,
        "sha256": sha256,
        "strategy_id": _text(
            value.get("strategy_id"), "preregistration_artifact.strategy_id"
        ),
        "strategy_version": _text(
            value.get("strategy_version"), "preregistration_artifact.strategy_version"
        ),
        "registration_date": registration_date.isoformat(),
        "freeze_date": freeze_date.isoformat(),
        "forward_start_after": forward_start_after.isoformat(),
        "lifecycle_scope": scope,
    }
    git_sha = value.get("git_commit_sha")
    git_time = value.get("git_commit_time")
    if (git_sha is None) != (git_time is None):
        raise ValueError("preregistration binding Git audit metadata is incomplete")
    if git_sha is not None:
        result["git_commit_sha"] = _text(
            git_sha, "preregistration_artifact.git_commit_sha"
        )
        git_time_text = _text(git_time, "preregistration_artifact.git_commit_time")
        try:
            committed_at = datetime.fromisoformat(git_time_text)
        except ValueError as exc:
            raise ValueError(
                "preregistration binding Git audit time is invalid"
            ) from exc
        if committed_at.tzinfo is None or committed_at.utcoffset() is None:
            raise ValueError("preregistration binding Git audit time is invalid")
        result["git_commit_time"] = git_time_text
    return result


def _validate_forward_boundary(
    payload: Mapping[str, Any], artifact: Mapping[str, Any]
) -> None:
    boundary = _iso_date(
        artifact.get("forward_start_after"),
        "preregistration_artifact.forward_start_after",
    )
    source_dates = payload.get("source_dates")
    if not isinstance(source_dates, Mapping):
        raise ValueError("registered decision signal date is missing")
    signal_date = _iso_date(
        source_dates.get("signal"),
        "source_dates.signal",
    )
    if signal_date <= boundary:
        raise ValueError("forward evidence must start after preregistration boundary")
    review_hooks = payload.get("review_hooks")
    if not isinstance(review_hooks, (list, tuple)):
        return
    for hook in review_hooks:
        if not isinstance(hook, Mapping) or "signal_at" not in hook:
            continue
        window = hook.get("forward_window")
        if not isinstance(window, Mapping):
            continue
        signal_at = _timestamp(hook.get("signal_at"), "review_hooks.signal_at")
        start = _iso_date(window.get("start"), "forward_window.start")
        if signal_at.date() <= boundary or start <= boundary:
            raise ValueError(
                "forward evidence must start after preregistration boundary"
            )


def _iso_date(value: object, field_name: str) -> date:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be an ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{field_name} must be an ISO date")
    return parsed


def _timestamp(value: object, field_name: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return parsed


__all__ = ["DecisionBundle", "build_decision_bundle", "render_decision_markdown"]
