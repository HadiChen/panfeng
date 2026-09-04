"""Read-only projection of immutable v2 decision bundles."""

from __future__ import annotations

from collections.abc import Mapping
import json
import math
from pathlib import Path
from types import MappingProxyType
from typing import Any

from panfeng.dashboard.decision_schemas import (
    CandidateDetail,
    DecisionAccountSnapshot,
    DecisionDetail,
    DecisionEvidence,
    DecisionListResponse,
    DecisionReviewHooks,
    DecisionSummary,
)
from panfeng.dashboard.schemas import DecisionStatus
from panfeng.reports.decision_bundle import DecisionBundle, build_decision_bundle


DECISION_ARTIFACT_ROOT = Path("data/reports/v2")
DECISION_ARTIFACT_NAME = "report.json"


class DecisionProjectionError(Exception):
    """Base class for v2 decision projection failures."""


class DecisionNotFoundError(DecisionProjectionError):
    """Raised when no indexed v2 decision exists."""


class DecisionArtifactMissingError(DecisionProjectionError):
    """Raised when a v2 decision directory has no report artifact."""


class DecisionArtifactInvalidError(DecisionProjectionError):
    """Raised when a v2 decision artifact is malformed or unsafe."""


class DecisionArtifactConflictError(DecisionProjectionError):
    """Raised when duplicated or requested v2 identity does not match."""


class DecisionBundleStore:
    """Load v2 bundles from one configured, root-confined artifact directory."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    def list_report_ids(self) -> tuple[str, ...]:
        try:
            entries = tuple(self.root.iterdir())
        except FileNotFoundError:
            return ()
        except OSError as exc:
            raise DecisionArtifactInvalidError(
                "decision artifact root unavailable"
            ) from exc
        report_ids = []
        for entry in entries:
            if entry.is_dir() and _safe_identifier(entry.name):
                report_ids.append(entry.name)
        return tuple(sorted(report_ids, reverse=True))

    def load(self, report_id: str) -> DecisionBundle:
        if not _safe_identifier(report_id):
            raise DecisionArtifactInvalidError("decision report id is invalid")
        report_path = self._confined_path(report_id)
        try:
            raw = report_path.read_bytes()
        except FileNotFoundError as exc:
            raise DecisionArtifactMissingError("decision artifact not found") from exc
        except OSError as exc:
            raise DecisionArtifactInvalidError(
                "decision artifact cannot be read"
            ) from exc
        try:
            value = json.loads(
                raw.decode("utf-8"), parse_constant=_reject_non_finite_constant
            )
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise DecisionArtifactInvalidError("decision artifact is invalid") from exc
        if not isinstance(value, dict):
            raise DecisionArtifactInvalidError("decision artifact is invalid")
        return _bundle_from_json(value, report_id=report_id)

    def latest(self) -> DecisionBundle:
        report_ids = self.list_report_ids()
        if not report_ids:
            raise DecisionNotFoundError("decision report not found")
        return self.load(report_ids[0])

    def _confined_path(self, report_id: str) -> Path:
        candidate = self.root / report_id / DECISION_ARTIFACT_NAME
        resolved = candidate.resolve(strict=False)
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise DecisionArtifactInvalidError(
                "decision artifact path is invalid"
            ) from exc
        return candidate


class DecisionProjectionService:
    def __init__(self, store: DecisionBundleStore) -> None:
        self.store = store

    def list_decisions(self) -> DecisionListResponse:
        return DecisionListResponse(
            items=[
                _summary(self.store.load(report_id))
                for report_id in self.store.list_report_ids()
            ]
        )

    def latest(self) -> DecisionDetail:
        return _detail(self.store.latest())

    def detail(self, report_id: str) -> DecisionDetail:
        return _detail(self.store.load(report_id))

    def candidate(self, report_id: str, candidate_id: str) -> CandidateDetail:
        bundle = self.store.load(report_id)
        candidates = _mapping_sequence(bundle.payload.get("strategy_candidates"))
        for index, candidate in enumerate(candidates):
            identity = _candidate_identity(candidate)
            if identity == candidate_id:
                return CandidateDetail(
                    report_id=bundle.report_id,
                    candidate_id=identity,
                    index=index,
                    candidate=_object_dict(candidate),
                    evidence_refs=_string_list(candidate.get("evidence_refs")),
                )
        raise DecisionNotFoundError("decision candidate not found")

    def evidence(self, report_id: str) -> DecisionEvidence:
        bundle = self.store.load(report_id)
        return DecisionEvidence(
            report_id=bundle.report_id,
            data_integrity=_object_dict(bundle.payload.get("data_integrity")),
            source_dates=_object_dict(bundle.payload.get("source_dates")),
            evidence_refs=_string_list(bundle.payload.get("evidence_refs")),
        )

    def account(self, report_id: str) -> DecisionAccountSnapshot:
        bundle = self.store.load(report_id)
        return DecisionAccountSnapshot(
            report_id=bundle.report_id,
            account_constraints=_object_dict(bundle.payload.get("account_constraints")),
            position_actions=[
                _object_dict(item)
                for item in _mapping_sequence(bundle.payload.get("position_actions"))
            ],
            t1_plan=_object_dict(bundle.payload.get("t1_plan")),
        )

    def review(self, report_id: str) -> DecisionReviewHooks:
        bundle = self.store.load(report_id)
        return DecisionReviewHooks(
            report_id=bundle.report_id,
            review_hooks=_jsonable(bundle.payload.get("review_hooks")),
            transition_history=[
                dict(item)
                for item in _mapping_sequence(bundle.payload.get("transition_history"))
            ],
        )


def _bundle_from_json(value: dict[str, Any], *, report_id: str) -> DecisionBundle:
    required = {
        "report_id",
        "schema_version",
        "input_manifest_hash",
        "status",
        "research_only",
        "offline",
        "payload",
    }
    if set(value) < required:
        raise DecisionArtifactInvalidError(
            "decision artifact is missing required fields"
        )
    if value.get("report_id") != report_id:
        raise DecisionArtifactConflictError("decision report identity conflict")
    if value.get("research_only") is not True or value.get("offline") is not True:
        raise DecisionArtifactInvalidError(
            "decision artifact must be local and research-only"
        )
    payload = value.get("payload")
    if not isinstance(payload, Mapping):
        raise DecisionArtifactInvalidError("decision payload is invalid")
    _validate_payload_sections(payload)
    for key in payload:
        if key in value and value[key] != payload[key]:
            raise DecisionArtifactConflictError("decision payload identity conflict")
    try:
        return build_decision_bundle(
            report_id=report_id,
            input_manifest_hash=value["input_manifest_hash"],
            status=value["status"],
            payload=payload,
            schema_version=value["schema_version"],
            research_only=value["research_only"],
            offline=value["offline"],
        )
    except (TypeError, ValueError) as exc:
        raise DecisionArtifactInvalidError("decision artifact is invalid") from exc


def _summary(bundle: DecisionBundle) -> DecisionSummary:
    return DecisionSummary(
        report_id=bundle.report_id,
        schema_version=bundle.schema_version,
        input_manifest_hash=bundle.input_manifest_hash,
        status=DecisionStatus(bundle.status),
        research_only=bundle.research_only,
        offline=bundle.offline,
    )


def _validate_payload_sections(payload: Mapping[str, Any]) -> None:
    mapping_sections = (
        "data_integrity",
        "market_state",
        "sector_state",
        "execution_plan",
        "t1_plan",
        "source_dates",
        "account_constraints",
    )
    sequence_sections = (
        "strategy_candidates",
        "position_actions",
        "canonical_objects",
        "transition_history",
    )
    if any(not isinstance(payload.get(key), Mapping) for key in mapping_sections):
        raise DecisionArtifactInvalidError("decision payload section must be an object")
    if any(
        not isinstance(payload.get(key), (list, tuple))
        or any(not isinstance(item, Mapping) for item in payload[key])
        for key in sequence_sections
    ):
        raise DecisionArtifactInvalidError(
            "decision payload section must be an object list"
        )
    if not isinstance(payload.get("evidence_refs"), (list, tuple)) or any(
        not isinstance(item, str) for item in payload["evidence_refs"]
    ):
        raise DecisionArtifactInvalidError("decision evidence refs must be strings")
    review_hooks = payload.get("review_hooks")
    if not isinstance(review_hooks, (Mapping, list, tuple)):
        raise DecisionArtifactInvalidError("decision review hooks have invalid type")


def _detail(bundle: DecisionBundle) -> DecisionDetail:
    payload = _jsonable(bundle.payload)
    assert isinstance(payload, dict)
    return DecisionDetail(
        **_summary(bundle).model_dump(),
        data_integrity=dict(_mapping(payload["data_integrity"])),
        market_state=dict(_mapping(payload["market_state"])),
        sector_state=dict(_mapping(payload["sector_state"])),
        strategy_candidates=[
            dict(item) for item in _mapping_sequence(payload["strategy_candidates"])
        ],
        position_actions=[
            dict(item) for item in _mapping_sequence(payload["position_actions"])
        ],
        execution_plan=dict(_mapping(payload["execution_plan"])),
        t1_plan=dict(_mapping(payload["t1_plan"])),
        review_hooks=_jsonable(payload["review_hooks"]),
        canonical_objects=[
            dict(item) for item in _mapping_sequence(payload["canonical_objects"])
        ],
        source_dates=dict(_mapping(payload["source_dates"])),
        evidence_refs=_string_list(payload["evidence_refs"]),
        transition_history=[
            dict(item) for item in _mapping_sequence(payload["transition_history"])
        ],
        account_constraints=dict(_mapping(payload["account_constraints"])),
    )


def _safe_identifier(value: object) -> bool:
    return (
        isinstance(value, str)
        and bool(value)
        and len(value) <= 256
        and value == value.strip()
        and "/" not in value
        and "\\" not in value
        and value not in {".", ".."}
    )


def _candidate_identity(candidate: Mapping[str, Any]) -> str:
    for key in ("candidate_id", "code", "symbol"):
        value = candidate.get(key)
        if isinstance(value, str) and _safe_identifier(value):
            return value
    raise DecisionArtifactInvalidError("decision candidate identity is invalid")


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _object_dict(value: object) -> dict[str, Any]:
    result = _jsonable(value)
    return result if isinstance(result, dict) else {}


def _mapping_sequence(value: object) -> tuple[Mapping[str, Any], ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(item for item in value if isinstance(item, Mapping))


def _string_list(value: object) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return [item for item in value if isinstance(item, str)]


def _jsonable(value: object) -> Any:
    if isinstance(value, MappingProxyType):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        raise DecisionArtifactInvalidError(
            "decision artifact contains non-finite values"
        )
    return value


def _reject_non_finite_constant(_: str) -> None:
    raise ValueError("decision artifact contains non-finite values")


__all__ = [
    "CandidateDetail",
    "DecisionAccountSnapshot",
    "DecisionArtifactConflictError",
    "DecisionArtifactInvalidError",
    "DecisionArtifactMissingError",
    "DecisionBundleStore",
    "DecisionDetail",
    "DecisionEvidence",
    "DecisionListResponse",
    "DecisionNotFoundError",
    "DecisionProjectionError",
    "DecisionProjectionService",
    "DecisionReviewHooks",
    "DecisionSummary",
]
