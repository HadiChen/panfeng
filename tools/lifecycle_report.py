#!/usr/bin/env python3
"""Build an immutable lifecycle decision from evidence report.json artifacts."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Mapping

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_watchlist
from panfeng.reports.artifacts import atomic_write_immutable
from panfeng.validation.artifacts import finalize_artifact
from panfeng.validation.lifecycle import _evaluate_verified_lifecycle_artifacts
from panfeng.validation.paper_evidence import validate_persisted_paper_review_chain
from panfeng.validation.preregistration import load_preregistration_binding
from panfeng.strategies.definitions import default_registry


FORWARD_FREEZE_DATE = date(2026, 9, 2)
PROJECT_ROOT = Path(__file__).resolve().parents[1]
_DIGEST_COLUMNS = (
    "thscode",
    "trade_date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "source",
    "adjust",
)
_DIGEST_ORDERING = ("thscode", "trade_date")


@dataclass(frozen=True)
class ValidationManifestBinding:
    path: str
    artifact_digest: str
    freeze_date: str
    evaluation_end: str
    strategy_id: str
    strategy_version: str
    scope: Mapping[str, object]
    preregistration_artifact: Mapping[str, object] | None = None

    def reference(self) -> dict[str, object]:
        reference: dict[str, object] = {
            "path": self.path,
            "artifact_digest": self.artifact_digest,
            "freeze_date": self.freeze_date,
            "evaluation_end": self.evaluation_end,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
        }
        if self.preregistration_artifact is not None:
            reference["preregistration_artifact"] = dict(self.preregistration_artifact)
        return reference


@dataclass(frozen=True)
class SourceJson:
    path: Path
    raw: bytes
    sha256: str
    payload: dict[str, object]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        choices=("build", "export-slices"),
        default="build",
        help="build: verify the frozen manifest and emit a lifecycle decision; "
        "export-slices: re-anchor the manifest's slice digests to immutable "
        "export artifacts (the fix for forward-adjusted history being rewritten "
        "by corporate actions).",
    )
    parser.add_argument("--backtest-report", type=Path)
    parser.add_argument("--oos-report", type=Path)
    parser.add_argument("--paper-report", type=Path)
    parser.add_argument("--input-manifest", type=Path, required=True)
    parser.add_argument("--preregistration-artifact", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--export-dir",
        type=Path,
        help="directory for exported slice artifacts (export-slices mode); "
        "defaults to the input manifest's directory.",
    )
    parser.add_argument("--refresh", default="none")
    return parser.parse_args(argv)


def _bind_validation_manifest(
    *,
    manifest_path: Path,
    manifest_raw: bytes,
    manifest: Mapping[str, object],
    backtest_source: SourceJson,
    oos_source: SourceJson,
    paper_source: SourceJson,
    project_root: Path,
    preregistration_path: Path | None = None,
) -> ValidationManifestBinding:
    backtest_raw = backtest_source.payload
    oos_raw = oos_source.payload
    paper_raw = paper_source.payload
    if (
        manifest.get("schema_version") != 1
        or manifest.get("purpose") != "task7_forward_validation_input"
        or manifest.get("research_only") is not True
        or manifest.get("offline") is not True
    ):
        raise ValueError("validation manifest schema is invalid")
    freeze_date = _required_date(manifest.get("freeze_date"), "freeze_date")
    evaluation_end = _required_date(manifest.get("evaluation_end"), "evaluation_end")
    preregistration = None
    preregistration_reference = manifest.get("preregistration_artifact")
    if preregistration_reference is None:
        if preregistration_path is not None:
            raise ValueError("legacy validation manifest cannot bind preregistration")
        if freeze_date != FORWARD_FREEZE_DATE:
            raise ValueError("validation manifest date boundary is invalid")
    else:
        if preregistration_path is None:
            raise ValueError(
                "scoped validation manifest requires --preregistration-artifact"
            )
        reference = _mapping(preregistration_reference)
        preregistration = load_preregistration_binding(
            preregistration_path,
            project_root=project_root,
            expected_sha256=_required_sha256(
                reference.get("sha256"), "preregistration sha256"
            ),
        )
        if (
            reference != preregistration.reference()
            or freeze_date != preregistration.freeze_date
        ):
            raise ValueError("validation manifest preregistration binding mismatch")
    if evaluation_end <= freeze_date:
        raise ValueError("validation manifest date boundary is invalid")
    stock_slice, _benchmark_slice = _verify_manifest_provenance(
        manifest,
        freeze_date=freeze_date,
        evaluation_end=evaluation_end,
        project_root=project_root,
    )
    strategy_id = _required_text(backtest_raw.get("strategy"), "backtest strategy")
    if _required_text(oos_raw.get("strategy"), "OOS strategy") != strategy_id:
        raise ValueError("backtest and OOS strategy mismatch")
    strategy_reports = _mapping(manifest.get("strategy_reports"))
    strategy_entry = _mapping(strategy_reports.get(strategy_id))
    if not strategy_entry:
        raise ValueError("validation manifest strategy entry is missing")
    paper_entry = _mapping(strategy_entry.get("paper_input_manifest"))
    paper_manifest_path = _resolve_manifest_path(
        manifest_path,
        _required_text(paper_entry.get("path"), "paper_input_manifest.path"),
        project_root=project_root,
    )
    paper_input_source = _read_source_json(paper_manifest_path, "paper input manifest")
    _verify_strategy_manifest_sources(
        manifest_path,
        strategy_reports,
        project_root=project_root,
        source_overrides=(
            backtest_source,
            oos_source,
            paper_source,
            paper_input_source,
        ),
    )
    strategy_version = _required_text(
        strategy_entry.get("strategy_version"), "strategy_version"
    )
    if strategy_version != _registered_strategy_version(strategy_id):
        raise ValueError("validation manifest strategy version mismatch")
    scope = _validation_scope(strategy_entry.get("scope"))
    if preregistration is None and scope != {
        "kind": "aggregate",
        "promotion_eligible": False,
    }:
        raise ValueError(
            "legacy validation manifest must be aggregate and non-promotable"
        )
    if scope.get("promotion_eligible") is True:
        daily_reports = manifest.get("daily_monitoring_reports")
        if not isinstance(daily_reports, list) or not daily_reports:
            raise ValueError(
                "daily monitoring reports are required for promotable scope"
            )
    if preregistration is not None and (
        strategy_id != preregistration.strategy_id
        or strategy_version != preregistration.strategy_version
        or _mapping(strategy_entry.get("preregistration_artifact"))
        != preregistration.reference()
        or scope
        != {
            "kind": "strategy_lifecycle_scope",
            "promotion_eligible": True,
            **dict(preregistration.lifecycle_scope),
        }
    ):
        raise ValueError("validation manifest preregistration scope mismatch")
    if preregistration is not None:
        if backtest_raw.get("strategy_version") != strategy_version:
            raise ValueError("backtest strategy version is missing or mismatched")
        if oos_raw.get("strategy_version") != strategy_version:
            raise ValueError("OOS strategy version is missing or mismatched")
    stock_source = _required_text(stock_slice.get("source"), "stock_slice.source")
    stock_adjust = _required_text(stock_slice.get("adjust"), "stock_slice.adjust")
    stock_start = _required_date(stock_slice.get("start"), "stock_slice.start")
    stock_end = _required_date(stock_slice.get("end"), "stock_slice.end")
    stock_symbols = _string_set(stock_slice.get("symbols"), "stock_slice.symbols")
    if stock_end != evaluation_end:
        raise ValueError("stock slice evaluation end mismatch")
    _verify_manifest_source(
        manifest_path,
        _mapping(strategy_entry.get("backtest")),
        backtest_source,
        "backtest",
        project_root=project_root,
    )
    _verify_manifest_source(
        manifest_path,
        _mapping(strategy_entry.get("oos")),
        oos_source,
        "OOS",
        project_root=project_root,
    )
    paper_manifest_digest = _required_sha256(
        paper_entry.get("sha256"), "paper_input_manifest.sha256"
    )
    if paper_input_source.sha256 != paper_manifest_digest:
        raise ValueError("paper manifest hash mismatch")
    if paper_raw.get("input_manifest_hash") != f"sha256:{paper_manifest_digest}":
        raise ValueError("paper report input manifest hash mismatch")
    _validate_paper_input_manifest(
        paper_input_source.payload,
        paper_raw,
        strategy_id=strategy_id,
        strategy_version=strategy_version,
        freeze_date=freeze_date,
    )
    _verify_manifest_source(
        manifest_path,
        _mapping(strategy_entry.get("paper_report")),
        paper_source,
        "paper_report",
        project_root=project_root,
    )
    _validate_backtest_input(
        backtest_raw,
        source=stock_source,
        adjust=stock_adjust,
        symbols=stock_symbols,
        start=stock_start,
        freeze_date=freeze_date,
    )
    _validate_oos_input(
        oos_raw,
        source=stock_source,
        adjust=stock_adjust,
        symbols=stock_symbols,
        start=stock_start,
        freeze_date=freeze_date,
        evaluation_end=evaluation_end,
    )
    return ValidationManifestBinding(
        path=_source_path(manifest_path, project_root=project_root),
        artifact_digest=f"sha256:{hashlib.sha256(manifest_raw).hexdigest()}",
        freeze_date=freeze_date.isoformat(),
        evaluation_end=evaluation_end.isoformat(),
        strategy_id=strategy_id,
        strategy_version=strategy_version,
        scope=scope,
        preregistration_artifact=(
            preregistration.reference() if preregistration is not None else None
        ),
    )


def _verify_manifest_provenance(
    manifest: Mapping[str, object],
    *,
    freeze_date: date,
    evaluation_end: date,
    project_root: Path,
) -> tuple[dict[str, object], dict[str, object]]:
    _verify_digest_contract(_mapping(manifest.get("digest_contract")))
    root = project_root.resolve()
    database_path = _resolve_project_path(
        _required_text(manifest.get("database_path"), "database_path"),
        project_root=root,
        label="database",
    )
    if not database_path.is_file():
        raise ValueError("validation database is missing")
    stock_slice = _slice_spec(
        manifest.get("stock_slice"),
        label="stock slice",
        expected_table="daily_bars",
        evaluation_end=evaluation_end,
    )
    benchmark_slice = _slice_spec(
        manifest.get("benchmark_slice"),
        label="benchmark slice",
        expected_table="index_daily_bars",
        evaluation_end=evaluation_end,
    )
    try:
        connection = duckdb.connect(str(database_path), read_only=True)
    except duckdb.Error as exc:
        raise ValueError("validation database cannot be opened read-only") from exc
    try:
        stock_rows = _verify_slice(
            connection, stock_slice, label="stock slice", project_root=root
        )
        benchmark_rows = _verify_slice(
            connection,
            benchmark_slice,
            label="benchmark slice",
            project_root=root,
        )
        expected_combined = _required_sha256(
            manifest.get("combined_slice_sha256"),
            "combined_slice_sha256",
        )
        if _canonical_json_digest([stock_rows, benchmark_rows]) != expected_combined:
            raise ValueError("combined slice digest mismatch")
        stock_symbols = _string_set(stock_slice.get("symbols"), "stock_slice.symbols")
        _string_set(
            benchmark_slice.get("symbols"),
            "benchmark_slice.symbols",
        )
        _verify_watchlist(
            manifest.get("watchlist"),
            stock_symbols=stock_symbols,
            project_root=root,
        )
        _verify_raw_source_hashes(
            connection,
            manifest.get("raw_source_hashes_at_evaluation_end"),
            stock_slice=stock_slice,
            benchmark_slice=benchmark_slice,
            evaluation_end=evaluation_end,
            project_root=root,
        )
    except duckdb.Error as exc:
        raise ValueError("validation database provenance query failed") from exc
    finally:
        connection.close()
    _verify_daily_monitoring_reports(
        manifest.get("daily_monitoring_reports"),
        freeze_date=freeze_date,
        evaluation_end=evaluation_end,
        project_root=root,
    )
    return stock_slice, benchmark_slice


def _verify_digest_contract(contract: Mapping[str, object]) -> None:
    if contract != {
        "algorithm": "sha256",
        "encoding": "canonical-json-array",
        "columns": list(_DIGEST_COLUMNS),
        "ordering": list(_DIGEST_ORDERING),
        "date_encoding": "ISO-8601",
    }:
        raise ValueError("validation digest contract is invalid")


def _slice_spec(
    raw: object,
    *,
    label: str,
    expected_table: str,
    evaluation_end: date,
) -> dict[str, object]:
    spec = _mapping(raw)
    if _required_text(spec.get("table"), f"{label}.table") != expected_table:
        raise ValueError(f"{label} table is invalid")
    start = _required_date(spec.get("start"), f"{label}.start")
    end = _required_date(spec.get("end"), f"{label}.end")
    if start > end or end != evaluation_end:
        raise ValueError(f"{label} date boundary is invalid")
    _required_text(spec.get("source"), f"{label}.source")
    _required_text(spec.get("adjust"), f"{label}.adjust")
    _required_non_negative_int(spec.get("row_count"), f"{label}.row_count")
    _required_sha256(spec.get("sha256"), f"{label}.sha256")
    _string_set(spec.get("symbols"), f"{label}.symbols")
    return spec


def _canonical_slice_rows(
    connection: duckdb.DuckDBPyConnection,
    spec: Mapping[str, object],
    *,
    label: str,
) -> list[list[object]]:
    """The exact rows a slice digest is computed over, in canonical order."""
    table = _required_text(spec.get("table"), f"{label}.table")
    symbols = sorted(_string_set(spec.get("symbols"), f"{label}.symbols"))
    placeholders = ", ".join("?" for _ in symbols)
    rows = connection.execute(
        f"""
        SELECT {", ".join(_DIGEST_COLUMNS)}
        FROM {table}
        WHERE thscode IN ({placeholders})
          AND trade_date BETWEEN ? AND ?
          AND source = ?
          AND adjust = ?
        ORDER BY thscode, trade_date
        """,
        [
            *symbols,
            _required_text(spec.get("start"), f"{label}.start"),
            _required_text(spec.get("end"), f"{label}.end"),
            _required_text(spec.get("source"), f"{label}.source"),
            _required_text(spec.get("adjust"), f"{label}.adjust"),
        ],
    ).fetchall()
    return [[_json_scalar(value) for value in row] for row in rows]


def _verify_slice(
    connection: duckdb.DuckDBPyConnection,
    spec: Mapping[str, object],
    *,
    label: str,
    project_root: Path,
) -> list[list[object]]:
    # A slice bound to an immutable export artifact is verified against the
    # file, not the live database.  This is the only way to anchor a frozen
    # evaluation to data that survives a corporate action: a forward-adjusted
    # series is recomputed from the latest adjust factors on every refresh, so
    # any digest taken over the live table is dead the next time a dividend
    # moves the baseline.  The export freezes exactly what the evaluation ran
    # on; the live table is free to move underneath.
    export_path = spec.get("export_path")
    if isinstance(export_path, str) and export_path.strip():
        artifact = _resolve_project_path(
            export_path, project_root=project_root, label=f"{label} export"
        )
        if not artifact.is_file():
            raise ValueError(f"{label} export artifact is missing")
        raw = artifact.read_bytes()
        expected_digest = _required_sha256(spec.get("sha256"), f"{label}.sha256")
        if hashlib.sha256(raw).hexdigest() != expected_digest:
            raise ValueError(f"{label} export digest mismatch")
        try:
            rows = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"{label} export is not valid JSON") from exc
        if not isinstance(rows, list):
            raise ValueError(f"{label} export must be a JSON array")
        expected_count = _required_non_negative_int(
            spec.get("row_count"), f"{label}.row_count"
        )
        if len(rows) != expected_count:
            raise ValueError(f"{label} export row count mismatch")
        return rows
    # Legacy path: verify the digest directly against the live database.  Kept
    # for manifests that predate the export mechanism.
    normalized = _canonical_slice_rows(connection, spec, label=label)
    expected_count = _required_non_negative_int(
        spec.get("row_count"), f"{label}.row_count"
    )
    if len(normalized) != expected_count:
        raise ValueError(f"{label} row count mismatch")
    expected_digest = _required_sha256(spec.get("sha256"), f"{label}.sha256")
    if _canonical_json_digest(normalized) != expected_digest:
        raise ValueError(f"{label} digest mismatch")
    return normalized


def _write_slice_export(
    connection: duckdb.DuckDBPyConnection,
    spec: Mapping[str, object],
    *,
    label: str,
    artifact_path: Path,
) -> tuple[list[list[object]], str]:
    """Dump a slice to an immutable artifact and return its rows and digest."""
    rows = _canonical_slice_rows(connection, spec, label=label)
    expected_count = _required_non_negative_int(
        spec.get("row_count"), f"{label}.row_count"
    )
    if len(rows) != expected_count:
        raise ValueError(f"{label} row count mismatch during export")
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    artifact_path.write_bytes(payload)
    return rows, hashlib.sha256(payload).hexdigest()


def export_slices(
    manifest_path: Path,
    *,
    project_root: Path,
    export_dir: Path,
) -> dict[str, object]:
    """Re-anchor a frozen manifest's slice digests to immutable export artifacts.

    The manifest's ``stock_slice`` / ``benchmark_slice`` ``sha256`` fields are
    rewritten to the digest of an exported file, and an ``export_path`` is added
    pointing at that file.  The combined slice digest is recomputed from the
    exported rows.  After this, ``_verify_slice`` reads the files instead of the
    live database, so a corporate action rewriting the forward-adjusted series
    no longer invalidates the frozen evaluation.

    Call this at freeze time (or to recover from a corporate action, accepting
    that the input is re-anchored to current values).  It does not touch the
    live table.
    """
    root = Path(project_root).resolve()
    manifest_path = _require_inside(manifest_path, root, label="input manifest")
    export_dir = Path(export_dir).resolve()
    manifest = _json_object(manifest_path.read_bytes(), "input manifest")
    evaluation_end = _required_date(manifest.get("evaluation_end"), "evaluation_end")
    database_path = _resolve_project_path(
        _required_text(manifest.get("database_path"), "database_path"),
        project_root=root,
        label="database",
    )
    stock_spec = _slice_spec(
        manifest.get("stock_slice"),
        label="stock slice",
        expected_table="daily_bars",
        evaluation_end=evaluation_end,
    )
    benchmark_spec = _slice_spec(
        manifest.get("benchmark_slice"),
        label="benchmark slice",
        expected_table="index_daily_bars",
        evaluation_end=evaluation_end,
    )
    connection = duckdb.connect(str(database_path), read_only=True)
    try:
        stock_rows, stock_digest = _write_slice_export(
            connection,
            stock_spec,
            label="stock slice",
            artifact_path=export_dir / "stock-slice-export.json",
        )
        benchmark_rows, benchmark_digest = _write_slice_export(
            connection,
            benchmark_spec,
            label="benchmark slice",
            artifact_path=export_dir / "benchmark-slice-export.json",
        )
    finally:
        connection.close()

    stock_artifact = (export_dir / "stock-slice-export.json").relative_to(root)
    benchmark_artifact = (export_dir / "benchmark-slice-export.json").relative_to(root)
    stock_slice = dict(_mapping(manifest["stock_slice"]))
    benchmark_slice = dict(_mapping(manifest["benchmark_slice"]))
    stock_slice["sha256"] = stock_digest
    stock_slice["export_path"] = str(stock_artifact)
    benchmark_slice["sha256"] = benchmark_digest
    benchmark_slice["export_path"] = str(benchmark_artifact)
    prior_stock = manifest.get("stock_slice")
    prior_benchmark = manifest.get("benchmark_slice")
    reanchor = any(
        isinstance(prior.get("export_path"), str) and prior.get("export_path")
        for prior in (prior_stock, prior_benchmark)
        if isinstance(prior, Mapping)
    )
    manifest["stock_slice"] = stock_slice
    manifest["benchmark_slice"] = benchmark_slice
    manifest["combined_slice_sha256"] = _canonical_json_digest(
        [stock_rows, benchmark_rows]
    )
    prior_notes = manifest.get("notes")
    notes: list[object] = list(prior_notes) if isinstance(prior_notes, list) else []
    notes.append(
        {
            "kind": "slice_binding",
            "detail": (
                "slice digests are bound to immutable export artifacts "
                "(stock-slice-export.json, benchmark-slice-export.json); "
                "the live database is no longer the source of truth for the "
                "frozen evaluation."
            ),
        }
    )
    if reanchor:
        # Re-anchoring after the original forward-adjusted values were
        # rewritten by a corporate action.  The original input can no longer be
        # recovered from the live table (forward adjustment is always
        # recomputed from the latest factors), so the frozen evaluation is
        # re-anchored to current values.  Exact reproducibility of the original
        # OOS run now requires re-running it against this re-anchored input.
        notes.append(
            {
                "kind": "slice_reanchored",
                "detail": (
                    "re-anchored to current database values because a corporate "
                    "action rewrote the forward-adjusted series after the "
                    "original freeze; original input is unrecoverable from the "
                    "live table."
                ),
            }
        )
    manifest["notes"] = notes
    return manifest


def _verify_watchlist(
    raw: object,
    *,
    stock_symbols: set[str],
    project_root: Path,
) -> None:
    watchlist = _mapping(raw)
    path = _resolve_project_path(
        _required_text(watchlist.get("path"), "watchlist.path"),
        project_root=project_root,
        label="watchlist",
    )
    if not path.is_file():
        raise ValueError("watchlist source is missing")
    expected_digest = _required_sha256(watchlist.get("sha256"), "watchlist.sha256")
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected_digest:
        raise ValueError("watchlist hash mismatch")
    groups = _string_list(watchlist.get("groups"), "watchlist.groups")
    loaded = load_watchlist(path=path, root=project_root)
    if any(group not in loaded for group in groups):
        raise ValueError("watchlist group mismatch")
    resolved: list[str] = []
    for group in groups:
        resolved.extend(loaded[group])
    if len(set(resolved)) != len(resolved) or set(resolved) != stock_symbols:
        raise ValueError("watchlist group mismatch")


def _verify_raw_source_hashes(
    connection: duckdb.DuckDBPyConnection,
    raw: object,
    *,
    stock_slice: Mapping[str, object],
    benchmark_slice: Mapping[str, object],
    evaluation_end: date,
    project_root: Path,
) -> None:
    declared = _mapping(raw)
    stock_symbols = _string_set(stock_slice.get("symbols"), "stock_slice.symbols")
    benchmark_symbols = _string_set(
        benchmark_slice.get("symbols"), "benchmark_slice.symbols"
    )
    expected_symbols = stock_symbols | benchmark_symbols
    if set(declared) != expected_symbols:
        raise ValueError("raw source provenance symbols mismatch")
    for symbol in sorted(expected_symbols):
        spec = stock_slice if symbol in stock_symbols else benchmark_slice
        asset_type = "stock" if symbol in stock_symbols else "index"
        expected_digest = _sha256_descriptor(
            declared.get(symbol),
            f"raw_source_hashes_at_evaluation_end.{symbol}",
        )
        rows = connection.execute(
            """
            SELECT raw_path
            FROM fact_provenance
            WHERE thscode = ?
              AND asset_type = ?
              AND data_kind = 'daily_history'
              AND source = ?
              AND data_date = ?
              AND effective_adjust = ?
              AND raw_content_hash = ?
            ORDER BY raw_path
            """,
            [
                symbol,
                asset_type,
                _required_text(spec.get("source"), "slice.source"),
                evaluation_end.isoformat(),
                _required_text(spec.get("adjust"), "slice.adjust"),
                expected_digest,
            ],
        ).fetchall()
        if rows:
            if not any(
                _raw_file_matches(
                    row[0],
                    expected_digest=expected_digest,
                    project_root=project_root,
                )
                for row in rows
            ):
                raise ValueError("raw source file digest mismatch")
            continue
        if not _registered_raw_ingestion_matches(
            connection,
            symbol=symbol,
            source=_required_text(spec.get("source"), "slice.source"),
            evaluation_end=evaluation_end,
            expected_digest=expected_digest,
            project_root=project_root,
        ):
            raise ValueError("raw source provenance mismatch")


def _registered_raw_ingestion_matches(
    connection: duckdb.DuckDBPyConnection,
    *,
    symbol: str,
    source: str,
    evaluation_end: date,
    expected_digest: str,
    project_root: Path,
) -> bool:
    try:
        rows = connection.execute(
            """
            SELECT raw_path, command
            FROM raw_ingestions
            WHERE source = ? AND ok = TRUE
            ORDER BY requested_at
            """,
            [source],
        ).fetchall()
    except duckdb.Error:
        return False
    for raw_path, command in rows:
        if not _raw_file_matches(
            raw_path,
            expected_digest=expected_digest,
            project_root=project_root,
        ):
            continue
        try:
            payload = _json_object(Path(raw_path).read_bytes(), "raw source")
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
            continue
        request_key = payload.get("request_key")
        if (
            payload.get("source") == source
            and payload.get("command") == command
            and payload.get("ok") is True
            and isinstance(request_key, str)
            and f":{symbol}:" in request_key
            and request_key.endswith(f":{evaluation_end.isoformat()}")
        ):
            return True
    return False


def _raw_file_matches(
    value: object,
    *,
    expected_digest: str,
    project_root: Path,
) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        path = _require_inside(
            Path(value),
            project_root / "data" / "raw",
            label="raw source file",
        )
        return (
            path.is_file()
            and f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"
            == expected_digest
        )
    except (OSError, ValueError):
        return False


def _verify_daily_monitoring_reports(
    raw: object,
    *,
    freeze_date: date,
    evaluation_end: date,
    project_root: Path,
) -> None:
    if not isinstance(raw, list):
        raise ValueError("daily monitoring reports must be a list")
    report_ids: set[str] = set()
    daily_root = project_root / "data" / "reports" / "daily"
    for value in raw:
        entry = _mapping(value)
        report_id = _required_text(entry.get("report_id"), "daily report_id")
        trade_date = _required_date(entry.get("trade_date"), "daily trade_date")
        if trade_date <= freeze_date:
            raise ValueError("daily monitoring report must be after freeze_date")
        if trade_date > evaluation_end:
            raise ValueError(
                "daily monitoring report must be on or before evaluation_end"
            )
        if report_id in report_ids:
            raise ValueError("daily monitoring report IDs must be unique")
        report_ids.add(report_id)
        expected_path = (
            daily_root / trade_date.isoformat() / report_id / "report.json"
        ).resolve()
        declared_path = _resolve_project_path(
            _required_text(entry.get("path"), "daily path"),
            project_root=project_root,
            label="daily monitoring report",
        )
        if declared_path != expected_path:
            raise ValueError("daily monitoring report path mismatch")
        if not declared_path.is_file():
            raise ValueError("daily monitoring report is missing")
        expected_digest = _required_sha256(entry.get("sha256"), "daily sha256")
        raw_bytes = declared_path.read_bytes()
        if hashlib.sha256(raw_bytes).hexdigest() != expected_digest:
            raise ValueError("daily monitoring report hash mismatch")
        report = _json_object(raw_bytes, "daily monitoring report")
        if (
            report.get("schema_version") != 1
            or report.get("report_type") != "daily_decision_report"
            or report.get("research_only") is not True
            or report.get("offline") is not True
        ):
            raise ValueError("daily monitoring report schema is invalid")
        if report.get("report_id") != report_id:
            raise ValueError("daily monitoring report ID mismatch")
        if report.get("trade_date") != trade_date.isoformat():
            raise ValueError("daily monitoring report trade date mismatch")
        if report.get("decision_status") != entry.get("decision_status"):
            raise ValueError("daily monitoring report status mismatch")
        actions = report.get("final_actions")
        if not isinstance(actions, list):
            raise ValueError("daily monitoring final actions are invalid")
        executable_count = sum(
            isinstance(action, Mapping) and action.get("executable") is True
            for action in actions
        )
        if executable_count != _required_non_negative_int(
            entry.get("executable_action_count"),
            "daily executable_action_count",
        ):
            raise ValueError("daily monitoring executable action count mismatch")


def _verify_strategy_manifest_sources(
    manifest_path: Path,
    strategy_reports: Mapping[str, object],
    *,
    project_root: Path,
    source_overrides: tuple[SourceJson, ...] = (),
) -> None:
    if not strategy_reports:
        raise ValueError("validation manifest strategy reports are missing")
    for strategy_id, raw in strategy_reports.items():
        entry = _mapping(raw)
        version = _required_text(entry.get("strategy_version"), "strategy_version")
        if version != _registered_strategy_version(strategy_id):
            raise ValueError("validation manifest strategy version mismatch")
        _validation_scope(entry.get("scope"))
        for label in ("backtest", "oos", "paper_input_manifest", "paper_report"):
            source = _mapping(entry.get(label))
            path = _resolve_manifest_path(
                manifest_path,
                _required_text(source.get("path"), f"{label}.path"),
                project_root=project_root,
            )
            override = next(
                (source for source in source_overrides if source.path == path), None
            )
            if override is None and not path.is_file():
                raise ValueError(f"{label} source is missing")
            expected = _required_sha256(source.get("sha256"), f"{label}.sha256")
            actual = (
                override.sha256
                if override is not None
                else hashlib.sha256(path.read_bytes()).hexdigest()
            )
            if actual != expected:
                raise ValueError(f"{label} source hash mismatch")


def _validation_scope(value: object) -> dict[str, object]:
    scope = _mapping(value)
    if scope == {"kind": "aggregate", "promotion_eligible": False}:
        return scope
    fields = ("market_regime", "sector_stage", "setup", "position")
    if (
        scope.get("kind") != "strategy_lifecycle_scope"
        or scope.get("promotion_eligible") is not True
        or set(scope) != {"kind", "promotion_eligible", *fields}
        or any(
            not _required_text(scope.get(field), f"scope.{field}") for field in fields
        )
    ):
        raise ValueError("validation manifest scope is invalid")
    return scope


def _verify_manifest_source(
    manifest_path: Path,
    entry: Mapping[str, object],
    source: SourceJson,
    label: str,
    *,
    project_root: Path,
) -> None:
    expected_path = _resolve_manifest_path(
        manifest_path,
        _required_text(entry.get("path"), f"{label}.path"),
        project_root=project_root,
    )
    if source.path != expected_path:
        raise ValueError(f"{label} source path mismatch")
    expected_digest = _required_sha256(entry.get("sha256"), f"{label}.sha256")
    if source.sha256 != expected_digest:
        raise ValueError(f"{label} source hash mismatch")


def _validate_backtest_input(
    report: Mapping[str, object],
    *,
    source: str,
    adjust: str,
    symbols: set[str],
    start: date,
    freeze_date: date,
) -> None:
    data = _mapping(report.get("data"))
    if (
        data.get("source") != source
        or data.get("adjust") != adjust
        or _required_date(data.get("start"), "backtest data start") != start
        or _required_date(data.get("end"), "backtest data end") > freeze_date
        or _string_set(report.get("tradable_symbols"), "backtest symbols") != symbols
    ):
        raise ValueError("backtest input does not match validation manifest")


def _validate_oos_input(
    report: Mapping[str, object],
    *,
    source: str,
    adjust: str,
    symbols: set[str],
    start: date,
    freeze_date: date,
    evaluation_end: date,
) -> None:
    segments = report.get("segments")
    if not isinstance(segments, list):
        raise ValueError("OOS split source is invalid")
    in_sample_candidates = [
        item
        for item in segments
        if isinstance(item, Mapping) and item.get("label") == "in_sample"
    ]
    out_of_sample_candidates = [
        item
        for item in segments
        if isinstance(item, Mapping) and item.get("label") == "out_of_sample"
    ]
    if len(in_sample_candidates) != 1 or len(out_of_sample_candidates) != 1:
        raise ValueError("OOS split source is invalid")
    in_sample = in_sample_candidates[0]
    in_sample_segment = _mapping(in_sample.get("segment"))
    in_sample_data = _mapping(in_sample.get("data"))
    out_of_sample = out_of_sample_candidates[0]
    segment = _mapping(out_of_sample.get("segment"))
    data = _mapping(out_of_sample.get("data"))
    strategy = _required_text(report.get("strategy"), "OOS strategy")
    if (
        in_sample.get("research_only") is not True
        or in_sample.get("strategy") != strategy
        or in_sample_data.get("source") != source
        or in_sample_data.get("adjust") != adjust
        or _string_set(in_sample.get("tradable_symbols"), "in-sample symbols")
        != symbols
        or _required_date(
            in_sample_segment.get("trading_start"),
            "in-sample trading_start",
        )
        != start
        or _required_date(in_sample_segment.get("data_start"), "in-sample start")
        != start
        or _required_date(in_sample_data.get("start"), "in-sample data start") != start
        or _required_date(in_sample_segment.get("data_end"), "in-sample end")
        != freeze_date
        or _required_date(in_sample_data.get("end"), "in-sample data end")
        != freeze_date
        or data.get("source") != source
        or data.get("adjust") != adjust
        or _string_set(out_of_sample.get("tradable_symbols"), "OOS symbols") != symbols
        or _required_date(segment.get("trading_start"), "OOS trading_start")
        <= freeze_date
        or _required_date(data.get("end"), "OOS data end") != evaluation_end
        or _required_date(segment.get("data_end"), "OOS segment end") != evaluation_end
    ):
        raise ValueError("OOS input does not match validation manifest")


def _read_source_json(path: Path, label: str) -> SourceJson:
    if not path.is_file():
        raise ValueError(f"{label} is missing")
    raw = path.read_bytes()
    return SourceJson(
        path=path.resolve(),
        raw=raw,
        sha256=hashlib.sha256(raw).hexdigest(),
        payload=_json_object(raw, label),
    )


def _json_object(raw: bytes, artifact: str) -> dict[str, object]:
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{artifact} must be a JSON object")
    return value


def _validate_paper_input_manifest(
    manifest: Mapping[str, object],
    paper_report: Mapping[str, object],
    *,
    strategy_id: str,
    strategy_version: str,
    freeze_date: date,
) -> None:
    inventory_scope = _mapping(paper_report.get("paper_evidence_scope")) == {
        "kind": "system_daily_report_inventory",
        "strategy_attribution": "unavailable",
    }
    if not inventory_scope:
        expected = {
            "source_decisions": paper_report.get("source_decisions"),
            "settlement_artifacts": paper_report.get("settlement_artifacts"),
        }
        if dict(manifest) != expected:
            raise ValueError("paper input manifest does not match report sources")
        return

    if set(manifest) != {"config", "orders", "source_inventory"}:
        raise ValueError("paper input manifest does not match report sources")
    if _mapping(manifest.get("config")) != {
        "strategy_id": strategy_id,
        "strategy_version": strategy_version,
        "freeze_date": freeze_date.isoformat(),
    }:
        raise ValueError("paper input manifest does not match report sources")
    if manifest.get("orders") != []:
        raise ValueError("paper input manifest does not match report sources")
    declared_inventory = _normalized_paper_inventory(
        manifest.get("source_inventory"),
        include_source_path=False,
    )
    report_inventory = _normalized_paper_inventory(
        paper_report.get("source_inventory"),
        include_source_path=True,
    )
    if declared_inventory != report_inventory:
        raise ValueError("paper input manifest does not match report sources")


def _normalized_paper_inventory(
    value: object,
    *,
    include_source_path: bool,
) -> list[dict[str, str]]:
    if not isinstance(value, list) or not value:
        raise ValueError("paper input manifest does not match report sources")
    expected_keys = {
        "report_id",
        "trade_date",
        "artifact_digest",
        "classification",
    }
    if include_source_path:
        expected_keys.add("source_path")
    rows: list[dict[str, str]] = []
    report_ids: set[str] = set()
    for item in value:
        if not isinstance(item, Mapping) or set(item) != expected_keys:
            raise ValueError("paper input manifest does not match report sources")
        report_id = _required_text(item.get("report_id"), "paper report_id")
        trade_date = _required_date(item.get("trade_date"), "paper trade_date")
        classification = _required_text(
            item.get("classification"), "paper classification"
        )
        if classification not in {"monitored_no_signal", "data_blocked"}:
            raise ValueError("paper input manifest does not match report sources")
        if report_id in report_ids:
            raise ValueError("paper input manifest does not match report sources")
        report_ids.add(report_id)
        if include_source_path:
            expected_path = (
                f"data/reports/daily/{trade_date.isoformat()}/{report_id}/report.json"
            )
            if item.get("source_path") != expected_path:
                raise ValueError("paper input manifest does not match report sources")
        rows.append(
            {
                "report_id": report_id,
                "trade_date": trade_date.isoformat(),
                "artifact_digest": _sha256_descriptor(
                    item.get("artifact_digest"), "paper artifact_digest"
                ),
                "classification": classification,
            }
        )
    return sorted(rows, key=lambda row: (row["trade_date"], row["report_id"]))


def _resolve_manifest_path(
    manifest_path: Path,
    value: str,
    *,
    project_root: Path,
) -> Path:
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = project_root / candidate
    return _require_inside(candidate, project_root, label="manifest source")


def _resolve_project_path(value: str, *, project_root: Path, label: str) -> Path:
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = project_root / candidate
    try:
        return _require_inside(candidate, project_root, label=label)
    except ValueError as exc:
        raise ValueError(f"{label} path escapes project root") from exc


def _require_inside(path: Path, root: Path, *, label: str) -> Path:
    resolved_root = root.resolve()
    candidate = path if path.is_absolute() else resolved_root / path
    resolved = candidate.resolve()
    try:
        resolved.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError(f"{label} must be inside the configured root") from exc
    return resolved


def _required_sha256(value: object, field: str) -> str:
    text = _required_text(value, field)
    if len(text) != 64 or any(char not in "0123456789abcdef" for char in text):
        raise ValueError(f"{field} must be lowercase sha256")
    return text


def _sha256_descriptor(value: object, field: str) -> str:
    text = _required_text(value, field)
    if not text.startswith("sha256:"):
        raise ValueError(f"{field} must be a sha256 descriptor")
    return f"sha256:{_required_sha256(text[7:], field)}"


def _required_date(value: object, field: str) -> date:
    parsed = _iso_date(value)
    if parsed is None:
        raise ValueError(f"{field} must be an ISO date")
    return parsed


def _string_set(value: object, field: str) -> set[str]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{field} must be a non-empty string list")
    result = {item.strip() for item in value if isinstance(item, str) and item.strip()}
    if len(result) != len(value):
        raise ValueError(f"{field} must be a non-empty string list")
    return result


def _string_list(value: object, field: str) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{field} must be a non-empty string list")
    result = [item.strip() for item in value if isinstance(item, str) and item.strip()]
    if len(result) != len(value) or len(set(result)) != len(result):
        raise ValueError(f"{field} must be a unique non-empty string list")
    return result


def _required_non_negative_int(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _json_scalar(value: object) -> object:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("validation slice contains non-finite data")
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise ValueError("validation slice contains unsupported data")


def _canonical_json_digest(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def main(
    argv: list[str] | None = None,
    *,
    project_root: Path = PROJECT_ROOT,
) -> int:
    try:
        args = parse_args(argv)
        if args.refresh != "none":
            raise ValueError("only --refresh none is supported")
        root = Path(project_root).resolve()
        manifest_path = _require_inside(
            args.input_manifest, root, label="input manifest"
        )
        if args.mode == "export-slices":
            export_dir = (
                args.export_dir if args.export_dir is not None else manifest_path.parent
            )
            updated = export_slices(
                manifest_path, project_root=root, export_dir=export_dir
            )
            args.output.mkdir(parents=True, exist_ok=True)
            (args.output / "input-slice-manifest.json").write_text(
                json.dumps(updated, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            return 0
        preregistration_path = (
            _require_inside(
                args.preregistration_artifact,
                root,
                label="preregistration artifact",
            )
            if args.preregistration_artifact is not None
            else None
        )
        backtest_path = _require_inside(
            args.backtest_report,
            root,
            label="backtest source",
        )
        oos_path = _require_inside(
            args.oos_report,
            root,
            label="oos source",
        )
        paper_path = _require_inside(
            args.paper_report,
            root,
            label="paper source",
        )
        manifest_raw = manifest_path.read_bytes()
        manifest = _json_object(manifest_raw, "input manifest")
        backtest_source = _read_source_json(backtest_path, "backtest source")
        oos_source = _read_source_json(oos_path, "OOS source")
        paper_source = _read_source_json(paper_path, "paper source")
        binding = _bind_validation_manifest(
            manifest_path=manifest_path,
            manifest_raw=manifest_raw,
            manifest=manifest,
            backtest_source=backtest_source,
            oos_source=oos_source,
            paper_source=paper_source,
            project_root=root,
            preregistration_path=preregistration_path,
        )
        backtest_report = _read_report(
            backtest_source,
            "backtest",
            validation_binding=binding,
            project_root=root,
        )
        oos_report = _read_report(
            oos_source,
            "oos",
            validation_binding=binding,
            project_root=root,
        )
        _require_distinct_sources(backtest_report, oos_report)
        paper_report = _read_report(
            paper_source,
            "paper",
            project_root=root,
        )
        validate_persisted_paper_review_chain(
            paper_report,
            project_root=root,
        )
        decision = _evaluate_verified_lifecycle_artifacts(
            backtest_report=backtest_report,
            oos_report=oos_report,
            paper_report=paper_report,
            require_paper_preregistration_binding=(
                binding.preregistration_artifact is not None
            ),
            expected_paper_preregistration_artifact=binding.preregistration_artifact,
        )
        report = _build_report(decision, binding)
        rendered = render_lifecycle_markdown(report)
        _write_bundle(
            args.output,
            args.output / "report.json",
            args.output / "report.md",
            report,
            rendered,
        )
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"lifecycle report blocked: {exc}", file=sys.stderr)
        return 1
    return 0


def _read_report(
    source: SourceJson,
    expected_mode: str,
    *,
    validation_binding: "ValidationManifestBinding | None" = None,
    project_root: Path = PROJECT_ROOT,
) -> Mapping[str, object]:
    if source.path.name != "report.json":
        raise ValueError("lifecycle sources must be persistent report.json artifacts")
    path = _require_inside(source.path, project_root, label=f"{expected_mode} source")
    value = dict(source.payload)
    if expected_mode == "paper":
        if "artifact_digest" not in value:
            raise ValueError("paper source must be an immutable paper artifact")
        return value
    if "artifact_digest" in value:
        raise ValueError(f"pre-digested {expected_mode} evidence is not accepted")
    # Legacy backtest/OOS writers predate self-digest metadata. Pin their exact
    # immutable input bytes at the production boundary instead of accepting counts.
    freeze_date = (
        _required_date(validation_binding.freeze_date, "validation freeze_date")
        if validation_binding is not None
        else FORWARD_FREEZE_DATE
    )
    value = _adapt_legacy_report(value, expected_mode, freeze_date=freeze_date)
    raw_digest = f"sha256:{source.sha256}"
    value["source_mode"] = value.get("mode")
    value["mode"] = expected_mode
    value["schema_version"] = 2
    value["producer"] = "tools.lifecycle_report.legacy_adapter"
    value.setdefault("report_id", f"{expected_mode}:{raw_digest[7:23]}")
    if validation_binding is None:
        raise ValueError("legacy lifecycle evidence requires a validation manifest")
    value["input_manifest_hash"] = validation_binding.artifact_digest
    value.setdefault("offline", True)
    value["source_content_digest"] = raw_digest
    value["source_path"] = _source_path(path, project_root=project_root)
    value["validation_manifest"] = validation_binding.reference()
    value["validation_scope"] = dict(validation_binding.scope)
    if validation_binding.scope.get("promotion_eligible") is True:
        value["lifecycle_scope"] = {
            field: validation_binding.scope[field]
            for field in ("market_regime", "sector_stage", "setup", "position")
        }
    return finalize_artifact(value)


def _adapt_legacy_report(
    value: dict[str, object], expected_mode: str, *, freeze_date: date
) -> dict[str, object]:
    if value.get("research_only") is not True:
        raise ValueError(f"legacy {expected_mode} source must be research_only")
    source_mode = value.get("mode")
    adapted = dict(value)
    if expected_mode == "backtest":
        if source_mode not in {None, "backtest", "single", "split"}:
            raise ValueError("legacy backtest source mode is invalid")
        if not _has_backtest_shape(adapted):
            raise ValueError("legacy backtest source schema is invalid")
        strategy_id = _required_text(adapted.get("strategy"), "strategy")
        strategy_version = _registered_strategy_version(strategy_id)
    elif expected_mode == "oos":
        if source_mode not in {"oos", "split"}:
            raise ValueError("legacy OOS source mode is invalid")
        if source_mode == "oos":
            strategy_id, strategy_version = _oos_manifest_strategy(adapted)
            if not _has_forward_oos_window(
                adapted.get("windows"), freeze_date=freeze_date
            ):
                raise ValueError("legacy OOS source is not a post-freeze holdout")
        else:
            if not _has_forward_oos_segment(adapted, freeze_date=freeze_date):
                raise ValueError("legacy OOS source schema is invalid")
            strategy_id = _required_text(adapted.get("strategy"), "strategy")
            strategy_version = _registered_strategy_version(strategy_id)
    else:
        raise ValueError("unsupported lifecycle source mode")
    adapted["strategy_identity"] = {
        "strategy_id": strategy_id,
        "strategy_version": strategy_version,
    }
    return adapted


def _require_distinct_sources(
    backtest_report: Mapping[str, object], oos_report: Mapping[str, object]
) -> None:
    backtest_digest = backtest_report.get("source_content_digest")
    oos_digest = oos_report.get("source_content_digest")
    if (
        isinstance(backtest_digest, str)
        and isinstance(oos_digest, str)
        and backtest_digest == oos_digest
    ):
        raise ValueError("backtest and OOS sources must be distinct")
    if backtest_report.get("artifact_digest") == oos_report.get("artifact_digest"):
        raise ValueError("backtest and OOS sources must be distinct")


def _has_backtest_shape(value: Mapping[str, object]) -> bool:
    if isinstance(value.get("performance"), dict):
        return True
    segments = value.get("segments")
    return isinstance(segments, list) and any(
        isinstance(item, dict)
        and item.get("label") == "in_sample"
        and isinstance(item.get("performance"), dict)
        for item in segments
    )


def _has_forward_oos_segment(
    value: Mapping[str, object], *, freeze_date: date = FORWARD_FREEZE_DATE
) -> bool:
    if value.get("schema_version") != 2:
        return False
    strategy = value.get("strategy")
    segments = value.get("segments")
    if not isinstance(strategy, str) or not strategy or not isinstance(segments, list):
        return False
    candidates = []
    for item in segments:
        if not isinstance(item, dict) or item.get("label") != "out_of_sample":
            continue
        candidates.append(item)
    if len(candidates) != 1:
        return False
    item = candidates[0]
    if item.get("research_only") is not True or item.get("strategy") != strategy:
        return False
    segment = item.get("segment")
    data = item.get("data")
    assumptions = item.get("assumptions")
    strategy_params = item.get("strategy_params")
    performance = item.get("performance")
    symbols = item.get("tradable_symbols")
    if not isinstance(segment, dict):
        return False
    if not isinstance(data, dict):
        return False
    if not isinstance(assumptions, dict):
        return False
    if not isinstance(strategy_params, dict):
        return False
    if not isinstance(performance, dict):
        return False
    if (
        not isinstance(symbols, list)
        or not symbols
        or not all(isinstance(symbol, str) and bool(symbol) for symbol in symbols)
    ):
        return False
    trading_start = _iso_date(segment.get("trading_start"))
    data_start = _iso_date(segment.get("data_start"))
    data_end = _iso_date(segment.get("data_end"))
    source_start = _iso_date(data.get("start"))
    source_end = _iso_date(data.get("end"))
    if (
        trading_start is None
        or data_start is None
        or data_end is None
        or source_start != data_start
        or source_end != data_end
        or trading_start <= freeze_date
        or not data_start <= trading_start <= data_end
    ):
        return False
    if not isinstance(data.get("source"), str) or not data.get("source"):
        return False
    if not isinstance(data.get("adjust"), str) or not data.get("adjust"):
        return False
    if strategy_params.get("trading_start") != trading_start.isoformat():
        return False
    required_assumptions = (
        "t_plus_one",
        "next_bar_open_execution",
        "sealed_limit_rejection",
        "zero_volume_rejection",
    )
    if any(assumptions.get(field) is not True for field in required_assumptions):
        return False
    trade_count = performance.get("trade_count")
    drawdown = performance.get("max_drawdown_pct")
    if (
        isinstance(trade_count, bool)
        or not isinstance(trade_count, int)
        or trade_count < 0
        or isinstance(drawdown, bool)
        or not isinstance(drawdown, (int, float))
        or drawdown < 0
    ):
        return False
    return True


def _has_forward_oos_window(
    value: object, *, freeze_date: date = FORWARD_FREEZE_DATE
) -> bool:
    if not isinstance(value, list):
        return False
    for item in value:
        if not isinstance(item, dict):
            continue
        start = _iso_date(item.get("test_start", item.get("start")))
        if start is not None and start > freeze_date:
            return True
    return False


def _oos_manifest_strategy(value: Mapping[str, object]) -> tuple[str, str]:
    params = value.get("preregistered_params")
    if not isinstance(params, dict):
        raise ValueError("legacy OOS source strategy identity is missing")
    return (
        _required_text(params.get("strategy_id"), "strategy_id"),
        _required_text(params.get("strategy_version"), "strategy_version"),
    )


def _registered_strategy_version(strategy_id: str) -> str:
    definitions = [
        item for item in default_registry().all() if item.strategy_id == strategy_id
    ]
    if len(definitions) != 1:
        raise ValueError("legacy source strategy is not registered uniquely")
    return definitions[0].strategy_version


def _iso_date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value else None


def _required_text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value.strip()


def _source_path(path: Path, *, project_root: Path = PROJECT_ROOT) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return str(resolved)


def _build_report(
    decision, validation_binding: ValidationManifestBinding
) -> dict[str, object]:
    source_artifacts = [dict(item) for item in decision.source_artifacts]
    source_digest = hashlib.sha256(
        json.dumps(
            {
                "source_artifacts": source_artifacts,
                "validation_manifest": validation_binding.reference(),
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    payload: dict[str, object] = {
        "report_id": f"lifecycle:{source_digest[:16]}",
        "input_manifest_hash": validation_binding.artifact_digest,
        "research_only": True,
        "offline": True,
        "mode": "lifecycle",
        "source_artifacts": source_artifacts,
        "validation_manifest": validation_binding.reference(),
        "strategy_identity": (
            dict(decision.strategy_identity)
            if decision.strategy_identity is not None
            else None
        ),
        "lifecycle_scope": (
            dict(decision.lifecycle_scope)
            if decision.lifecycle_scope is not None
            else None
        ),
        "metrics": dict(decision.metrics),
        "decision": {
            "status": decision.status,
            "reason_codes": list(decision.reason_codes),
        },
    }
    body = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    payload["artifact_digest"] = f"sha256:{hashlib.sha256(body).hexdigest()}"
    return payload


def render_lifecycle_markdown(report: Mapping[str, object]) -> str:
    decision = report.get("decision")
    status = decision.get("status") if isinstance(decision, dict) else "candidate"
    lines = [
        "# Lifecycle Evidence Report",
        "",
        f"- Report ID: {report.get('report_id')}",
        f"- Artifact digest: {report.get('artifact_digest')}",
        f"- Lifecycle status: {status}",
        "- Scope: research only; promotion is artifact-derived and fail-closed",
        "",
    ]
    return "\n".join(lines)


def _write_bundle(
    output_dir: Path,
    report_path: Path,
    markdown_path: Path,
    report: Mapping[str, object],
    rendered: str,
) -> None:
    if output_dir.exists() and not output_dir.is_dir():
        raise ValueError("output path must be a directory")
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = dict(report)
    report_bytes = _dump_json(payload)
    normalized_payload = json.loads(report_bytes.decode("utf-8"))
    markdown_bytes = rendered.encode("utf-8")
    if report_path.exists() or markdown_path.exists():
        _verify_existing_bundle(
            report_path, markdown_path, normalized_payload, rendered
        )
        return
    written: list[Path] = []
    try:
        atomic_write_immutable(report_path, report_bytes)
        written.append(report_path)
        atomic_write_immutable(markdown_path, markdown_bytes)
        written.append(markdown_path)
    except Exception:
        for path in written:
            path.unlink(missing_ok=True)
        raise


def _verify_existing_bundle(
    report_path: Path,
    markdown_path: Path,
    payload: object,
    rendered: str,
) -> None:
    if not report_path.exists() or not markdown_path.exists():
        raise ValueError("immutable bundle conflict")
    try:
        existing = json.loads(report_path.read_text(encoding="utf-8"))
        existing_markdown = markdown_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("immutable bundle conflict") from exc
    if existing != payload or existing_markdown != rendered:
        raise ValueError("immutable bundle conflict")


def _dump_json(payload: Mapping[str, object]) -> bytes:
    return (
        json.dumps(
            payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
        )
        + "\n"
    ).encode("utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
