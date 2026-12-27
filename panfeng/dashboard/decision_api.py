"""Read-only projection of immutable v2 decision bundles."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import json
import math
from pathlib import Path
from types import MappingProxyType
from typing import Any
from zoneinfo import ZoneInfo

from panfeng.dashboard.decision_summary import (
    derive_decision_summary,
    derive_state_details,
)
from panfeng.dashboard.decision_schemas import (
    CandidateDetail,
    DecisionSummaryResponse,
    SummaryCandidate,
    DecisionAccountSnapshot,
    DecisionDataQualityResponse,
    DecisionDataQualityRow,
    DecisionDetail,
    DecisionEvidence,
    DecisionListResponse,
    DecisionMarketContextResponse,
    MarketBenchmarkContext,
    DecisionQualityObservation,
    DecisionReviewHooks,
    DecisionSummary,
    DecisionTimeSeriesResponse,
    TimeSeriesAction,
    TimeSeriesGap,
    TimeSeriesPoint,
)
from panfeng.contracts import DecisionStatus
from panfeng.reports.artifacts import (
    REPORT_SESSIONS,
    REPORT_SESSION_ORDER,
    ReportIdentity,
    parse_report_id,
)
from panfeng.regime.market_benchmark import market_benchmark_for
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
        bundle, _ = self.load_with_digest(report_id)
        return bundle

    def load_with_digest(self, report_id: str) -> tuple[DecisionBundle, str]:
        """Load one bundle and its on-disk SHA-256, verifying any sidecar digest.

        When a ``report.json.sha256`` sidecar is present the file's content hash
        must match it; a mismatch (silent tampering) is rejected fail-closed.
        Legacy artifacts without a sidecar still load — there is no external
        reference to compare against, so they are not falsely rejected.
        """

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
        content_sha256 = hashlib.sha256(raw).hexdigest()
        _verify_sidecar_digest(report_path, content_sha256)
        try:
            value = json.loads(
                raw.decode("utf-8"), parse_constant=_reject_non_finite_constant
            )
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise DecisionArtifactInvalidError("decision artifact is invalid") from exc
        if not isinstance(value, dict):
            raise DecisionArtifactInvalidError("decision artifact is invalid")
        return _bundle_from_json(value, report_id=report_id), content_sha256

    def latest(self) -> DecisionBundle:
        bundle, _ = self.latest_with_digest()
        return bundle

    def latest_with_digest(self) -> tuple[DecisionBundle, str]:
        """Load the newest canonical decision and its SHA-256.

        Fail-closed: when every directory is non-canonical the recency is
        unknowable, so this raises instead of returning an arbitrary directory.
        """
        for report_id in self.list_report_ids():
            if parse_report_id(report_id) is not None:
                return self.load_with_digest(report_id)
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
        items: list[DecisionSummary] = []
        for report_id in self.store.list_report_ids():
            try:
                bundle, digest = self.store.load_with_digest(report_id)
            except DecisionArtifactMissingError:
                # data/reports/v2 根下还并存 paper 结算与扫描等非决策目录，
                # 它们没有 report.json，不是决策工件。跳过它们以免整页列表
                # fail-closed；损坏或身份冲突的工件仍照常抛出。
                continue
            items.append(_summary(bundle, digest))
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
        bundle, digest = self.store.latest_with_digest()
        return _detail(bundle, digest)

    def detail(self, report_id: str) -> DecisionDetail:
        bundle, digest = self.store.load_with_digest(report_id)
        return _detail(bundle, digest)

    def market_context(
        self, report_id: str, market: Any
    ) -> DecisionMarketContextResponse:
        """R-4：按决策交易日与候选所属市场，展开各基准的可复核数字。

        交易日与候选代码都来自冻结工件；基准分派用 ``market_benchmark_for``
        真源。数字与状态由 ``market.benchmark_context()`` 从 index_daily_bars
        现算；取不到就是 unavailable + None，绝不用个股价格冒充基准。
        """
        # report_id 已由 API 层 _bounded_id 校验；service 层只做只读投影。
        bundle = self.store.load(report_id)
        identity = parse_report_id(report_id)
        trade_date = identity.trade_date if identity is not None else None
        codes = {
            str(raw.get("code") or raw.get("symbol"))
            for raw in _mapping_sequence(bundle.payload.get("strategy_candidates"))
            if isinstance(raw.get("code") or raw.get("symbol"), str)
        }
        benchmarks = sorted({market_benchmark_for(code) for code in codes})
        items: list[MarketBenchmarkContext] = []
        for code in benchmarks:
            if trade_date is None:
                items.append(
                    MarketBenchmarkContext(
                        thscode=code,
                        trade_date=None,
                        close=None,
                        ma20=None,
                        ma60=None,
                        status="unavailable",
                        bar_count=0,
                    )
                )
                continue
            raw = market.benchmark_context(
                thscode=code, trade_date=trade_date.isoformat()
            )
            items.append(MarketBenchmarkContext.model_validate(raw))
        return DecisionMarketContextResponse(
            report_id=report_id, trade_date=trade_date, benchmarks=items
        )

    def summary(self, report_id: str) -> DecisionSummaryResponse:
        """R-5 / 7.4：十字段封顶的类型化候选摘要（纯加法，不动详情端点）。

        字段全部从冻结 payload 原样投影；数值缺失为 None、理由码缺失为空列表，
        绝不在这里补默认值或重算业务指标。详情仍走既有详情端点。
        """
        detail = self.detail(report_id)
        bundle = self.store.load(report_id)
        payload = bundle.payload
        rows: list[SummaryCandidate] = []
        for raw in _mapping_sequence(payload.get("strategy_candidates")):
            setup = _mapping(raw.get("setup_evaluation"))
            blockers = [
                code
                for code in _string_list(raw.get("reason_codes"))
                if code.startswith(("veto:", "condition_failed:"))
            ]
            rows.append(
                SummaryCandidate(
                    code=str(
                        raw.get("code")
                        if isinstance(raw.get("code"), str)
                        else raw.get("symbol")
                        if isinstance(raw.get("symbol"), str)
                        else _candidate_identity(raw)
                    ),
                    name=raw.get("name") if isinstance(raw.get("name"), str) else None,
                    structure=raw.get("structure_stage")
                    if isinstance(raw.get("structure_stage"), str)
                    else None,
                    setup=setup.get("setup_type")
                    if isinstance(setup.get("setup_type"), str)
                    else None,
                    classification=raw.get("classification")
                    if isinstance(raw.get("classification"), str)
                    else None,
                    price=_optional_number(raw.get("current_price")),
                    trigger=_optional_number(
                        setup.get("trigger_price", raw.get("trigger_price"))
                    ),
                    invalidation=_optional_number(
                        setup.get("invalidation_price", raw.get("invalidation"))
                    ),
                    blockers=blockers,
                    executable=raw.get("executable")
                    if isinstance(raw.get("executable"), bool)
                    else None,
                )
            )
        sector_state = _mapping(payload.get("sector_state"))
        sector_pairs = _mapping(sector_state.get("sectors"))
        gates = [
            {"key": key, **dict(_mapping(value))}
            for key, value in _mapping(
                _mapping(payload.get("data_integrity")).get("source_gates")
            ).items()
        ]
        return DecisionSummaryResponse(
            report_id=detail.report_id,
            verdict=detail.verdict,
            market=detail.market_state,
            sectors=[
                {"code": code, "stage": stage} for code, stage in sector_pairs.items()
            ],
            candidates=rows,
            positions=[
                dict(item)
                for item in _mapping_sequence(
                    _mapping(payload.get("account_constraints")).get("positions")
                )
            ],
            gates=gates,
        )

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

    def timeseries(
        self,
        report_id: str,
        thscode: str,
        bars: list[dict[str, Any]],
        prior_close: float | None,
    ) -> DecisionTimeSeriesResponse:
        """Build the read-only v2 time-series contract for one symbol.

        ``bars`` and ``prior_close`` are fetched by the caller from the frozen
        read-only ``minute_bars`` evidence; this method only projects them and
        never recomputes or fetches live data.
        """

        bundle = self.store.load(report_id)
        identity = parse_report_id(report_id)
        trade_date = identity.trade_date if identity is not None else None
        generated_at = identity.generated_at if identity is not None else None
        data_integrity = _mapping(bundle.payload.get("data_integrity"))
        status = data_integrity.get("status")
        source_status = status if isinstance(status, str) and status else "unknown"
        action = _find_candidate_action(bundle.payload, thscode)
        return _build_timeseries_response(
            report_id=report_id,
            thscode=thscode,
            trade_date=trade_date,
            generated_at=generated_at,
            source_status=source_status,
            bars=bars,
            prior_close=prior_close,
            action=action,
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


def _verify_sidecar_digest(report_path: Path, content_sha256: str) -> None:
    """Reject a v2 artifact whose content hash diverges from its sidecar.

    A missing sidecar is treated as a legacy artifact (no external reference),
    not a tamper signal. A present-but-different digest is fail-closed.
    """

    sidecar = report_path.with_name(f"{report_path.name}.sha256")
    if not sidecar.exists():
        return
    try:
        recorded = sidecar.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise DecisionArtifactInvalidError(
            "decision artifact digest is unreadable"
        ) from exc
    recorded_hash = recorded.split()[0] if recorded else ""
    if recorded_hash != content_sha256:
        raise DecisionArtifactInvalidError("decision artifact digest mismatch")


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
    # 存量工件（双份）顶层平铺段必须与 payload 一致；新工件只有 payload
    # 键，顶层没有平铺段——那是合法的新形状，不是缺失。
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


def _summary(bundle: DecisionBundle, content_sha256: str) -> DecisionSummary:
    identity = parse_report_id(bundle.report_id)
    return DecisionSummary(
        report_id=bundle.report_id,
        schema_version=bundle.schema_version,
        input_manifest_hash=bundle.input_manifest_hash,
        content_sha256=content_sha256,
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


def _detail(bundle: DecisionBundle, content_sha256: str) -> DecisionDetail:
    payload = _jsonable(bundle.payload)
    if not isinstance(payload, dict):
        raise AssertionError("payload is not a dict")
    summary_projection = derive_decision_summary(payload)
    state_details = derive_state_details(payload)
    enriched_market = state_details[0] if state_details else payload["market_state"]
    enriched_sector = state_details[1] if state_details else payload["sector_state"]
    return DecisionDetail(
        **_summary(bundle, content_sha256).model_dump(),
        verdict=summary_projection.verdict if summary_projection else None,
        blockers=summary_projection.blockers if summary_projection else [],
        data_integrity=dict(_mapping(payload["data_integrity"])),
        market_state=dict(_mapping(enriched_market)),
        sector_state=dict(_mapping(enriched_sector)),
        strategy_candidates=[
            dict(item) for item in _mapping_sequence(payload["strategy_candidates"])
        ],
        position_actions=[
            dict(item) for item in _mapping_sequence(payload["position_actions"])
        ],
        execution_plan=dict(_mapping(payload["execution_plan"])),
        execution_plans=[
            dict(item) for item in _mapping_sequence(payload.get("execution_plans"))
        ],
        pipeline_stage=(
            stage if isinstance(stage := payload.get("pipeline_stage"), str) else None
        ),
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
        conflict_resolutions=[
            dict(item)
            for item in _mapping_sequence(payload.get("conflict_resolutions"))
        ],
        lifecycle_scope=dict(_mapping(bundle.lifecycle_scope)),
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


def _find_candidate_action(
    payload: Mapping[str, Any], thscode: str
) -> TimeSeriesAction | None:
    """Decision-level action annotation for ``thscode``, if it is a candidate.

    Matches on the symbol ``code``/``symbol`` (or ``candidate_id``), not the
    bundle's internal candidate identity, because the time-series is keyed by the
    market symbol the operator queries.
    """

    for candidate in _mapping_sequence(payload.get("strategy_candidates")):
        code = (
            candidate.get("code")
            or candidate.get("symbol")
            or candidate.get("candidate_id")
        )
        if code != thscode:
            continue
        action_type = (
            candidate.get("action_type")
            or candidate.get("action")
            or candidate.get("classification")
        )
        label = candidate.get("label") or action_type or "candidate"
        return TimeSeriesAction(
            time=None,
            label=str(label),
            action_type=str(action_type) if action_type is not None else "unknown",
        )
    return None


def _as_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


# 分钟线时间戳是北京墙钟裸时间（sidecar 里开盘即 09:30），数据库列又是
# timezone-naive，所以比较前必须按市场时区补时区，不能贴报告的 UTC 时区。
MARKET_TIMEZONE = ZoneInfo("Asia/Shanghai")


def _to_aware(ts: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(ts)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=MARKET_TIMEZONE)
    return parsed


def _build_timeseries_response(
    *,
    report_id: str,
    thscode: str,
    trade_date: date | None,
    generated_at: datetime | None,
    source_status: str,
    bars: list[dict[str, Any]],
    prior_close: float | None,
    action: TimeSeriesAction | None,
) -> DecisionTimeSeriesResponse:
    """Project frozen ``minute_bars`` into the v2 time-series contract.

    Fail-closed: any bar stamped after the decision was generated (intraday
    future data) is dropped, and malformed samples are skipped rather than
    patched. The browser must consume ``points`` verbatim.
    """

    points: list[TimeSeriesPoint] = []
    cum_turnover = 0.0
    cum_volume = 0.0
    closes: list[float] = []
    first_open: float | None = None
    first_time: str | None = None
    for bar in bars:
        ts = bar.get("timestamp")
        close = _as_float(bar.get("close"))
        volume = _as_int(bar.get("volume"))
        turnover = _as_float(bar.get("turnover"))
        if ts is None or close is None:
            continue
        aware = _to_aware(ts)
        if aware is not None and generated_at is not None and aware > generated_at:
            continue
        if first_open is None:
            first_open = _as_float(bar.get("open"))
            first_time = ts
        closes.append(close)
        if volume:
            cum_volume += volume
        if turnover:
            cum_turnover += turnover
        vwap = (cum_turnover / cum_volume) if cum_volume else None
        points.append(
            TimeSeriesPoint(
                time=ts,
                open=_as_float(bar.get("open")),
                high=_as_float(bar.get("high")),
                low=_as_float(bar.get("low")),
                close=close,
                price=close,
                vwap=vwap,
                ma5=_mean(closes[-5:]),
                ma20=_mean(closes[-20:]),
                volume=volume,
                turnover=turnover,
            )
        )
    gaps: list[TimeSeriesGap] = []
    if (
        first_open is not None
        and prior_close not in (None, 0)
        and first_time is not None
    ):
        gaps.append(
            TimeSeriesGap(
                time=first_time,
                gap_type="overnight_open",
                pct=(first_open - prior_close) / prior_close,
            )
        )
    return DecisionTimeSeriesResponse(
        report_id=report_id,
        thscode=thscode,
        trade_date=trade_date,
        source_status=source_status,
        points=points,
        actions=[action] if action is not None else [],
        gaps=gaps,
    )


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


def _optional_number(value: object) -> float | None:
    """投影层数值：只接受有限数，缺字段返回 None，绝不用 0 顶替。"""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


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
