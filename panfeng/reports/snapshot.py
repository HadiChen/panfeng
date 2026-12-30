"""Strict local artifact loading for immutable Phase 6 report inputs."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
import hashlib
import json
import math
from pathlib import Path
from typing import Any
from types import MappingProxyType

import pandas as pd

from panfeng.config import load_watchlist
from panfeng.contracts import (
    CandidateClassification,
    EvidenceStatus,
)
from panfeng.reports.signal_candidate import SignalScanCandidate
from panfeng.data.source_status import (
    source_gate_from_dict,
    source_gate_to_dict,
    source_observation_from_dict,
)
from panfeng.indicators import build_features
from panfeng.regime import market_regime, sector_stage
from panfeng.strategies.rules import (
    INDICATOR_KEYS,
    MARKET_STATES,
    SECTOR_STAGES,
    SYMBOL_PATTERN,
)
from panfeng.storage.duckdb_store import DuckDBStore
from tools.a_share_intraday_probe import cross_validate


SIGNAL_ARTIFACT_TYPE = "signal_scan"
PROBE_ARTIFACT_TYPE = "intraday_probe"
LEGACY_COMPATIBILITY = "legacy_unversioned"
VERSIONED_COMPATIBILITY = "versioned"
AUDIT_COMPLETE = "complete"
AUDIT_DIAGNOSTIC_ONLY = "diagnostic_only"

SIGNAL_ROOT_KEYS = frozenset(
    {"candidate_count", "actionable_count", "blocked_count", "candidates"}
)
SIGNAL_V1_KEYS = SIGNAL_ROOT_KEYS | frozenset(
    {"schema_version", "artifact_type", "trade_date"}
)
PROBE_ROOT_KEYS = frozenset(
    {
        "ok",
        "thscode",
        "tencent_code",
        "eastmoney_code",
        "trade_date",
        "validation",
        "sources",
        "signal_ready",
    }
)
PROBE_V1_KEYS = PROBE_ROOT_KEYS | frozenset(
    {"schema_version", "artifact_type", "generated_at"}
)
PROBE_V2_KEYS = PROBE_V1_KEYS | frozenset({"raw_provenance"})
CANDIDATE_KEYS = frozenset(
    {
        "code",
        "name",
        "signal_stage",
        "action_strength",
        "classification",
        "entry_band",
        "no_chase",
        "pressure",
        "invalidation",
        "t1_plan",
        "market_regime",
        "sector_stage",
        "indicators",
        "source_status",
        "reason_codes",
    }
)
T1_PLAN_KEYS = frozenset({"buy_day", "sell_earliest", "note"})
SOURCE_STATUS_KEYS = frozenset({"daily", "intraday"})
GATE_KEYS = frozenset({"status", "allowed", "reason", "observations"})
PROBE_VALIDATION_BASE_KEYS = frozenset(
    {"status", "allowed_for_signal", "usable_sources"}
)
PROBE_VALIDATION_FIELD_STATUS_KEYS = frozenset(
    {"last", "high", "low", "vwap", "last_above_vwap", "new_low_15m", "new_low_30m"}
)
PROBE_VALIDATION_FIELD_STATUSES = frozenset({"available", "conflict"})
PROBE_WINDOW_KEYS = frozenset(
    {
        "available",
        "points",
        "start_time",
        "end_time",
        "low",
        "high",
        "made_new_low",
        "last_vs_window_low_pct",
        "last_vs_day_low_pct",
        "day_low",
        "day_high",
        "vwap",
        "last_above_window_vwap",
        # 窗口量能摘要（2026-10-12，TODO 189 尾盘抢筹证据）：**可选键**——
        # 旧工件不带它们仍然合法（闭合子集校验），新工件由 probe 生产。
        "window_volume",
        "day_volume",
        "window_volume_share",
        "last_vs_day_high_pct",
    }
)
PROBE_WINDOW_UNAVAILABLE_KEYS = frozenset({"available", "reason"})
PROBE_SOURCE_KEYS = frozenset(
    {
        "source",
        "date",
        "quote_time",
        "period",
        "points",
        "last",
        "prev_close",
        "high",
        "high_time",
        "low",
        "low_time",
        "vwap",
        "last_above_vwap",
        "last_vs_low_pct",
        "windows",
    }
)
PROBE_ERROR_SOURCE_KEYS = frozenset({"source", "error"})
# P0-2: was a literal re-declaration of contracts.CandidateClassification.
CLASSIFICATIONS = frozenset(status.value for status in CandidateClassification)
# v1-legacy vocabulary, kept verbatim for byte-compatible historical artifacts
# (contracts deliberately has no counterpart; the semantic source is the
# legacy mapping in reports/compat.py).
ACTION_STRENGTHS = frozenset(
    {"actionable", "small_watch", "hold_manage", "delete", "no_chase"}
)
SIGNAL_STAGES = frozenset(
    {
        "right_side_confirmed",
        "pre_launch",
        "repair_watch",
        "acceleration_climax",
        "retreat",
        "unclassified",
        "unavailable",
    }
)
# P0-2: was a literal subset re-declaration of contracts.EvidenceStatus
# (deliberately without diverged/unknown: a probe validation never reports
# those -- diverged is a cross-source verdict, unknown means "not probed").
PROBE_VALIDATION_STATUSES = frozenset(
    {
        EvidenceStatus.AVAILABLE,
        EvidenceStatus.STALE,
        EvidenceStatus.UNAVAILABLE,
        EvidenceStatus.CONFLICT,
        EvidenceStatus.SINGLE_SOURCE,
    }
)
PROBE_SOURCES = frozenset({"tencent", "akshare"})
LEGACY_PROBE_SOURCES = frozenset({"tencent", "eastmoney"})
PROBE_V2_SOURCES = frozenset({"tencent", "eastmoney", "akshare"})
PROBE_V2_ALLOWED_PAIRS = {frozenset({"tencent", "akshare"})}
REVIEW_SUMMARY_KEYS = frozenset(
    {
        "total_count",
        "confirmed_count",
        "missed_count",
        "not_missed_count",
        "false_positive_count",
        "pending_count",
        "ambiguous_count",
        "blocked_count",
        "execution_error_count",
    }
)
MORNING_OPEN = time(9, 25, 0)
MORNING_CLOSE = time(11, 30, 0)
AFTERNOON_OPEN = time(13, 0, 0)
AFTERNOON_CLOSE = time(15, 0, 0)
DAILY_HISTORY_STATUS_KIND = "daily_history"


@dataclass(frozen=True)
class LocalArtifact:
    artifact_type: str
    schema_version: int
    compatibility: str
    audit_capability: str
    sha256: str
    content: dict[str, Any]


@dataclass(frozen=True)
class ReportSnapshot:
    schema_version: int
    trade_date: str
    generated_at: str
    inputs: Mapping[str, Any]
    data_integrity: Mapping[str, Any]
    market_state: Mapping[str, Any]
    sector_rotation: Mapping[str, Any]
    opportunity_pool: Mapping[str, Any]
    fixed_watchlist: tuple[Mapping[str, Any], ...]
    review: Mapping[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "inputs", _freeze_snapshot_value(self.inputs))
        object.__setattr__(
            self, "data_integrity", _freeze_snapshot_value(self.data_integrity)
        )
        object.__setattr__(
            self, "market_state", _freeze_snapshot_value(self.market_state)
        )
        object.__setattr__(
            self, "sector_rotation", _freeze_snapshot_value(self.sector_rotation)
        )
        object.__setattr__(
            self, "opportunity_pool", _freeze_snapshot_value(self.opportunity_pool)
        )
        object.__setattr__(
            self,
            "fixed_watchlist",
            tuple(_freeze_snapshot_value(item) for item in self.fixed_watchlist),
        )
        object.__setattr__(self, "review", _freeze_snapshot_value(self.review))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "trade_date": _snapshot_jsonable(self.trade_date),
            "generated_at": self.generated_at,
            "inputs": _snapshot_jsonable(self.inputs),
            "data_integrity": _snapshot_jsonable(self.data_integrity),
            "market_state": _snapshot_jsonable(self.market_state),
            "sector_rotation": _snapshot_jsonable(self.sector_rotation),
            "opportunity_pool": _snapshot_jsonable(self.opportunity_pool),
            "fixed_watchlist": [
                _snapshot_jsonable(item) for item in self.fixed_watchlist
            ],
            "review": _snapshot_jsonable(self.review),
        }


def build_report_snapshot(
    store: DuckDBStore,
    *,
    project_root: Path,
    trade_date: date,
    generated_at: datetime,
    watchlist_path: Path,
    signal_path: Path | None = None,
    probe_paths: Sequence[Path] = (),
) -> ReportSnapshot:
    if not isinstance(store, DuckDBStore):
        raise ValueError("store must be a DuckDBStore")
    if not isinstance(project_root, Path):
        project_root = Path(project_root)
    project_root = project_root.resolve()
    if (
        not isinstance(generated_at, datetime)
        or generated_at.tzinfo is None
        or generated_at.utcoffset() is None
    ):
        raise ValueError("generated_at must be timezone-aware")
    if not isinstance(trade_date, date) or isinstance(trade_date, datetime):
        raise ValueError("trade_date must be a date")
    trade_date = date.fromisoformat(trade_date.isoformat())
    generated_at_utc = generated_at.astimezone(timezone.utc)

    watchlist_path = Path(watchlist_path)
    watchlist_raw = watchlist_path.read_bytes()
    watchlist_payload = load_watchlist(watchlist_path, root=project_root)
    watchlist_descriptor = _local_yaml_descriptor(
        watchlist_path,
        project_root=project_root,
        raw=watchlist_raw,
        content=watchlist_payload,
        kind="watchlist_path",
    )

    database_descriptor = _local_database_descriptor(
        store.path, project_root=project_root
    )
    signal_artifact = (
        load_signal_artifact(signal_path, trade_date=trade_date)
        if signal_path is not None
        else None
    )
    if signal_artifact is not None:
        if signal_path is None:
            raise AssertionError("signal_path is None with signal_artifact")
        signal_descriptor = _local_artifact_descriptor(
            signal_path, project_root=project_root, artifact=signal_artifact
        )
    else:
        signal_descriptor = {
            "status": "missing",
            "path": None,
            "sha256": None,
            "schema_version": None,
            "compatibility": "missing",
            "audit_capability": "missing",
            "artifact_type": None,
            "content": None,
        }
    probe_artifacts = [
        load_probe_artifact(Path(path), trade_date=trade_date) for path in probe_paths
    ]
    probe_descriptors = [
        _local_artifact_descriptor(
            Path(path), project_root=project_root, artifact=artifact
        )
        for path, artifact in zip(probe_paths, probe_artifacts, strict=False)
    ]

    symbols = _watchlist_symbols(watchlist_payload)
    fixed_watchlist = _build_fixed_watchlist(
        store,
        trade_date=trade_date,
        project_root=project_root,
        watchlist_payload=watchlist_payload,
        signal_artifact=signal_artifact,
    )
    market_state, market_gate, _market_frame = _market_state_section(
        store, trade_date=trade_date
    )
    sector_rotation, sector_gates, sector_section = _build_sector_rotation(
        store,
        trade_date=trade_date,
        watchlist_payload=watchlist_payload,
    )
    opportunity_pool, opportunity_section = _build_opportunity_pool(
        signal_artifact, trade_date=trade_date
    )
    input_source_gates = {
        **market_gates_to_snapshot(market_gate, trade_date=trade_date),
        **sector_gates_to_snapshot(sector_gates, trade_date=trade_date),
        **watchlist_gates_to_snapshot(
            store, trade_date=trade_date, watchlist_payload=watchlist_payload
        ),
    }
    if signal_artifact is not None:
        input_source_gates.update(_signal_artifact_source_gates(signal_artifact))
    failed_ingestions = _build_failed_ingestions(
        store,
        trade_date=trade_date,
        watchlist_payload=watchlist_payload,
        market_gate=market_gate,
        sector_gates=sector_gates,
        fixed_watchlist=fixed_watchlist,
        signal_artifact=signal_artifact,
    )
    data_integrity = _build_data_integrity(
        signal_artifact=signal_artifact,
        market_section=market_state,
        sector_section=sector_rotation,
        opportunity_section=opportunity_section,
        fixed_watchlist=fixed_watchlist,
        input_source_gates=input_source_gates,
        failed_ingestions=failed_ingestions,
    )
    inputs = {
        "project_root": "<project>",
        "database": database_descriptor,
        "watchlist_path": watchlist_descriptor,
        "signal_artifact": signal_descriptor,
        "probe_artifacts": tuple(probe_descriptors),
        "watchlist": _freeze_snapshot_value(watchlist_payload),
        "symbols": tuple(sorted(symbols)),
    }
    review = _embedded_review_snapshot(
        store, project_root=project_root, trade_date=trade_date
    )
    trade_date_text = trade_date.isoformat()
    return ReportSnapshot(
        schema_version=1,
        trade_date=trade_date_text,
        generated_at=generated_at_utc.isoformat(),
        inputs=inputs,
        data_integrity=data_integrity,
        market_state=market_state,
        sector_rotation=sector_rotation,
        opportunity_pool=opportunity_pool,
        fixed_watchlist=tuple(fixed_watchlist),
        review=review,
    )


def _embedded_review_snapshot(
    store: DuckDBStore,
    *,
    project_root: Path,
    trade_date: date,
) -> dict[str, Any]:
    row = store.latest_review_index(before_or_on=trade_date)
    if row is None:
        return _review_unavailable("review_artifact_missing")
    try:
        json_path = _review_json_path(row[10], project_root=project_root)
        payload = _review_json_payload(json_path)
        return _embedded_review_from_payload(
            payload, index_row=row, trade_date=trade_date
        )
    except FileNotFoundError:
        return _review_unavailable("review_artifact_missing")
    except OSError:
        return _review_unavailable("review_artifact_missing")
    except ValueError as exc:
        code = str(exc)
        if code not in {
            "review_artifact_missing",
            "review_schema_mismatch",
            "review_artifact_not_applicable",
        }:
            code = "review_schema_mismatch"
        return _review_unavailable(code)


def _review_unavailable(reason_code: str) -> dict[str, Any]:
    return {
        "status": "not_available",
        "review_id": None,
        "reason_codes": (reason_code,),
        "missed_signals": (),
        "false_positives": (),
    }


def _review_json_path(value: Any, *, project_root: Path) -> Path:
    token = _string(value, field="review json_path")
    candidate = Path(token)
    if (
        candidate.is_absolute()
        or candidate.anchor
        or token.startswith("~")
        or token == "."
        or token.startswith("./")
        or token.startswith(".\\")
        or "\\" in token
        or ":" in token
        or any(part in {"..", "."} for part in candidate.parts)
    ):
        raise ValueError("review_artifact_missing")
    resolved = (project_root / candidate).resolve()
    try:
        resolved.relative_to(project_root.resolve())
    except ValueError as exc:
        raise ValueError("review_artifact_missing") from exc
    return resolved


def _review_json_payload(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("review_schema_mismatch") from exc
    if not isinstance(payload, dict):
        raise ValueError("review_schema_mismatch")
    return payload


def _embedded_review_from_payload(
    payload: Mapping[str, Any],
    *,
    index_row: tuple[Any, ...],
    trade_date: date,
) -> dict[str, Any]:
    if (
        _non_negative_int(payload.get("schema_version"), field="review schema_version")
        != 1
    ):
        raise ValueError("review_schema_mismatch")
    if (
        _string(payload.get("report_type"), field="review report_type")
        != "signal_review"
    ):
        raise ValueError("review_schema_mismatch")
    if (
        _strict_bool(payload.get("research_only"), field="review research_only")
        is not True
    ):
        raise ValueError("review_schema_mismatch")
    review_id = _string(payload.get("review_id"), field="review review_id")
    report_id = _string(payload.get("report_id"), field="review report_id")
    signal_trade_date = _iso_date_string(
        payload.get("signal_trade_date"), field="review signal_trade_date"
    )
    review_date = _iso_date_string(
        payload.get("review_date"), field="review review_date"
    )
    horizon = _non_negative_int(
        payload.get("evaluation_horizon_trading_days"),
        field="review evaluation_horizon_trading_days",
    )
    summary = _review_summary(payload.get("summary"))
    missed_signals = _string_tuple(
        payload.get("missed_signals"), field="review missed_signals"
    )
    false_positives = _string_tuple(
        payload.get("false_positives"), field="review false_positives"
    )

    if (
        review_id != index_row[0]
        or report_id != index_row[1]
        or review_date != index_row[2]
        or horizon != index_row[3]
        or summary["confirmed_count"] != index_row[4]
        or summary["missed_count"] != index_row[5]
        or summary["false_positive_count"] != index_row[6]
        or summary["pending_count"] != index_row[7]
        or summary["ambiguous_count"] != index_row[8]
        or summary["blocked_count"] != index_row[9]
    ):
        raise ValueError("review_schema_mismatch")
    if review_date > trade_date or signal_trade_date >= trade_date:
        raise ValueError("review_artifact_not_applicable")
    if summary["missed_count"] != len(missed_signals) or summary[
        "false_positive_count"
    ] != len(false_positives):
        raise ValueError("review_schema_mismatch")

    return {
        "status": "available",
        "review_id": review_id,
        "review_date": review_date.isoformat(),
        "evaluation_horizon_trading_days": horizon,
        "summary": summary,
        "missed_signals": missed_signals,
        "false_positives": false_positives,
        "reason_codes": (),
    }


def _freeze_snapshot_value(value: Any) -> Any:
    if isinstance(value, MappingProxyType):
        return value
    if isinstance(value, Mapping):
        return MappingProxyType(
            {str(key): _freeze_snapshot_value(item) for key, item in value.items()}
        )
    if isinstance(value, tuple):
        return tuple(_freeze_snapshot_value(item) for item in value)
    if isinstance(value, list):
        return tuple(_freeze_snapshot_value(item) for item in value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("snapshot contains non-finite JSON values")
        return value
    return value


def _snapshot_jsonable(value: Any) -> Any:
    if isinstance(value, MappingProxyType) or isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("snapshot contains a non-string object key")
            result[key] = _snapshot_jsonable(item)
        return result
    if isinstance(value, tuple):
        return [_snapshot_jsonable(item) for item in value]
    if isinstance(value, list):
        return [_snapshot_jsonable(item) for item in value]
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("snapshot contains non-finite JSON values")
        return value
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("snapshot contains naive datetime values")
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _safe_project_path(path: Path, *, project_root: Path, digest: str) -> str:
    resolved = path.resolve()
    try:
        relative = resolved.relative_to(project_root.resolve())
    except ValueError:
        return f"external/{digest[:12]}"
    return relative.as_posix()


def _local_database_descriptor(path: Path, *, project_root: Path) -> dict[str, Any]:
    raw = Path(path).read_bytes()
    digest = _sha256_bytes(raw)
    return {
        "path": _safe_project_path(
            Path(path), project_root=project_root, digest=digest
        ),
        "sha256": digest,
        "schema_version": None,
        "compatibility": "duckdb",
        "audit_capability": "read_only",
        "status": "present",
    }


def _local_yaml_descriptor(
    path: Path,
    *,
    project_root: Path,
    raw: bytes,
    content: Mapping[str, Any],
    kind: str,
) -> dict[str, Any]:
    digest = _sha256_bytes(raw)
    return {
        "path": _safe_project_path(
            Path(path), project_root=project_root, digest=digest
        ),
        "sha256": digest,
        "schema_version": None,
        "compatibility": "yaml",
        "audit_capability": "complete",
        "status": "present",
        "kind": kind,
        "content": _freeze_snapshot_value(dict(content)),
    }


def _local_artifact_descriptor(
    path: Path, *, project_root: Path, artifact: LocalArtifact
) -> dict[str, Any]:
    raw = Path(path).read_bytes()
    digest = _sha256_bytes(raw)
    return {
        "path": _safe_project_path(
            Path(path), project_root=project_root, digest=digest
        ),
        "sha256": digest,
        "schema_version": artifact.schema_version,
        "compatibility": artifact.compatibility,
        "audit_capability": artifact.audit_capability,
        "status": "present",
        "artifact_type": artifact.artifact_type,
        "content": _freeze_snapshot_value(dict(artifact.content)),
    }


def _watchlist_symbols(watchlist: Mapping[str, Sequence[str]]) -> set[str]:
    codes: set[str] = set()
    for group, values in watchlist.items():
        if not isinstance(values, Sequence):
            continue
        if group in {"indices", "sector_indices"}:
            continue
        for raw in values:
            try:
                symbol = _normalize_watchlist_symbol(group, raw)
            except ValueError:
                continue
            if symbol is not None:
                codes.add(symbol["code"])
    return codes


def _normalize_watchlist_symbol(group: str, raw: str) -> dict[str, str]:
    if group == "etfs":
        asset_type = "etf"
    elif group in {"indices", "sector_indices"}:
        asset_type = "index" if group == "indices" else "sector_index"
    else:
        asset_type = "stock"
    token = raw.strip().upper()
    if "." not in token or token.startswith("SH") or token.startswith("SZ"):
        raise ValueError("unsupported watchlist code")
    ticker, suffix = token.split(".", 1)
    if len(ticker) != 6 or not ticker.isdigit() or suffix not in {"SH", "SZ", "TI"}:
        raise ValueError("unsupported watchlist code")
    return {"code": f"{ticker}.{suffix}", "asset_type": asset_type, "group": group}


def _watchlist_groups(
    watchlist: Mapping[str, Sequence[str]],
) -> dict[str, dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for group, values in watchlist.items():
        if group in {"indices", "sector_indices"}:
            continue
        for raw in values:
            symbol = _normalize_watchlist_symbol(group, raw)
            entry = grouped.setdefault(
                symbol["code"],
                {
                    "code": symbol["code"],
                    "asset_type": symbol["asset_type"],
                    "groups": [],
                },
            )
            if symbol["group"] not in entry["groups"]:
                entry["groups"].append(symbol["group"])
    return grouped


def _status_rows(
    store: DuckDBStore, thscode: str, data_kind: str
) -> list[tuple[Any, ...]]:
    """Read current status rows, retaining compatibility with legacy `daily` rows."""

    if data_kind == "daily":
        current = store.read_source_status(thscode, DAILY_HISTORY_STATUS_KIND)
        if current:
            return current
    return store.read_source_status(thscode, data_kind)


def _daily_source_gate(store: DuckDBStore, thscode: str):
    """Resolve the canonical daily-history status, with a legacy fallback."""

    if store.read_source_status(thscode, DAILY_HISTORY_STATUS_KIND):
        return store.source_gate(thscode, DAILY_HISTORY_STATUS_KIND)
    return store.source_gate(thscode, "daily")


def _preferred_adjust(
    store: DuckDBStore, thscode: str, data_kind: str, *, source: str = "hithink"
) -> str:
    rows = _status_rows(store, thscode, data_kind)
    for row in rows:
        (
            row_source,
            status,
            _checked_at,
            _last_success_at,
            _provider,
            requested_adjust,
            effective_adjust,
            _error_message,
            _data_date,
        ) = row
        if (
            str(row_source).strip().lower() == source.strip().lower()
            and status == "available"
        ):
            if isinstance(effective_adjust, str) and effective_adjust:
                return effective_adjust
            if isinstance(requested_adjust, str) and requested_adjust:
                return requested_adjust
    return "forward"


def _preferred_history_source(
    store: DuckDBStore, thscode: str, *, asset_type: str
) -> str:
    """Use AKShare only as a controlled fallback for ETF daily history."""

    if asset_type == "etf":
        if any(
            str(row[0]).strip().lower() == "hithink" and row[1] == "available"
            for row in _status_rows(store, thscode, "daily")
        ):
            return "hithink"
        for row in _status_rows(store, thscode, "daily"):
            source, status = str(row[0]).strip().lower(), row[1]
            if source == "akshare" and status == "available":
                return "akshare"
    return "hithink"


def _history_frame(
    store: DuckDBStore,
    *,
    table: str,
    thscode: str,
    trade_date: date,
    adjust: str,
    source: str = "hithink",
) -> pd.DataFrame:
    return store.connection.execute(
        f"""
        SELECT thscode, trade_date, open, high, low, close, volume, turnover, source, adjust, timestamp, ingested_at
        FROM {table}
        WHERE thscode = ? AND source = ? AND adjust = ? AND trade_date <= ?
        ORDER BY trade_date
        """,
        [thscode, source, adjust, trade_date],
    ).fetchdf()


def _exact_row(frame: pd.DataFrame, trade_date: date) -> pd.Series | None:
    if frame.empty or "trade_date" not in frame:
        return None
    normalized = pd.to_datetime(frame["trade_date"], errors="coerce").dt.date
    matches = frame.loc[normalized == trade_date]
    if matches.empty:
        return None
    return matches.iloc[-1]


def _row_name(store: DuckDBStore, thscode: str) -> str:
    row = store.connection.execute(
        "SELECT name FROM symbols WHERE thscode = ?", [thscode]
    ).fetchone()
    if row is None or not row[0]:
        return thscode
    return str(row[0])


def _market_row_from_frame(
    *,
    frame: pd.DataFrame,
    trade_date: date,
    gate_dict: Mapping[str, Any],
    thscode: str,
    name: str,
) -> dict[str, Any]:
    exact = _exact_row(frame, trade_date)
    reason_codes: list[str] = []
    if not gate_dict.get("allowed"):
        reason_codes.append("source_gate_unverified")
    if exact is None:
        reason_codes.append("exact_trade_date_missing")
        return {
            "symbol": thscode,
            "name": name,
            "state": "unavailable",
            "verified": False,
            "data_date": None,
            "source": None,
            "checked_at": None,
            "last_success_at": None,
            "indicators": {"close": None, "ma20": None, "ma60": None},
            "reason_codes": tuple(dict.fromkeys(reason_codes)),
        }
    features = build_features(frame.copy())
    feature_row = features.iloc[-1]
    indicators = {
        "close": _json_number(feature_row.get("close")),
        "ma20": _json_number(feature_row.get("ma20")),
        "ma60": _json_number(feature_row.get("ma60")),
    }
    state = market_regime(features.tail(1)).iloc[0]
    if any(value is None for value in indicators.values()):
        state = "unavailable"
        reason_codes.append("warmup_missing")
    if state == "unavailable" and "warmup_missing" not in reason_codes:
        reason_codes.append("warmup_missing")
    observations = list(gate_dict.get("observations", []))
    source = observations[0]["source"] if observations else "hithink"
    checked_at = observations[0]["checked_at"] if observations else None
    last_success_at = observations[0]["last_success_at"] if observations else None
    verified = bool(gate_dict.get("allowed")) and state != "unavailable"
    return {
        "symbol": thscode,
        "name": name,
        "state": state,
        "verified": verified,
        "data_date": trade_date.isoformat() if exact is not None else None,
        "source": source,
        "checked_at": checked_at,
        "last_success_at": last_success_at,
        "indicators": indicators,
        "reason_codes": tuple(dict.fromkeys(reason_codes)),
    }


def _json_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _market_state_section(
    store: DuckDBStore, *, trade_date: date
) -> tuple[dict[str, Any], Any, pd.DataFrame]:
    symbol = "000001.SH"
    adjust = _preferred_adjust(store, symbol, "daily")
    gate = _daily_source_gate(store, symbol)
    gate_dict = source_gate_to_dict(
        gate,
        required_sources=frozenset({"hithink"}),
        expected_data_date=trade_date.isoformat(),
    )
    frame = _history_frame(
        store,
        table="index_daily_bars",
        thscode=symbol,
        trade_date=trade_date,
        adjust=adjust,
    )
    row = _market_row_from_frame(
        frame=frame,
        trade_date=trade_date,
        gate_dict=gate_dict,
        thscode=symbol,
        name=_row_name(store, symbol),
    )
    return row, gate, frame


def _sector_row_from_frame(
    *,
    frame: pd.DataFrame,
    benchmark_frame: pd.DataFrame | None,
    trade_date: date,
    gate_dict: Mapping[str, Any],
    thscode: str,
    name: str,
) -> dict[str, Any]:
    exact = _exact_row(frame, trade_date)
    reason_codes: list[str] = []
    if not gate_dict.get("allowed"):
        reason_codes.append("source_gate_unverified")
    if benchmark_frame is None or benchmark_frame.empty:
        reason_codes.append("benchmark_missing")
    if exact is None:
        reason_codes.append("exact_trade_date_missing")
    if exact is None or benchmark_frame is None or benchmark_frame.empty:
        return {
            "code": thscode,
            "name": name,
            "stage": "unavailable",
            "verified": False,
            "data_date": None,
            "source": None,
            "checked_at": None,
            "last_success_at": None,
            "indicators": {
                "close": None,
                "ma5": None,
                "ma20": None,
                "ma60": None,
                "relative_strength": None,
            },
            "reason_codes": tuple(dict.fromkeys(reason_codes)),
        }
    benchmark_subset = benchmark_frame.loc[:, ["trade_date", "close"]].rename(
        columns={"close": "benchmark_close"}
    )
    aligned = frame.merge(benchmark_subset, on="trade_date", how="left")
    features = build_features(aligned.copy())
    feature_row = features.iloc[-1]
    indicators = {
        "close": _json_number(feature_row.get("close")),
        "ma5": _json_number(feature_row.get("ma5")),
        "ma20": _json_number(feature_row.get("ma20")),
        "ma60": _json_number(feature_row.get("ma60")),
        "relative_strength": _json_number(feature_row.get("relative_strength")),
    }
    stage = sector_stage(features.tail(1)).iloc[0]
    if any(
        value is None
        for value in (
            indicators["ma5"],
            indicators["ma20"],
            indicators["relative_strength"],
        )
    ):
        stage = "unavailable"
        reason_codes.append("warmup_missing")
    observations = list(gate_dict.get("observations", []))
    source = observations[0]["source"] if observations else "hithink"
    checked_at = observations[0]["checked_at"] if observations else None
    last_success_at = observations[0]["last_success_at"] if observations else None
    verified = bool(gate_dict.get("allowed")) and stage != "unavailable"
    if stage not in {
        "pre_launch",
        "right_side_confirmed",
        "repair_watch",
        "acceleration_climax",
        "retreat",
    }:
        stage = "unavailable"
    return {
        "code": thscode,
        "name": name,
        "stage": stage,
        "verified": verified,
        "data_date": trade_date.isoformat(),
        "source": source,
        "checked_at": checked_at,
        "last_success_at": last_success_at,
        "indicators": indicators,
        "reason_codes": tuple(dict.fromkeys(reason_codes)),
    }


def _build_sector_rotation(
    store: DuckDBStore,
    *,
    trade_date: date,
    watchlist_payload: Mapping[str, Sequence[str]],
) -> tuple[dict[str, tuple[dict[str, Any], ...]], dict[str, Any], dict[str, Any]]:
    benchmark_adjust = _preferred_adjust(store, "000001.SH", "daily")
    benchmark_frame = _history_frame(
        store,
        table="index_daily_bars",
        thscode="000001.SH",
        trade_date=trade_date,
        adjust=benchmark_adjust,
    )
    benchmark_exact = _exact_row(benchmark_frame, trade_date)
    sector_rows: dict[str, list[dict[str, Any]]] = {
        "leading": [],
        "repairing": [],
        "retreating": [],
        "overheated": [],
        "unavailable": [],
    }
    sector_gates: dict[str, Any] = {}
    for raw in watchlist_payload.get("sector_indices", []):
        symbol = _normalize_watchlist_symbol("sector_indices", raw)
        thscode = symbol["code"]
        adjust = _preferred_adjust(store, thscode, "daily")
        gate = _daily_source_gate(store, thscode)
        gate_dict = source_gate_to_dict(
            gate,
            required_sources=frozenset({"hithink"}),
            expected_data_date=trade_date.isoformat(),
        )
        sector_gates[f"sector:{thscode}:daily"] = gate
        frame = _history_frame(
            store,
            table="index_daily_bars",
            thscode=thscode,
            trade_date=trade_date,
            adjust=adjust,
        )
        row = _sector_row_from_frame(
            frame=frame,
            benchmark_frame=benchmark_frame if benchmark_exact is not None else None,
            trade_date=trade_date,
            gate_dict=gate_dict,
            thscode=thscode,
            name=_row_name(store, thscode),
        )
        if row["stage"] in {"pre_launch", "right_side_confirmed"}:
            sector_rows["leading"].append(row)
        elif row["stage"] == "repair_watch":
            sector_rows["repairing"].append(row)
        elif row["stage"] == "retreat":
            sector_rows["retreating"].append(row)
        elif row["stage"] == "acceleration_climax":
            sector_rows["overheated"].append(row)
        else:
            sector_rows["unavailable"].append(row)
    return (
        {key: tuple(value) for key, value in sector_rows.items()},
        sector_gates,
        {"status": "partial" if sector_rows["unavailable"] else "ready"},
    )


def _build_fixed_watchlist(
    store: DuckDBStore,
    *,
    trade_date: date,
    project_root: Path,
    watchlist_payload: Mapping[str, Sequence[str]],
    signal_artifact: LocalArtifact | None,
) -> list[dict[str, Any]]:
    grouped = _watchlist_groups(watchlist_payload)
    candidate_map = {
        candidate["code"]: candidate
        for candidate in (
            signal_artifact.content.get("candidates", []) if signal_artifact else []
        )
    }
    rows: list[dict[str, Any]] = []
    for code, entry in grouped.items():
        asset_type = entry["asset_type"]
        table = "fund_daily_bars" if asset_type == "etf" else "daily_bars"
        gate = _daily_source_gate(store, code)
        history_source = _preferred_history_source(store, code, asset_type=asset_type)
        gate_dict = source_gate_to_dict(
            gate,
            required_sources=frozenset({history_source}),
            expected_data_date=trade_date.isoformat(),
        )
        adjust = _preferred_adjust(store, code, "daily", source=history_source)
        frame = _history_frame(
            store,
            table=table,
            thscode=code,
            trade_date=trade_date,
            adjust=adjust,
            source=history_source,
        )
        exact = _exact_row(frame, trade_date)
        candidate = candidate_map.get(code)
        if candidate is not None:
            signal_classification = candidate["classification"]
            reason_codes = list(candidate.get("reason_codes", []))
        else:
            signal_classification = "not_evaluated"
            reason_codes = ["signal_not_evaluated"]
        if exact is None:
            reason_codes.append("watchlist_data_unavailable")
            row = {
                "code": code,
                "name": _row_name(store, code),
                "asset_type": asset_type,
                "groups": tuple(entry["groups"]),
                "data_date": None,
                "source": None,
                "close": None,
                "signal_classification": signal_classification,
                "watch_status": "unavailable" if candidate is None else "unavailable",
                "reason_codes": tuple(dict.fromkeys(reason_codes)),
            }
        else:
            if not gate_dict.get("allowed"):
                reason_codes.append("watchlist_source_unverified")
            row = {
                "code": code,
                "name": _row_name(store, code),
                "asset_type": asset_type,
                "groups": tuple(entry["groups"]),
                "data_date": trade_date.isoformat(),
                "source": history_source,
                "close": _json_number(exact.get("close")),
                "signal_classification": signal_classification,
                "watch_status": _watch_status(
                    signal_classification, bool(gate_dict.get("allowed", False))
                ),
                "reason_codes": tuple(dict.fromkeys(reason_codes)),
            }
        rows.append(row)
    return rows


def _watch_status(signal_classification: str, verified: bool) -> str:
    if signal_classification == "today_actionable":
        return "action"
    if signal_classification == "tomorrow_confirm":
        return "confirm"
    if signal_classification == "watch_only":
        return "watch"
    if signal_classification == "reject":
        return "remove"
    return "watch" if verified else "unavailable"


def _build_opportunity_pool(
    signal_artifact: LocalArtifact | None,
    *,
    trade_date: date,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if signal_artifact is None:
        return (
            {
                "candidate_count": 0,
                "actionable_count": 0,
                "blocked_count": 0,
                "candidates": (),
            },
            {"status": "blocked", "reason_codes": ("signal_artifact_missing",)},
        )
    content = signal_artifact.content
    candidates = tuple(
        _freeze_snapshot_value(candidate) for candidate in content.get("candidates", [])
    )
    pool = {
        "candidate_count": int(content.get("candidate_count", 0)),
        "actionable_count": int(content.get("actionable_count", 0)),
        "blocked_count": int(content.get("blocked_count", 0)),
        "candidates": candidates,
    }
    blocked = any(
        SignalScanCandidate.from_mapping(candidate).classification == "reject"
        for candidate in candidates
    )
    return pool, {
        "status": "ready" if not blocked else "partial",
        "reason_codes": tuple(),
    }


def _signal_artifact_source_gates(signal_artifact: LocalArtifact) -> dict[str, Any]:
    gates: dict[str, Any] = {}
    for candidate in signal_artifact.content.get("candidates", []):
        source_status = candidate.get("source_status", {})
        for key in ("daily", "intraday"):
            gate = source_gate_from_dict(source_status.get(key))
            if gate is not None:
                required_sources = (
                    _daily_required_sources_from_raw_gate(source_status.get(key))
                    if key == "daily"
                    else frozenset({"tencent", "akshare"})
                )
                gates[f"opportunity_pool:{candidate['code']}:{key}"] = (
                    source_gate_to_dict(
                        gate,
                        required_sources=required_sources,
                        expected_data_date=signal_artifact.content.get("trade_date"),
                    )
                )
    return gates


def market_gates_to_snapshot(gate: Any, *, trade_date: date) -> dict[str, Any]:
    return {
        "market:000001.SH:daily": source_gate_to_dict(
            gate,
            required_sources=frozenset({"hithink"}),
            expected_data_date=trade_date.isoformat(),
        )
    }


def sector_gates_to_snapshot(
    gates: Mapping[str, Any], *, trade_date: date
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, gate in gates.items():
        result[key] = source_gate_to_dict(
            gate,
            required_sources=frozenset({"hithink"}),
            expected_data_date=trade_date.isoformat(),
        )
    return result


def watchlist_gates_to_snapshot(
    store: DuckDBStore,
    *,
    trade_date: date,
    watchlist_payload: Mapping[str, Sequence[str]],
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for code, entry in _watchlist_groups(watchlist_payload).items():
        gate = _daily_source_gate(store, code)
        required_source = _preferred_history_source(
            store, code, asset_type=entry["asset_type"]
        )
        result[f"watchlist:{code}:daily"] = source_gate_to_dict(
            gate,
            required_sources=frozenset({required_source}),
            expected_data_date=trade_date.isoformat(),
        )
    return result


def _build_failed_ingestions(
    store: DuckDBStore,
    *,
    trade_date: date,
    watchlist_payload: Mapping[str, Sequence[str]],
    market_gate: Any,
    sector_gates: Mapping[str, Any],
    fixed_watchlist: Sequence[Mapping[str, Any]],
    signal_artifact: LocalArtifact | None,
) -> tuple[dict[str, Any], ...]:
    failures: list[dict[str, Any]] = []
    for key, gate in market_gates_to_snapshot(
        market_gate, trade_date=trade_date
    ).items():
        if not gate.get("allowed"):
            failures.append(
                {
                    "section": key,
                    "status": gate.get("status"),
                    "reason": gate.get("reason"),
                }
            )
    for key, gate in sector_gates_to_snapshot(
        sector_gates, trade_date=trade_date
    ).items():
        if not gate.get("allowed"):
            failures.append(
                {
                    "section": key,
                    "status": gate.get("status"),
                    "reason": gate.get("reason"),
                }
            )
    for row in fixed_watchlist:
        if row["watch_status"] == "unavailable":
            failures.append(
                {
                    "section": f"watchlist:{row['code']}",
                    "status": "unavailable",
                    "reason": "watchlist data unavailable",
                }
            )
    if signal_artifact is None:
        failures.append(
            {
                "section": "opportunity_pool",
                "status": "blocked",
                "reason": "signal_artifact_missing",
            }
        )
    return tuple(failures)


def _build_data_integrity(
    *,
    signal_artifact: LocalArtifact | None,
    market_section: Mapping[str, Any],
    sector_section: Mapping[str, tuple[Mapping[str, Any], ...]],
    opportunity_section: Mapping[str, Any],
    fixed_watchlist: Sequence[Mapping[str, Any]],
    input_source_gates: Mapping[str, Any],
    failed_ingestions: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    blocked_sections: list[str] = []
    reason_codes: list[str] = []
    if signal_artifact is None:
        blocked_sections.append("opportunity_pool")
        reason_codes.append("signal_artifact_missing")
    if not market_section.get("verified", False):
        blocked_sections.append("market_state")
        reason_codes.extend(
            str(code) for code in market_section.get("reason_codes", ())
        )
    if sector_section.get("unavailable"):
        blocked_sections.append("sector_rotation")
        for row in sector_section["unavailable"]:
            reason_codes.extend(str(code) for code in row.get("reason_codes", ()))
    if any(row.get("watch_status") == "unavailable" for row in fixed_watchlist):
        blocked_sections.append("fixed_watchlist")
        reason_codes.append("watchlist_data_unavailable")
    if opportunity_section.get("status") == "blocked":
        blocked_sections.append("opportunity_pool")
        reason_codes.extend(
            str(code) for code in opportunity_section.get("reason_codes", ())
        )
    if not blocked_sections and not failed_ingestions:
        status = "ready"
    elif signal_artifact is None:
        status = "blocked"
    else:
        status = "partial"
    return {
        "status": status,
        "blocked_sections": tuple(dict.fromkeys(blocked_sections)),
        "reason_codes": tuple(dict.fromkeys(reason_codes)),
        "source_gates": _freeze_snapshot_value(dict(input_source_gates)),
        "failed_ingestions": _freeze_snapshot_value(tuple(failed_ingestions)),
    }


def load_signal_artifact(path: Path, *, trade_date: date) -> LocalArtifact:
    raw_path = Path(path)
    digest, content = _read_json_artifact(raw_path, label="signal artifact")
    schema_version, compatibility, expected_trade_date = _detect_signal_version(content)
    candidates = _validate_signal_root(content)
    if expected_trade_date is None:
        expected_trade_date = _infer_legacy_signal_trade_date(candidates)
    requested_trade_date = trade_date.isoformat()
    if expected_trade_date != requested_trade_date:
        raise ValueError("signal artifact trade_date does not match requested date")
    for index, candidate in enumerate(candidates):
        _validate_signal_candidate(
            candidate,
            index=index,
            expected_trade_date=expected_trade_date,
            allow_legacy_intraday_sources=schema_version in {0, 1},
        )
    return LocalArtifact(
        artifact_type=SIGNAL_ARTIFACT_TYPE,
        schema_version=schema_version,
        compatibility=compatibility,
        audit_capability=AUDIT_COMPLETE,
        sha256=digest,
        content=content,
    )


def load_probe_artifact(path: Path, *, trade_date: date) -> LocalArtifact:
    raw_path = Path(path)
    digest, content = _read_json_artifact(raw_path, label="probe artifact")
    schema_version, compatibility = _detect_probe_version(content)
    requested_trade_date = trade_date.strftime("%Y%m%d")
    actual_trade_date = _compact_trade_date(
        content.get("trade_date"), field="probe artifact trade_date"
    )
    if actual_trade_date != requested_trade_date:
        raise ValueError("probe artifact trade_date does not match requested date")
    all_sources_complete = _validate_probe_root(
        content,
        expected_trade_date=requested_trade_date,
        artifact_path=raw_path,
        schema_version=schema_version,
    )
    if schema_version in {1, 2}:
        _aware_timestamp(
            content.get("generated_at"), field="probe artifact generated_at"
        )
        audit_capability = (
            AUDIT_COMPLETE if all_sources_complete else AUDIT_DIAGNOSTIC_ONLY
        )
    else:
        audit_capability = AUDIT_DIAGNOSTIC_ONLY
    return LocalArtifact(
        artifact_type=PROBE_ARTIFACT_TYPE,
        schema_version=schema_version,
        compatibility=compatibility,
        audit_capability=audit_capability,
        sha256=digest,
        content=content,
    )


def _read_json_artifact(path: Path, *, label: str) -> tuple[str, dict[str, Any]]:
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    try:
        content = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} must be valid UTF-8 JSON") from exc
    _validate_json_safe(content, path=label)
    if not isinstance(content, dict):
        raise ValueError(f"{label} root must be an object")
    return digest, content


def _validate_json_safe(value: Any, *, path: str) -> None:
    if value is None or isinstance(value, (bool, str, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} contains non-finite JSON values")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_json_safe(item, path=f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{path} contains a non-string object key")
            _validate_json_safe(item, path=f"{path}.{key}")
        return
    raise ValueError(f"{path} contains a non-JSON-safe value")


def _detect_signal_version(content: Mapping[str, Any]) -> tuple[int, str, str | None]:
    if "schema_version" not in content:
        _require_exact_keys(content, SIGNAL_ROOT_KEYS, label="legacy signal artifact")
        return 0, LEGACY_COMPATIBILITY, None
    schema_version = _non_negative_int(
        content.get("schema_version"), field="signal artifact schema_version"
    )
    if schema_version != 1:
        raise ValueError("unsupported signal artifact schema_version")
    _require_exact_keys(content, SIGNAL_V1_KEYS, label="signal artifact")
    if content.get("artifact_type") != SIGNAL_ARTIFACT_TYPE:
        raise ValueError("signal artifact artifact_type must be signal_scan")
    return (
        1,
        VERSIONED_COMPATIBILITY,
        _iso_trade_date(content.get("trade_date"), field="signal artifact trade_date"),
    )


def _detect_probe_version(content: Mapping[str, Any]) -> tuple[int, str]:
    if "schema_version" not in content:
        _require_exact_keys(content, PROBE_ROOT_KEYS, label="legacy probe artifact")
        return 0, LEGACY_COMPATIBILITY
    schema_version = _non_negative_int(
        content.get("schema_version"), field="probe artifact schema_version"
    )
    if schema_version not in {1, 2}:
        raise ValueError("unsupported probe artifact schema_version")
    _require_exact_keys(
        content,
        PROBE_V2_KEYS if schema_version == 2 else PROBE_V1_KEYS,
        label="probe artifact",
    )
    if content.get("artifact_type") != PROBE_ARTIFACT_TYPE:
        raise ValueError("probe artifact artifact_type must be intraday_probe")
    return schema_version, VERSIONED_COMPATIBILITY


def _validate_signal_root(content: Mapping[str, Any]) -> list[dict[str, Any]]:
    candidate_count = _non_negative_int(
        content.get("candidate_count"), field="signal artifact candidate_count"
    )
    actionable_count = _non_negative_int(
        content.get("actionable_count"), field="signal artifact actionable_count"
    )
    blocked_count = _non_negative_int(
        content.get("blocked_count"), field="signal artifact blocked_count"
    )
    candidates = _mapping_list(
        content.get("candidates"), field="signal artifact candidates"
    )
    if candidate_count != len(candidates):
        raise ValueError(
            "signal artifact candidate_count does not match candidates length"
        )
    if candidate_count > 5:
        raise ValueError("signal artifact candidate_count exceeds the Phase 4 cap")
    if actionable_count > 2:
        raise ValueError("signal artifact actionable_count exceeds the Phase 4 cap")
    actual_actionable = sum(
        item.get("classification") == "today_actionable" for item in candidates
    )
    if actionable_count != actual_actionable:
        raise ValueError("signal artifact actionable_count does not match candidates")
    actual_blocked = sum(
        any(
            code in {"daily_source_blocked", "intraday_confirmation_missing"}
            for code in item.get("reason_codes", [])
        )
        for item in candidates
    )
    if blocked_count != actual_blocked:
        raise ValueError("signal artifact blocked_count does not match candidates")
    return candidates


def _infer_legacy_signal_trade_date(candidates: Sequence[Mapping[str, Any]]) -> str:
    observation_dates: set[str] = set()
    for index, candidate in enumerate(candidates):
        _validate_signal_candidate(
            candidate,
            index=index,
            expected_trade_date=None,
            allow_legacy_intraday_sources=True,
        )
        source_status = _mapping(
            candidate.get("source_status"),
            field=f"signal artifact candidate[{index}] source_status",
        )
        for key in ("daily", "intraday"):
            gate = source_gate_from_dict(
                _mapping(
                    source_status.get(key),
                    field=f"signal artifact candidate[{index}] {key}",
                )
            )
            if gate is None:
                raise AssertionError("gate is None in gate iteration")
            for observation in gate.observations:
                if observation.data_date is not None:
                    observation_dates.add(observation.data_date)
    if len(observation_dates) != 1:
        raise ValueError("legacy signal artifact trade_date is unverifiable")
    return next(iter(observation_dates))


def _validate_signal_candidate(
    candidate: Mapping[str, Any],
    *,
    index: int,
    expected_trade_date: str | None,
    allow_legacy_intraday_sources: bool = False,
) -> None:
    _require_exact_keys(
        candidate, CANDIDATE_KEYS, label=f"signal artifact candidate[{index}]"
    )
    code = _string(
        candidate.get("code"), field=f"signal artifact candidate[{index}] code"
    )
    if SYMBOL_PATTERN.fullmatch(code) is None:
        raise ValueError("signal artifact candidate code must be a canonical symbol")
    _string(candidate.get("name"), field=f"signal artifact candidate[{index}] name")
    _enum(
        candidate.get("classification"),
        CLASSIFICATIONS,
        field=f"signal artifact candidate[{index}] classification",
    )
    _enum(
        candidate.get("action_strength"),
        ACTION_STRENGTHS,
        field=f"signal artifact candidate[{index}] action_strength",
    )
    _enum(
        candidate.get("signal_stage"),
        SIGNAL_STAGES,
        field=f"signal artifact candidate[{index}] signal_stage",
    )
    _enum(
        candidate.get("market_regime"),
        MARKET_STATES,
        field=f"signal artifact candidate[{index}] market_regime",
    )
    _enum(
        candidate.get("sector_stage"),
        SECTOR_STAGES,
        field=f"signal artifact candidate[{index}] sector_stage",
    )
    _strict_bool(
        candidate.get("no_chase"), field=f"signal artifact candidate[{index}] no_chase"
    )
    _entry_band(
        candidate.get("entry_band"),
        field=f"signal artifact candidate[{index}] entry_band",
    )
    _optional_number(
        candidate.get("pressure"), field=f"signal artifact candidate[{index}] pressure"
    )
    _optional_number(
        candidate.get("invalidation"),
        field=f"signal artifact candidate[{index}] invalidation",
    )
    _t1_plan(
        candidate.get("t1_plan"), field=f"signal artifact candidate[{index}] t1_plan"
    )
    _indicators(
        candidate.get("indicators"),
        field=f"signal artifact candidate[{index}] indicators",
    )
    reason_codes = candidate.get("reason_codes")
    if not isinstance(reason_codes, list) or not all(
        isinstance(item, str) and item for item in reason_codes
    ):
        raise ValueError(
            "signal artifact candidate reason_codes must be a list of non-empty strings"
        )
    if len(dict.fromkeys(reason_codes)) != len(reason_codes):
        raise ValueError("signal artifact candidate reason_codes must be unique")
    source_status = _mapping(
        candidate.get("source_status"),
        field=f"signal artifact candidate[{index}] source_status",
    )
    _require_exact_keys(
        source_status,
        SOURCE_STATUS_KEYS,
        label=f"signal artifact candidate[{index}] source_status",
    )
    daily_required_sources = _daily_required_sources_from_raw_gate(
        source_status.get("daily")
    )
    _validate_signal_gate(
        source_status.get("daily"),
        expected_trade_date=expected_trade_date,
        required_sources=daily_required_sources,
        extra_sources=frozenset({"akshare"}),
        field=f"signal artifact candidate[{index}] daily",
    )
    intraday_required_sources = frozenset({"tencent", "akshare"})
    if allow_legacy_intraday_sources:
        intraday_observations = source_status.get("intraday", {}).get(
            "observations", []
        )
        available = {
            str(item.get("source", "")).strip().lower()
            for item in intraday_observations
            if isinstance(item, Mapping) and item.get("status") == "available"
        }
        if available == {"tencent", "eastmoney"}:
            intraday_required_sources = frozenset(available)
    _validate_signal_gate(
        source_status.get("intraday"),
        expected_trade_date=expected_trade_date,
        required_sources=intraday_required_sources,
        field=f"signal artifact candidate[{index}] intraday",
    )


def _daily_required_sources_from_raw_gate(raw_gate: Any) -> frozenset[str]:
    """Choose the source that actually backs a candidate's daily bars.

    ETF history may be sourced from AKShare when Hithink reports the known
    unsupported-fund error.  When both providers are available, retain the
    historical Hithink-first contract; when only AKShare is available, use it
    as the required source rather than rejecting an otherwise valid artifact.
    """

    gate_mapping = _mapping(raw_gate, field="signal artifact daily")
    observations = _mapping_list(
        gate_mapping.get("observations"), field="signal artifact daily observations"
    )
    available_sources: set[str] = set()
    for observation in observations:
        parsed = source_observation_from_dict(observation)
        if parsed.status == "available":
            available_sources.add(parsed.source.strip().lower())
    if "hithink" in available_sources:
        return frozenset({"hithink"})
    if "akshare" in available_sources:
        return frozenset({"akshare"})
    return frozenset({"hithink"})


def _validate_signal_gate(
    raw_gate: Any,
    *,
    expected_trade_date: str | None,
    required_sources: frozenset[str],
    extra_sources: frozenset[str] = frozenset(),
    field: str,
) -> None:
    gate_mapping = _mapping(raw_gate, field=field)
    _require_exact_keys(gate_mapping, GATE_KEYS, label=field)
    _validate_required_source_observations(
        gate_mapping.get("observations"),
        required_sources=required_sources,
        extra_sources=extra_sources,
        field=field,
    )
    gate = source_gate_from_dict(gate_mapping)
    if gate is None:
        raise ValueError(f"{field} is required")
    normalized = source_gate_to_dict(
        gate, required_sources=required_sources, expected_data_date=expected_trade_date
    )
    if normalized["status"] != gate_mapping.get("status") or normalized[
        "allowed"
    ] != gate_mapping.get("allowed"):
        raise ValueError(f"{field} source_status is not self-consistent")


def _validate_probe_root(
    content: Mapping[str, Any],
    *,
    expected_trade_date: str,
    artifact_path: Path | None = None,
    schema_version: int = 1,
) -> bool:
    _strict_bool(content.get("ok"), field="probe artifact ok")
    code = _string(content.get("thscode"), field="probe artifact thscode")
    if SYMBOL_PATTERN.fullmatch(code) is None:
        raise ValueError("probe artifact thscode must be a canonical symbol")
    _string(content.get("tencent_code"), field="probe artifact tencent_code")
    _string(content.get("eastmoney_code"), field="probe artifact eastmoney_code")
    payload_validation = _validate_probe_validation(content.get("validation"))
    sources = _mapping_list(content.get("sources"), field="probe artifact sources")
    seen_sources: set[str] = set()
    usable_sources: dict[str, dict[str, Any]] = {}
    all_sources_time_verifiable = True
    for index, source in enumerate(sources):
        canonical, summary, time_verifiable = _validate_probe_source(
            source,
            index=index,
            expected_trade_date=expected_trade_date,
            allowed_sources=(
                PROBE_V2_SOURCES
                if schema_version == 2
                else PROBE_SOURCES | LEGACY_PROBE_SOURCES
            ),
        )
        if canonical in seen_sources:
            raise ValueError(
                "probe artifact sources contain a duplicate normalized source"
            )
        seen_sources.add(canonical)
        if summary is not None:
            usable_sources[canonical] = summary
            all_sources_time_verifiable = (
                all_sources_time_verifiable and time_verifiable
            )
    signal_ready = _strict_bool(
        content.get("signal_ready"), field="probe artifact signal_ready"
    )
    actual_validation = cross_validate(
        list(usable_sources.values()), expected_date=expected_trade_date
    )
    if payload_validation["usable_sources"] != len(usable_sources):
        raise ValueError(
            "probe artifact validation usable_sources does not match normalized usable sources"
        )
    if payload_validation["status"] != actual_validation["status"]:
        raise ValueError(
            "probe artifact validation status does not match recomputed source status"
        )
    if (
        payload_validation["allowed_for_signal"]
        != actual_validation["allowed_for_signal"]
    ):
        raise ValueError(
            "probe artifact validation allowed_for_signal does not match recomputed source status"
        )
    payload_field_status = payload_validation["field_status"]
    if payload_field_status is not None and (
        payload_field_status != actual_validation.get("field_status")
    ):
        raise ValueError(
            "probe artifact validation field_status does not match recomputed source status"
        )
    if signal_ready != actual_validation["allowed_for_signal"]:
        raise ValueError(
            "probe artifact signal_ready must match recomputed allowed_for_signal"
        )
    raw_complete = True
    if schema_version == 2:
        if artifact_path is None:
            raise ValueError("v2 probe artifact path is required")
        raw_complete = _validate_probe_raw_provenance(
            content.get("raw_provenance"),
            artifact_path=artifact_path,
            required_sources=frozenset(usable_sources),
        )
    time_complete = all_sources_time_verifiable or schema_version == 2
    source_pair = frozenset(usable_sources)
    allowed_sources = (
        source_pair in {PROBE_SOURCES, LEGACY_PROBE_SOURCES}
        if schema_version == 1
        else source_pair in PROBE_V2_ALLOWED_PAIRS
    )
    return raw_complete and allowed_sources and time_complete


def _validate_probe_raw_provenance(
    value: Any,
    *,
    artifact_path: Path,
    required_sources: frozenset[str],
) -> bool:
    provenance = _mapping(value, field="probe artifact raw_provenance")
    source_names = set(provenance)
    if not source_names.issubset(PROBE_V2_SOURCES) or not source_names:
        raise ValueError("probe artifact raw_provenance sources are invalid")
    complete = True
    for source_name in sorted(source_names):
        item = _mapping(
            provenance.get(source_name),
            field=f"probe artifact raw_provenance[{source_name}]",
        )
        base_keys = frozenset({"source", "endpoint", "request", "collected_at"})
        allowed_item_keys = base_keys | frozenset({"path", "sha256", "error"})
        actual_item_keys = set(item)
        if not base_keys.issubset(actual_item_keys) or not actual_item_keys.issubset(
            allowed_item_keys
        ):
            raise ValueError(
                f"probe artifact raw_provenance[{source_name}] has an invalid shape"
            )
        canonical = _canonical_named_source(
            item.get("source"),
            allowed_sources=PROBE_V2_SOURCES,
            field=f"probe artifact raw_provenance[{source_name}] source",
        )
        if canonical != source_name:
            raise ValueError("probe raw provenance source identity mismatch")
        _string(
            item.get("endpoint"),
            field=f"probe artifact raw_provenance[{source_name}] endpoint",
        )
        _mapping(
            item.get("request"),
            field=f"probe artifact raw_provenance[{source_name}] request",
        )
        _aware_timestamp(
            item.get("collected_at"),
            field=f"probe artifact raw_provenance[{source_name}] collected_at",
        )
        if "error" in item:
            _string(
                item.get("error"),
                field=f"probe artifact raw_provenance[{source_name}] error",
            )
            if source_name in required_sources:
                complete = False
            continue
        path_value = _string(
            item.get("path"),
            field=f"probe artifact raw_provenance[{source_name}] path",
        )
        digest = _string(
            item.get("sha256"),
            field=f"probe artifact raw_provenance[{source_name}] sha256",
        )
        if not digest.startswith("sha256:") or len(digest) != 71:
            raise ValueError("probe raw provenance sha256 is invalid")
        raw_path = Path(path_value)
        resolved = (
            raw_path if raw_path.is_absolute() else artifact_path.parent / raw_path
        )
        try:
            resolved = resolved.resolve()
            resolved.relative_to(artifact_path.parent.resolve())
        except ValueError as exc:
            raise ValueError(
                "probe raw provenance path escapes artifact directory"
            ) from exc
        if not resolved.is_file():
            raise ValueError("probe raw provenance path does not exist")
        actual = "sha256:" + hashlib.sha256(resolved.read_bytes()).hexdigest()
        if actual != digest:
            raise ValueError("probe raw provenance content hash mismatch")
    return complete


def _validate_probe_validation(value: Any) -> dict[str, Any]:
    validation = _mapping(value, field="probe artifact validation")
    allowed_keys = PROBE_VALIDATION_BASE_KEYS | frozenset(
        {
            "note",
            "last_diff_pct",
            "high_diff_pct",
            "low_diff_pct",
            "field_status",
            # 批次 46：新低翻转经容忍合并的窗口清单（可选键，cross_validate 恒产）。
            "new_low_merged_windows",
        }
    )
    _require_exact_keys(
        validation, allowed_keys, label="probe artifact validation", allow_subset=True
    )
    status = _enum(
        validation.get("status"),
        PROBE_VALIDATION_STATUSES,
        field="probe artifact validation status",
    )
    allowed_for_signal = _strict_bool(
        validation.get("allowed_for_signal"),
        field="probe artifact validation allowed_for_signal",
    )
    usable_sources = _non_negative_int(
        validation.get("usable_sources"),
        field="probe artifact validation usable_sources",
    )
    if validation.get("note") is not None:
        _string(validation.get("note"), field="probe artifact validation note")
    for key in ("last_diff_pct", "high_diff_pct", "low_diff_pct"):
        if key in validation:
            _optional_number(
                validation.get(key), field=f"probe artifact validation {key}"
            )
    if status == "available":
        for key in ("last_diff_pct", "high_diff_pct", "low_diff_pct"):
            if key not in validation:
                raise ValueError(
                    "probe artifact validation is missing divergence metrics"
                )
    merged_windows = _validate_probe_merged_windows(
        validation.get("new_low_merged_windows")
    )
    return {
        "status": status,
        "allowed_for_signal": allowed_for_signal,
        "usable_sources": usable_sources,
        "field_status": _validate_probe_field_status(validation.get("field_status")),
        "new_low_merged_windows": merged_windows,
    }


def _validate_probe_merged_windows(value: Any) -> list[str]:
    """批次 46 可选键：缺省 = 老工件（无合并语义），存在时必须是字符串列表。"""

    if value is None:
        return []
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise ValueError(
            "probe artifact validation new_low_merged_windows must be a list"
        )
    names: list[str] = []
    for item in value:
        names.append(
            _string(
                item, field="probe artifact validation new_low_merged_windows entry"
            )
        )
    return names


def _validate_probe_field_status(value: Any) -> dict[str, str] | None:
    """字段级白名单是可选键：缺失代表老工件，调用方必须回退到整体 status。

    存在时必须**恰好**含全部字段 —— 少一个键就等于某个字段没人判定，
    这正是 fail-closed 要挡的形状。
    """
    if value is None:
        return None
    field_status = _mapping(value, field="probe artifact validation field_status")
    _require_exact_keys(
        field_status,
        PROBE_VALIDATION_FIELD_STATUS_KEYS,
        label="probe artifact validation field_status",
    )
    return {
        key: _enum(
            field_status.get(key),
            PROBE_VALIDATION_FIELD_STATUSES,
            field=f"probe artifact validation field_status {key}",
        )
        for key in sorted(PROBE_VALIDATION_FIELD_STATUS_KEYS)
    }


def _validate_probe_source(
    source: Mapping[str, Any],
    *,
    index: int,
    expected_trade_date: str,
    allowed_sources: frozenset[str] = PROBE_SOURCES,
) -> tuple[str, dict[str, Any] | None, bool]:
    if "error" in source:
        _require_exact_keys(
            source, PROBE_ERROR_SOURCE_KEYS, label=f"probe artifact source[{index}]"
        )
        canonical = _canonical_named_source(
            source.get("source"),
            allowed_sources=allowed_sources,
            field=f"probe artifact source[{index}] source",
        )
        _string(source.get("error"), field=f"probe artifact source[{index}] error")
        return canonical, None, False
    _require_exact_keys(
        source, PROBE_SOURCE_KEYS, label=f"probe artifact source[{index}]"
    )
    canonical = _canonical_named_source(
        source.get("source"),
        allowed_sources=allowed_sources,
        field=f"probe artifact source[{index}] source",
    )
    source_trade_date = _compact_trade_date(
        source.get("date"), field=f"probe artifact source[{index}] date"
    )
    if source_trade_date != expected_trade_date:
        raise ValueError(
            "probe artifact source date does not match requested trade_date"
        )
    quote_time = source.get("quote_time")
    parsed_quote_time = (
        _probe_time(quote_time, field=f"probe artifact source[{index}] quote_time")
        if quote_time is not None
        else None
    )
    _string(source.get("period"), field=f"probe artifact source[{index}] period")
    _non_negative_int(
        source.get("points"), field=f"probe artifact source[{index}] points"
    )
    _finite_number(source.get("last"), field=f"probe artifact source[{index}] last")
    _optional_number(
        source.get("prev_close"), field=f"probe artifact source[{index}] prev_close"
    )
    _finite_number(source.get("high"), field=f"probe artifact source[{index}] high")
    high_time, high_time_verifiable = _probe_extrema_time(
        source.get("high_time"),
        field=f"probe artifact source[{index}] high_time",
    )
    _finite_number(source.get("low"), field=f"probe artifact source[{index}] low")
    low_time, low_time_verifiable = _probe_extrema_time(
        source.get("low_time"),
        field=f"probe artifact source[{index}] low_time",
    )
    _optional_number(source.get("vwap"), field=f"probe artifact source[{index}] vwap")
    _strict_bool(
        source.get("last_above_vwap"),
        field=f"probe artifact source[{index}] last_above_vwap",
    )
    _optional_number(
        source.get("last_vs_low_pct"),
        field=f"probe artifact source[{index}] last_vs_low_pct",
    )
    windows = _mapping(
        source.get("windows"), field=f"probe artifact source[{index}] windows"
    )
    _require_exact_keys(
        windows,
        frozenset({"15m", "30m"}),
        label=f"probe artifact source[{index}] windows",
    )
    parsed_window_end_times: list[time] = []
    for window_name in ("15m", "30m"):
        end_time = _validate_probe_window(
            windows.get(window_name),
            field=f"probe artifact source[{index}] windows[{window_name}]",
        )
        if end_time is not None:
            parsed_window_end_times.append(end_time)
    if parsed_quote_time is not None:
        if any(end_time != parsed_quote_time for end_time in parsed_window_end_times):
            raise ValueError(
                "probe artifact source window end time must match quote_time"
            )
        if high_time is not None and high_time > parsed_quote_time:
            raise ValueError(
                "probe artifact source event time cannot be after quote_time"
            )
        if low_time is not None and low_time > parsed_quote_time:
            raise ValueError(
                "probe artifact source event time cannot be after quote_time"
            )
    if (
        len(parsed_window_end_times) == 2
        and parsed_window_end_times[0] != parsed_window_end_times[1]
    ):
        raise ValueError("probe artifact source windows must share the same end time")
    return (
        canonical,
        {
            "source": canonical,
            "date": source_trade_date,
            "last": source["last"],
            "high": source["high"],
            "low": source["low"],
            # cross_validate 的字段级判定（field_status）要读这三个。生产路径的
            # summarize_source 会带上它们，校验路径缺了，重算结果就必然与 payload
            # 对不上 —— cross_validate 的入参契约必须在两条路径上完全一致，
            # 否则「工件自洽」校验本身就是假的。
            "vwap": source.get("vwap"),
            "last_above_vwap": source.get("last_above_vwap"),
            "windows": source["windows"],
        },
        high_time_verifiable and low_time_verifiable,
    )


def _validate_probe_window(value: Any, *, field: str) -> time | None:
    window = _mapping(value, field=field)
    available = _strict_bool(window.get("available"), field=f"{field} available")
    if not available:
        _require_exact_keys(window, PROBE_WINDOW_UNAVAILABLE_KEYS, label=field)
        _string(window.get("reason"), field=f"{field} reason")
        return None
    # 闭合子集校验：未知键仍然拒绝；量能摘要是可选键（旧工件兼容，
    # 基础键的缺失由下方逐键 coercer 把关）。
    unknown_window_keys = set(window.keys()) - PROBE_WINDOW_KEYS
    if unknown_window_keys:
        raise ValueError(f"{field} has an invalid shape")
    _non_negative_int(window.get("points"), field=f"{field} points")
    start_time = _probe_time(window.get("start_time"), field=f"{field} start_time")
    end_time = _probe_time(window.get("end_time"), field=f"{field} end_time")
    if start_time > end_time:
        raise ValueError(f"{field} start_time must not be after end_time")
    _finite_number(window.get("low"), field=f"{field} low")
    _finite_number(window.get("high"), field=f"{field} high")
    _strict_bool(window.get("made_new_low"), field=f"{field} made_new_low")
    _optional_number(
        window.get("last_vs_window_low_pct"), field=f"{field} last_vs_window_low_pct"
    )
    _optional_number(
        window.get("last_vs_day_low_pct"), field=f"{field} last_vs_day_low_pct"
    )
    _finite_number(window.get("day_low"), field=f"{field} day_low")
    _finite_number(window.get("day_high"), field=f"{field} day_high")
    _optional_number(window.get("vwap"), field=f"{field} vwap")
    _strict_bool(
        window.get("last_above_window_vwap"), field=f"{field} last_above_window_vwap"
    )
    # 可选量能摘要：出现即校验类型，缺失即"证据不存在"。
    _optional_number(window.get("window_volume"), field=f"{field} window_volume")
    _optional_number(window.get("day_volume"), field=f"{field} day_volume")
    _optional_number(
        window.get("window_volume_share"), field=f"{field} window_volume_share"
    )
    _optional_number(
        window.get("last_vs_day_high_pct"), field=f"{field} last_vs_day_high_pct"
    )
    return end_time


def _entry_band(value: Any, *, field: str) -> None:
    if value is None:
        return
    band = _mapping(value, field=field)
    _require_exact_keys(band, frozenset({"low", "high"}), label=field)
    low = _finite_number(band.get("low"), field=f"{field} low")
    high = _finite_number(band.get("high"), field=f"{field} high")
    if low >= high:
        raise ValueError(f"{field} low must be lower than high")


def _t1_plan(value: Any, *, field: str) -> None:
    plan = _mapping(value, field=field)
    _require_exact_keys(plan, T1_PLAN_KEYS, label=field)
    for key in ("buy_day", "sell_earliest", "note"):
        _string(plan.get(key), field=f"{field} {key}")


def _indicators(value: Any, *, field: str) -> None:
    indicators = _mapping(value, field=field)
    _require_exact_keys(indicators, frozenset(INDICATOR_KEYS), label=field)
    for key in INDICATOR_KEYS:
        _optional_number(indicators.get(key), field=f"{field} {key}")


def _iso_trade_date(value: Any, *, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO date") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{field} must be an ISO date")
    return value


def _compact_trade_date(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or len(value) != 8 or not value.isdigit():
        raise ValueError(f"{field} must be YYYYMMDD")
    try:
        parsed = date(int(value[:4]), int(value[4:6]), int(value[6:8]))
    except ValueError as exc:
        raise ValueError(f"{field} must be YYYYMMDD") from exc
    return parsed.strftime("%Y%m%d")


def _aware_timestamp(value: Any, *, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return parsed


def _iso_date_string(value: Any, *, field: str) -> date:
    token = _string(value, field=field)
    try:
        return date.fromisoformat(token)
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO date") from exc


def _probe_time(value: Any, *, field: str) -> time:
    token = _string(value, field=field)
    if len(token) != 6 or not token.isdigit():
        raise ValueError(f"{field} must be a HHMMSS time")
    try:
        parsed = time(int(token[:2]), int(token[2:4]), int(token[4:6]))
    except ValueError as exc:
        raise ValueError(f"{field} must be a HHMMSS time") from exc
    if not _is_trading_session_time(parsed):
        raise ValueError(f"{field} must be within a trading session time")
    return parsed


def _probe_extrema_time(value: Any, *, field: str) -> tuple[time | None, bool]:
    token = _string(value, field=field)
    if token == "quote":
        return None, False
    return _probe_time(token, field=field), True


def _is_trading_session_time(value: time) -> bool:
    return (
        MORNING_OPEN <= value <= MORNING_CLOSE
        or AFTERNOON_OPEN <= value <= AFTERNOON_CLOSE
    )


def _mapping(value: Any, *, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be an object")
    return value


def _mapping_list(value: Any, *, field: str) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError(f"{field} must be a list of objects")
    return value


def _string_tuple(value: Any, *, field: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a list of strings")
    items: list[str] = []
    for index, item in enumerate(value):
        items.append(_string(item, field=f"{field}[{index}]"))
    return tuple(items)


def _review_summary(value: Any) -> dict[str, int]:
    summary = _mapping(value, field="review summary")
    if set(summary.keys()) != set(REVIEW_SUMMARY_KEYS):
        raise ValueError("review_schema_mismatch")
    return {
        key: _non_negative_int(summary.get(key), field=f"review summary {key}")
        for key in REVIEW_SUMMARY_KEYS
    }


def _validate_required_source_observations(
    value: Any,
    *,
    required_sources: frozenset[str],
    extra_sources: frozenset[str] = frozenset(),
    field: str,
) -> None:
    observations = _mapping_list(value, field=f"{field} observations")
    seen_sources: set[str] = set()
    for index, observation in enumerate(observations):
        parsed = source_observation_from_dict(observation)
        canonical = _canonical_named_source(
            parsed.source,
            allowed_sources=required_sources | extra_sources,
            field=f"{field} observation[{index}] source",
        )
        if canonical in seen_sources:
            raise ValueError(
                f"{field} observations contain a duplicate normalized source"
            )
        seen_sources.add(canonical)


def _canonical_named_source(
    value: Any, *, allowed_sources: frozenset[str], field: str
) -> str:
    token = _string(value, field=field).strip().lower()
    if token not in allowed_sources:
        raise ValueError(f"{field} has an unsupported source")
    return token


def _string(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _strict_bool(value: Any, *, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field} must be boolean")
    return value


def _non_negative_int(value: Any, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _finite_number(value: Any, *, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{field} must be a finite number")
    return number


def _optional_number(value: Any, *, field: str) -> float | None:
    if value is None:
        return None
    return _finite_number(value, field=field)


def _enum(value: Any, choices: frozenset[str] | set[str], *, field: str) -> str:
    token = _string(value, field=field)
    if token not in choices:
        raise ValueError(f"{field} has an unsupported value")
    return token


def _require_exact_keys(
    value: Mapping[str, Any],
    keys: frozenset[str],
    *,
    label: str,
    allow_subset: bool = False,
) -> None:
    actual = set(value.keys())
    if allow_subset:
        if not actual.issubset(keys) or not PROBE_VALIDATION_BASE_KEYS.issubset(actual):
            raise ValueError(f"{label} has an invalid shape")
        return
    if actual != set(keys):
        raise ValueError(f"{label} has an invalid shape")
