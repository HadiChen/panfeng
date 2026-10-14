#!/usr/bin/env python3
"""Create immutable preregistration, freeze, and forward validation artifacts."""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import sys
from zoneinfo import ZoneInfo

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_watchlist
from panfeng.reports.artifacts import _bundle_lock, atomic_write_immutable
from panfeng.symbols import classify_watchlist_group, normalize_thscode
from panfeng.validation.artifacts import artifact_digest_matches
from panfeng.validation.preregistration import (
    PreregistrationBinding,
    allowed_market_regimes,
    forward_boundary,
    load_preregistration_binding,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SHANGHAI = ZoneInfo("Asia/Shanghai")
SLICE_START = date(2025, 1, 2)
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
_DIGEST_CONTRACT = {
    "algorithm": "sha256",
    "encoding": "canonical-json-array",
    "columns": list(_DIGEST_COLUMNS),
    "ordering": ["thscode", "trade_date"],
    "date_encoding": "ISO-8601",
}


@dataclass(frozen=True)
class SourceJson:
    path: Path
    raw: bytes
    sha256: str
    payload: dict[str, object]

    def descriptor(self, root: Path) -> dict[str, str]:
        return {"path": _project_path(self.path, root), "sha256": self.sha256}


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    preregister = subparsers.add_parser("preregister")
    preregister.add_argument("--strategy", required=True)
    preregister.add_argument("--strategy-version", required=True)
    preregister.add_argument("--market-regime", required=True)
    preregister.add_argument("--sector-stage", required=True)
    preregister.add_argument("--setup", required=True)
    preregister.add_argument("--position", required=True)
    preregister.add_argument("--registration-date", required=True)
    preregister.add_argument("--freeze-date", required=True)
    preregister.add_argument("--output", type=Path, required=True)

    freeze = subparsers.add_parser("freeze")
    freeze.add_argument("--db", type=Path, required=True)
    freeze.add_argument("--watchlist", type=Path, required=True)
    freeze.add_argument("--watchlist-groups", required=True)
    freeze.add_argument("--benchmark-symbol", required=True)
    freeze.add_argument("--preregistration-artifact", type=Path, required=True)
    freeze.add_argument("--backtest-report", type=Path, required=True)
    freeze.add_argument("--output", type=Path, required=True)

    validation = subparsers.add_parser("validation-manifest")
    validation.add_argument("--freeze-manifest", type=Path, required=True)
    validation.add_argument("--db", type=Path, required=True)
    validation.add_argument("--evaluation-end", required=True)
    validation.add_argument("--oos-report", type=Path, required=True)
    validation.add_argument("--paper-input-manifest", type=Path, required=True)
    validation.add_argument("--paper-report", type=Path, required=True)
    validation.add_argument("--daily-report", type=Path, action="append", default=[])
    validation.add_argument("--output", type=Path, required=True)
    return parser.parse_args(argv)


def main(
    argv: Sequence[str] | None = None,
    *,
    project_root: Path = PROJECT_ROOT,
    now: datetime | None = None,
) -> int:
    try:
        args = parse_args(argv)
        root = Path(project_root).resolve()
        if args.command == "preregister":
            _run_preregister(args, root=root)
        elif args.command == "freeze":
            _run_freeze(args, root=root, now=now)
        else:
            _run_validation_manifest(args, root=root)
    except (OSError, TypeError, ValueError, json.JSONDecodeError, duckdb.Error) as exc:
        print(f"scoped promotion blocked: {exc}", file=sys.stderr)
        return 1
    return 0


def _run_preregister(args: argparse.Namespace, *, root: Path) -> None:
    payload = {
        "schema_version": 1,
        "purpose": "task7_lifecycle_scope_preregistration",
        "research_only": True,
        "offline": True,
        "strategy_id": args.strategy,
        "strategy_version": args.strategy_version,
        "scope": {
            "kind": "strategy_lifecycle_scope",
            "promotion_eligible": True,
            "market_regime": args.market_regime,
            "sector_stage": args.sector_stage,
            "setup": args.setup,
            "position": args.position,
        },
        "registration_date": args.registration_date,
        "evidence_boundary": {
            "freeze_date": args.freeze_date,
            "forward_start_after": args.freeze_date,
        },
    }
    output = _inside_root(args.output, root, "preregistration output")
    raw = _json_bytes(payload)
    # Validate the exact bytes and canonical path before writing them.
    from panfeng.validation.preregistration import binding_from_payload

    binding_from_payload(
        payload,
        path=_project_path(output, root),
        sha256=hashlib.sha256(raw).hexdigest(),
    )
    _write_immutable(output, raw)


def _run_freeze(
    args: argparse.Namespace,
    *,
    root: Path,
    now: datetime | None,
) -> None:
    binding = load_preregistration_binding(
        args.preregistration_artifact,
        project_root=root,
    )
    current = now or datetime.now(SHANGHAI)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("current time must be timezone-aware")
    if current.astimezone(SHANGHAI) < datetime.combine(
        binding.freeze_date, time(15, 30), SHANGHAI
    ):
        raise ValueError("freeze is only allowed after 15:30 Asia/Shanghai")

    db_path = _existing_file(args.db, root, "database")
    watchlist_path = _existing_file(args.watchlist, root, "watchlist")
    groups = _csv(args.watchlist_groups, "watchlist groups")
    symbols = _watchlist_symbols(watchlist_path, groups=groups, root=root)
    benchmark = normalize_thscode(args.benchmark_symbol, "index")
    if benchmark.asset_type != "index":
        raise ValueError("benchmark symbol must be an index")
    backtest = _backtest_binding(
        args.backtest_report,
        binding=binding,
        symbols=symbols,
        root=root,
    )

    connection = duckdb.connect(str(db_path), read_only=True)
    try:
        stock_slice, stock_rows = _slice(
            connection,
            table="daily_bars",
            symbols=symbols,
            start=SLICE_START,
            end=binding.freeze_date,
            source="hithink",
            adjust="forward",
        )
        benchmark_slice, benchmark_rows = _slice(
            connection,
            table="index_daily_bars",
            symbols=[benchmark.thscode],
            start=SLICE_START,
            end=binding.freeze_date,
            source="hithink",
            adjust="none",
        )
        provenance = _provenance(
            connection,
            stock_symbols=symbols,
            benchmark_symbol=benchmark.thscode,
            data_date=binding.freeze_date,
            root=root,
        )
    finally:
        connection.close()

    payload = {
        "schema_version": 1,
        "purpose": "task7_scoped_promotion_freeze",
        "research_only": True,
        "offline": True,
        "preregistration_artifact": binding.reference(),
        "freeze_date": binding.freeze_date.isoformat(),
        "database_path": _project_path(db_path, root),
        "digest_contract": dict(_DIGEST_CONTRACT),
        "watchlist": {
            "path": _project_path(watchlist_path, root),
            "sha256": _file_sha256(watchlist_path),
            "groups": groups,
        },
        "stock_slice": stock_slice,
        "benchmark_slice": benchmark_slice,
        "combined_slice_sha256": _canonical_digest([stock_rows, benchmark_rows]),
        "raw_source_provenance_at_freeze": provenance,
        "backtest": backtest,
    }
    output = _inside_root(args.output, root, "freeze output")
    _write_immutable(output, _json_bytes(payload))


def _run_validation_manifest(args: argparse.Namespace, *, root: Path) -> None:
    freeze_path = _existing_file(args.freeze_manifest, root, "freeze manifest")
    freeze_raw = freeze_path.read_bytes()
    freeze = _json_object(freeze_raw, "freeze manifest")
    binding = _verify_freeze_manifest(freeze, root=root, db_arg=args.db)
    evaluation_end = _iso_date(args.evaluation_end, "evaluation_end")
    if evaluation_end <= forward_boundary(binding):
        raise ValueError(
            "evaluation_end must be after the preregistered forward boundary"
        )

    db_path = _existing_file(args.db, root, "database")
    stock_spec = _mapping(freeze.get("stock_slice"), "freeze stock_slice")
    benchmark_spec = _mapping(freeze.get("benchmark_slice"), "freeze benchmark_slice")
    stock_symbols = _strings(stock_spec.get("symbols"), "stock symbols")
    benchmark_symbols = _strings(benchmark_spec.get("symbols"), "benchmark symbols")
    connection = duckdb.connect(str(db_path), read_only=True)
    try:
        stock_slice, stock_rows = _slice(
            connection,
            table="daily_bars",
            symbols=stock_symbols,
            start=_iso_date(stock_spec.get("start"), "stock slice start"),
            end=evaluation_end,
            source="hithink",
            adjust="forward",
        )
        benchmark_slice, benchmark_rows = _slice(
            connection,
            table="index_daily_bars",
            symbols=benchmark_symbols,
            start=_iso_date(benchmark_spec.get("start"), "benchmark slice start"),
            end=evaluation_end,
            source="hithink",
            adjust="none",
        )
        provenance = _provenance(
            connection,
            stock_symbols=stock_symbols,
            benchmark_symbol=benchmark_symbols[0],
            data_date=evaluation_end,
            root=root,
        )
    finally:
        connection.close()

    oos = _source_json(args.oos_report, root=root, label="OOS report")
    _validate_oos_report(
        oos.payload,
        binding=binding,
        symbols=stock_symbols,
        evaluation_end=evaluation_end,
        root=root,
    )
    paper_input = _source_json(
        args.paper_input_manifest, root=root, label="paper input manifest"
    )
    paper = _source_json(args.paper_report, root=root, label="paper report")
    _validate_paper_sources(
        paper_input_source=paper_input,
        paper_input=paper_input.payload,
        paper=paper.payload,
        binding=binding,
    )
    daily_reports = [
        _daily_report_descriptor(
            path,
            root=root,
            boundary=forward_boundary(binding),
            evaluation_end=evaluation_end,
        )
        for path in args.daily_report
    ]
    if not daily_reports:
        raise ValueError("daily monitoring reports are required")
    freeze_backtest = _mapping(freeze.get("backtest"), "freeze backtest")
    lifecycle_scope = dict(binding.lifecycle_scope)
    payload = {
        "schema_version": 1,
        "purpose": "task7_forward_validation_input",
        "research_only": True,
        "offline": True,
        "preregistration_artifact": binding.reference(),
        "freeze_manifest": {
            "path": _project_path(freeze_path, root),
            "sha256": hashlib.sha256(freeze_raw).hexdigest(),
        },
        "freeze_date": binding.freeze_date.isoformat(),
        "evaluation_end": evaluation_end.isoformat(),
        "database_path": _project_path(db_path, root),
        "digest_contract": dict(_DIGEST_CONTRACT),
        "stock_slice": stock_slice,
        "benchmark_slice": benchmark_slice,
        "combined_slice_sha256": _canonical_digest([stock_rows, benchmark_rows]),
        "watchlist": dict(_mapping(freeze.get("watchlist"), "freeze watchlist")),
        "raw_source_hashes_at_evaluation_end": {
            symbol: item["raw_content_hash"] for symbol, item in provenance.items()
        },
        "raw_source_provenance_at_evaluation_end": provenance,
        "daily_monitoring_reports": daily_reports,
        "strategy_reports": {
            binding.strategy_id: {
                "strategy_version": binding.strategy_version,
                "scope": {
                    "kind": "strategy_lifecycle_scope",
                    "promotion_eligible": True,
                    **lifecycle_scope,
                },
                "preregistration_artifact": binding.reference(),
                "backtest": {
                    "path": freeze_backtest["path"],
                    "sha256": freeze_backtest["sha256"],
                },
                "oos": oos.descriptor(root),
                "paper_input_manifest": paper_input.descriptor(root),
                "paper_report": paper.descriptor(root),
            }
        },
    }
    output = _inside_root(args.output, root, "validation manifest output")
    _write_immutable(output, _json_bytes(payload))


def _verify_freeze_manifest(
    freeze: Mapping[str, object], *, root: Path, db_arg: Path
) -> PreregistrationBinding:
    required = {
        "schema_version",
        "purpose",
        "research_only",
        "offline",
        "preregistration_artifact",
        "freeze_date",
        "database_path",
        "digest_contract",
        "watchlist",
        "stock_slice",
        "benchmark_slice",
        "combined_slice_sha256",
        "raw_source_provenance_at_freeze",
        "backtest",
    }
    if set(freeze) != required or (
        freeze.get("schema_version") != 1
        or freeze.get("purpose") != "task7_scoped_promotion_freeze"
        or freeze.get("research_only") is not True
        or freeze.get("offline") is not True
        or freeze.get("digest_contract") != _DIGEST_CONTRACT
    ):
        raise ValueError("freeze manifest schema is invalid")
    reference = _mapping(
        freeze.get("preregistration_artifact"), "preregistration binding"
    )
    binding = load_preregistration_binding(
        _text(reference.get("path"), "preregistration path"),
        project_root=root,
        expected_sha256=_text(reference.get("sha256"), "preregistration sha256"),
    )
    if reference != binding.reference():
        raise ValueError("freeze preregistration binding mismatch")
    if freeze.get("freeze_date") != binding.freeze_date.isoformat():
        raise ValueError("freeze date does not match preregistration")
    db_path = _existing_file(db_arg, root, "database")
    if _project_path(db_path, root) != freeze.get("database_path"):
        raise ValueError("freeze database path mismatch")

    watchlist = _mapping(freeze.get("watchlist"), "freeze watchlist")
    watchlist_path = _existing_file(
        _text(watchlist.get("path"), "watchlist path"), root, "watchlist"
    )
    if _file_sha256(watchlist_path) != _text(
        watchlist.get("sha256"), "watchlist sha256"
    ):
        raise ValueError("freeze watchlist hash mismatch")
    groups = _strings(watchlist.get("groups"), "watchlist groups")
    symbols = _watchlist_symbols(watchlist_path, groups=groups, root=root)
    stock_spec = _mapping(freeze.get("stock_slice"), "freeze stock slice")
    benchmark_spec = _mapping(freeze.get("benchmark_slice"), "freeze benchmark slice")
    if _strings(stock_spec.get("symbols"), "freeze stock symbols") != symbols:
        raise ValueError("freeze watchlist symbols mismatch")
    benchmark_symbols = _strings(
        benchmark_spec.get("symbols"), "freeze benchmark symbols"
    )
    if len(benchmark_symbols) != 1:
        raise ValueError("freeze benchmark symbol is invalid")

    connection = duckdb.connect(str(db_path), read_only=True)
    try:
        actual_stock, stock_rows = _slice(
            connection,
            table="daily_bars",
            symbols=symbols,
            start=SLICE_START,
            end=binding.freeze_date,
            source="hithink",
            adjust="forward",
        )
        actual_benchmark, benchmark_rows = _slice(
            connection,
            table="index_daily_bars",
            symbols=benchmark_symbols,
            start=SLICE_START,
            end=binding.freeze_date,
            source="hithink",
            adjust="none",
        )
        _verify_recorded_provenance(
            connection,
            stock_symbols=symbols,
            benchmark_symbol=benchmark_symbols[0],
            data_date=binding.freeze_date,
            root=root,
            recorded=freeze.get("raw_source_provenance_at_freeze"),
        )
    finally:
        connection.close()
    if actual_stock != stock_spec or actual_benchmark != benchmark_spec:
        raise ValueError("freeze data slice drift")
    if freeze.get("combined_slice_sha256") != _canonical_digest(
        [stock_rows, benchmark_rows]
    ):
        raise ValueError("freeze combined slice digest mismatch")
    _verify_frozen_backtest(
        freeze.get("backtest"), binding=binding, symbols=symbols, root=root
    )
    return binding


def _backtest_binding(
    path: Path,
    *,
    binding: PreregistrationBinding,
    symbols: list[str],
    root: Path,
) -> dict[str, object]:
    source = _source_json(path, root=root, label="backtest report")
    _validate_backtest_report(
        source.payload, binding=binding, symbols=symbols, root=root
    )
    return {
        **source.descriptor(root),
        "strategy_id": binding.strategy_id,
        "strategy_version": binding.strategy_version,
        "allowed_market_regimes": list(allowed_market_regimes(binding)),
    }


def _verify_frozen_backtest(
    raw: object,
    *,
    binding: PreregistrationBinding,
    symbols: list[str],
    root: Path,
) -> None:
    entry = _mapping(raw, "freeze backtest")
    source = _source_json(
        Path(_text(entry.get("path"), "backtest path")), root=root, label="backtest"
    )
    if source.sha256 != _text(entry.get("sha256"), "backtest sha256"):
        raise ValueError("freeze backtest hash mismatch")
    _validate_backtest_report(
        source.payload, binding=binding, symbols=symbols, root=root
    )
    expected = {
        **source.descriptor(root),
        "strategy_id": binding.strategy_id,
        "strategy_version": binding.strategy_version,
        "allowed_market_regimes": list(allowed_market_regimes(binding)),
    }
    if entry != expected:
        raise ValueError("freeze backtest binding mismatch")


def _verify_strategy_code(payload: Mapping[str, object], *, root: Path) -> None:
    """校验报告携带的策略代码身份摘要（P2-6 代码身份）。

    证据必须能回答"这份报告是哪份代码跑出来的"：``strategy_code`` 缺失、模块
    路径逃逸、或摘要与当前字节不一致（代码漂移）都直接拒绝 —— 旧证据与新代码
    从此可区分。模块在证据根找不到时回退到本工具所在的仓库根（测试用隔离的
    project_root，但被验证的策略代码始终是真实仓库里的那份）。
    """

    code = _mapping(payload.get("strategy_code"), "strategy_code identity")
    module = _text(code.get("module"), "strategy_code module")
    digest = _text(code.get("sha256"), "strategy_code sha256")
    pure = PurePosixPath(module)
    if pure.is_absolute() or ".." in pure.parts or not module.startswith("panfeng/"):
        raise ValueError("strategy_code module must be a relative in-repo panfeng path")
    module_path = (root / module).resolve()
    if not module_path.is_file():
        module_path = (Path(__file__).resolve().parents[1] / module).resolve()
    repo_root = Path(__file__).resolve().parents[1]
    if not module_path.is_file() or repo_root not in module_path.parents:
        raise ValueError("strategy_code module not found")
    if hashlib.sha256(module_path.read_bytes()).hexdigest() != digest:
        raise ValueError(
            "strategy_code digest drift: current strategy code differs from the evidence"
        )


def _validate_backtest_report(
    report: Mapping[str, object],
    *,
    binding: PreregistrationBinding,
    symbols: list[str],
    root: Path,
) -> None:
    data = _mapping(report.get("data"), "backtest data")
    params = _mapping(report.get("strategy_params"), "backtest strategy_params")
    assumptions = _mapping(report.get("assumptions"), "backtest assumptions")
    allowed = list(allowed_market_regimes(binding))
    if (
        report.get("schema_version") != 2
        or report.get("research_only") is not True
        or report.get("strategy") != binding.strategy_id
        or report.get("strategy_version") != binding.strategy_version
        or params.get("allowed_market_regimes") != allowed
        or assumptions.get("allowed_market_regimes") != allowed
        or data.get("start") != SLICE_START.isoformat()
        or data.get("end") != binding.freeze_date.isoformat()
        or data.get("source") != "hithink"
        or data.get("adjust") != "forward"
        or sorted(_strings(report.get("tradable_symbols"), "backtest symbols"))
        != symbols
    ):
        raise ValueError("backtest does not match preregistered freeze scope")
    _verify_strategy_code(report, root=root)
    _verify_entry_regimes(report, allowed=set(allowed))


def _validate_oos_report(
    report: Mapping[str, object],
    *,
    binding: PreregistrationBinding,
    symbols: list[str],
    evaluation_end: date,
    root: Path,
) -> None:
    if (
        report.get("schema_version") != 2
        or report.get("research_only") is not True
        or report.get("strategy") != binding.strategy_id
        or report.get("strategy_version") != binding.strategy_version
        or report.get("mode") != "split"
    ):
        raise ValueError("OOS report does not match preregistered scope")
    segments = report.get("segments")
    if not isinstance(segments, list):
        raise ValueError("OOS report segments must be a list")
    indexed = {
        item.get("label"): item
        for item in segments
        if isinstance(item, Mapping) and isinstance(item.get("label"), str)
    }
    if set(indexed) != {"in_sample", "out_of_sample"} or len(segments) != 2:
        raise ValueError("OOS report must contain one in-sample and one OOS segment")
    in_sample = _mapping(indexed["in_sample"], "in-sample segment")
    out_of_sample = _mapping(indexed["out_of_sample"], "OOS segment")
    _validate_oos_segment_common(in_sample, binding=binding, symbols=symbols, root=root)
    _validate_oos_segment_common(
        out_of_sample, binding=binding, symbols=symbols, root=root
    )
    in_data = _mapping(in_sample.get("data"), "in-sample data")
    in_boundary = _mapping(in_sample.get("segment"), "in-sample boundary")
    out_data = _mapping(out_of_sample.get("data"), "OOS data")
    out_boundary = _mapping(out_of_sample.get("segment"), "OOS boundary")
    if (
        _iso_date(in_data.get("start"), "in-sample data start") != SLICE_START
        or _iso_date(in_data.get("end"), "in-sample data end") != binding.freeze_date
        or _iso_date(in_boundary.get("data_start"), "in-sample start") != SLICE_START
        or _iso_date(in_boundary.get("data_end"), "in-sample end")
        != binding.freeze_date
        or _iso_date(in_boundary.get("trading_start"), "in-sample trading start")
        != SLICE_START
        or _iso_date(out_data.get("end"), "OOS data end") != evaluation_end
        or _iso_date(out_boundary.get("data_end"), "OOS end") != evaluation_end
        or _iso_date(out_boundary.get("trading_start"), "OOS trading start")
        <= forward_boundary(binding)
    ):
        raise ValueError("OOS report date boundary does not match preregistration")
    _verify_entry_regimes(report, allowed=set(allowed_market_regimes(binding)))


def _validate_oos_segment_common(
    segment: Mapping[str, object],
    *,
    binding: PreregistrationBinding,
    symbols: list[str],
    root: Path,
) -> None:
    params = _mapping(segment.get("strategy_params"), "OOS strategy_params")
    assumptions = _mapping(segment.get("assumptions"), "OOS assumptions")
    data = _mapping(segment.get("data"), "OOS data")
    allowed = list(allowed_market_regimes(binding))
    if (
        segment.get("schema_version") != 2
        or segment.get("research_only") is not True
        or segment.get("strategy") != binding.strategy_id
        or segment.get("strategy_version") != binding.strategy_version
        or params.get("allowed_market_regimes") != allowed
        or assumptions.get("allowed_market_regimes") != allowed
        or sorted(_strings(segment.get("tradable_symbols"), "OOS symbols")) != symbols
        or data.get("source") != "hithink"
        or data.get("adjust") != "forward"
    ):
        raise ValueError("OOS segment does not match preregistered scope")
    _verify_strategy_code(segment, root=root)


def _verify_entry_regimes(report: Mapping[str, object], *, allowed: set[str]) -> None:
    segments = report.get("segments")
    if segments is None:
        containers: list[Mapping[str, object]] = [report]
    else:
        if not isinstance(segments, list):
            raise ValueError("report segments must be a list")
        containers = []
        for segment in segments:
            if not isinstance(segment, Mapping):
                raise ValueError("report segment must be an object")
            containers.append(segment)
    for container in containers:
        performance = _mapping(container.get("performance"), "report performance")
        total_trades = _non_negative_int(
            performance.get("trade_count"), "performance.trade_count"
        )
        by_regime = _mapping(container.get("by_regime"), "report by_regime")
        if set(by_regime) != {"trend", "range", "weak"}:
            raise ValueError("report by_regime keys are invalid")
        regime_counts = {
            regime: _non_negative_int(
                _mapping(metrics, f"by_regime.{regime}").get("trade_count"),
                f"by_regime.{regime}.trade_count",
            )
            for regime, metrics in by_regime.items()
        }
        if sum(regime_counts.values()) != total_trades:
            raise ValueError("report by_regime trade counts do not reconcile")
        if any(
            trade_count != 0
            for regime, trade_count in regime_counts.items()
            if regime not in allowed
        ):
            raise ValueError("persisted regime counts are outside preregistered scope")
        if "closed_trades" not in container:
            continue
        trades = container.get("closed_trades")
        if not isinstance(trades, list):
            raise ValueError("closed_trades must be a list")
        for trade in trades:
            if (
                not isinstance(trade, Mapping)
                or trade.get("entry_regime") not in allowed
            ):
                raise ValueError(
                    "closed trade entry_regime is outside preregistered scope"
                )


def _validate_paper_sources(
    *,
    paper_input_source: SourceJson,
    paper_input: Mapping[str, object],
    paper: Mapping[str, object],
    binding: PreregistrationBinding,
) -> None:
    identity = _mapping(paper.get("strategy_identity"), "paper strategy identity")
    raw_paper_scope = paper.get("paper_evidence_scope")
    inventory_scope = isinstance(raw_paper_scope, Mapping) and dict(
        raw_paper_scope
    ) == {
        "kind": "system_daily_report_inventory",
        "strategy_attribution": "unavailable",
    }
    common_valid = (
        paper.get("schema_version") == 2
        and paper.get("research_only") is True
        and paper.get("offline") is True
        and artifact_digest_matches(paper)
        and paper.get("input_manifest_hash") == f"sha256:{paper_input_source.sha256}"
    )
    if inventory_scope:
        config = _mapping(paper_input.get("config"), "paper input config")
        if (
            not common_valid
            or identity
            != {
                "strategy_id": binding.strategy_id,
                "strategy_version": binding.strategy_version,
            }
            or _mapping(paper.get("lifecycle_scope"), "paper lifecycle scope")
            != dict(binding.lifecycle_scope)
            or _mapping(
                paper.get("preregistration_artifact"),
                "paper preregistration artifact",
            )
            != binding.reference()
            or config
            != {
                "strategy_id": binding.strategy_id,
                "strategy_version": binding.strategy_version,
                "freeze_date": binding.freeze_date.isoformat(),
            }
            or paper_input.get("orders") != []
            or not isinstance(paper_input.get("source_inventory"), list)
            or paper.get("source_decisions") != []
            or paper.get("settlement_artifacts") != []
            or paper.get("promotion_paper_trade_count") != 0
        ):
            raise ValueError("paper artifacts do not match preregistered scope")
        return
    expected_input = {
        "source_decisions": paper.get("source_decisions"),
        "settlement_artifacts": paper.get("settlement_artifacts"),
    }
    if (
        not common_valid
        or identity
        != {
            "strategy_id": binding.strategy_id,
            "strategy_version": binding.strategy_version,
        }
        or paper.get("input_manifest_hash") != f"sha256:{paper_input_source.sha256}"
        or dict(paper_input) != expected_input
    ):
        raise ValueError("paper artifacts do not match preregistered scope")


def _daily_report_descriptor(
    path: Path,
    *,
    root: Path,
    boundary: date,
    evaluation_end: date,
) -> dict[str, object]:
    source = _source_json(path, root=root, label="daily report")
    source_path = source.path
    report = source.payload
    report_id = _text(report.get("report_id"), "daily report_id")
    trade_date = _iso_date(report.get("trade_date"), "daily trade_date")
    expected = (
        root
        / "data"
        / "reports"
        / "daily"
        / trade_date.isoformat()
        / report_id
        / "report.json"
    ).resolve()
    actions = report.get("final_actions")
    if (
        source_path != expected
        or trade_date <= boundary
        or trade_date > evaluation_end
        or report.get("schema_version") != 1
        or report.get("report_type") != "daily_decision_report"
        or report.get("research_only") is not True
        or report.get("offline") is not True
        or not isinstance(actions, list)
    ):
        raise ValueError("daily monitoring report is invalid")
    return {
        **source.descriptor(root),
        "report_id": report_id,
        "trade_date": trade_date.isoformat(),
        "decision_status": _text(report.get("decision_status"), "decision_status"),
        "executable_action_count": sum(
            isinstance(item, Mapping) and item.get("executable") is True
            for item in actions
        ),
    }


def _watchlist_symbols(path: Path, *, groups: list[str], root: Path) -> list[str]:
    watchlist = load_watchlist(path=path, root=root)
    missing = [group for group in groups if group not in watchlist]
    if missing:
        raise ValueError(f"watchlist groups are missing: {', '.join(missing)}")
    result: list[str] = []
    for group in groups:
        for raw in watchlist[group]:
            symbol = classify_watchlist_group(group, raw)
            if symbol.asset_type != "stock":
                raise ValueError("scoped promotion watchlist must contain only stocks")
            if symbol.thscode in result:
                raise ValueError("selected watchlist symbols must be unique")
            result.append(symbol.thscode)
    if not result:
        raise ValueError("selected watchlist is empty")
    return sorted(result)


def _slice(
    connection: duckdb.DuckDBPyConnection,
    *,
    table: str,
    symbols: list[str],
    start: date,
    end: date,
    source: str,
    adjust: str,
) -> tuple[dict[str, object], list[list[object]]]:
    if table not in {"daily_bars", "index_daily_bars"}:
        raise ValueError("unsupported slice table")
    placeholders = ", ".join("?" for _ in symbols)
    rows = connection.execute(
        f"""
        SELECT {", ".join(_DIGEST_COLUMNS)}
        FROM {table}
        WHERE thscode IN ({placeholders})
          AND trade_date BETWEEN ? AND ?
          AND source = ? AND adjust = ?
        ORDER BY thscode, trade_date
        """,
        [*symbols, start.isoformat(), end.isoformat(), source, adjust],
    ).fetchall()
    normalized = [[_json_scalar(value) for value in row] for row in rows]
    present_at_end = {str(row[0]) for row in normalized if row[1] == end.isoformat()}
    if present_at_end != set(symbols):
        raise ValueError("data slice is missing end-date symbols")
    return (
        {
            "table": table,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "source": source,
            "adjust": adjust,
            "row_count": len(normalized),
            "sha256": _canonical_digest(normalized),
            "symbols": sorted(symbols),
        },
        normalized,
    )


def _provenance(
    connection: duckdb.DuckDBPyConnection,
    *,
    stock_symbols: list[str],
    benchmark_symbol: str,
    data_date: date,
    root: Path,
    require_latest: bool = True,
) -> dict[str, dict[str, object]]:
    result: dict[str, dict[str, object]] = {}
    for symbol in sorted([*stock_symbols, benchmark_symbol]):
        is_benchmark = symbol == benchmark_symbol
        if require_latest:
            latest = connection.execute(
                """
                SELECT MAX(data_date)
                FROM fact_provenance
                WHERE thscode = ? AND asset_type = ?
                  AND data_kind = 'daily_history'
                """,
                [symbol, "index" if is_benchmark else "stock"],
            ).fetchone()
            if latest is None or _date_value(latest[0]) != data_date:
                raise ValueError(f"latest fact provenance date mismatch for {symbol}")
        rows = connection.execute(
            """
            SELECT data_date, checked_at, raw_path, raw_content_hash,
                   reason_codes_json, source, effective_adjust
            FROM fact_provenance
            WHERE thscode = ? AND asset_type = ? AND data_kind = 'daily_history'
              AND data_date = ?
            ORDER BY checked_at DESC
            """,
            [
                symbol,
                "index" if is_benchmark else "stock",
                data_date.isoformat(),
            ],
        ).fetchall()
        if not rows:
            raise ValueError(f"fact provenance is missing for {symbol}")
        stored_date, checked_at, raw_path, raw_hash, reason_codes, source, adjust = (
            rows[0]
        )
        if _date_value(stored_date) != data_date:  # pragma: no cover - SQL bound
            raise ValueError(f"fact provenance date mismatch for {symbol}")
        expected_adjust = "none" if is_benchmark else "forward"
        if source != "hithink" or adjust != expected_adjust:
            raise ValueError(f"fact provenance source contract mismatch for {symbol}")
        checked = _checked_at(checked_at, data_date=data_date, symbol=symbol)
        try:
            reasons = json.loads(reason_codes)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError(
                f"fact provenance reason codes are invalid for {symbol}"
            ) from exc
        if reasons != []:
            raise ValueError(f"fact provenance reason codes are not empty for {symbol}")
        raw_file = _existing_raw_file(raw_path, root=root)
        digest = _sha256_descriptor(raw_hash, "raw_content_hash")
        if f"sha256:{_file_sha256(raw_file)}" != digest:
            raise ValueError(f"raw source hash mismatch for {symbol}")
        result[symbol] = {
            "data_date": data_date.isoformat(),
            "checked_at": checked.isoformat(),
            "raw_path": _project_path(raw_file, root),
            "raw_content_hash": digest,
            "reason_codes": [],
        }
    return result


def _verify_recorded_provenance(
    connection: duckdb.DuckDBPyConnection,
    *,
    stock_symbols: list[str],
    benchmark_symbol: str,
    data_date: date,
    root: Path,
    recorded: object,
) -> None:
    expected_by_symbol = _mapping(recorded, "freeze raw provenance")
    symbols = sorted([*stock_symbols, benchmark_symbol])
    if set(expected_by_symbol) != set(symbols):
        raise ValueError("freeze raw provenance symbols mismatch")
    fields = {
        "data_date",
        "checked_at",
        "raw_path",
        "raw_content_hash",
        "reason_codes",
    }
    for symbol in symbols:
        expected = _mapping(
            expected_by_symbol.get(symbol), f"freeze raw provenance for {symbol}"
        )
        if set(expected) != fields or expected.get("reason_codes") != []:
            raise ValueError(f"freeze raw provenance schema is invalid for {symbol}")
        if (
            _iso_date(expected.get("data_date"), "freeze provenance data_date")
            != data_date
        ):
            raise ValueError(f"freeze raw provenance date mismatch for {symbol}")
        checked_text = _text(expected.get("checked_at"), "freeze provenance checked_at")
        try:
            checked = datetime.fromisoformat(checked_text)
        except ValueError as exc:
            raise ValueError(
                f"freeze raw provenance checked_at is invalid for {symbol}"
            ) from exc
        if checked.tzinfo is None or checked.utcoffset() is None:
            raise ValueError(
                f"freeze raw provenance checked_at is invalid for {symbol}"
            )
        local_checked = checked.astimezone(SHANGHAI)
        if local_checked.date() != data_date or local_checked.time().replace(
            tzinfo=None
        ) < time(15, 30):
            raise ValueError(
                f"freeze raw provenance checked_at is not post-close for {symbol}"
            )
        raw_file = _existing_raw_file(expected.get("raw_path"), root=root)
        raw_digest = _sha256_descriptor(
            expected.get("raw_content_hash"), "freeze provenance raw_content_hash"
        )
        if f"sha256:{_file_sha256(raw_file)}" != raw_digest:
            raise ValueError(f"freeze raw source hash mismatch for {symbol}")

        is_benchmark = symbol == benchmark_symbol
        rows = connection.execute(
            """
            SELECT data_date, checked_at, raw_path, raw_content_hash,
                   reason_codes_json, source, effective_adjust
            FROM fact_provenance
            WHERE thscode = ? AND asset_type = ? AND data_kind = 'daily_history'
              AND data_date = ?
            ORDER BY checked_at DESC
            """,
            [
                symbol,
                "index" if is_benchmark else "stock",
                data_date.isoformat(),
            ],
        ).fetchall()
        matched = False
        for row in rows:
            stored_date, row_checked, row_path, row_hash, reasons, source, adjust = row
            expected_adjust = "none" if is_benchmark else "forward"
            if (
                _date_value(stored_date) != data_date
                or source != "hithink"
                or adjust != expected_adjust
            ):
                continue
            try:
                parsed_reasons = json.loads(reasons)
                row_file = _existing_raw_file(row_path, root=root)
                descriptor = {
                    "data_date": data_date.isoformat(),
                    "checked_at": _checked_at(
                        row_checked, data_date=data_date, symbol=symbol
                    ).isoformat(),
                    "raw_path": _project_path(row_file, root),
                    "raw_content_hash": _sha256_descriptor(
                        row_hash, "raw_content_hash"
                    ),
                    "reason_codes": parsed_reasons,
                }
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if descriptor == expected:
                matched = True
                break
        if not matched:
            raise ValueError(f"freeze raw provenance record is missing for {symbol}")


def _checked_at(value: object, *, data_date: date, symbol: str) -> datetime:
    if not isinstance(value, datetime):
        raise ValueError(f"fact provenance checked_at is missing for {symbol}")
    aware = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
    local = aware.astimezone(SHANGHAI)
    if local.date() != data_date or local.time().replace(tzinfo=None) < time(15, 30):
        raise ValueError(f"fact provenance checked_at is not post-close for {symbol}")
    return local


def _existing_raw_file(value: object, *, root: Path) -> Path:
    if not isinstance(value, str) or not value:
        raise ValueError("raw source path is missing")
    path = _inside_root(Path(value), root, "raw source")
    try:
        path.relative_to((root / "data" / "raw").resolve())
    except ValueError as exc:
        raise ValueError("raw source path escapes data/raw") from exc
    if not path.is_file():
        raise ValueError("raw source file is missing")
    return path


def _source_json(path: Path, *, root: Path, label: str) -> SourceJson:
    source_path = _existing_file(path, root, label)
    raw = source_path.read_bytes()
    return SourceJson(
        path=source_path,
        raw=raw,
        sha256=hashlib.sha256(raw).hexdigest(),
        payload=_json_object(raw, label),
    )


def _existing_file(path: str | Path, root: Path, label: str) -> Path:
    resolved = _inside_root(path, root, label)
    if not resolved.is_file():
        raise ValueError(f"{label} is missing")
    return resolved


def _inside_root(path: str | Path, root: Path, label: str) -> Path:
    resolved_root = root.resolve()
    candidate = Path(path)
    if any(part == ".." for part in candidate.parts):
        raise ValueError(f"{label} path escapes project root")
    resolved = (
        candidate.resolve()
        if candidate.is_absolute()
        else (resolved_root / candidate).resolve()
    )
    try:
        resolved.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError(f"{label} path escapes project root") from exc
    return resolved


def _project_path(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as exc:
        raise ValueError("artifact path escapes project root") from exc


def _write_immutable(path: Path, raw: bytes) -> None:
    with _bundle_lock(path.parent / f".{path.name}.lock"):
        if path.exists():
            if path.read_bytes() != raw:
                raise ValueError("immutable artifact conflict")
            return
        atomic_write_immutable(path, raw)


def _json_bytes(value: Mapping[str, object]) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
        + "\n"
    ).encode("utf-8")


def _json_object(raw: bytes, label: str) -> dict[str, object]:
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def _mapping(value: object, field: str) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be an object")
    return {str(key): item for key, item in value.items()}


def _strings(value: object, field: str) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{field} must be a non-empty list")
    result = [_text(item, field) for item in value]
    if len(set(result)) != len(result):
        raise ValueError(f"{field} must contain unique values")
    return result


def _csv(value: object, field: str) -> list[str]:
    text = _text(value, field)
    result = [item.strip() for item in text.split(",") if item.strip()]
    if not result or len(set(result)) != len(result):
        raise ValueError(f"{field} must contain unique comma-separated values")
    return result


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _iso_date(value: object, field: str) -> date:
    text = _text(value, field)
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO date") from exc
    if parsed.isoformat() != text:
        raise ValueError(f"{field} must be an ISO date")
    return parsed


def _date_value(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return _iso_date(value, "stored data date")


def _non_negative_int(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _sha256_descriptor(value: object, field: str) -> str:
    text = _text(value, field)
    digest = text[7:] if text.startswith("sha256:") else ""
    if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
        raise ValueError(f"{field} must be a sha256 descriptor")
    return text


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json_scalar(value: object) -> object:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("data slice contains non-finite data")
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise ValueError("data slice contains unsupported data")


def _canonical_digest(value: object) -> str:
    raw = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


if __name__ == "__main__":
    raise SystemExit(main())
