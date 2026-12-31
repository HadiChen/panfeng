"""Read-only projection of the immutable research-family artifacts.

批次 57（UI 优化批次 C-1）：把策略族研究工件——因子截面、行业轮动、
止损五基线回放、walk-forward 分段回测、ML 就绪与观察期、事件日内门、归因——
以 GET-only、fail-closed 的方式投影给 UI。

纪律：
- 只读：不写文件、不建表、不开网络连接；
- 不重算：所有数值原样透传冻结工件，缺失就是 ``None``；
- 抽样只挑点不插值，排序只排现有值（缺失恒排末尾）；
- sidecar 摘要、路径约束、research_only/offline 标志全部 fail-closed。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

import duckdb

from panfeng.dashboard.db_unavailable import (
    connect_read_only,
    raise_for_query_error,
)
from panfeng.dashboard.research_schemas import (
    AttributionResponse,
    BaselineSummary,
    EventAuctionProgress,
    EventCapability,
    EventGateStatusArtifact,
    EventGatesResponse,
    EventLimitUpObservation,
    EventTask0Decision,
    EventTaskGate,
    EventTaskGateStatus,
    FactorRankingResponse,
    FactorRankingRow,
    MlDiscrimination,
    MlFold,
    MlObservationResponse,
    MlObservationThresholds,
    MlReadinessResponse,
    RotationRankingResponse,
    RotationRankingRow,
    RotationReplaySummary,
    StopBaselinePosition,
    StopBaselineReplayResponse,
    WalkForwardResponse,
    WalkForwardSegment,
)

FACTOR_ARTIFACT_NAME = "ranking.json"
ROTATION_ARTIFACT_NAME = "industry-ranking.json"
DEFAULT_FACTOR_TOP = 50
MAX_FACTOR_TOP = 500
DEFAULT_ROTATION_TOP = 200
MAX_ROTATION_TOP = 1000
DEFAULT_FACTOR_SORT = "momentum_20d"
EQUITY_CURVE_SAMPLE_LIMIT = 366

DATE_DIR_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PREFIXED_DIR_PATTERN_TEMPLATE = r"^{prefix}\d{{4}}-\d{{2}}-\d{{2}}$"

STOP_BASELINE_PREFIX = "stop-baseline-replay-"
STOP_BASELINE_ARTIFACT_NAME = "replay-results.json"
WALK_FORWARD_PREFIX = "walk-forward-"
WALK_FORWARD_ARTIFACT_NAME = "report.json"
ML_READINESS_GLOB = "ml-readiness-*.json"
# ML 观察期晋升门槛（与 docs/v2/ml-observation-mode.md §四一致）：样本量、
# 覆盖交易日、跨 regime。达门槛只代表可重新评估，不代表自动转拦截。
ML_OBSERVATION_THRESHOLD_CANDIDATE_ROWS = 200
ML_OBSERVATION_THRESHOLD_TRADE_DAYS = 60
ML_OBSERVATION_THRESHOLD_REGIMES = 2
EVENT_CAPABILITIES_RELATIVE = (
    "event-family",
    "data-feasibility",
    "hithink-capabilities.json",
)
EVENT_GATE_ARTIFACT_NAME = "gate-status.json"
EVENT_TASK_GATE_NOTE = (
    "事件日内族没有日更工件落盘（Task 0 硬门与 Task 1-6 时间门的状态未持久化），"
    "门状态不可知，端点恒报 unknown，不推断已开/未开。"
)
EVENT_GATE_INVALID_NOTE = (
    "事件日内日更工件缺失必要字段、摘要校验失败或 research_only/offline 标志不符，"
    "按 fail-closed 降级为 unknown，不回退旧工件、不推断门状态。"
)

ATTRIBUTION_SOURCES: dict[str, tuple[str, str]] = {
    "rejection": ("rejection-attribution-", "attribution.json"),
    "trend-regime": ("trend-regime-attribution-", "attribution.json"),
    "silence-window": ("silence-window-", "silence-window.json"),
}


class ResearchProjectionError(Exception):
    """Base class for research-family projection failures."""


class ResearchArtifactMissingError(ResearchProjectionError):
    """Raised when a research artifact is absent (reported as 404)."""


class ResearchArtifactInvalidError(ResearchProjectionError):
    """Raised when a research artifact is malformed, unsafe or tampered with."""


class ResearchFilterError(ResearchProjectionError):
    """Raised when a research query parameter cannot be honoured as asked."""


@dataclass(frozen=True)
class ResearchArtifactStore:
    """Load research artifacts from three configured, root-confined directories."""

    factor_root: Path
    rotation_root: Path
    event_root: Path
    evidence_root: Path

    def __post_init__(self) -> None:
        for name in ("factor_root", "rotation_root", "event_root", "evidence_root"):
            object.__setattr__(self, name, Path(getattr(self, name)).resolve())

    # ------------------------------------------------------------------ #
    # 底层加载（root 约束 + sidecar 摘要 + 非有限数拒绝）
    # ------------------------------------------------------------------ #

    def load_json(self, path: Path, root: Path) -> Any:
        """Load one JSON artifact confined to ``root``."""

        root_resolved = Path(root).resolve()
        try:
            resolved = Path(path).resolve(strict=False)
        except OSError as exc:
            raise ResearchArtifactInvalidError(
                "research artifact path is invalid"
            ) from exc
        if not resolved.is_relative_to(root_resolved):
            raise ResearchArtifactInvalidError("research artifact path is invalid")
        try:
            raw = Path(path).read_bytes()
        except FileNotFoundError as exc:
            raise ResearchArtifactMissingError("research artifact not found") from exc
        except OSError as exc:
            raise ResearchArtifactInvalidError(
                "research artifact cannot be read"
            ) from exc
        _verify_sidecar_digest(Path(path), hashlib.sha256(raw).hexdigest())
        try:
            value = json.loads(
                raw.decode("utf-8"), parse_constant=_reject_non_finite_constant
            )
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise ResearchArtifactInvalidError("research artifact is invalid") from exc
        return value

    def available_dates(self, root: Path) -> tuple[str, ...]:
        """Strict ``YYYY-MM-DD`` directory names, newest first."""

        try:
            entries = tuple(Path(root).iterdir())
        except FileNotFoundError:
            return ()
        except OSError as exc:
            raise ResearchArtifactInvalidError(
                "research artifact root unavailable"
            ) from exc
        return tuple(
            sorted(
                (
                    entry.name
                    for entry in entries
                    if entry.is_dir() and DATE_DIR_PATTERN.match(entry.name)
                ),
                reverse=True,
            )
        )

    def dated_artifact(
        self, root: Path, artifact_name: str, trade_date: str | None
    ) -> tuple[str, dict[str, Any]]:
        """Load ``<root>/<date>/<artifact_name>``; newest date when omitted."""

        if trade_date is not None:
            if not isinstance(trade_date, str) or not DATE_DIR_PATTERN.match(
                trade_date
            ):
                raise ResearchFilterError("research trade date must be YYYY-MM-DD")
        else:
            dates = self.available_dates(root)
            # 根目录下可能混有不含本工件的日期目录（如 factors/2026-12-14/
            # 只有 pool-screener.json）；默认取「最新且真的带该工件」的日期，
            # 不能因杂项文件目录把整条端点打成 404。显式指定日期仍严格校验。
            trade_date = next(
                (
                    candidate
                    for candidate in dates
                    if (Path(root) / candidate / artifact_name).is_file()
                ),
                None,
            )
            if trade_date is None:
                raise ResearchArtifactMissingError("research artifact not found")
        payload = self.load_json(Path(root) / trade_date / artifact_name, Path(root))
        if not isinstance(payload, dict):
            raise ResearchArtifactInvalidError("research artifact is invalid")
        return trade_date, payload

    def newest_prefixed_artifact(
        self, prefix: str, artifact_name: str
    ) -> tuple[str, dict[str, Any]]:
        """Load the newest ``<prefix><date>/<artifact_name>`` evidence artifact."""

        directory = self._newest_prefixed_dir(prefix)
        payload = self.load_json(
            self.evidence_root / directory / artifact_name, self.evidence_root
        )
        if not isinstance(payload, dict):
            raise ResearchArtifactInvalidError("research artifact is invalid")
        return directory, payload

    def newest_ml_readiness(self) -> tuple[str, dict[str, Any]]:
        """Load the newest ``*/ml-readiness-*.json`` by (as_of_date, generated_at).

        Multiple batches ship an ML readiness artifact for the same ``as_of_date``
        (batch-41 and batch-50 both cover 2026-10-16), so recency needs both keys.
        Every candidate is parsed: a broken candidate is rejected rather than
        silently skipped, otherwise a corrupt newest file would fall back to a
        stale older one.
        """

        candidates = sorted(self.evidence_root.glob(f"*/{ML_READINESS_GLOB}"))
        if not candidates:
            raise ResearchArtifactMissingError("research artifact not found")
        best_directory: str | None = None
        best_payload: dict[str, Any] | None = None
        best_key: tuple[str, str, str] | None = None
        for path in candidates:
            payload = self.load_json(path, self.evidence_root)
            if not isinstance(payload, dict):
                raise ResearchArtifactInvalidError("research artifact is invalid")
            key = (
                _text(payload.get("as_of_date")),
                _text(payload.get("generated_at")),
                path.name,
            )
            if best_key is None or key > best_key:
                best_key = key
                best_payload = payload
                best_directory = path.parent.name
        if best_payload is None or best_directory is None:
            raise ResearchArtifactMissingError("research artifact not found")
        return best_directory, best_payload

    def _newest_prefixed_dir(self, prefix: str) -> str:
        pattern = re.compile(
            PREFIXED_DIR_PATTERN_TEMPLATE.format(prefix=re.escape(prefix))
        )
        try:
            entries = tuple(self.evidence_root.iterdir())
        except FileNotFoundError as exc:
            raise ResearchArtifactMissingError("research artifact not found") from exc
        except OSError as exc:
            raise ResearchArtifactInvalidError(
                "research artifact root unavailable"
            ) from exc
        matching = sorted(
            (
                entry.name
                for entry in entries
                if entry.is_dir() and pattern.match(entry.name)
            ),
            reverse=True,
        )
        if not matching:
            raise ResearchArtifactMissingError("research artifact not found")
        return matching[0]


def _verify_sidecar_digest(artifact_path: Path, content_sha256: str) -> None:
    """Reject an artifact whose content hash diverges from its sidecar.

    A missing sidecar is legacy (no external reference), not a tamper signal.
    """

    sidecar = artifact_path.with_name(f"{artifact_path.name}.sha256")
    if not sidecar.exists():
        return
    try:
        recorded = sidecar.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise ResearchArtifactInvalidError(
            "research artifact digest is unreadable"
        ) from exc
    recorded_hash = recorded.split()[0] if recorded else ""
    if recorded_hash != content_sha256:
        raise ResearchArtifactInvalidError("research artifact digest mismatch")


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _sequence(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _flag(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _optional_text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _version(value: Any) -> int | str | None:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    return value


def _length(value: Any) -> int | None:
    return len(value) if isinstance(value, list) else None


def _reject_non_finite_constant(_: str) -> None:
    raise ValueError("research artifact contains non-finite values")


def _require_research_flags(payload: Mapping[str, Any]) -> None:
    """Research artifacts declare ``research_only`` / ``offline``; verify when present."""

    for flag in ("research_only", "offline"):
        if flag in payload and payload[flag] is not True:
            raise ResearchArtifactInvalidError(f"research artifact {flag} must be true")


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _numeric(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _integer(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _numeric_map(value: object) -> dict[str, float | None]:
    if not isinstance(value, dict):
        return {}
    return {str(key): _numeric(item) for key, item in value.items()}


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, str)]


def _rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _sample_equity_curve(
    curve: object, limit: int | None
) -> tuple[list[list[object]], bool]:
    """Pick points evenly; never interpolate, never invent values."""

    if not isinstance(curve, list):
        return [], False
    points = [list(item) if isinstance(item, list) else [item] for item in curve]
    if limit is None or len(points) <= limit:
        return points, False
    last = len(points) - 1
    sampled = [points[index * last // (limit - 1)] for index in range(limit)]
    return sampled, True


class ResearchProjectionService:
    """Project research artifacts into stable, UI-ready DTOs."""

    def __init__(
        self,
        store: ResearchArtifactStore,
        *,
        database_path: str | Path | None = None,
    ) -> None:
        self.store = store
        self.database_path = Path(database_path) if database_path is not None else None

    # ------------------------------------------------------------------ #
    # 因子截面
    # ------------------------------------------------------------------ #

    def factor_ranking(
        self,
        *,
        trade_date: str | None = None,
        top: int = DEFAULT_FACTOR_TOP,
        sort: str | None = None,
        evidence_status: str | None = None,
    ) -> FactorRankingResponse:
        if (
            isinstance(top, bool)
            or not isinstance(top, int)
            or not 1 <= top <= MAX_FACTOR_TOP
        ):
            raise ResearchFilterError(
                f"research top must be between 1 and {MAX_FACTOR_TOP}"
            )
        as_of_date, payload = self.store.dated_artifact(
            self.store.factor_root, FACTOR_ARTIFACT_NAME, trade_date
        )
        _require_research_flags(payload)
        rows = _rows(payload)

        factor_names: set[str] = set()
        for row in rows:
            values = row.get("factor_values")
            if isinstance(values, dict):
                factor_names.update(str(key) for key in values)
        factor_names_sorted = sorted(factor_names)
        sort_by, sort_direction = self._resolve_sort(sort, factor_names_sorted)

        ordered = rows
        if sort_by is not None:

            def sort_key(row: Mapping[str, Any]) -> tuple[int, float]:
                values = row.get("factor_values")
                value = values.get(sort_by) if isinstance(values, dict) else None
                number = _numeric(value)
                if number is None:
                    return (1, 0.0)  # 缺失恒排末尾，不填默认值
                return (0, -number if sort_direction == "desc" else number)

            ordered = sorted(rows, key=sort_key)

        if evidence_status is not None:
            present = {
                row.get("evidence_status")
                for row in rows
                if isinstance(row.get("evidence_status"), str)
            }
            if evidence_status not in present:
                raise ResearchFilterError(
                    "research evidence_status filter is not present in the artifact"
                )
            ordered = [
                row for row in ordered if row.get("evidence_status") == evidence_status
            ]

        projected = [
            FactorRankingRow(
                thscode=_text(row.get("thscode")),
                factor_values=_numeric_map(row.get("factor_values")),
                factor_percentiles=_numeric_map(row.get("factor_percentiles")),
                evidence_status=_optional_text(row.get("evidence_status")),
            )
            for row in ordered[:top]
        ]
        return FactorRankingResponse(
            as_of_date=as_of_date,
            family=_text(payload.get("family")) or None,
            schema_version=_version(payload.get("schema_version")),
            status=_text(payload.get("status")) or None,
            blocked_reason=_text(payload.get("blocked_reason")) or None,
            rejected_counts=_mapping(payload.get("rejected_counts")),
            fundamentals_source=_text(payload.get("fundamentals_source")) or None,
            fundamentals_asof_note=_text(payload.get("fundamentals_asof_note")) or None,
            factor_names=factor_names_sorted,
            total_rows=len(rows),
            returned_rows=len(projected),
            truncated=len(projected) < len(rows),
            sort_by=sort_by,
            sort_direction=sort_direction,
            rows=projected,
        )

    def _resolve_sort(
        self, sort: str | None, factor_names: list[str]
    ) -> tuple[str | None, str]:
        requested = sort if sort is not None else DEFAULT_FACTOR_SORT
        if not isinstance(requested, str):
            raise ResearchFilterError("research sort must be a string")
        name, separator, tail = requested.partition(":")
        direction = "desc"
        if separator:
            if tail not in ("asc", "desc"):
                raise ResearchFilterError("research sort direction must be asc or desc")
            direction = tail
        if name in factor_names:
            return name, direction
        # 默认因子缺失时退回第一个因子（确定性），而不是拒掉整个请求；
        # 调用方显式指定的因子不存在则 fail-closed 拒绝。
        if sort is not None:
            raise ResearchFilterError(
                "research sort factor is not present in the artifact"
            )
        return (factor_names[0] if factor_names else None), direction

    # ------------------------------------------------------------------ #
    # 行业轮动
    # ------------------------------------------------------------------ #

    def rotation_ranking(
        self,
        *,
        trade_date: str | None = None,
        top: int = DEFAULT_ROTATION_TOP,
        tier: str | None = None,
        full_equity_curve: bool = False,
    ) -> RotationRankingResponse:
        if (
            isinstance(top, bool)
            or not isinstance(top, int)
            or not 1 <= top <= MAX_ROTATION_TOP
        ):
            raise ResearchFilterError(
                f"research top must be between 1 and {MAX_ROTATION_TOP}"
            )
        as_of_date, payload = self.store.dated_artifact(
            self.store.rotation_root, ROTATION_ARTIFACT_NAME, trade_date
        )
        _require_research_flags(payload)
        rows = _rows(payload)

        tier_counts: dict[str, int] = {}
        for row in rows:
            label = row.get("tier")
            if isinstance(label, str):
                tier_counts[label] = tier_counts.get(label, 0) + 1

        if tier is not None:
            if tier not in tier_counts:
                raise ResearchFilterError(
                    "research tier filter is not present in the artifact"
                )
            rows = [row for row in rows if row.get("tier") == tier]

        def rank_key(row: Mapping[str, Any]) -> tuple[int, int]:
            rank = _integer(row.get("rank"))
            return (1, 0) if rank is None else (0, rank)

        ordered = sorted(rows, key=rank_key)
        projected = [
            RotationRankingRow(
                thscode=_text(row.get("thscode")),
                name=_text(row.get("name")) or None,
                rank=_integer(row.get("rank")),
                tier=_optional_text(row.get("tier")),
                dimension_values=_numeric_map(row.get("dimension_values")),
                dimension_percentiles=_numeric_map(row.get("dimension_percentiles")),
                reason_codes=_string_list(row.get("reason_codes")),
                evidence_status=_optional_text(row.get("evidence_status")),
            )
            for row in ordered[:top]
        ]
        return RotationRankingResponse(
            as_of_date=as_of_date,
            run_id=_text(payload.get("run_id")) or None,
            family=_text(payload.get("family")) or None,
            schema_version=_version(payload.get("schema_version")),
            status=_text(payload.get("status")) or None,
            blocked_reason=_text(payload.get("blocked_reason")) or None,
            research_only=_flag(payload.get("research_only")),
            offline=_flag(payload.get("offline")),
            composite_score=_numeric(payload.get("composite_score")),
            composite_note=_text(payload.get("composite_note")) or None,
            scope_note=_text(_replay_note(payload, "scope_note")) or None,
            coverage=_mapping(payload.get("coverage")),
            tier_counts=tier_counts,
            total_rows=len(rows),
            returned_rows=len(projected),
            truncated=len(projected) < len(rows),
            rows=projected,
            replay=self._replay(payload, full_equity_curve),
        )

    def _replay(
        self, payload: Mapping[str, Any], full_equity_curve: bool
    ) -> RotationReplaySummary | None:
        replay = payload.get("rotation_replay")
        if not isinstance(replay, dict):
            return None
        curve, sampled = _sample_equity_curve(
            replay.get("equity_curve"),
            None if full_equity_curve else EQUITY_CURVE_SAMPLE_LIMIT,
        )
        return RotationReplaySummary(
            total_return=_numeric(replay.get("total_return")),
            max_drawdown=_numeric(replay.get("max_drawdown")),
            rebalance_count=_integer(replay.get("rebalance_count")),
            turnover=_numeric(replay.get("turnover")),
            trade_count=len(replay["trades"])
            if isinstance(replay.get("trades"), list)
            else None,
            equity_curve=curve,
            equity_curve_sampled=sampled,
            equity_curve_total_points=len(replay["equity_curve"])
            if isinstance(replay.get("equity_curve"), list)
            else 0,
            scope_note=_text(replay.get("scope_note")) or None,
            skipped_count=len(replay["skipped"])
            if isinstance(replay.get("skipped"), list)
            else None,
        )

    # ------------------------------------------------------------------ #
    # 止损五基线回放 / walk-forward / ML 就绪与观察期 / 事件门 / 归因
    # ------------------------------------------------------------------ #

    def stop_baseline_replay(
        self, *, include_positions: bool = False
    ) -> StopBaselineReplayResponse:
        _directory, payload = self.store.newest_prefixed_artifact(
            STOP_BASELINE_PREFIX, STOP_BASELINE_ARTIFACT_NAME
        )
        manifest = payload.get("manifest")
        manifest = _mapping(manifest)
        summaries = payload.get("per_baseline_summary")
        summaries = _mapping(summaries)

        baselines: list[BaselineSummary] = []
        for key in sorted(summaries):
            item = summaries[key]
            if not isinstance(item, dict):
                continue
            baselines.append(
                BaselineSummary(
                    key=str(key),
                    positions=_integer(item.get("positions")),
                    exit_signals=_integer(item.get("exit_signals")),
                    horizon_exits=_integer(item.get("horizon_exits")),
                    net_pnl=_numeric(item.get("net_pnl")),
                    wrong_exit_count=_integer(item.get("wrong_exit_count")),
                    wrong_exit_fraction=_numeric(item.get("wrong_exit_fraction")),
                    sold_too_early_count=_integer(item.get("sold_too_early_count")),
                    sold_too_early_fraction=_numeric(
                        item.get("sold_too_early_fraction")
                    ),
                    avg_extra_loss_vs_fixed2_bps=_numeric(
                        item.get("avg_extra_loss_vs_fixed2_bps")
                    ),
                    execution_failures=_integer(item.get("execution_failures")),
                )
            )

        positions: list[StopBaselinePosition] | None = None
        if include_positions:
            positions = []
            per_position = payload.get("per_position_results")
            per_position = _mapping(per_position)
            for key in sorted(per_position):
                entries = per_position[key]
                if not isinstance(entries, list):
                    continue
                for item in entries:
                    if not isinstance(item, dict):
                        continue
                    positions.append(
                        StopBaselinePosition(
                            baseline=str(key),
                            segment=_text(item.get("segment")) or None,
                            symbol=_text(item.get("symbol")) or None,
                            entry_date=_text(item.get("entry_date")) or None,
                            entry_price=_numeric(item.get("entry_price")),
                            size=_integer(item.get("size")),
                            entry_regime=_text(item.get("entry_regime")) or None,
                            group=_text(item.get("group")) or None,
                            exit_date=_text(item.get("exit_date")) or None,
                            exit_price=_numeric(item.get("exit_price")),
                            exit_reason=_text(item.get("exit_reason")) or None,
                            net_pnl=_numeric(item.get("net_pnl")),
                            wrong_exit=_flag(item.get("wrong_exit")),
                            sold_too_early=_flag(item.get("sold_too_early")),
                            post_exit_min_low_10d=_numeric(
                                item.get("post_exit_min_low_10d")
                            ),
                        )
                    )

        return StopBaselineReplayResponse(
            experiment_id=_text(manifest.get("experiment_id")) or None,
            entries_replayed=_integer(payload.get("entries_replayed")),
            symbols=_string_list(manifest.get("symbols")),
            date_range=_string_list(manifest.get("date_range")),
            market_regime=_text(manifest.get("market_regime")) or None,
            baseline_keys=[item.key for item in baselines],
            baselines=baselines,
            positions=positions,
        )

    def walk_forward(self) -> WalkForwardResponse:
        _directory, payload = self.store.newest_prefixed_artifact(
            WALK_FORWARD_PREFIX, WALK_FORWARD_ARTIFACT_NAME
        )
        raw_segments = payload.get("segments")
        raw_segments = _sequence(raw_segments)

        segments: list[WalkForwardSegment] = []
        for item in raw_segments:
            if not isinstance(item, dict):
                continue
            data = _mapping(item.get("data"))
            summary = _mapping(item.get("summary"))
            performance = _mapping(item.get("performance"))
            segments.append(
                WalkForwardSegment(
                    label=_text(item.get("label")) or None,
                    start=_text(data.get("start")) or None,
                    end=_text(data.get("end")) or None,
                    trade_count=_integer(performance.get("trade_count")),
                    win_rate_pct=_numeric(performance.get("win_rate_pct")),
                    total_return_pct=_numeric(summary.get("total_return_pct")),
                    max_drawdown_pct=_numeric(performance.get("max_drawdown_pct")),
                    net_pnl=_numeric(performance.get("net_pnl")),
                    profit_factor=_numeric(performance.get("profit_factor")),
                    strategy_params=_mapping(item.get("strategy_params")),
                    data_limitations=_string_list(item.get("data_limitations")),
                )
            )

        return WalkForwardResponse(
            strategy=_text(payload.get("strategy")) or None,
            strategy_version=_text(payload.get("strategy_version")) or None,
            benchmark_symbol=_text(payload.get("benchmark_symbol")) or None,
            mode=_text(payload.get("mode")) or None,
            research_only=_flag(payload.get("research_only")),
            schema_version=_version(payload.get("schema_version")),
            tradable_symbols=_string_list(payload.get("tradable_symbols")),
            groups_by_symbol={
                str(key): _text(value)
                for key, value in (_mapping(payload.get("groups_by_symbol"))).items()
            },
            selection=_mapping(payload.get("selection")),
            aggregate=_mapping(payload.get("aggregate")),
            segments=segments,
        )

    def ml_readiness(self) -> MlReadinessResponse:
        _directory, payload = self.store.newest_ml_readiness()
        _require_research_flags(payload)
        readiness = _mapping(payload.get("readiness"))
        validation = _mapping(payload.get("validation"))
        discrimination_raw = validation.get("discrimination")
        discrimination: MlDiscrimination | None = None
        if isinstance(discrimination_raw, dict):
            discrimination = MlDiscrimination(
                auc_mean=_numeric(discrimination_raw.get("auc_mean")),
                auc_min=_numeric(discrimination_raw.get("auc_min")),
                aucs=[
                    value
                    for value in (
                        _numeric(item)
                        for item in (_sequence(discrimination_raw.get("aucs")))
                    )
                    if value is not None
                ],
                lift_mean=_numeric(discrimination_raw.get("lift_mean")),
                lift_min=_numeric(discrimination_raw.get("lift_min")),
                top_quantile_lift=[
                    value
                    for value in (
                        _numeric(item)
                        for item in (
                            _sequence(discrimination_raw.get("top_quantile_lift"))
                        )
                    )
                    if value is not None
                ],
                permutation_verdict=_text(discrimination_raw.get("permutation_verdict"))
                or None,
                failed_checks=_string_list(discrimination_raw.get("failed_checks")),
                passed=_flag(discrimination_raw.get("passed")),
                verdict=_text(discrimination_raw.get("verdict")) or None,
            )

        folds_raw = _sequence(readiness.get("folds"))
        folds = [
            MlFold(
                fold=_integer(item.get("fold")),
                train_start=_text(item.get("train_start")) or None,
                train_end=_text(item.get("train_end")) or None,
                test_start=_text(item.get("test_start")) or None,
                test_end=_text(item.get("test_end")) or None,
                n_train=_integer(item.get("n_train")),
                n_train_positives=_integer(item.get("n_train_positives")),
                n_test=_integer(item.get("n_test")),
                n_test_positives=_integer(item.get("n_test_positives")),
                purge_days=_integer(item.get("purge_days")),
                embargo_days=_integer(item.get("embargo_days")),
            )
            for item in folds_raw
            if isinstance(item, dict)
        ]

        return MlReadinessResponse(
            as_of_date=_text(payload.get("as_of_date")) or None,
            run_id=_text(payload.get("run_id")) or None,
            generated_at=_text(payload.get("generated_at")) or None,
            schema_version=_version(payload.get("schema_version")),
            research_only=_flag(payload.get("research_only")),
            offline=_flag(payload.get("offline")),
            ready=_flag(readiness.get("ready")),
            failed_gates=_string_list(readiness.get("failed_gates")),
            feature_mode=_text(validation.get("feature_mode")) or None,
            features=_string_list(validation.get("features")),
            model_status=_text(validation.get("model_status")) or None,
            discrimination=discrimination,
            folds=folds,
            label_definition=_mapping(validation.get("label_definition")),
            future_leakage=_mapping(validation.get("future_leakage")),
            overfit=_mapping(validation.get("overfit")),
            constraint_boundaries=_mapping(payload.get("constraint_boundaries")),
        )

    def ml_observation(self) -> MlObservationResponse:
        """Aggregate the forward shadow ledger (observation period only).

        The ledger is written by the close-session heartbeat; this projection
        is read-only and never feeds the decision chain.  A missing database,
        missing ledger table or empty ledger is the documented empty state
        (``available=false`` / zero counts), while a readable-but-broken
        database still fails closed with 503 via ``raise_for_query_error``.
        """

        thresholds = MlObservationThresholds(
            candidate_rows=ML_OBSERVATION_THRESHOLD_CANDIDATE_ROWS,
            trade_days=ML_OBSERVATION_THRESHOLD_TRADE_DAYS,
            regimes=ML_OBSERVATION_THRESHOLD_REGIMES,
        )
        empty = MlObservationResponse(available=False, thresholds=thresholds)
        if self.database_path is None or not self.database_path.exists():
            return empty
        connection = connect_read_only(self.database_path)
        if connection is None:
            return empty
        try:
            try:
                row = connection.execute(
                    """
                    SELECT
                        COUNT(*),
                        COUNT(model_probability),
                        COUNT(*) FILTER (WHERE executable IS TRUE),
                        COUNT(*) FILTER (WHERE executable IS FALSE),
                        COUNT(*) FILTER (WHERE forward_return_10d IS NULL),
                        COUNT(DISTINCT trade_date),
                        COUNT(DISTINCT market_regime),
                        MIN(trade_date),
                        MAX(trade_date)
                    FROM ml_shadow_ledger
                    """
                ).fetchone()
                latest = connection.execute(
                    """
                    SELECT model_version
                    FROM ml_shadow_ledger
                    ORDER BY trade_date DESC, created_at DESC, candidate_id DESC
                    LIMIT 1
                    """
                ).fetchone()
            except duckdb.CatalogException:
                return empty
            except duckdb.Error as exc:
                raise_for_query_error(exc)
                return empty
        finally:
            connection.close()
        if row is None:
            return empty
        candidate_rows = int(row[0] or 0)
        scored_rows = int(row[1] or 0)
        executable_rows = int(row[2] or 0)
        blocked_rows = int(row[3] or 0)
        pending_outcome_rows = int(row[4] or 0)
        trade_days = int(row[5] or 0)
        regimes = int(row[6] or 0)
        first_trade_date = row[7].isoformat() if row[7] is not None else None
        last_trade_date = row[8].isoformat() if row[8] is not None else None
        return MlObservationResponse(
            available=True,
            model_version=(
                str(latest[0]) if latest is not None and latest[0] is not None else None
            ),
            first_trade_date=first_trade_date,
            last_trade_date=last_trade_date,
            trade_days=trade_days,
            candidate_rows=candidate_rows,
            scored_rows=scored_rows,
            unscored_rows=candidate_rows - scored_rows,
            executable_rows=executable_rows,
            blocked_rows=blocked_rows,
            pending_outcome_rows=pending_outcome_rows,
            regimes=regimes,
            thresholds=thresholds,
            thresholds_met=(
                candidate_rows >= thresholds.candidate_rows
                and trade_days >= thresholds.trade_days
                and regimes >= thresholds.regimes
            ),
        )

    @staticmethod
    def _project_event_gate_status(payload: dict[str, Any]) -> EventGateStatusArtifact:
        """Project a verified ``gate-status.json`` without inferring gate outcomes."""

        _require_research_flags(payload)
        as_of_date = payload.get("as_of_date")
        if not isinstance(as_of_date, str) or not DATE_DIR_PATTERN.match(as_of_date):
            raise ResearchArtifactInvalidError("gate-status as_of_date is invalid")

        task0_raw = payload.get("task0")
        task0: EventTask0Decision | None = None
        if task0_raw is not None:
            if not isinstance(task0_raw, dict):
                raise ResearchArtifactInvalidError("gate-status task0 is invalid")
            task0 = EventTask0Decision(
                decision=_text(task0_raw.get("decision")) or None,
                decided_on=_text(task0_raw.get("decided_on")) or None,
                note=_text(task0_raw.get("note")) or None,
            )

        auction_raw = payload.get("auction_progress")
        auction: EventAuctionProgress | None = None
        if auction_raw is not None:
            if not isinstance(auction_raw, dict):
                raise ResearchArtifactInvalidError(
                    "gate-status auction_progress is invalid"
                )
            accumulated = auction_raw.get("accumulated_days")
            if (
                isinstance(accumulated, bool)
                or not isinstance(accumulated, int)
                or accumulated < 0
            ):
                raise ResearchArtifactInvalidError(
                    "gate-status accumulated_days is invalid"
                )
            passed = auction_raw.get("time_gate_passed")
            auction = EventAuctionProgress(
                accumulated_days=accumulated,
                required_days=_integer(auction_raw.get("required_days")),
                remaining_days=_integer(auction_raw.get("remaining_days")),
                time_gate_passed=passed if isinstance(passed, bool) else None,
                first_date=_text(auction_raw.get("first_date")) or None,
                last_date=_text(auction_raw.get("last_date")) or None,
                total_rows=_integer(auction_raw.get("total_rows")),
                latest_day_rows=_integer(auction_raw.get("latest_day_rows")),
                universe_size=_integer(auction_raw.get("universe_size")),
                coverage_ratio=_numeric(auction_raw.get("coverage_ratio")),
                null_rates={
                    str(key): _numeric(value)
                    for key, value in _mapping(auction_raw.get("null_rates")).items()
                },
                history_backfill_days=_integer(
                    auction_raw.get("history_backfill_days")
                ),
            )

        limit_up_raw = payload.get("limit_up_observation")
        limit_up: EventLimitUpObservation | None = None
        if limit_up_raw is not None:
            if not isinstance(limit_up_raw, dict):
                raise ResearchArtifactInvalidError(
                    "gate-status limit_up_observation is invalid"
                )
            trade_date = limit_up_raw.get("trade_date")
            count = limit_up_raw.get("limit_up_count")
            if (
                not isinstance(trade_date, str)
                or isinstance(count, bool)
                or not isinstance(count, int)
                or count < 0
            ):
                raise ResearchArtifactInvalidError(
                    "gate-status limit_up_observation is invalid"
                )
            distribution = {
                str(key): value
                for key, value in _mapping(
                    limit_up_raw.get("consecutive_board_distribution")
                ).items()
                if isinstance(value, int) and not isinstance(value, bool)
            }
            limit_up = EventLimitUpObservation(
                trade_date=trade_date,
                limit_up_count=count,
                consecutive_board_distribution=distribution,
                seal_money_null_rate=_numeric(limit_up_raw.get("seal_money_null_rate")),
                limit_up_time_null_rate=_numeric(
                    limit_up_raw.get("limit_up_time_null_rate")
                ),
            )

        if auction is None and limit_up is None:
            raise ResearchArtifactInvalidError("gate-status has no observation payload")
        return EventGateStatusArtifact(
            as_of_date=as_of_date,
            generated_at=_text(payload.get("generated_at")) or None,
            schema_version=_version(payload.get("schema_version")),
            research_only=payload.get("research_only"),
            offline=payload.get("offline"),
            task0=task0,
            auction_progress=auction,
            limit_up_observation=limit_up,
            execution_binding=_text(payload.get("execution_binding")) or None,
        )

    def event_gates(self) -> EventGatesResponse:
        path = self.store.evidence_root.joinpath(*EVENT_CAPABILITIES_RELATIVE)
        payload = self.store.load_json(path, self.store.evidence_root)
        capabilities: list[EventCapability] = []
        if isinstance(payload, list):
            for item in payload:
                if not isinstance(item, dict):
                    continue
                identifier = item.get("id")
                if not isinstance(identifier, str):
                    continue
                capabilities.append(
                    EventCapability(
                        id=identifier,
                        command=_text(item.get("command")) or None,
                        window=_text(item.get("window")) or None,
                        paging=_text(item.get("paging")) or None,
                    )
                )

        gate_status: EventGateStatusArtifact | None = None
        gate_note = EVENT_TASK_GATE_NOTE
        try:
            _, gate_payload = self.store.dated_artifact(
                self.store.event_root, EVENT_GATE_ARTIFACT_NAME, None
            )
        except ResearchArtifactMissingError:
            gate_payload = None
        except ResearchArtifactInvalidError:
            gate_payload = None
            gate_note = EVENT_GATE_INVALID_NOTE
        if gate_payload is not None:
            try:
                if (
                    gate_payload.get("research_only") is not True
                    or gate_payload.get("offline") is not True
                ):
                    raise ResearchArtifactInvalidError(
                        "gate-status research flags must be true"
                    )
                gate_status = self._project_event_gate_status(gate_payload)
            except ResearchArtifactInvalidError:
                gate_note = EVENT_GATE_INVALID_NOTE

        if gate_status is None:
            task_gate_status = EventTaskGateStatus(
                status="unknown",
                tasks=[],
                missing_artifact_note=gate_note,
            )
        else:
            auction = gate_status.auction_progress
            task_gate_status = EventTaskGateStatus(
                status="unknown",
                tasks=[
                    EventTaskGate(
                        task="task_0",
                        label="Task 0 数据源可行性硬门",
                        status=(
                            gate_status.task0.decision
                            if gate_status.task0 and gate_status.task0.decision
                            else "unknown"
                        ),
                        required_data=[
                            "auction_snapshot",
                            "limit_up_pool",
                            "minute_bars",
                        ],
                    ),
                    EventTaskGate(
                        task="task_2_auction",
                        label="竞价 ≥20 交易日时间门",
                        status=(
                            "sample_ready"
                            if auction is not None and auction.time_gate_passed is True
                            else "accumulating"
                            if auction is not None
                            else "unknown"
                        ),
                        required_data=["auction_snapshot"],
                    ),
                ],
                missing_artifact_note="",
            )
        return EventGatesResponse(
            source="/".join(EVENT_CAPABILITIES_RELATIVE),
            capability_count=len(capabilities),
            capabilities=capabilities,
            task_gate_status=task_gate_status,
            gate_status=gate_status,
        )

    def attribution(
        self, kind: str, *, include_records: bool = False
    ) -> AttributionResponse:
        if not isinstance(kind, str) or kind not in ATTRIBUTION_SOURCES:
            raise ResearchFilterError("research attribution kind is invalid")
        prefix, artifact_name = ATTRIBUTION_SOURCES[kind]
        directory, payload = self.store.newest_prefixed_artifact(prefix, artifact_name)
        # 工件自带 summary 就用它；没有（trend-regime / silence-window）
        # 就把顶层非列表键值整体透传，不为了统一形状去猜一个 summary 出来。
        declared = payload.get("summary")
        summary: dict[str, Any] = (
            declared
            if isinstance(declared, dict)
            else {
                key: value
                for key, value in sorted(payload.items())
                if not isinstance(value, list)
            }
        )
        records_key: str | None = None
        records: list[dict[str, Any]] = []
        for key in sorted(payload):
            value = payload[key]
            if not isinstance(value, list):
                continue
            if (
                records_key is None
                and value
                and all(isinstance(item, dict) for item in value)
            ):
                records_key = key
                records = [item for item in value if isinstance(item, dict)]
        return AttributionResponse(
            kind=kind,
            source=artifact_name,
            artifact_dir=directory,
            summary=summary,
            record_count=len(records),
            records_key=records_key,
            records=records if include_records else None,
        )


def _replay_note(payload: Mapping[str, Any], key: str) -> object:
    replay = payload.get("rotation_replay")
    if isinstance(replay, dict):
        return replay.get(key)
    return None


__all__ = [
    "ATTRIBUTION_SOURCES",
    "DEFAULT_FACTOR_TOP",
    "DEFAULT_ROTATION_TOP",
    "EQUITY_CURVE_SAMPLE_LIMIT",
    "MAX_FACTOR_TOP",
    "MAX_ROTATION_TOP",
    "ResearchArtifactInvalidError",
    "ResearchArtifactMissingError",
    "ResearchArtifactStore",
    "ResearchFilterError",
    "ResearchProjectionError",
    "ResearchProjectionService",
]
