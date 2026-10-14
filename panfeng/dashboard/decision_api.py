"""Read-only projection of immutable v2 decision bundles."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
import json
import math
from pathlib import Path
from types import MappingProxyType
from typing import Any

from panfeng.dashboard.decision_schemas import (
    CandidateDetail,
    DecisionAccountSnapshot,
    DecisionDataQualityResponse,
    DecisionDataQualityRow,
    DecisionDetail,
    DecisionEvidence,
    DecisionListResponse,
    DecisionQualityObservation,
    DecisionReviewHooks,
    DecisionSummary,
)
from panfeng.contracts import DecisionStatus
from panfeng.reports.artifacts import (
    REPORT_SESSIONS,
    REPORT_SESSION_ORDER,
    ReportIdentity,
    parse_report_id,
)
from panfeng.reports.decision_bundle import DecisionBundle, build_decision_bundle


DECISION_ARTIFACT_ROOT = Path("data/reports/v2")
DECISION_ARTIFACT_NAME = "report.json"
DEFAULT_DECISION_LIMIT = 50
MAX_DECISION_LIMIT = 500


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


class DecisionFilterError(DecisionProjectionError):
    """Raised when a v2 decision filter cannot be applied as asked."""


class DecisionBundleStore:
    """Load v2 bundles from one configured, root-confined artifact directory."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    def list_report_ids(self) -> tuple[str, ...]:
        """List decision directories, newest canonical decision first.

        Canonical ids (``make_report_id`` output) are ordered by
        ``(trade_date, generated_at, session)`` — not by directory name. Sorting
        the raw names makes ``intraday`` outrank ``close`` and lets hand-made
        validation directories such as ``...-batch4-validation-v4`` win, because
        ``b`` > ``2`` lexicographically. Ids that cannot be parsed carry no
        ordering information, so they are appended at the end, still readable by
        id but never competing for recency.
        """
        try:
            entries = tuple(self.root.iterdir())
        except FileNotFoundError:
            return ()
        except OSError as exc:
            raise DecisionArtifactInvalidError(
                "decision artifact root unavailable"
            ) from exc
        canonical: list[tuple[str, ReportIdentity]] = []
        unparsed: list[str] = []
        for entry in entries:
            if entry.is_dir() and _safe_identifier(entry.name):
                identity = parse_report_id(entry.name)
                if identity is None:
                    unparsed.append(entry.name)
                else:
                    canonical.append((entry.name, identity))
        canonical.sort(key=_recency_key, reverse=True)
        unparsed.sort(reverse=True)
        return tuple(report_id for report_id, _ in canonical) + tuple(unparsed)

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
        """Load the newest canonical decision.

        Fail-closed: when every directory is non-canonical the recency is
        unknowable, so this raises instead of returning an arbitrary directory.
        """
        for report_id in self.list_report_ids():
            if parse_report_id(report_id) is not None:
                return self.load(report_id)
        raise DecisionNotFoundError("decision report not found")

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


@dataclass(frozen=True)
class DecisionFilters:
    """Identity filters for the v2 decision list.

    Mirrors the v1 ``ReportFilters`` surface (date / range / session / status).
    An artifact with no parseable identity never matches an identity filter —
    it is not "a decision of some day", so returning it would be a guess.
    """

    trade_date: date | None = None
    trade_date_from: date | None = None
    trade_date_to: date | None = None
    session: str | None = None
    # Accepts the raw query string: ``__post_init__`` normalises it to a
    # ``DecisionStatus`` or rejects it, so callers never see the string form.
    status: str | DecisionStatus | None = None

    def __post_init__(self) -> None:
        if (
            self.trade_date_from is not None
            and self.trade_date_to is not None
            and self.trade_date_from > self.trade_date_to
        ):
            raise DecisionFilterError(
                "trade_date_from must be on or before trade_date_to"
            )
        if self.session is not None and self.session not in REPORT_SESSIONS:
            raise DecisionFilterError("decision session filter is invalid")
        if self.status is not None:
            try:
                object.__setattr__(self, "status", DecisionStatus(self.status))
            except ValueError as exc:
                raise DecisionFilterError("decision status filter is invalid") from exc

    def has_identity_filter(self) -> bool:
        return any(
            value is not None
            for value in (
                self.trade_date,
                self.trade_date_from,
                self.trade_date_to,
                self.session,
            )
        )

    def matches(self, summary: DecisionSummary) -> bool:
        if self.status is not None and summary.status != self.status:
            return False
        if not self.has_identity_filter():
            return True
        trade_date = summary.trade_date
        if trade_date is None:
            return False
        if self.trade_date is not None and trade_date != self.trade_date:
            return False
        if self.trade_date_from is not None and trade_date < self.trade_date_from:
            return False
        if self.trade_date_to is not None and trade_date > self.trade_date_to:
            return False
        if self.session is not None and summary.session != self.session:
            return False
        return True


class DecisionProjectionService:
    def __init__(self, store: DecisionBundleStore) -> None:
        self.store = store

    def list_decisions(
        self,
        filters: DecisionFilters | None = None,
        *,
        limit: int = DEFAULT_DECISION_LIMIT,
        cursor: str | None = None,
    ) -> DecisionListResponse:
        """One page of the v2 decision list, newest first.

        ``cursor`` is the ``report_id`` of the previous page's last item.  The
        order is ``(trade_date, generated_at, session)`` descending, which can
        tie; ``report_id`` is unique, so paging on it cannot skip or repeat a
        row at a tie.  Filtering happens *before* paging, otherwise a page
        could come back short or mix in rows the caller asked to exclude.
        An unknown cursor is rejected rather than guessed at.
        """
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= MAX_DECISION_LIMIT
        ):
            raise DecisionFilterError(
                f"decision limit must be between 1 and {MAX_DECISION_LIMIT}"
            )
        items = [
            _summary(self.store.load(report_id))
            for report_id in self.store.list_report_ids()
        ]
        if filters is not None:
            items = [item for item in items if filters.matches(item)]
        if cursor is not None:
            if not isinstance(cursor, str):
                raise DecisionFilterError("decision cursor must be a string")
            identifiers = [item.report_id for item in items]
            if cursor not in identifiers:
                raise DecisionFilterError("decision cursor is not in the result set")
            items = items[identifiers.index(cursor) + 1 :]
        # The cursor is this page's *last* item, and the next page resumes
        # strictly after it.  Pointing at the next page's first item instead
        # would drop that item on the floor.
        next_cursor = items[limit - 1].report_id if len(items) > limit else None
        return DecisionListResponse(items=items[:limit], next_cursor=next_cursor)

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

    def data_quality(self, report_id: str) -> DecisionDataQualityResponse:
        bundle = self.store.load(report_id)
        data_integrity = _mapping(bundle.payload.get("data_integrity"))
        status = data_integrity.get("status")
        return DecisionDataQualityResponse(
            report_id=bundle.report_id,
            status=status if isinstance(status, str) and status else "unknown",
            reason_codes=_string_list(data_integrity.get("reason_codes")),
            rows=_quality_rows(data_integrity),
            observations=_quality_observations(data_integrity),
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


def _quality_rows(data_integrity: Mapping[str, Any]) -> list[DecisionDataQualityRow]:
    gates = data_integrity.get("source_gates")
    if not isinstance(gates, Mapping):
        return []
    rows = []
    for gate_key, gate in gates.items():
        if not isinstance(gate, Mapping):
            continue
        status = gate.get("status")
        status_text = status if isinstance(status, str) and status else "unknown"
        rows.append(
            DecisionDataQualityRow(
                gate_key=str(gate.get("gate_id") or gate_key),
                status=status_text,
                allowed=status_text == "available",
                reason=_text_or_none(gate.get("reason")),
                reason_codes=_string_list(gate.get("reason_codes")),
                data_date=_parse_date(gate.get("data_date")),
                last_success_at=_parse_datetime(gate.get("last_success_at")),
                source_identity=_string_list(gate.get("source_identity")),
                evidence_count=_sequence_length(gate.get("evidence_refs")),
                error_count=_sequence_length(gate.get("error_refs")),
            )
        )
    rows.sort(key=lambda row: row.gate_key)
    return rows


def _quality_observations(
    data_integrity: Mapping[str, Any],
) -> list[DecisionQualityObservation]:
    """Project point-in-time facts through an allowlist.

    Facts keep ``raw_path`` (an absolute local path) and ``raw_content_hash``,
    so the projection copies named fields only instead of dumping the mapping.
    """
    facts = data_integrity.get("facts")
    items = facts.get("items") if isinstance(facts, Mapping) else None
    if not isinstance(items, (list, tuple)):
        return []
    observations = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        source = item.get("source")
        if not isinstance(source, str) or not source:
            continue
        observations.append(
            DecisionQualityObservation(
                source=source,
                thscode=_text_or_none(item.get("thscode")),
                data_kind=_text_or_none(item.get("data_kind")),
                data_date=_parse_date(item.get("data_date")),
                checked_at=_parse_datetime(item.get("checked_at")),
                adjustment=_text_or_none(item.get("effective_adjust")),
                fact_key=_text_or_none(item.get("fact_key")),
                reason_codes=_string_list(item.get("reason_codes")),
            )
        )
    return observations


def _text_or_none(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _parse_date(value: object) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _parse_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _sequence_length(value: object) -> int:
    return len(value) if isinstance(value, (list, tuple)) else 0


def _recency_key(item: tuple[str, ReportIdentity]) -> tuple[Any, ...]:
    _, identity = item
    return (
        identity.trade_date,
        identity.generated_at,
        REPORT_SESSION_ORDER[identity.session],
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
    identity = parse_report_id(bundle.report_id)
    return DecisionSummary(
        report_id=bundle.report_id,
        schema_version=bundle.schema_version,
        input_manifest_hash=bundle.input_manifest_hash,
        status=DecisionStatus(bundle.status),
        research_only=bundle.research_only,
        offline=bundle.offline,
        trade_date=identity.trade_date if identity is not None else None,
        session=identity.session if identity is not None else None,
        generated_at=identity.generated_at if identity is not None else None,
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
        behavioral_reminders=[
            dict(item)
            for item in _mapping_sequence(payload.get("behavioral_reminders"))
        ],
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
    "DecisionFilterError",
    "DecisionFilters",
    "DecisionListResponse",
    "DecisionNotFoundError",
    "DecisionProjectionError",
    "DecisionProjectionService",
    "DecisionReviewHooks",
    "DecisionSummary",
]
