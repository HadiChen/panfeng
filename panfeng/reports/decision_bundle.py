"""Frozen v2 decision bundle DTO and renderer."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import json
from pathlib import PurePosixPath
from pathlib import Path
from typing import Any

from panfeng.contracts import (
    ActionPlan,
    DecisionStatus,
    ReviewRecord,
    SignalEvidence,
    StrategyCandidate,
    freeze_value,
    to_jsonable,
)
from panfeng.reports.artifacts import _write_bundle_locked


# P0-2: previously a literal re-declaration of contracts.DecisionStatus while
# this module already imported from contracts.
_ALLOWED_STATUSES = frozenset(status.value for status in DecisionStatus)

#: to_dict 把 payload 的必备分区**平铺**到顶层（``**payload``），schema 必须
#: 同时声明这些键，否则 additionalProperties: False 会拒绝真实工件。
_SPREAD_PAYLOAD_SECTIONS = (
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
)


def decision_bundle_json_schema() -> dict[str, Any]:
    """JSON Schema（draft 2020-12）for the serialized v2 DecisionBundle.

    描述的是 ``DecisionBundle`` 落盘形状的超集：envelope 键 + ``payload``
    嵌套分区（新工件），顶层平铺段是存量工件的兼容形状、保留在 properties
    但不再是 required。分区内部形状由各自契约的 schema / 强类型 from_dict
    负责，这里只钉 envelope 与 payload 分区存在性（TODO.md:94 十类契约统一
    JSON Schema 的最后一类）。键级 parity 由
    ``tests/test_p0_2_contract_schemas_complete.py`` 钉住。
    """

    section_shapes: dict[str, Any] = {
        "data_integrity": {"type": "object"},
        "market_state": {"type": "object"},
        "sector_state": {"type": "object"},
        "strategy_candidates": {"type": "array"},
        "position_actions": {"type": "array"},
        "execution_plan": {"type": "object"},
        "t1_plan": {"type": "object"},
        "review_hooks": {"type": "array"},
        "canonical_objects": {"type": "array"},
        "source_dates": {"type": "object"},
        "evidence_refs": {"type": "array", "items": {"type": "string"}},
        "transition_history": {"type": "array"},
        "account_constraints": {"type": "object"},
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Panfeng v2 DecisionBundle",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "report_id",
            "schema_version",
            "input_manifest_hash",
            "status",
            "research_only",
            "offline",
            "payload",
        ],
        "properties": {
            "report_id": {"type": "string", "minLength": 1},
            "schema_version": {"const": 2},
            "input_manifest_hash": {"type": "string", "minLength": 1},
            "status": {
                "type": "string",
                # 规范序（DecisionStatus：ready/partial/blocked），非字母序。
                "enum": ["ready", "partial", "blocked"],
            },
            "research_only": {"const": True},
            "offline": {"const": True},
            "payload": {
                "type": "object",
                "required": sorted(_REQUIRED_PAYLOAD_KEYS),
            },
            **{name: shape for name, shape in section_shapes.items()},
            "strategy_identity": {"type": "object"},
            "lifecycle_scope": {"type": "object"},
            "preregistration_artifact": {"type": "object"},
        },
    }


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
        normalized_payload = dict(self.payload)
        normalized_payload["position_actions"] = _normalize_position_actions(
            normalized_payload.get("position_actions")
        )
        frozen_payload = freeze_value(normalized_payload)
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
        if self.status in {"partial", "blocked"} and _position_action_executable(
            frozen_payload
        ):
            raise ValueError(
                "blocked/partial report cannot contain an executable position action"
            )
        _validate_position_action_refs(frozen_payload)
        if self.research_only is not True:
            raise ValueError("research_only must remain true")
        if self.offline is not True:
            raise ValueError("offline must remain true")
        if registered[2] is not None:
            _validate_forward_boundary(frozen_payload, registered[2])

    def to_dict(self) -> dict[str, Any]:
        """历史双份形状：payload 分区同时平铺在顶层并嵌在 ``payload`` 键里。

        ⚠️ 这是 ``digest()`` 的唯一输入，也是全部 210 个存量工件与 paper
        证据引用的形状，**不得改**。新工件落盘改用 ``to_storage_dict()``，
        两者都可读（见 ``decision_api._bundle_from_json``）。
        """
        payload = to_jsonable(self.payload)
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
        result.update(self._metadata_dict())
        return result

    def to_storage_dict(self) -> dict[str, Any]:
        """落盘形状：envelope + 单个 payload 分区，不再平铺顶层副本。

        体积约为双份形状的一半。``payload`` 键始终保留，因此所有读取端
        （dashboard / heartbeat / paper evidence）都能无分支地取到分区；
        旧的顶层平铺段在新工件里**不存在**，读取端不得依赖它。
        """
        result = {
            "report_id": self.report_id,
            "schema_version": self.schema_version,
            "input_manifest_hash": self.input_manifest_hash,
            "status": self.status,
            "research_only": True,
            "offline": True,
            "payload": to_jsonable(self.payload),
        }
        result.update(self._metadata_dict())
        return result

    def _metadata_dict(self) -> dict[str, Any]:
        if self.strategy_identity is None:
            return {}
        return {
            "strategy_identity": to_jsonable(self.strategy_identity),
            "lifecycle_scope": to_jsonable(self.lifecycle_scope),
            "preregistration_artifact": to_jsonable(self.preregistration_artifact),
        }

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
    # Section order is pinned to the documented reading order (review horizon
    # first, then market, sector, structure, conditions, risk, conflicts,
    # account, lots, budget, actions, levels, T+1, next-day plan).  The
    # per-action risk assessment has no separate section in the payload - it
    # rides in each action's overlay and reason codes - so it renders with the
    # actions, and the per-symbol execution plans (the contract-projected ones,
    # not the hand-built envelope) render between the envelope and the T1 plan.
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
        "## Review Hooks",
        "",
        _json_block(payload.get("review_hooks")),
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
        "## Conflict Resolutions",
        "",
        _json_block(payload.get("conflict_resolutions")),
        "",
        "## Account Constraints",
        "",
        _json_block(payload.get("account_constraints")),
        "",
        "## Position Actions",
        "",
        _json_block(payload.get("position_actions")),
        "",
        "## Execution Plan",
        "",
        _json_block(payload.get("execution_plan")),
        "",
        "## Execution Plans",
        "",
        _json_block(payload.get("execution_plans")),
        "",
        "## T1 Plan",
        "",
        _json_block(payload.get("t1_plan")),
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
        "## Behavioral Reminders",
        "",
        _json_block(payload.get("behavioral_reminders")),
    ]
    return "\n".join(sections)


def write_decision_bundle(
    output_dir: str | Path, bundle: DecisionBundle
) -> dict[str, object]:
    if not isinstance(bundle, DecisionBundle):
        raise ValueError("bundle must be a DecisionBundle")
    directory = Path(output_dir)
    report_path = directory / "report.json"
    markdown_path = directory / "report.md"
    report_bytes = (
        json.dumps(
            bundle.to_storage_dict(),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")
    markdown_bytes = render_decision_markdown(bundle).encode("utf-8")
    try:
        _write_bundle_locked(
            {report_path: report_bytes, markdown_path: markdown_bytes},
            lock_path=directory / ".bundle.lock",
        )
    except ValueError as exc:
        if "immutable bundle conflict" in str(exc):
            raise ValueError("immutable v2 decision artifact conflict") from exc
        raise
    return {
        "report_path": report_path,
        "markdown_path": markdown_path,
        "report_sha256": hashlib.sha256(report_bytes).hexdigest(),
        "markdown_sha256": hashlib.sha256(markdown_bytes).hexdigest(),
    }


def _execution_plan_executable(payload: Mapping[str, Any]) -> bool:
    execution_plan = payload.get("execution_plan")
    if isinstance(execution_plan, Mapping):
        return bool(execution_plan.get("executable"))
    return False


def _position_action_executable(payload: Mapping[str, Any]) -> bool:
    actions = payload.get("position_actions")
    if not isinstance(actions, Sequence) or isinstance(actions, (str, bytes)):
        return False
    return any(
        isinstance(action, Mapping) and action.get("executable") is True
        for action in actions
    )


def _normalize_position_actions(value: object) -> list[dict[str, object]]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise ValueError("position_actions must be an array of canonical ActionPlan")
    normalized: list[dict[str, object]] = []
    for item in value:
        try:
            action = (
                item if isinstance(item, ActionPlan) else ActionPlan.from_dict(item)
            )  # type: ignore[arg-type]
        except (TypeError, ValueError) as exc:
            raise ValueError("position action is not a canonical ActionPlan") from exc
        if not isinstance(action.action_plan_id, str) or not action.action_plan_id:
            raise ValueError("position action id is required")
        normalized.append(action.to_dict())
    return normalized


def deserialize_decision_bundle_payload(
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    """Strongly-typed deserialize of a v2 bundle payload (TODO.md:126).

    Partitions that already have a canonical DTO are parsed into those DTOs;
    the rest stay as plain dicts.  This is the single entry point consumers
    (web/e2e, dashboard, review tooling) should use instead of hand-rolling
    ``ActionPlan.from_dict`` / ``ReviewRecord.from_dict`` /
    ``StrategyCandidate.from_dict`` per call site.

    ``strategy_candidates`` requires the canonical candidate shape (P2-1c
    batch 2: ``object_type`` / ``setup`` mapping / ``trade_date`` /
    ``generated_at`` present); artifacts produced before that wiring fail the
    strict parse by design - consumers of legacy artifacts should keep reading
    the raw dicts.
    """
    result: dict[str, Any] = dict(payload)
    result["position_actions"] = _deserialize_position_actions(
        payload.get("position_actions")
    )
    result["review_hooks"] = _deserialize_review_hooks(payload.get("review_hooks"))
    result["strategy_candidates"] = _deserialize_strategy_candidates(
        payload.get("strategy_candidates")
    )
    return result


def _deserialize_strategy_candidates(value: object) -> list[StrategyCandidate]:
    if value is None:
        # 缺失分区 = 没有可解析的内容（bundle 构造器负责必填分区校验）；
        # 存在但畸形仍然严格拒绝。
        return []
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise ValueError("strategy_candidates must be an array")
    parsed: list[StrategyCandidate] = []
    for item in value:
        try:
            candidate = (
                item
                if isinstance(item, StrategyCandidate)
                else StrategyCandidate.from_dict(item)  # type: ignore[arg-type]
            )
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "strategy candidate is not a canonical StrategyCandidate"
            ) from exc
        parsed.append(candidate)
    return parsed


def extract_signal_evidence(payload: Mapping[str, Any]) -> tuple[SignalEvidence, ...]:
    """Aggregate canonical ``SignalEvidence`` across candidates (P0-3).

    The canonical evidence objects ride each candidate's ``evidence`` key (an
    operational-superset key, outside ``StrategyCandidate``'s field set, so the
    DTO round-trip does not carry them).  This is the consumers' single entry:
    strict parse, de-duplicated by deterministic ``evidence_id`` (the same
    observation backs every setup routed on that row), legacy artifacts
    without evidence simply yield an empty tuple.
    """
    candidates = payload.get("strategy_candidates")
    if not isinstance(candidates, Sequence) or isinstance(candidates, (str, bytes)):
        return ()
    parsed: list[SignalEvidence] = []
    seen: set[str] = set()
    for candidate in candidates:
        if not isinstance(candidate, Mapping):
            continue
        evidence = candidate.get("evidence")
        if not isinstance(evidence, Sequence) or isinstance(evidence, (str, bytes)):
            continue
        for item in evidence:
            try:
                record = (
                    item
                    if isinstance(item, SignalEvidence)
                    else SignalEvidence.from_dict(item)  # type: ignore[arg-type]
                )
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    "candidate evidence is not a canonical SignalEvidence"
                ) from exc
            if record.evidence_id in seen:
                continue
            seen.add(record.evidence_id)
            parsed.append(record)
    return tuple(parsed)


def _deserialize_position_actions(value: object) -> list[ActionPlan]:
    if value is None:
        # 同 review_hooks：缺失分区跳过（构造器已保证 bundle 必填分区），
        # 存在但畸形仍然严格拒绝。
        return []
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise ValueError("position_actions must be an array of canonical ActionPlan")
    parsed: list[ActionPlan] = []
    for item in value:
        try:
            action = (
                item if isinstance(item, ActionPlan) else ActionPlan.from_dict(item)
            )  # type: ignore[arg-type]
        except (TypeError, ValueError) as exc:
            raise ValueError("position action is not a canonical ActionPlan") from exc
        if not isinstance(action.action_plan_id, str) or not action.action_plan_id:
            raise ValueError("position action id is required")
        parsed.append(action)
    return parsed


def _deserialize_review_hooks(value: object) -> list[ReviewRecord]:
    if value is None:
        return []
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise ValueError("review_hooks must be an array")
    parsed: list[ReviewRecord] = []
    for item in value:
        try:
            record = (
                item if isinstance(item, ReviewRecord) else ReviewRecord.from_dict(item)
            )  # type: ignore[arg-type]
        except (TypeError, ValueError) as exc:
            raise ValueError("review hook is not a canonical ReviewRecord") from exc
        parsed.append(record)
    return parsed


def _validate_position_action_refs(payload: Mapping[str, Any]) -> None:
    objects = payload.get("canonical_objects")
    if not isinstance(objects, Sequence) or isinstance(objects, (str, bytes)):
        raise ValueError("canonical_objects must be an array")
    action_ids: set[str] = set()
    for item in objects:
        if not isinstance(item, Mapping) or item.get("object_type") != "action_plan":
            continue
        object_id = item.get("object_id")
        if not isinstance(object_id, str) or not object_id.strip():
            raise ValueError("canonical action object id is required")
        action_ids.add(object_id)
    actions = payload.get("position_actions")
    if not isinstance(actions, Sequence) or isinstance(actions, (str, bytes)):
        raise ValueError("position_actions must be an array")
    for action in actions:
        if (
            not isinstance(action, Mapping)
            or action.get("action_plan_id") not in action_ids
        ):
            raise ValueError("position action canonical object identity mismatch")


def _json_block(value: object) -> str:
    return (
        "```json\n"
        + json.dumps(
            to_jsonable(value),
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
    if not isinstance(identity_value, Mapping):
        raise AssertionError("identity_value is not a Mapping")
    if not isinstance(scope_value, Mapping):
        raise AssertionError("scope_value is not a Mapping")
    if not isinstance(artifact_value, Mapping):
        raise AssertionError("artifact_value is not a Mapping")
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
    return freeze_value(identity), freeze_value(scope), freeze_value(artifact)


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
        observed = candidate.get(field)
        if field == "setup" and isinstance(observed, Mapping):
            # Canonical StrategyCandidate.setup is a mapping; the registered
            # scope names the setup via its ``setup_type``.
            observed = observed.get("setup_type")
        if _text(observed, f"strategy_candidate.{field}") != expected:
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


def expand_report_sections(raw: Mapping[str, Any]) -> dict[str, Any]:
    """R-5 兼容双读：把只含 ``payload`` 键的新工件还原成历史展开视图。

    7.6 之后磁盘上只写一份（体积减半）；存量 210 个双份工件顶层仍平铺各
    section。简报 / OOS / 诊断脚本 / 集成测试等只读消费者历史上直接读顶层
    section，这里在内存里补齐，避免它们各自改口径。

    顶层已有的键优先保留（``setdefault``），防止存量工件里顶层与 payload
    万一不一致时静默改口径；对没有 ``payload`` 键的普通 JSON 是 no-op。
    """

    result = dict(raw)
    payload = raw.get("payload")
    if isinstance(payload, Mapping):
        for key, value in payload.items():
            result.setdefault(key, value)
    return result


__all__ = [
    "DecisionBundle",
    "build_decision_bundle",
    "deserialize_decision_bundle_payload",
    "expand_report_sections",
    "extract_signal_evidence",
    "render_decision_markdown",
    "write_decision_bundle",
]
