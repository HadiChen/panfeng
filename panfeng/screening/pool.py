"""Candidate pool orchestration + frozen artifact (v2.1 Step 5/6).

Layered flow: L0 universe -> L1 cross-section screen -> L2 sector attribution
-> L3 structure admission -> frozen ``candidate-pool-YYYYMMDD`` artifact.

Any blocked layer makes the whole pool blocked — never a partial pool dressed
up as usable.  The pool emits no buy points, position sizes, stops or account
actions; it is an additional observation universe for human curation.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
import json
import re
from typing import Any

from panfeng.contracts import StructureStage
from panfeng.regime.structure import (
    StructureDecision,
    classify_structure,
)
from panfeng.screening.cross_section import (
    CrossSectionBlockedError,
    CrossSectionResult,
    screen_cross_section,
)
from panfeng.screening.sector_map import SectorMap
from panfeng.screening.universe import (
    UniverseSnapshot,
)

POOL_SCHEMA_VERSION = 1
POOL_ARTIFACT_PREFIX = "candidate-pool-"
FEATURE_FIELDS = (
    "trade_date",
    "close",
    "ma5",
    "ma20",
    "ma60",
    "ma5_slope_pct_5d",
    "ma20_slope_pct_5d",
    "ma60_slope_pct_5d",
    "ma_convergence_score",
)


class CandidatePoolBlockedError(RuntimeError):
    """Raised when a pool layer is blocked and the run cannot continue."""


@dataclass(frozen=True)
class LayerStatus:
    name: str
    status: str  # "available" | "blocked"
    reason: str | None = None


@dataclass(frozen=True)
class PoolMember:
    thscode: str
    sectors: tuple[str, ...]
    screen_reason_codes: tuple[str, ...]
    structure_stage: str
    relative_strength: float | None
    evidence_refs: tuple[str, ...]


@dataclass(frozen=True)
class CandidatePool:
    as_of_date: date
    run_id: str
    universe_manifest_digest: str
    members: tuple[PoolMember, ...]
    rejected_counts: dict[str, int]
    layer_statuses: tuple[LayerStatus, ...]
    status: str  # "complete" | "blocked"
    blocked_reason: str | None
    generated_at: datetime

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": POOL_SCHEMA_VERSION,
            "run_id": self.run_id,
            "as_of_date": self.as_of_date.isoformat(),
            "generated_at": self.generated_at.isoformat(),
            "universe_manifest_digest": self.universe_manifest_digest,
            "members": [
                {
                    "thscode": member.thscode,
                    "asset_type": "stock",
                    "sectors": list(member.sectors),
                    "screen_reason_codes": list(member.screen_reason_codes),
                    "structure_stage": member.structure_stage,
                    "relative_strength": member.relative_strength,
                    "evidence_refs": list(member.evidence_refs),
                }
                for member in self.members
            ],
            "rejected_counts": dict(sorted(self.rejected_counts.items())),
            "source_status": {
                layer.name: {
                    "status": layer.status,
                    "reason": layer.reason,
                }
                for layer in self.layer_statuses
            },
            "status": self.status,
            "research_only": True,
            "offline": True,
        }


StructureEvaluator = Callable[[str, Sequence[Mapping[str, Any]]], StructureDecision]


def default_structure_evaluator(
    thscode: str, history: Sequence[Mapping[str, Any]]
) -> StructureDecision:
    """L3 admission: classify the latest bar via the existing structure module.

    ``history`` rows carry the structure feature fields (ma5/ma20/ma60, slopes,
    convergence) produced by ``panfeng.indicators.structure_features`` from
    frozen forward-adjusted daily bars.  Missing features classify as UNKNOWN,
    which never enters the pool.
    """

    del thscode
    if not history:
        return StructureDecision(
            stage=StructureStage.UNKNOWN,
            transition="unknown",
            winning_rule="unknown",
            rejected_alternatives=(),
        )
    return classify_structure(dict(history[-1]))


def build_candidate_pool(
    *,
    universe: UniverseSnapshot,
    snapshot_rows: Sequence[Mapping[str, Any]],
    sector_map: SectorMap | None,
    history_provider: Callable[[str], Sequence[Mapping[str, Any]]] | None,
    suspended: frozenset[str] | None = None,
    strong_pools: Mapping[str, frozenset[str]] | None = None,
    run_id: str,
    as_of: date | None = None,
    structure_evaluator: StructureEvaluator | None = None,
    turnover_floor: float | None = None,
    strong_gain_pct: float | None = None,
    generated_at: datetime | None = None,
) -> CandidatePool:
    """Run the layered screen; blocked layers fail the whole pool."""

    layers: list[LayerStatus] = []
    try:
        cross_result: CrossSectionResult | None = screen_cross_section(
            universe.symbols,
            snapshot_rows,
            suspended=suspended,
            strong_pools=strong_pools,
            **(
                {"turnover_floor": turnover_floor} if turnover_floor is not None else {}
            ),
            **(
                {"strong_gain_pct": strong_gain_pct}
                if strong_gain_pct is not None
                else {}
            ),
        )
    except CrossSectionBlockedError as exc:
        cross_result = None
        layers.append(LayerStatus("cross_section", "blocked", str(exc)))
    layers.append(LayerStatus("universe", universe.source_status))
    evaluate = structure_evaluator or default_structure_evaluator

    if cross_result is None:
        return CandidatePool(
            as_of_date=as_of or universe.as_of,
            run_id=run_id,
            universe_manifest_digest=universe.manifest_digest,
            members=(),
            rejected_counts={},
            layer_statuses=tuple(layers),
            status="blocked",
            blocked_reason="cross_section layer blocked",
            generated_at=generated_at or datetime.now(timezone.utc),
        )

    if sector_map is None:
        # blocked 层必须让整个池不可用：无板块归属就不产出任何成员。
        layers.append(LayerStatus("sector_map", "blocked", "sector_map not provided"))
        return CandidatePool(
            as_of_date=as_of or universe.as_of,
            run_id=run_id,
            universe_manifest_digest=universe.manifest_digest,
            members=(),
            rejected_counts=dict(cross_result.rejected_counts),
            layer_statuses=tuple(layers),
            status="blocked",
            blocked_reason="sector_map not provided",
            generated_at=generated_at or datetime.now(timezone.utc),
        )

    members: list[PoolMember] = []
    rejected_counts = dict(cross_result.rejected_counts)
    for screened in cross_result.retained:
        sectors: tuple[str, ...] = ()
        if sector_map is not None:
            sectors = sector_map.sectors_for(screened.thscode)
        history = history_provider(screened.thscode) if history_provider else []
        missing = [field for field in FEATURE_FIELDS if _missing(history, field)]
        if missing or not history:
            rejected_counts["insufficient_history"] = (
                rejected_counts.get("insufficient_history", 0) + 1
            )
            continue
        decision = evaluate(screened.thscode, history)
        if decision.stage in (StructureStage.UNKNOWN,):
            rejected_counts["structure_unknown"] = (
                rejected_counts.get("structure_unknown", 0) + 1
            )
            continue
        members.append(
            PoolMember(
                thscode=screened.thscode,
                sectors=sectors,
                screen_reason_codes=screened.screen_reason_codes,
                structure_stage=str(decision.stage.value)
                if hasattr(decision.stage, "value")
                else str(decision.stage),
                relative_strength=None,
                evidence_refs=tuple(
                    f"screen:{reason}" for reason in screened.screen_reason_codes
                ),
            )
        )
    layers.append(LayerStatus("sector_map", "available"))
    layers.append(LayerStatus("structure", "available"))
    return CandidatePool(
        as_of_date=as_of or universe.as_of,
        run_id=run_id,
        universe_manifest_digest=universe.manifest_digest,
        members=tuple(members),
        rejected_counts=rejected_counts,
        layer_statuses=tuple(layers),
        status="complete",
        blocked_reason=None,
        generated_at=generated_at or datetime.now(timezone.utc),
    )


def pool_artifact_name(as_of: date) -> str:
    return f"{POOL_ARTIFACT_PREFIX}{as_of.isoformat().replace('-', '')}.json"


def _missing(history: Sequence[Mapping[str, Any]], field: str) -> bool:
    if not history:
        return True
    latest = history[-1]
    value = latest.get(field)
    if value is None:
        return True
    if isinstance(value, float) and (
        value != value or value in (float("inf"), float("-inf"))
    ):
        return True
    return False


def render_pool_artifact(pool: CandidatePool) -> bytes:
    """Canonical artifact bytes (sorted keys, deterministic)."""

    text = json.dumps(
        pool.to_dict(), ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False
    )
    return f"{text}\n".encode("utf-8")


_POOL_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def load_pool_artifact(path) -> dict[str, Any]:
    """Fail-closed load of one frozen pool artifact."""

    from pathlib import Path

    raw_path = Path(path)
    payload = json.loads(raw_path.read_text(encoding="utf-8"))
    required = {
        "schema_version",
        "run_id",
        "as_of_date",
        "generated_at",
        "universe_manifest_digest",
        "members",
        "rejected_counts",
        "source_status",
        "status",
        "research_only",
        "offline",
    }
    if not isinstance(payload, dict) or set(payload) < required:
        raise CandidatePoolBlockedError("pool artifact is missing required fields")
    if payload.get("research_only") is not True or payload.get("offline") is not True:
        raise CandidatePoolBlockedError("pool artifact must be research-only offline")
    if not _POOL_ID_RE.fullmatch(str(payload.get("as_of_date", ""))):
        raise CandidatePoolBlockedError("pool artifact as_of_date is invalid")
    return payload


def validate_pool_is_observation_only(payload: Mapping[str, Any]) -> None:
    """对抗性不变量：池工件不得携带买点/仓位/止损/任何账户动作字段。"""

    forbidden = {
        "action_type",
        "position_size",
        "stop_loss",
        "invalidation",
        "entry_band",
        "buy",
        "sell",
        "order",
        "final_actions",
        "position_actions",
        "execution_plan",
    }

    def _walk(node: object, depth: int = 0) -> None:
        if depth > 6:
            return
        if isinstance(node, Mapping):
            for key in node:
                if str(key).lower() in forbidden:
                    raise CandidatePoolBlockedError(
                        f"pool artifact carries action-like field: {key}"
                    )
            for value in node.values():
                _walk(value, depth + 1)
        elif isinstance(node, (list, tuple)):
            for item in node:
                _walk(item, depth + 1)

    _walk(payload)
