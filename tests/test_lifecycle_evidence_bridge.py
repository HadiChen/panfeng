from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
import subprocess
from typing import Mapping, cast

import duckdb
import pytest

from panfeng.reports.decision_bundle import build_decision_bundle
from panfeng.risk.action_plan import build_action_plan
from panfeng.validation.lifecycle import (
    LifecyclePolicy,
    _evaluate_verified_lifecycle_artifacts,
    evaluate_lifecycle_artifacts,
)
from panfeng.validation.paper_evidence import (
    build_empty_paper_report_from_manifest,
    build_paper_report_from_decision_reports,
    paper_report_source_chain_valid,
)
from panfeng.validation.preregistration import load_preregistration_binding


DAILY_REPORT_ID = "2026-09-04-close-20260904T070000000000Z"
REVIEW_ID = f"{DAILY_REPORT_ID}-review-2026-09-08-h2-20260908T073000000000Z"


def _dump(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _with_digest(payload: dict[str, object]) -> dict[str, object]:
    body = json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    return {**payload, "artifact_digest": f"sha256:{hashlib.sha256(body).hexdigest()}"}


def _daily_inventory_report(
    *,
    report_id: str = "2026-09-04-intraday-test",
    trade_date: str = "2026-09-04",
    decision_status: str = "ready",
    executable: bool = False,
) -> dict[str, object]:
    return {
        "schema_version": 1,
        "report_type": "daily_decision_report",
        "report_id": report_id,
        "trade_date": trade_date,
        "research_only": True,
        "offline": True,
        "decision_status": decision_status,
        "final_actions": [
            {
                "code": "600000.SH",
                "action_type": "open" if executable else "no_action",
                "classification": (
                    "today_actionable" if executable else "no_eligible_action"
                ),
                "executable": executable,
            }
        ],
    }


def _decision_report(
    *,
    report_id: str,
    strategy_id: str = "ma5_pullback_right_side",
    strategy_version: str = "1.0.0",
    market_regime: str = "trend",
    sector_stage: str = "right_side_confirmed",
    setup: str = "trend_pullback",
    position: str = "flat",
    signal_at: str = "2026-09-04T09:35:00+08:00",
    executable: bool = True,
    decision_status: str = "ready",
    data_status: str = "ready",
    include_action: bool = True,
    include_evidence: bool = True,
) -> dict[str, object]:
    evidence_refs = ("evidence:entry",) if include_evidence else ()
    action_plan = (
        (
            build_action_plan(
                action_plan_id="action:600000.SH:1",
                candidate_id="candidate:600000.SH:1",
                action="open" if executable else "no_action",
                classification="starter_only" if executable else "watch_only",
                decision_status=decision_status,
                structure_stage="trend_reclaim",
                setup_type="ma_pullback_confirm",
                risk_overlay="none" if executable else "unknown",
                evidence_status="available" if executable else "unknown",
                entry_band=(10.0, 10.5) if executable else None,
                no_chase=False,
                pressure=11.0 if executable else None,
                invalidation=9.5 if executable else None,
                position_precondition="flat",
                evidence_refs=evidence_refs,
                blocking_reasons=() if executable else ("not_executable",),
                generated_at=datetime.fromisoformat(signal_at),
                as_of=datetime.fromisoformat(signal_at),
                source="hithink",
                data_date=signal_at[:10],
                confidence=0.8 if executable else 0.0,
            ),
        )
        if include_action
        else ()
    )
    payload: dict[str, object] = {
        "data_integrity": {"status": data_status, "reason_codes": ()},
        "market_state": {"trade_date": "2026-09-04", "status": "trend"},
        "sector_state": {"trade_date": "2026-09-04", "status": "trend"},
        "strategy_candidates": (
            {
                "object_type": "strategy_candidate",
                "candidate_id": "candidate:600000.SH:1",
                "strategy_id": strategy_id,
                "strategy_version": strategy_version,
                "market_regime": market_regime,
                "sector_stage": sector_stage,
                "setup": setup,
                "position": position,
                "version": 2,
            },
        ),
        "position_actions": action_plan,
        "execution_plan": {
            "action_type": "open" if executable else "no_action",
            "entry_band": [10.0, 10.5],
            "trigger_price": 10.0,
            "size": 100,
            "executable": executable,
            "reason_codes": [],
        },
        "t1_plan": {"high_open": "hold"},
        "review_hooks": (
            {
                "hook_id": "paper:forward",
                "signal_at": signal_at,
                "forward_window": {
                    "start": signal_at[:10],
                    "end": "2026-09-08",
                    "status": "pending",
                },
            },
        ),
        "canonical_objects": (
            (
                {
                    "object_type": "action_plan",
                    "object_id": "action:600000.SH:1",
                    "symbol": "600000.SH",
                    "version": 2,
                },
            )
            if include_action
            else ()
        ),
        "source_dates": {"signal": signal_at[:10]},
        "evidence_refs": (
            ("#/strategy_candidates/0", f"report:{DAILY_REPORT_ID}", "evidence:entry")
            if include_evidence
            else evidence_refs
        ),
        "transition_history": (),
        "account_constraints": {},
    }
    return build_decision_bundle(
        report_id=report_id,
        input_manifest_hash="sha256:" + "1" * 64,
        status=decision_status,
        payload=payload,
    ).to_dict()


def _settlement_report(
    decision: dict[str, object],
    *,
    outcome: str = "profitable",
    review_result: str | None = None,
    settled_at: str = "2026-09-08T15:30:00+08:00",
    market_data_date: str = "2026-09-08",
    review_artifact_digest: str = "sha256:" + "8" * 64,
    review_reason_codes: tuple[str, ...] = ("review_touched_entry",),
) -> dict[str, object]:
    decision_payload = cast(Mapping[str, object], decision["payload"])
    strategy_candidates = cast(
        tuple[Mapping[str, object], ...], decision_payload["strategy_candidates"]
    )
    strategy_candidate = strategy_candidates[0]
    source = build_decision_bundle(
        report_id=str(decision["report_id"]),
        input_manifest_hash=str(decision["input_manifest_hash"]),
        status=str(decision["status"]),
        payload=decision_payload,
        strategy_identity=(
            cast(Mapping[str, object], decision["strategy_identity"])
            if isinstance(decision.get("strategy_identity"), Mapping)
            else None
        ),
        lifecycle_scope=(
            cast(Mapping[str, object], decision["lifecycle_scope"])
            if isinstance(decision.get("lifecycle_scope"), Mapping)
            else None
        ),
        preregistration_artifact=(
            cast(Mapping[str, object], decision["preregistration_artifact"])
            if isinstance(decision.get("preregistration_artifact"), Mapping)
            else None
        ),
    )
    source_decision = {
        "report_id": source.report_id,
        "decision_bundle_digest": f"sha256:{source.digest()}",
        "input_manifest_hash": source.input_manifest_hash,
        "strategy_identity": decision.get("strategy_identity")
        or {
            "strategy_id": "ma5_pullback_right_side",
            "strategy_version": "1.0.0",
        },
        "lifecycle_scope": decision.get("lifecycle_scope")
        or {
            "market_regime": strategy_candidate["market_regime"],
            "sector_stage": strategy_candidate["sector_stage"],
            "setup": strategy_candidate["setup"],
            "position": strategy_candidate["position"],
        },
    }
    preregistration_artifact = decision.get("preregistration_artifact")
    if isinstance(preregistration_artifact, Mapping):
        source_decision["preregistration_artifact"] = dict(preregistration_artifact)
    action_plan_identity = {
        "object_id": "action:600000.SH:1",
        "symbol": "600000.SH",
        "version": 2,
    }
    review_artifact = {
        "path": (
            f"data/reports/daily/2026-09-04/{DAILY_REPORT_ID}/reviews/{REVIEW_ID}.json"
        ),
        "artifact_digest": review_artifact_digest,
        "review_id": REVIEW_ID,
    }
    input_body = json.dumps(
        {
            "source_decision": source_decision,
            "action_plan_identity": action_plan_identity,
            "review_artifact": review_artifact,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    input_manifest_hash = f"sha256:{hashlib.sha256(input_body).hexdigest()}"
    payload: dict[str, object] = {
        "schema_version": 2,
        "producer": "tools.paper_settlement",
        "mode": "paper_settlement",
        "report_id": f"paper-settlement:{input_manifest_hash[7:23]}",
        "input_manifest_hash": input_manifest_hash,
        "research_only": True,
        "offline": True,
        "strategy_identity": decision.get("strategy_identity")
        or {
            "strategy_id": "ma5_pullback_right_side",
            "strategy_version": "1.0.0",
        },
        "lifecycle_scope": decision.get("lifecycle_scope")
        or {
            "market_regime": strategy_candidate["market_regime"],
            "sector_stage": strategy_candidate["sector_stage"],
            "setup": strategy_candidate["setup"],
            "position": strategy_candidate["position"],
        },
        "settled_at": settled_at,
        "review_artifact": review_artifact,
        "market_data_evidence": {
            "report_id": REVIEW_ID,
            "data_date": market_data_date,
            "input_manifest_hash": review_artifact_digest,
            "artifact_digest": review_artifact_digest,
        },
        "settlements": [
            {
                "source_decision": source_decision,
                "action_plan_identity": action_plan_identity,
                "signal_at": "2026-09-04T09:35:00+08:00",
                "forward_window": {
                    "start": "2026-09-04",
                    "end": "2026-09-08",
                    "status": "settled",
                    "outcome": outcome,
                },
                "review_result": review_result
                or (
                    "confirmed"
                    if outcome == "profitable"
                    else "false_positive"
                    if outcome == "false_positive"
                    else "ambiguous"
                    if outcome == "ambiguous"
                    else "confirmed"
                ),
                "review_reason_codes": list(review_reason_codes),
                "review_evidence_refs": ["bar:600000.SH:2026-09-08"],
            }
        ],
    }
    if isinstance(preregistration_artifact, Mapping):
        payload["preregistration_artifact"] = dict(preregistration_artifact)
    return _with_digest(payload)


def _review_report(
    *,
    result: str = "confirmed",
    complete: bool = True,
    review_reason_codes: tuple[str, ...] = ("review_touched_entry",),
) -> dict[str, object]:
    return {
        "schema_version": 1,
        "report_type": "signal_review",
        "research_only": True,
        "review_id": REVIEW_ID,
        "report_id": DAILY_REPORT_ID,
        "signal_trade_date": "2026-09-04",
        "review_date": "2026-09-08",
        "evaluation_horizon_trading_days": 2,
        "generated_at": "2026-09-08T15:30:00+08:00",
        "window_start": "2026-09-07",
        "window_end": "2026-09-08",
        "source_status": {
            "report": {"status": "available"},
            "probe": {"status": "available"},
        },
        "reviewed_signals": [
            {
                "code": "600000.SH",
                "was_final_action": True,
                "review_result": result,
                "evaluation_window": {
                    "target_end_date": "2026-09-08",
                    "observed_through_date": "2026-09-08" if complete else None,
                    "complete": complete,
                },
                "review_reason_codes": list(review_reason_codes),
                "evidence_refs": ["bar:600000.SH:2026-09-08"],
            }
        ],
    }


def _write_persisted_review(
    project_root: Path,
    review: dict[str, object],
) -> Path:
    report_id = str(review["report_id"])
    trade_date = str(review["signal_trade_date"])
    review_id = str(review["review_id"])
    run_dir = project_root / "data" / "reports" / "daily" / trade_date / report_id
    _dump(
        run_dir / "report.json",
        _daily_inventory_report(
            report_id=report_id,
            trade_date=trade_date,
            executable=True,
        ),
    )
    review_path = run_dir / "reviews" / f"{review_id}.json"
    _dump(review_path, review)
    review_path.with_suffix(".md").write_text("# Review\n", encoding="utf-8")
    return review_path


def _lifecycle_artifact(
    *,
    mode: str,
    report_id: str,
    trades: int,
    max_drawdown: float = -0.05,
    profitable_samples: int = 0,
    false_positive_rate: float = 0.0,
    strategy_id: str = "ma5_pullback_right_side",
    strategy_version: str = "1.0.0",
    market_regime: str = "trend",
    sector_stage: str = "right_side_confirmed",
    setup: str = "trend_pullback",
    position: str = "flat",
) -> dict[str, object]:
    payload: dict[str, object] = {
        "mode": mode,
        "report_id": report_id,
        "input_manifest_hash": "sha256:" + "2" * 64,
        "research_only": True,
        "offline": True,
        "strategy_identity": {
            "strategy_id": strategy_id,
            "strategy_version": strategy_version,
        },
        "lifecycle_scope": {
            "market_regime": market_regime,
            "sector_stage": sector_stage,
            "setup": setup,
            "position": position,
        },
        "data_integrity": {"status": "ready"},
        "evaluation": {
            "trades": trades,
            "max_drawdown": max_drawdown,
            "profitable_samples": profitable_samples,
            "false_positive_rate": false_positive_rate,
        },
    }
    return _with_digest(payload)


def _legacy_split_report(
    *,
    report_tag: str,
    top_level_trade_count: int | None = None,
    out_of_sample_trade_count: int = 0,
) -> dict[str, object]:
    report: dict[str, object] = {
        "schema_version": 2,
        "mode": "split",
        "research_only": True,
        "report_tag": report_tag,
        "strategy": "ma5_pullback_right_side",
        "strategy_version": "1.0.0",
        "tradable_symbols": ["600000.SH"],
        "data": {
            "source": "hithink",
            "adjust": "forward",
            "start": "2025-01-02",
            "end": "2026-09-02",
        },
        "segments": [
            {
                "label": "in_sample",
                "research_only": True,
                "strategy": "ma5_pullback_right_side",
                "strategy_version": "1.0.0",
                "segment": {
                    "trading_start": "2025-01-02",
                    "data_start": "2025-01-02",
                    "data_end": "2026-09-02",
                },
                "data": {
                    "source": "hithink",
                    "adjust": "forward",
                    "start": "2025-01-02",
                    "end": "2026-09-02",
                },
                "tradable_symbols": ["600000.SH"],
                "performance": {"trade_count": 4, "max_drawdown_pct": 5.0},
            },
            {
                "label": "out_of_sample",
                "research_only": True,
                "strategy": "ma5_pullback_right_side",
                "strategy_version": "1.0.0",
                "segment": {
                    "trading_start": "2026-09-03",
                    "data_start": "2026-06-10",
                    "data_end": "2026-09-04",
                },
                "data": {
                    "source": "hithink",
                    "adjust": "forward",
                    "start": "2026-06-10",
                    "end": "2026-09-04",
                },
                "tradable_symbols": ["600000.SH"],
                "assumptions": {
                    "t_plus_one": True,
                    "next_bar_open_execution": True,
                    "sealed_limit_rejection": True,
                    "zero_volume_rejection": True,
                },
                "strategy_params": {"trading_start": "2026-09-03"},
                "performance": {
                    "trade_count": out_of_sample_trade_count,
                    "max_drawdown_pct": 0.0,
                },
            },
        ],
    }
    if top_level_trade_count is not None:
        report["evaluation"] = {
            "trades": top_level_trade_count,
            "max_drawdown": 0.0,
        }
        report["performance"] = {
            "trade_count": top_level_trade_count + 111,
            "max_drawdown_pct": 0.0,
        }
    return report


def _legacy_backtest_report(*, trades: int = 100) -> dict[str, object]:
    return {
        "schema_version": 2,
        "mode": "single",
        "research_only": True,
        "strategy": "ma5_pullback_right_side",
        "strategy_version": "1.0.0",
        "tradable_symbols": ["600000.SH"],
        "data": {
            "source": "hithink",
            "adjust": "forward",
            "start": "2025-01-02",
            "end": "2026-09-02",
        },
        "performance": {"trade_count": trades, "max_drawdown_pct": 5.0},
    }


def _write_validation_manifest(
    *,
    tmp_path: Path,
    backtest_path: Path,
    oos_path: Path,
    paper_path: Path,
    scope: Mapping[str, object] | None = None,
    preregistration: Mapping[str, object] | None = None,
) -> Path:
    paper = json.loads(paper_path.read_text(encoding="utf-8"))
    paper_manifest = json.dumps(
        {
            "source_decisions": paper.get("source_decisions", []),
            "settlement_artifacts": paper.get("settlement_artifacts", []),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    paper_manifest_digest = hashlib.sha256(paper_manifest).hexdigest()
    assert paper["input_manifest_hash"] == f"sha256:{paper_manifest_digest}"
    paper_manifest_path = tmp_path / "paper-manifest.json"
    paper_manifest_path.write_bytes(paper_manifest)

    db_path = tmp_path / "data" / "panfeng.duckdb"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    stock_rows = [
        [
            "600000.SH",
            "2025-01-02",
            10.0,
            10.5,
            9.8,
            10.2,
            1000,
            "hithink",
            "forward",
        ],
        [
            "600000.SH",
            "2026-09-04",
            11.0,
            11.4,
            10.8,
            11.2,
            1200,
            "hithink",
            "forward",
        ],
    ]
    benchmark_rows = [
        [
            "000001.SH",
            "2025-01-02",
            3000.0,
            3010.0,
            2990.0,
            3005.0,
            100000,
            "hithink",
            "none",
        ],
        [
            "000001.SH",
            "2026-09-04",
            3200.0,
            3210.0,
            3190.0,
            3205.0,
            110000,
            "hithink",
            "none",
        ],
    ]
    raw_dir = tmp_path / "data" / "raw" / "hithink"
    stock_raw_path = raw_dir / "stock.json"
    benchmark_raw_path = raw_dir / "benchmark.json"
    _dump(
        stock_raw_path,
        {
            "source": "hithink",
            "command": "market.history",
            "request_key": "history:600000.SH:2025-01-02:2026-09-04",
            "ok": True,
        },
    )
    _dump(
        benchmark_raw_path,
        {
            "source": "hithink",
            "command": "index.history",
            "request_key": "history:000001.SH:2025-01-02:2026-09-04",
            "ok": True,
        },
    )
    stock_raw_digest = (
        f"sha256:{hashlib.sha256(stock_raw_path.read_bytes()).hexdigest()}"
    )
    benchmark_raw_digest = (
        f"sha256:{hashlib.sha256(benchmark_raw_path.read_bytes()).hexdigest()}"
    )
    connection = duckdb.connect(str(db_path))
    try:
        connection.execute(
            """
            CREATE TABLE daily_bars (
              thscode VARCHAR, trade_date DATE, open DOUBLE, high DOUBLE,
              low DOUBLE, close DOUBLE, volume BIGINT, source VARCHAR, adjust VARCHAR
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE index_daily_bars (
              thscode VARCHAR, trade_date DATE, open DOUBLE, high DOUBLE,
              low DOUBLE, close DOUBLE, volume BIGINT, source VARCHAR, adjust VARCHAR
            )
            """
        )
        connection.executemany(
            "INSERT INTO daily_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            stock_rows,
        )
        connection.executemany(
            "INSERT INTO index_daily_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            benchmark_rows,
        )
        connection.execute(
            """
            CREATE TABLE fact_provenance (
              thscode VARCHAR, asset_type VARCHAR, data_kind VARCHAR,
              source VARCHAR, data_date DATE, effective_adjust VARCHAR,
              raw_path VARCHAR, raw_content_hash VARCHAR
            )
            """
        )
        connection.executemany(
            "INSERT INTO fact_provenance VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    "600000.SH",
                    "stock",
                    "daily_history",
                    "hithink",
                    "2026-09-04",
                    "forward",
                    str(stock_raw_path),
                    stock_raw_digest,
                ),
                (
                    "000001.SH",
                    "index",
                    "daily_history",
                    "hithink",
                    "2026-09-04",
                    "none",
                    str(benchmark_raw_path),
                    benchmark_raw_digest,
                ),
            ],
        )
    finally:
        connection.close()

    watchlist_path = tmp_path / "configs" / "watchlist.yaml"
    watchlist_path.parent.mkdir(parents=True, exist_ok=True)
    watchlist_path.write_text("validation_group:\n  - 600000.SH\n", encoding="utf-8")
    stock_slice_digest = _canonical_rows_digest(stock_rows)
    benchmark_slice_digest = _canonical_rows_digest(benchmark_rows)
    combined_slice_digest = _canonical_rows_digest([stock_rows, benchmark_rows])

    effective_scope = dict(scope or {"kind": "aggregate", "promotion_eligible": False})
    daily_reports: list[dict[str, object]] = []
    if effective_scope.get("promotion_eligible") is True:
        report_id = "2026-09-04-close-20260904T080000000000Z"
        daily_path = (
            tmp_path
            / "data"
            / "reports"
            / "daily"
            / "2026-09-04"
            / report_id
            / "report.json"
        )
        _dump(
            daily_path,
            _daily_inventory_report(
                report_id=report_id,
                trade_date="2026-09-04",
            ),
        )
        daily_reports.append(
            {
                "path": str(daily_path.relative_to(tmp_path)),
                "sha256": hashlib.sha256(daily_path.read_bytes()).hexdigest(),
                "report_id": report_id,
                "trade_date": "2026-09-04",
                "decision_status": "ready",
                "executable_action_count": 0,
            }
        )
    manifest_path = tmp_path / "input-slice-manifest.json"
    manifest: dict[str, object] = {
        "schema_version": 1,
        "purpose": "task7_forward_validation_input",
        "research_only": True,
        "offline": True,
        "freeze_date": "2026-09-02",
        "evaluation_end": "2026-09-04",
        "database_path": "data/panfeng.duckdb",
        "digest_contract": {
            "algorithm": "sha256",
            "encoding": "canonical-json-array",
            "columns": [
                "thscode",
                "trade_date",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "source",
                "adjust",
            ],
            "ordering": ["thscode", "trade_date"],
            "date_encoding": "ISO-8601",
        },
        "stock_slice": {
            "table": "daily_bars",
            "start": "2025-01-02",
            "source": "hithink",
            "adjust": "forward",
            "end": "2026-09-04",
            "row_count": len(stock_rows),
            "sha256": stock_slice_digest,
            "symbols": ["600000.SH"],
        },
        "benchmark_slice": {
            "table": "index_daily_bars",
            "start": "2025-01-02",
            "end": "2026-09-04",
            "source": "hithink",
            "adjust": "none",
            "row_count": len(benchmark_rows),
            "sha256": benchmark_slice_digest,
            "symbols": ["000001.SH"],
        },
        "combined_slice_sha256": combined_slice_digest,
        "watchlist": {
            "path": "configs/watchlist.yaml",
            "sha256": hashlib.sha256(watchlist_path.read_bytes()).hexdigest(),
            "groups": ["validation_group"],
        },
        "raw_source_hashes_at_evaluation_end": {
            "000001.SH": benchmark_raw_digest,
            "600000.SH": stock_raw_digest,
        },
        "daily_monitoring_reports": daily_reports,
        "strategy_reports": {
            "ma5_pullback_right_side": {
                "strategy_version": "1.0.0",
                "scope": effective_scope,
                **(
                    {"preregistration_artifact": dict(preregistration)}
                    if preregistration is not None
                    else {}
                ),
                "backtest": {
                    "path": str(backtest_path),
                    "sha256": hashlib.sha256(backtest_path.read_bytes()).hexdigest(),
                },
                "oos": {
                    "path": str(oos_path),
                    "sha256": hashlib.sha256(oos_path.read_bytes()).hexdigest(),
                },
                "paper_input_manifest": {
                    "path": str(paper_manifest_path),
                    "sha256": paper_manifest_digest,
                },
                "paper_report": {
                    "path": str(paper_path),
                    "sha256": hashlib.sha256(paper_path.read_bytes()).hexdigest(),
                },
            }
        },
    }
    if preregistration is not None:
        manifest["preregistration_artifact"] = dict(preregistration)
    _dump(manifest_path, manifest)
    return manifest_path


def _canonical_rows_digest(rows: object) -> str:
    encoded = json.dumps(
        rows,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _set_nested(
    payload: dict[str, object], path: tuple[str, ...], value: object
) -> None:
    target = payload
    for key in path[:-1]:
        child = target[key]
        assert isinstance(child, dict)
        target = child
    target[path[-1]] = value


def _lifecycle_cli_sources(tmp_path: Path) -> dict[str, Path]:
    backtest_path = tmp_path / "backtest" / "report.json"
    oos_path = tmp_path / "oos" / "report.json"
    paper_path = tmp_path / "paper" / "report.json"
    _dump(backtest_path, _legacy_backtest_report(trades=7))
    _dump(
        oos_path,
        _legacy_split_report(report_tag="oos", out_of_sample_trade_count=3),
    )
    _dump(
        paper_path,
        build_paper_report_from_decision_reports(
            (_decision_report(report_id="decision-manifest-validation"),)
        ),
    )
    manifest_path = _write_validation_manifest(
        tmp_path=tmp_path,
        backtest_path=backtest_path,
        oos_path=oos_path,
        paper_path=paper_path,
    )
    return {
        "backtest": backtest_path,
        "oos": oos_path,
        "paper": paper_path,
        "manifest": manifest_path,
    }


def _promotable_lifecycle_cli_sources(
    tmp_path: Path,
    *,
    settlement_outcome: str = "profitable",
    review_result: str = "confirmed",
    review_reason_codes: tuple[str, ...] = ("review_touched_entry",),
) -> dict[str, Path]:
    preregistration_path = tmp_path / "docs" / "preregistration.json"
    _dump(
        preregistration_path,
        {
            "schema_version": 1,
            "purpose": "task7_lifecycle_scope_preregistration",
            "research_only": True,
            "offline": True,
            "strategy_id": "ma5_pullback_right_side",
            "strategy_version": "1.0.0",
            "scope": {
                "kind": "strategy_lifecycle_scope",
                "promotion_eligible": True,
                "market_regime": "trend_or_range",
                "sector_stage": "not_applicable",
                "setup": "ma5_pullback_right_side",
                "position": "starter_only",
            },
            "registration_date": "2026-09-02",
            "evidence_boundary": {
                "freeze_date": "2026-09-02",
                "forward_start_after": "2026-09-02",
            },
        },
    )
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "config", "user.email", "tests@example.com"],
        cwd=tmp_path,
        check=True,
    )
    subprocess.run(["git", "config", "user.name", "Tests"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "add", preregistration_path.relative_to(tmp_path)],
        cwd=tmp_path,
        check=True,
    )
    commit_time = "2026-09-02T15:00:00+08:00"
    subprocess.run(
        ["git", "commit", "-qm", "anchor preregistration"],
        cwd=tmp_path,
        env={
            **os.environ,
            "GIT_AUTHOR_DATE": commit_time,
            "GIT_COMMITTER_DATE": commit_time,
        },
        check=True,
    )
    preregistration = load_preregistration_binding(
        preregistration_path, project_root=tmp_path
    ).reference()
    backtest_path = tmp_path / "backtest" / "report.json"
    oos_path = tmp_path / "oos" / "report.json"
    paper_path = tmp_path / "paper" / "report.json"
    review_path = _write_persisted_review(
        tmp_path,
        _review_report(
            result=review_result,
            review_reason_codes=review_reason_codes,
        ),
    )
    review_digest = f"sha256:{hashlib.sha256(review_path.read_bytes()).hexdigest()}"
    decisions = tuple(
        build_decision_bundle(
            report_id=f"decision-promotable-{index}",
            input_manifest_hash="sha256:" + "1" * 64,
            status="ready",
            payload=cast(
                dict[str, object],
                _decision_report(
                    report_id=f"decision-promotable-{index}",
                    market_regime="trend_or_range",
                    sector_stage="not_applicable",
                    setup="ma5_pullback_right_side",
                    position="starter_only",
                )["payload"],
            ),
            strategy_identity={
                "strategy_id": preregistration["strategy_id"],
                "strategy_version": preregistration["strategy_version"],
            },
            lifecycle_scope=cast(
                Mapping[str, object], preregistration["lifecycle_scope"]
            ),
            preregistration_artifact=preregistration,
        ).to_dict()
        for index in range(10)
    )
    settlements = tuple(
        _settlement_report(
            decision,
            outcome=settlement_outcome,
            review_result=review_result,
            review_artifact_digest=review_digest,
            review_reason_codes=review_reason_codes,
        )
        for decision in decisions
    )
    _dump(backtest_path, _legacy_backtest_report(trades=100))
    _dump(
        oos_path,
        _legacy_split_report(report_tag="oos", out_of_sample_trade_count=30),
    )
    _dump(
        paper_path,
        build_paper_report_from_decision_reports(
            decisions,
            settlement_reports=settlements,
        ),
    )
    manifest_path = _write_validation_manifest(
        tmp_path=tmp_path,
        backtest_path=backtest_path,
        oos_path=oos_path,
        paper_path=paper_path,
        scope={
            "kind": "strategy_lifecycle_scope",
            "promotion_eligible": True,
            "market_regime": "trend_or_range",
            "sector_stage": "not_applicable",
            "setup": "ma5_pullback_right_side",
            "position": "starter_only",
        },
        preregistration=preregistration,
    )
    return {
        "backtest": backtest_path,
        "oos": oos_path,
        "paper": paper_path,
        "manifest": manifest_path,
        "review": review_path,
        "preregistration": preregistration_path,
    }


def _preregistration_cli_args(paths: Mapping[str, Path]) -> list[str]:
    path = paths.get("preregistration")
    return ["--preregistration-artifact", str(path)] if path is not None else []


def test_paper_report_only_counts_linked_settled_executable_decisions(tmp_path, capsys):
    module = __import__("tools.paper_report", fromlist=["main"])
    source_path = tmp_path / "decision" / "report.json"
    decision = _decision_report(report_id="decision-1")
    settlement_path = tmp_path / "settlement" / "report.json"
    review_path = _write_persisted_review(tmp_path, _review_report())
    review_digest = f"sha256:{hashlib.sha256(review_path.read_bytes()).hexdigest()}"
    _dump(source_path, decision)
    _dump(
        settlement_path,
        _settlement_report(decision, review_artifact_digest=review_digest),
    )
    output = tmp_path / "paper"

    exit_code = module.main(
        [
            "--decision-report",
            str(source_path),
            "--settlement-report",
            str(settlement_path),
            "--output",
            str(output),
            "--refresh",
            "none",
        ],
        project_root=tmp_path,
    )

    assert exit_code == 0
    assert capsys.readouterr().err == ""
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    observation = report["observations"][0]
    assert observation["classification"] == "paper_trade"
    assert observation["settlement_status"] == "settled"
    assert observation["promotion_eligible"] is True
    assert observation["source_decision"]["report_id"] == "decision-1"
    assert observation["source_decision"]["decision_bundle_digest"].startswith(
        "sha256:"
    )
    assert observation["canonical_action"]["action_type"] == "open"
    assert observation["action_plan_identity"]["object_id"] == "action:600000.SH:1"
    assert observation["evidence_refs"] == [
        "#/strategy_candidates/0",
        f"report:{DAILY_REPORT_ID}",
        "evidence:entry",
    ]
    assert observation["source_gate_status"] == "ready"
    assert observation["data_integrity_status"] == "ready"
    assert observation["signal_at"] == "2026-09-04T09:35:00+08:00"
    assert observation["forward_window"]["end"] == "2026-09-08"
    assert observation["live_order_calls"] == 0
    assert report["promotion_paper_trade_count"] == 1

    assert (
        module.main(
            [
                "--decision-report",
                str(source_path),
                "--settlement-report",
                str(settlement_path),
                "--output",
                str(output),
                "--refresh",
                "none",
            ],
            project_root=tmp_path,
        )
        == 0
    )
    assert capsys.readouterr().err == ""


def test_paper_report_rejects_settlement_without_persisted_review_binding():
    decision = _decision_report(report_id="decision-review-binding-missing")
    settlement = _settlement_report(decision)
    body = {
        key: value
        for key, value in settlement.items()
        if key not in {"artifact_digest", "review_artifact"}
    }
    records = cast(list[dict[str, object]], body["settlements"])
    body["settlements"] = [
        {
            key: value
            for key, value in records[0].items()
            if key
            not in {"review_result", "review_reason_codes", "review_evidence_refs"}
        }
    ]

    with pytest.raises(ValueError, match="review artifact"):
        build_paper_report_from_decision_reports(
            (decision,),
            settlement_reports=(_with_digest(body),),
        )


def test_bound_paper_chain_preserves_registered_scope_and_rejects_tampered_binding():
    root = Path(__file__).resolve().parents[1]
    binding = load_preregistration_binding(
        "docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json",
        project_root=root,
    )
    decision = _decision_report(
        report_id="decision-bound-chain",
        market_regime="range",
        sector_stage="rotation",
        setup="ma5_pullback_right_side",
        position="starter_only",
        signal_at="2026-09-09T09:35:00+08:00",
    )
    decision_payload = cast(dict[str, object], decision["payload"])
    bound = build_decision_bundle(
        report_id=str(decision["report_id"]),
        input_manifest_hash=str(decision["input_manifest_hash"]),
        status=str(decision["status"]),
        payload=decision_payload,
        strategy_identity={
            "strategy_id": binding.strategy_id,
            "strategy_version": binding.strategy_version,
        },
        lifecycle_scope=dict(binding.lifecycle_scope),
        preregistration_artifact=binding.reference(),
    ).to_dict()

    paper = build_paper_report_from_decision_reports((bound,))
    paper_sources = cast(list[dict[str, object]], paper["source_decisions"])
    observations = cast(list[dict[str, object]], paper["observations"])
    source_artifacts = cast(list[dict[str, object]], paper["source_decision_artifacts"])

    assert paper["preregistration_artifact"] == binding.reference()
    assert paper_sources[0]["preregistration_artifact"] == binding.reference()
    assert observations[0]["preregistration_artifact"] == binding.reference()
    assert observations[0]["lifecycle_scope"] == dict(binding.lifecycle_scope)
    assert (
        cast(
            tuple[Mapping[str, object], ...],
            source_artifacts[0]["strategy_candidates"],
        )[0]["market_regime"]
        == "range"
    )

    tampered = dict(bound)
    tampered["preregistration_artifact"] = {
        **binding.reference(),
        "strategy_id": "different_strategy",
    }
    with pytest.raises(ValueError, match="preregistration binding mismatch"):
        build_paper_report_from_decision_reports((tampered,))


def test_paper_and_settlement_clis_revalidate_every_bound_decision_binding(
    tmp_path, capsys
):
    paths = _promotable_lifecycle_cli_sources(tmp_path)
    binding = load_preregistration_binding(
        paths["preregistration"], project_root=tmp_path
    )
    source = _decision_report(
        report_id="decision-cli-bound",
        market_regime="range",
        sector_stage="rotation",
        setup="ma5_pullback_right_side",
        position="starter_only",
    )
    decision = build_decision_bundle(
        report_id=str(source["report_id"]),
        input_manifest_hash=str(source["input_manifest_hash"]),
        status=str(source["status"]),
        payload=cast(dict[str, object], source["payload"]),
        strategy_identity={
            "strategy_id": binding.strategy_id,
            "strategy_version": binding.strategy_version,
        },
        lifecycle_scope=dict(binding.lifecycle_scope),
        preregistration_artifact=binding.reference(),
    ).to_dict()
    decision_path = tmp_path / "decision-cli-bound" / "report.json"
    _dump(decision_path, decision)

    paper_module = __import__("tools.paper_report", fromlist=["main"])
    paper_output = tmp_path / "paper-cli-bound"
    assert (
        paper_module.main(
            [
                "--decision-report",
                str(decision_path),
                "--output",
                str(paper_output),
                "--refresh",
                "none",
            ],
            project_root=tmp_path,
        )
        == 1
    )
    assert "requires --preregistration-artifact" in capsys.readouterr().err

    settlement_module = __import__("tools.paper_settlement", fromlist=["main"])
    settlement_output = tmp_path / "settlement-cli-bound"
    assert (
        settlement_module.main(
            [
                "--decision-report",
                str(decision_path),
                "--review-report",
                str(paths["review"]),
                "--output",
                str(settlement_output),
                "--refresh",
                "none",
            ],
            project_root=tmp_path,
        )
        == 1
    )
    assert "requires --preregistration-artifact" in capsys.readouterr().err

    assert (
        paper_module.main(
            [
                "--decision-report",
                str(decision_path),
                "--preregistration-artifact",
                str(paths["preregistration"]),
                "--output",
                str(paper_output),
                "--refresh",
                "none",
            ],
            project_root=tmp_path,
        )
        == 0
    )
    assert capsys.readouterr().err == ""

    tampered = json.loads(decision_path.read_text(encoding="utf-8"))
    tampered["preregistration_artifact"]["sha256"] = "0" * 64
    _dump(decision_path, tampered)
    assert (
        paper_module.main(
            [
                "--decision-report",
                str(decision_path),
                "--preregistration-artifact",
                str(paths["preregistration"]),
                "--output",
                str(tmp_path / "paper-cli-tampered"),
                "--refresh",
                "none",
            ],
            project_root=tmp_path,
        )
        == 1
    )
    assert "preregistration artifact hash mismatch" in capsys.readouterr().err

    _dump(decision_path, decision)
    preregistration = paths["preregistration"]
    preregistration.write_text(
        preregistration.read_text(encoding="utf-8") + "\n",
        encoding="utf-8",
    )
    assert (
        settlement_module.main(
            [
                "--decision-report",
                str(decision_path),
                "--review-report",
                str(paths["review"]),
                "--preregistration-artifact",
                str(preregistration),
                "--output",
                str(tmp_path / "settlement-cli-tampered"),
                "--refresh",
                "none",
            ],
            project_root=tmp_path,
        )
        == 1
    )
    assert "preregistration artifact hash mismatch" in capsys.readouterr().err


def test_scoped_lifecycle_rejects_paper_with_different_preregistration_reference(
    tmp_path,
):
    paths = _promotable_lifecycle_cli_sources(tmp_path)
    binding = load_preregistration_binding(
        paths["preregistration"], project_root=tmp_path
    ).reference()
    result = _evaluate_verified_lifecycle_artifacts(
        backtest_report=json.loads(paths["backtest"].read_text(encoding="utf-8")),
        oos_report=json.loads(paths["oos"].read_text(encoding="utf-8")),
        paper_report=json.loads(paths["paper"].read_text(encoding="utf-8")),
        require_paper_preregistration_binding=True,
        expected_paper_preregistration_artifact={
            **binding,
            "path": "docs/alternate-preregistration.json",
        },
    )

    assert result.status == "candidate"
    assert result.metrics["paper_trades"] == 0
    assert "paper_provenance_invalid" in result.reason_codes


@pytest.mark.parametrize(
    ("field", "value", "expected_error"),
    [
        (
            "input_manifest_hash",
            "sha256:" + "6" * 64,
            "settlement input manifest hash mismatch",
        ),
        ("report_id", "paper-settlement:forged", "settlement report ID mismatch"),
    ],
)
def test_paper_report_rejects_self_signed_settlement_identity_fields(
    field, value, expected_error
):
    decision = _decision_report(report_id=f"decision-forged-{field}")
    settlement = _settlement_report(decision)
    settlement[field] = value
    settlement = _with_digest(
        {key: item for key, item in settlement.items() if key != "artifact_digest"}
    )

    with pytest.raises(ValueError, match=expected_error):
        build_paper_report_from_decision_reports(
            (decision,), settlement_reports=(settlement,)
        )


def test_paper_report_rejects_duplicate_settlement_report_ids():
    decision = _decision_report(report_id="decision-duplicate-settlement-id")
    settlement = _settlement_report(decision)

    with pytest.raises(ValueError, match="duplicate settlement report ID"):
        build_paper_report_from_decision_reports(
            (decision,), settlement_reports=(settlement, settlement)
        )


def test_paper_report_cli_revalidates_review_file_bytes(tmp_path, capsys):
    module = __import__("tools.paper_report", fromlist=["main"])
    decision = _decision_report(report_id="decision-review-file-tampered")
    decision_path = tmp_path / "decision" / "report.json"
    settlement_path = tmp_path / "settlement" / "report.json"
    review_path = _write_persisted_review(tmp_path, _review_report())
    review_digest = f"sha256:{hashlib.sha256(review_path.read_bytes()).hexdigest()}"
    _dump(decision_path, decision)
    _dump(
        settlement_path,
        _settlement_report(decision, review_artifact_digest=review_digest),
    )
    review = json.loads(review_path.read_text(encoding="utf-8"))
    review["generated_at"] = "2026-09-08T15:31:00+08:00"
    _dump(review_path, review)

    exit_code = module.main(
        [
            "--decision-report",
            str(decision_path),
            "--settlement-report",
            str(settlement_path),
            "--output",
            str(tmp_path / "paper"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert "review artifact digest mismatch" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("review_reason_codes", "expected_error"),
    [
        ((), "review fill evidence is missing"),
        (("review_gap_above_entry",), "unfilled review must settle as missed"),
        (("review_never_reached_entry",), "unfilled review must settle as missed"),
    ],
)
def test_paper_report_cli_replays_open_fill_rules(
    review_reason_codes, expected_error, tmp_path, capsys
):
    module = __import__("tools.paper_report", fromlist=["main"])
    decision = _decision_report(report_id="decision-forged-fill")
    decision_path = tmp_path / "decision" / "report.json"
    settlement_path = tmp_path / "settlement" / "report.json"
    review_path = _write_persisted_review(
        tmp_path,
        _review_report(review_reason_codes=review_reason_codes),
    )
    review_digest = f"sha256:{hashlib.sha256(review_path.read_bytes()).hexdigest()}"
    _dump(decision_path, decision)
    _dump(
        settlement_path,
        _settlement_report(
            decision,
            outcome="profitable",
            review_artifact_digest=review_digest,
            review_reason_codes=review_reason_codes,
        ),
    )

    exit_code = module.main(
        [
            "--decision-report",
            str(decision_path),
            "--settlement-report",
            str(settlement_path),
            "--output",
            str(tmp_path / "paper"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert expected_error in capsys.readouterr().err


def test_paper_report_cli_rejects_settlement_outcome_that_disagrees_with_review(
    tmp_path, capsys
):
    module = __import__("tools.paper_report", fromlist=["main"])
    decision = _decision_report(report_id="decision-forged-review-outcome")
    decision_path = tmp_path / "decision" / "report.json"
    settlement_path = tmp_path / "settlement" / "report.json"
    review_path = _write_persisted_review(
        tmp_path,
        _review_report(result="ambiguous"),
    )
    review_digest = f"sha256:{hashlib.sha256(review_path.read_bytes()).hexdigest()}"
    _dump(decision_path, decision)
    _dump(
        settlement_path,
        _settlement_report(
            decision,
            outcome="profitable",
            review_result="ambiguous",
            review_artifact_digest=review_digest,
        ),
    )

    exit_code = module.main(
        [
            "--decision-report",
            str(decision_path),
            "--settlement-report",
            str(settlement_path),
            "--output",
            str(tmp_path / "paper"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert "settlement outcome does not match review" in capsys.readouterr().err


@pytest.mark.parametrize("external_source", ["decision", "settlement"])
def test_paper_report_rejects_external_sources_before_read(
    external_source, tmp_path, monkeypatch, capsys
):
    module = __import__("tools.paper_report", fromlist=["main"])
    project_root = tmp_path / "project"
    external_root = tmp_path / "external"
    decision = _decision_report(report_id=f"decision-external-{external_source}")
    decision_path = (
        external_root if external_source == "decision" else project_root / "decision"
    ) / "report.json"
    settlement_path = external_root / "report.json"
    _dump(decision_path, decision)
    arguments = ["--decision-report", str(decision_path)]
    if external_source == "settlement":
        review_path = _write_persisted_review(project_root, _review_report())
        review_digest = f"sha256:{hashlib.sha256(review_path.read_bytes()).hexdigest()}"
        _dump(
            settlement_path,
            _settlement_report(decision, review_artifact_digest=review_digest),
        )
        arguments.extend(("--settlement-report", str(settlement_path)))
    external_path = decision_path if external_source == "decision" else settlement_path
    original_read_bytes = Path.read_bytes

    def guarded_read_bytes(path: Path) -> bytes:
        if path.resolve() == external_path.resolve():
            raise AssertionError(f"external {external_source} report was read")
        return original_read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", guarded_read_bytes)

    exit_code = module.main(
        [*arguments, "--output", str(project_root / "paper")],
        project_root=project_root,
    )

    assert exit_code == 1
    assert (
        f"{external_source} report must be inside project root"
        in capsys.readouterr().err
    )


def test_paper_report_rejects_external_empty_manifest_before_read(
    tmp_path, monkeypatch, capsys
):
    module = __import__("tools.paper_report", fromlist=["main"])
    project_root = tmp_path / "project"
    external_manifest = tmp_path / "external" / "manifest.json"
    _dump(external_manifest, {"source_inventory": []})
    original_read_bytes = Path.read_bytes

    def guarded_read_bytes(path: Path) -> bytes:
        if path.resolve() == external_manifest.resolve():
            raise AssertionError("external empty manifest was read")
        return original_read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", guarded_read_bytes)

    exit_code = module.main(
        [
            "--empty-manifest",
            str(external_manifest),
            "--output",
            str(project_root / "paper"),
        ],
        project_root=project_root,
    )

    assert exit_code == 1
    assert "empty paper manifest must be inside project root" in capsys.readouterr().err


def test_paper_report_identity_binds_settlement_artifacts_without_mutating_pending():
    decision = _decision_report(report_id="decision-identity")
    pending = build_paper_report_from_decision_reports((decision,))
    settled = build_paper_report_from_decision_reports(
        (decision,),
        settlement_reports=(_settlement_report(decision),),
    )

    assert pending["report_id"] != settled["report_id"]
    assert pending["input_manifest_hash"] != settled["input_manifest_hash"]
    assert pending["artifact_digest"] != settled["artifact_digest"]
    pending_observations = cast(list[dict[str, object]], pending["observations"])
    settled_observations = cast(list[dict[str, object]], settled["observations"])
    assert pending_observations[0]["settlement_status"] == "pending"
    assert settled_observations[0]["settlement_status"] == "settled"
    assert (
        build_paper_report_from_decision_reports((decision,))["artifact_digest"]
        == pending["artifact_digest"]
    )


def test_paper_report_rejects_reused_report_id_with_different_content():
    first = _decision_report(report_id="decision-reused")
    second = _decision_report(
        report_id="decision-reused",
        signal_at="2026-09-05T09:35:00+08:00",
    )

    with pytest.raises(ValueError, match="decision report ID has conflicting content"):
        build_paper_report_from_decision_reports((first, second))


def test_paper_report_rejects_cross_strategy_settlement_identity():
    decision = _decision_report(report_id="decision-settlement-strategy")
    settlement = _settlement_report(decision)
    settlement_without_digest = {
        key: value for key, value in settlement.items() if key != "artifact_digest"
    }
    settlement_without_digest["strategy_identity"] = {
        "strategy_id": "trend_breakout_pullback",
        "strategy_version": "1.0.0",
    }

    with pytest.raises(ValueError, match="settlement strategy identity mismatch"):
        build_paper_report_from_decision_reports(
            (decision,),
            settlement_reports=(_with_digest(settlement_without_digest),),
        )


def test_paper_report_fail_closes_blocked_no_action_unlinked_and_pre_freeze_evidence(
    tmp_path, capsys
):
    module = __import__("tools.paper_report", fromlist=["main"])
    cases = (
        _decision_report(
            report_id="blocked", decision_status="blocked", executable=False
        ),
        _decision_report(report_id="no-action", executable=False),
        _decision_report(report_id="unlinked", include_action=False),
        _decision_report(report_id="pre-freeze", signal_at="2026-09-02T09:35:00+08:00"),
    )
    paths: list[Path] = []
    for index, report in enumerate(cases):
        path = tmp_path / f"decision-{index}" / "report.json"
        _dump(path, report)
        paths.append(path)

    output = tmp_path / "paper"
    arguments = [flag for path in paths for flag in ("--decision-report", str(path))]
    exit_code = module.main(
        [*arguments, "--output", str(output), "--refresh", "none"],
        project_root=tmp_path,
    )

    assert exit_code == 0
    assert capsys.readouterr().err == ""
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert report["promotion_paper_trade_count"] == 0
    assert {item["classification"] for item in report["observations"]} == {
        "data_blocked",
        "monitored_no_signal",
        "invalid",
    }
    assert all(item["promotion_eligible"] is False for item in report["observations"])


def test_paper_report_rejects_decision_content_mismatch_without_emitting_orders(
    tmp_path, capsys
):
    module = __import__("tools.paper_report", fromlist=["main"])
    source_path = tmp_path / "decision" / "report.json"
    report = _decision_report(report_id="tampered")
    payload = cast(dict[str, object], report["payload"])
    execution_plan = cast(dict[str, object], payload["execution_plan"])
    report["payload"] = {
        **payload,
        "execution_plan": {
            **execution_plan,
            "size": 200,
        },
    }
    _dump(source_path, report)

    exit_code = module.main(
        [
            "--decision-report",
            str(source_path),
            "--output",
            str(tmp_path / "paper"),
            "--refresh",
            "none",
        ],
        project_root=tmp_path,
    )

    assert exit_code != 0
    assert "decision artifact content mismatch" in capsys.readouterr().err
    assert not (tmp_path / "paper").exists()


def test_paper_report_accepts_only_zero_order_inventory_manifest(tmp_path, capsys):
    module = __import__("tools.paper_report", fromlist=["main"])
    manifest_path = tmp_path / "paper-inventory.json"
    output = tmp_path / "paper"
    report_id = "2026-09-04-intraday-example"
    trade_date = "2026-09-04"
    source_path = (
        tmp_path / "data" / "reports" / "daily" / trade_date / report_id / "report.json"
    )
    _dump(
        source_path,
        _daily_inventory_report(report_id=report_id, trade_date=trade_date),
    )
    source_digest = f"sha256:{hashlib.sha256(source_path.read_bytes()).hexdigest()}"
    _dump(
        manifest_path,
        {
            "config": {
                "strategy_id": "ma5_pullback_right_side",
                "strategy_version": "1.0.0",
                "freeze_date": "2026-09-02",
            },
            "orders": [],
            "source_inventory": [
                {
                    "report_id": report_id,
                    "trade_date": trade_date,
                    "artifact_digest": source_digest,
                    "classification": "monitored_no_signal",
                }
            ],
        },
    )

    assert (
        module.main(
            [
                "--empty-manifest",
                str(manifest_path),
                "--output",
                str(output),
                "--refresh",
                "none",
            ],
            project_root=tmp_path,
        )
        == 0
    )
    assert capsys.readouterr().err == ""
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert report["promotion_paper_trade_count"] == 0
    assert report["observations"] == []
    assert report["paper_evidence_scope"] == {
        "kind": "system_daily_report_inventory",
        "strategy_attribution": "unavailable",
    }
    assert report["strategy_identity"] is None
    assert report["lifecycle_scope"] is None
    assert report["source_inventory"][0]["source_path"] == (
        f"data/reports/daily/{trade_date}/{report_id}/report.json"
    )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["orders"] = [{"quantity": 100}]
    _dump(manifest_path, manifest)
    assert (
        module.main(
            [
                "--empty-manifest",
                str(manifest_path),
                "--output",
                str(tmp_path / "rejected"),
            ],
            project_root=tmp_path,
        )
        != 0
    )
    assert "empty paper manifest cannot contain orders" in capsys.readouterr().err


def test_empty_paper_manifest_requires_persisted_daily_source(tmp_path, capsys):
    module = __import__("tools.paper_report", fromlist=["main"])
    manifest_path = tmp_path / "paper-inventory.json"
    _dump(
        manifest_path,
        {
            "config": {
                "strategy_id": "ma5_pullback_right_side",
                "strategy_version": "1.0.0",
                "freeze_date": "2026-09-02",
            },
            "orders": [],
            "source_inventory": [
                {
                    "report_id": "2026-09-04-intraday-missing",
                    "trade_date": "2026-09-04",
                    "artifact_digest": "sha256:" + "9" * 64,
                    "classification": "monitored_no_signal",
                }
            ],
        },
    )

    exit_code = module.main(
        [
            "--empty-manifest",
            str(manifest_path),
            "--output",
            str(tmp_path / "paper"),
            "--refresh",
            "none",
        ],
        project_root=tmp_path,
    )

    assert exit_code != 0
    assert "inventory source report is missing" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("manifest_changes", "report_changes", "expected_error"),
    [
        ({"artifact_digest": "sha256:" + "9" * 64}, {}, "digest mismatch"),
        ({"trade_date": "2026-09-03"}, {}, "trade date mismatch"),
        ({"report_id": "2026-09-04-intraday-other"}, {}, "report ID mismatch"),
        ({}, {"executable": True}, "contains an executable action"),
        (
            {"classification": "data_blocked"},
            {},
            "classification mismatch",
        ),
    ],
)
def test_empty_paper_manifest_rejects_forged_inventory_metadata(
    manifest_changes, report_changes, expected_error, tmp_path, capsys
):
    module = __import__("tools.paper_report", fromlist=["main"])
    report_id = "2026-09-04-intraday-source"
    trade_date = "2026-09-04"
    daily_report = _daily_inventory_report(
        report_id=report_id,
        trade_date=trade_date,
        executable=bool(report_changes.get("executable", False)),
    )
    inventory = {
        "report_id": report_id,
        "trade_date": trade_date,
        "artifact_digest": "",
        "classification": "monitored_no_signal",
        **manifest_changes,
    }
    report_path = (
        tmp_path
        / "data"
        / "reports"
        / "daily"
        / str(inventory["trade_date"])
        / str(inventory["report_id"])
        / "report.json"
    )
    _dump(report_path, daily_report)
    if "artifact_digest" not in manifest_changes:
        inventory["artifact_digest"] = (
            f"sha256:{hashlib.sha256(report_path.read_bytes()).hexdigest()}"
        )
    manifest_path = tmp_path / "paper-inventory.json"
    _dump(
        manifest_path,
        {
            "config": {
                "strategy_id": "ma5_pullback_right_side",
                "strategy_version": "1.0.0",
                "freeze_date": "2026-09-02",
            },
            "orders": [],
            "source_inventory": [inventory],
        },
    )

    exit_code = module.main(
        [
            "--empty-manifest",
            str(manifest_path),
            "--output",
            str(tmp_path / "paper"),
            "--refresh",
            "none",
        ],
        project_root=tmp_path,
    )

    assert exit_code != 0
    assert expected_error in capsys.readouterr().err


@pytest.mark.parametrize(
    "source_inventory",
    [
        [],
        [
            {
                "report_id": "2026-09-04-intraday-example",
                "trade_date": "2026-09-04",
                "artifact_digest": "sha256:" + "9" * 64,
                "classification": "monitored_no_signal",
            },
            {
                "report_id": "2026-09-04-intraday-example",
                "trade_date": "2026-09-04",
                "artifact_digest": "sha256:" + "9" * 64,
                "classification": "monitored_no_signal",
            },
        ],
    ],
)
def test_empty_paper_manifest_requires_unique_source_inventory(
    source_inventory, tmp_path, capsys
):
    module = __import__("tools.paper_report", fromlist=["main"])
    manifest_path = tmp_path / "paper-inventory.json"
    _dump(
        manifest_path,
        {
            "config": {
                "strategy_id": "ma5_pullback_right_side",
                "strategy_version": "1.0.0",
                "freeze_date": "2026-09-02",
            },
            "orders": [],
            "source_inventory": source_inventory,
        },
    )

    exit_code = module.main(
        [
            "--empty-manifest",
            str(manifest_path),
            "--output",
            str(tmp_path / "paper"),
            "--refresh",
            "none",
        ],
        project_root=tmp_path,
    )

    assert exit_code != 0
    assert (
        "source_inventory must contain unique monitored reports"
        in capsys.readouterr().err
    )


def test_lifecycle_artifacts_cannot_promote_hand_entered_counts_and_require_linked_paper():
    policy = LifecyclePolicy(
        min_backtest_trades=1,
        min_oos_trades=1,
        min_paper_trades=1,
        min_profitable_samples=1,
    )
    backtest = _lifecycle_artifact(
        mode="backtest", report_id="backtest-1", trades=100, profitable_samples=100
    )
    oos = _lifecycle_artifact(
        mode="oos", report_id="oos-1", trades=100, profitable_samples=100
    )
    paper = _with_digest(
        {
            "mode": "paper",
            "report_id": "paper-1",
            "input_manifest_hash": "sha256:" + "3" * 64,
            "research_only": True,
            "offline": True,
            "observations": [
                {
                    "classification": "paper_trade",
                    "settlement_status": "pending",
                    "promotion_eligible": False,
                    "source_decision": {
                        "report_id": "decision-1",
                        "decision_bundle_digest": "sha256:" + "4" * 64,
                        "input_manifest_hash": "sha256:" + "5" * 64,
                    },
                    "canonical_action": {"action_type": "open"},
                    "action_plan_identity": {"object_id": "action:1", "version": 2},
                    "evidence_refs": ["evidence:entry"],
                    "source_gate_status": "ready",
                    "data_integrity_status": "ready",
                    "signal_at": "2026-09-04T09:35:00+08:00",
                    "forward_window": {
                        "start": "2026-09-04",
                        "end": "2026-09-08",
                        "status": "pending",
                    },
                    "live_order_calls": 0,
                }
            ],
        }
    )

    decision = evaluate_lifecycle_artifacts(
        backtest_report=backtest,
        oos_report=oos,
        paper_report=paper,
        policy=policy,
    )

    assert decision.status == "candidate"
    assert decision.metrics["trades"] == 100
    assert decision.metrics["oos_trades"] == 100
    assert decision.metrics["paper_trades"] == 0
    assert "paper_evidence" in decision.reason_codes
    assert "paper_provenance_invalid" in decision.reason_codes

    blocked_source = _decision_report(report_id="blocked-decision")
    blocked_paper = build_paper_report_from_decision_reports((blocked_source,))
    observations = cast(list[dict[str, object]], blocked_paper["observations"])
    observations[0]["classification"] = "data_blocked"
    blocked_paper = _with_digest(
        {key: value for key, value in blocked_paper.items() if key != "artifact_digest"}
    )
    blocked = evaluate_lifecycle_artifacts(
        backtest_report=backtest,
        oos_report=oos,
        paper_report=blocked_paper,
        policy=policy,
    )
    assert blocked.status == "candidate"
    assert "blocked_paper_evidence" in blocked.reason_codes


def test_lifecycle_mapping_api_never_promotes_self_signed_artifacts():
    policy = LifecyclePolicy(
        min_backtest_trades=1,
        min_oos_trades=1,
        min_paper_trades=1,
        min_profitable_samples=1,
    )
    backtest = _lifecycle_artifact(
        mode="backtest", report_id="backtest-1", trades=1, profitable_samples=1
    )
    oos = _lifecycle_artifact(mode="oos", report_id="oos-1", trades=1)
    source_decision = _decision_report(report_id="decision-1")
    paper = build_paper_report_from_decision_reports(
        (source_decision,),
        settlement_reports=(_settlement_report(source_decision),),
    )

    decision = evaluate_lifecycle_artifacts(
        backtest_report=backtest,
        oos_report=oos,
        paper_report=paper,
        policy=policy,
    )
    assert decision.status == "candidate"
    assert decision.metrics["paper_trades"] == 1
    assert decision.metrics["profitable_samples"] == 2
    assert "persisted_artifact_validation_required" in decision.reason_codes

    downgraded = evaluate_lifecycle_artifacts(
        backtest_report=_lifecycle_artifact(
            mode="backtest",
            report_id="backtest-2",
            trades=1,
            profitable_samples=1,
            max_drawdown=-0.25,
        ),
        oos_report=oos,
        paper_report=paper,
        policy=policy,
    )
    assert downgraded.status == "candidate"
    assert "drawdown_warning" in downgraded.reason_codes
    assert "persisted_artifact_validation_required" in downgraded.reason_codes

    paper["observations"] = []
    paper["source_content_digest"] = paper["artifact_digest"]
    rejected = evaluate_lifecycle_artifacts(
        backtest_report=backtest,
        oos_report=oos,
        paper_report=paper,
        policy=policy,
    )
    assert rejected.status == "candidate"
    assert "artifact_digest_mismatch" in rejected.reason_codes


def test_lifecycle_report_cli_is_artifact_only_immutable_and_idempotent(
    tmp_path, capsys
):
    module = __import__("tools.lifecycle_report", fromlist=["main", "parse_args"])
    backtest_path = tmp_path / "backtest" / "report.json"
    oos_path = tmp_path / "oos" / "report.json"
    paper_path = tmp_path / "paper" / "report.json"
    _dump(backtest_path, _legacy_backtest_report(trades=100))
    _dump(
        oos_path,
        _legacy_split_report(report_tag="oos", out_of_sample_trade_count=30),
    )
    _dump(
        paper_path,
        build_paper_report_from_decision_reports(
            (_decision_report(report_id="decision-lifecycle-cli"),)
        ),
    )
    manifest_path = _write_validation_manifest(
        tmp_path=tmp_path,
        backtest_path=backtest_path,
        oos_path=oos_path,
        paper_path=paper_path,
    )
    output = tmp_path / "lifecycle"

    assert (
        module.main(
            [
                "--input-manifest",
                str(manifest_path),
                "--backtest-report",
                str(backtest_path),
                "--oos-report",
                str(oos_path),
                "--paper-report",
                str(paper_path),
                "--output",
                str(output),
                "--refresh",
                "none",
            ],
            project_root=tmp_path,
        )
        == 0
    )
    assert capsys.readouterr().err == ""
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert report["decision"]["status"] == "candidate"
    assert report["metrics"]["trades"] == 100
    assert report["metrics"]["oos_trades"] == 30
    assert report["metrics"]["paper_trades"] == 0
    assert report["artifact_digest"].startswith("sha256:")

    assert (
        module.main(
            [
                "--input-manifest",
                str(manifest_path),
                "--backtest-report",
                str(backtest_path),
                "--oos-report",
                str(oos_path),
                "--paper-report",
                str(paper_path),
                "--output",
                str(output),
                "--refresh",
                "none",
            ],
            project_root=tmp_path,
        )
        == 0
    )
    assert capsys.readouterr().err == ""

    with pytest.raises(SystemExit):
        module.parse_args(
            [
                "--input-manifest",
                str(manifest_path),
                "--backtest-report",
                str(backtest_path),
                "--oos-report",
                str(oos_path),
                "--paper-report",
                str(paper_path),
                "--output",
                str(output),
                "--trades",
                "999999",
            ]
        )


def test_lifecycle_report_cli_consumes_bound_backtest_and_split_oos_shapes(
    tmp_path, capsys
):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    backtest_path = tmp_path / "backtest" / "report.json"
    oos_path = tmp_path / "oos" / "report.json"
    paper_path = tmp_path / "paper" / "report.json"
    _dump(backtest_path, _legacy_backtest_report(trades=7))
    _dump(
        oos_path,
        _legacy_split_report(report_tag="oos", out_of_sample_trade_count=3),
    )
    source_decision = _decision_report(report_id="decision-legacy")
    _dump(
        paper_path,
        build_paper_report_from_decision_reports((source_decision,)),
    )
    manifest_path = _write_validation_manifest(
        tmp_path=tmp_path,
        backtest_path=backtest_path,
        oos_path=oos_path,
        paper_path=paper_path,
    )

    assert (
        module.main(
            [
                "--input-manifest",
                str(manifest_path),
                "--backtest-report",
                str(backtest_path),
                "--oos-report",
                str(oos_path),
                "--paper-report",
                str(paper_path),
                "--output",
                str(tmp_path / "lifecycle"),
            ],
            project_root=tmp_path,
        )
        == 0
    )
    assert capsys.readouterr().err == ""
    report = json.loads(
        (tmp_path / "lifecycle" / "report.json").read_text(encoding="utf-8")
    )
    assert report["metrics"]["trades"] == 7
    assert report["metrics"]["oos_trades"] == 3
    assert report["decision"]["status"] == "candidate"


def test_lifecycle_cli_promotes_only_manifest_bound_persisted_evidence(
    tmp_path, capsys
):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _promotable_lifecycle_cli_sources(tmp_path)

    assert (
        module.main(
            [
                "--input-manifest",
                str(paths["manifest"]),
                *_preregistration_cli_args(paths),
                "--backtest-report",
                str(paths["backtest"]),
                "--oos-report",
                str(paths["oos"]),
                "--paper-report",
                str(paths["paper"]),
                "--output",
                str(tmp_path / "lifecycle-active"),
            ],
            project_root=tmp_path,
        )
        == 0
    )
    assert capsys.readouterr().err == ""
    report = json.loads(
        (tmp_path / "lifecycle-active" / "report.json").read_text(encoding="utf-8")
    )
    assert report["decision"]["status"] == "active"
    assert report["metrics"]["paper_trades"] == 10


def test_lifecycle_cli_revalidates_embedded_review_file_bytes(tmp_path, capsys):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _promotable_lifecycle_cli_sources(tmp_path)
    review = json.loads(paths["review"].read_text(encoding="utf-8"))
    review["window_end"] = "2026-09-09"
    _dump(paths["review"], review)

    exit_code = module.main(
        [
            "--input-manifest",
            str(paths["manifest"]),
            *_preregistration_cli_args(paths),
            "--backtest-report",
            str(paths["backtest"]),
            "--oos-report",
            str(paths["oos"]),
            "--paper-report",
            str(paths["paper"]),
            "--output",
            str(tmp_path / "lifecycle-rejected"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert "review artifact digest mismatch" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("review_reason_codes", "expected_error"),
    [
        ((), "review fill evidence is missing"),
        (("review_gap_above_entry",), "unfilled review must settle as missed"),
        (("review_never_reached_entry",), "unfilled review must settle as missed"),
    ],
)
def test_lifecycle_cli_replays_open_fill_rules(
    review_reason_codes, expected_error, tmp_path, capsys
):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _promotable_lifecycle_cli_sources(
        tmp_path,
        settlement_outcome="profitable",
        review_reason_codes=review_reason_codes,
    )

    exit_code = module.main(
        [
            "--input-manifest",
            str(paths["manifest"]),
            *_preregistration_cli_args(paths),
            "--backtest-report",
            str(paths["backtest"]),
            "--oos-report",
            str(paths["oos"]),
            "--paper-report",
            str(paths["paper"]),
            "--output",
            str(tmp_path / "lifecycle-rejected"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert expected_error in capsys.readouterr().err


def test_lifecycle_cli_rejects_settlement_outcome_that_disagrees_with_review(
    tmp_path, capsys
):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _promotable_lifecycle_cli_sources(
        tmp_path,
        settlement_outcome="profitable",
        review_result="ambiguous",
    )

    exit_code = module.main(
        [
            "--input-manifest",
            str(paths["manifest"]),
            *_preregistration_cli_args(paths),
            "--backtest-report",
            str(paths["backtest"]),
            "--oos-report",
            str(paths["oos"]),
            "--paper-report",
            str(paths["paper"]),
            "--output",
            str(tmp_path / "lifecycle-rejected"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert "settlement outcome does not match review" in capsys.readouterr().err


def test_lifecycle_cli_binds_actual_paper_report_bytes(tmp_path, capsys):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _lifecycle_cli_sources(tmp_path)
    paper = json.loads(paths["paper"].read_text(encoding="utf-8"))
    paper["report_id"] = "paper:self-signed-replacement"
    paper.pop("artifact_digest")
    _dump(paths["paper"], _with_digest(paper))

    exit_code = module.main(
        [
            "--input-manifest",
            str(paths["manifest"]),
            "--backtest-report",
            str(paths["backtest"]),
            "--oos-report",
            str(paths["oos"]),
            "--paper-report",
            str(paths["paper"]),
            "--output",
            str(tmp_path / "lifecycle-rejected"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert "paper_report source hash mismatch" in capsys.readouterr().err


def test_lifecycle_cli_rejects_unrelated_paper_input_manifest_content(tmp_path, capsys):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _promotable_lifecycle_cli_sources(tmp_path)
    paper_manifest_path = tmp_path / "paper-manifest.json"
    paper_manifest_path.write_text('{"unrelated":true}', encoding="utf-8")
    paper_manifest_digest = hashlib.sha256(paper_manifest_path.read_bytes()).hexdigest()

    paper = json.loads(paths["paper"].read_text(encoding="utf-8"))
    paper["input_manifest_hash"] = f"sha256:{paper_manifest_digest}"
    paper["report_id"] = f"paper:{paper_manifest_digest[:16]}"
    paper = _with_digest(
        {key: value for key, value in paper.items() if key != "artifact_digest"}
    )
    _dump(paths["paper"], paper)

    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    strategy_reports = cast(dict[str, object], manifest["strategy_reports"])
    strategy_entry = cast(
        dict[str, object], strategy_reports["ma5_pullback_right_side"]
    )
    paper_input = cast(dict[str, object], strategy_entry["paper_input_manifest"])
    paper_input["sha256"] = paper_manifest_digest
    paper_report = cast(dict[str, object], strategy_entry["paper_report"])
    paper_report["sha256"] = hashlib.sha256(paths["paper"].read_bytes()).hexdigest()
    _dump(paths["manifest"], manifest)

    exit_code = module.main(
        [
            "--input-manifest",
            str(paths["manifest"]),
            *_preregistration_cli_args(paths),
            "--backtest-report",
            str(paths["backtest"]),
            "--oos-report",
            str(paths["oos"]),
            "--paper-report",
            str(paths["paper"]),
            "--output",
            str(tmp_path / "lifecycle-rejected"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert (
        "paper input manifest does not match report sources" in capsys.readouterr().err
    )


def test_lifecycle_cli_rejects_external_paper_before_read(
    tmp_path, monkeypatch, capsys
):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    project_root = tmp_path / "project"
    backtest_path = project_root / "backtest" / "report.json"
    oos_path = project_root / "oos" / "report.json"
    paper_path = tmp_path / "external" / "report.json"
    _dump(backtest_path, _legacy_backtest_report(trades=7))
    _dump(
        oos_path,
        _legacy_split_report(report_tag="oos", out_of_sample_trade_count=3),
    )
    _dump(
        paper_path,
        build_paper_report_from_decision_reports(
            (_decision_report(report_id="decision-external-paper"),)
        ),
    )
    manifest_path = _write_validation_manifest(
        tmp_path=project_root,
        backtest_path=backtest_path,
        oos_path=oos_path,
        paper_path=paper_path,
    )
    original_read_bytes = Path.read_bytes

    def guarded_read_bytes(path: Path) -> bytes:
        if path.resolve() == paper_path.resolve():
            raise AssertionError("external paper report was read")
        return original_read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", guarded_read_bytes)

    exit_code = module.main(
        [
            "--input-manifest",
            str(manifest_path),
            "--backtest-report",
            str(backtest_path),
            "--oos-report",
            str(oos_path),
            "--paper-report",
            str(paper_path),
            "--output",
            str(project_root / "lifecycle-rejected"),
        ],
        project_root=project_root,
    )

    assert exit_code == 1
    assert "paper source must be inside the configured root" in capsys.readouterr().err


def test_lifecycle_rejects_cross_strategy_evidence():
    decision_report = _decision_report(report_id="decision-ma5")
    paper = build_paper_report_from_decision_reports(
        (decision_report,),
        settlement_reports=(_settlement_report(decision_report),),
    )
    policy = LifecyclePolicy(
        min_backtest_trades=1,
        min_oos_trades=1,
        min_paper_trades=1,
        min_profitable_samples=1,
    )

    result = evaluate_lifecycle_artifacts(
        backtest_report=_lifecycle_artifact(
            mode="backtest", report_id="backtest-ma5", trades=1
        ),
        oos_report=_lifecycle_artifact(
            mode="oos",
            report_id="oos-breakout",
            trades=1,
            strategy_id="trend_breakout_pullback",
        ),
        paper_report=paper,
        policy=policy,
    )

    assert result.status == "candidate"
    assert "strategy_identity_mismatch" in result.reason_codes


def test_lifecycle_rejects_cross_context_evidence():
    decision_report = _decision_report(report_id="decision-context")
    paper = build_paper_report_from_decision_reports(
        (decision_report,),
        settlement_reports=(_settlement_report(decision_report),),
    )
    policy = LifecyclePolicy(
        min_backtest_trades=1,
        min_oos_trades=1,
        min_paper_trades=1,
        min_profitable_samples=1,
    )

    result = evaluate_lifecycle_artifacts(
        backtest_report=_lifecycle_artifact(
            mode="backtest", report_id="backtest-context", trades=1
        ),
        oos_report=_lifecycle_artifact(
            mode="oos",
            report_id="oos-context",
            trades=1,
            market_regime="weak",
        ),
        paper_report=paper,
        policy=policy,
    )

    assert result.status == "candidate"
    assert "lifecycle_scope_mismatch" in result.reason_codes


def test_lifecycle_rejects_self_digested_paper_without_declared_source_chain():
    forged = _with_digest(
        {
            "schema_version": 2,
            "producer": "tools.paper_report",
            "mode": "paper",
            "report_id": "forged-paper",
            "input_manifest_hash": "sha256:" + "3" * 64,
            "research_only": True,
            "offline": True,
            "strategy_identity": {
                "strategy_id": "ma5_pullback_right_side",
                "strategy_version": "1.0.0",
            },
            "source_decisions": [],
            "settlement_artifacts": [],
            "observations": [
                {
                    "classification": "paper_trade",
                    "settlement_status": "settled",
                    "promotion_eligible": True,
                    "source_decision": {
                        "report_id": "decision-1",
                        "decision_bundle_digest": "sha256:" + "4" * 64,
                        "input_manifest_hash": "sha256:" + "5" * 64,
                    },
                    "settlement_artifact_digest": "sha256:" + "6" * 64,
                    "strategy_identity": {
                        "strategy_id": "ma5_pullback_right_side",
                        "strategy_version": "1.0.0",
                    },
                    "canonical_action": {"action_type": "open"},
                    "action_plan_identity": {"object_id": "action:1", "version": 2},
                    "evidence_refs": ["#/strategy_candidates/0"],
                    "source_gate_status": "ready",
                    "data_integrity_status": "ready",
                    "signal_at": "2026-09-04T09:35:00+08:00",
                    "forward_window": {
                        "start": "2026-09-04",
                        "end": "2026-09-08",
                        "status": "settled",
                        "outcome": "profitable",
                    },
                    "live_order_calls": 0,
                }
            ],
        }
    )
    policy = LifecyclePolicy(
        min_backtest_trades=1,
        min_oos_trades=1,
        min_paper_trades=1,
        min_profitable_samples=1,
    )

    result = evaluate_lifecycle_artifacts(
        backtest_report=_lifecycle_artifact(
            mode="backtest", report_id="backtest-1", trades=1
        ),
        oos_report=_lifecycle_artifact(mode="oos", report_id="oos-1", trades=1),
        paper_report=forged,
        policy=policy,
    )

    assert result.status == "candidate"
    assert "paper_provenance_invalid" in result.reason_codes


def test_lifecycle_rejects_paper_refs_without_embedded_source_artifacts():
    decision_report = _decision_report(report_id="decision-stripped-sources")
    complete = build_paper_report_from_decision_reports(
        (decision_report,),
        settlement_reports=(_settlement_report(decision_report),),
    )
    stripped = _with_digest(
        {
            key: value
            for key, value in complete.items()
            if key
            not in {
                "artifact_digest",
                "source_decision_artifacts",
                "settlement_evidence_artifacts",
            }
        }
    )
    policy = LifecyclePolicy(
        min_backtest_trades=1,
        min_oos_trades=1,
        min_paper_trades=1,
        min_profitable_samples=1,
    )

    result = evaluate_lifecycle_artifacts(
        backtest_report=_lifecycle_artifact(
            mode="backtest", report_id="backtest-1", trades=1
        ),
        oos_report=_lifecycle_artifact(mode="oos", report_id="oos-1", trades=1),
        paper_report=stripped,
        policy=policy,
    )

    assert result.status == "candidate"
    assert result.metrics["paper_trades"] == 0
    assert "paper_provenance_invalid" in result.reason_codes


@pytest.mark.parametrize("outcome", ["ambiguous", "missed"])
def test_paper_report_does_not_promote_unresolved_or_unfilled_outcomes(outcome):
    decision_report = _decision_report(report_id=f"decision-{outcome}")

    report = build_paper_report_from_decision_reports(
        (decision_report,),
        settlement_reports=(_settlement_report(decision_report, outcome=outcome),),
    )

    assert report["promotion_paper_trade_count"] == 0
    observation = cast(list[dict[str, object]], report["observations"])[0]
    assert observation["promotion_eligible"] is False


@pytest.mark.parametrize(
    ("settled_at", "market_data_date"),
    [
        ("2026-09-07T15:30:00+08:00", "2026-09-08"),
        ("2026-09-08T15:30:00+08:00", "2026-09-07"),
    ],
)
def test_paper_settlement_requires_elapsed_window_and_market_data_evidence(
    settled_at, market_data_date
):
    decision_report = _decision_report(report_id="decision-too-early")

    with pytest.raises(ValueError, match="settlement .* evidence is invalid"):
        build_paper_report_from_decision_reports(
            (decision_report,),
            settlement_reports=(
                _settlement_report(
                    decision_report,
                    settled_at=settled_at,
                    market_data_date=market_data_date,
                ),
            ),
        )


def test_paper_settlement_cli_derives_immutable_outcome_from_review(tmp_path, capsys):
    module = __import__("tools.paper_settlement", fromlist=["main"])
    decision_path = tmp_path / "decision" / "report.json"
    output = tmp_path / "settlement"
    decision = _decision_report(report_id="decision-reviewed")
    review = _review_report()
    _dump(decision_path, decision)
    review_path = _write_persisted_review(tmp_path, review)
    review_digest = hashlib.sha256(review_path.read_bytes()).hexdigest()

    assert (
        module.main(
            [
                "--decision-report",
                str(decision_path),
                "--review-report",
                str(review_path),
                "--output",
                str(output),
                "--refresh",
                "none",
            ],
            project_root=tmp_path,
        )
        == 0
    )
    assert capsys.readouterr().err == ""
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert report["mode"] == "paper_settlement"
    assert report["settlements"][0]["forward_window"]["outcome"] == "profitable"
    assert report["market_data_evidence"]["report_id"] == review["review_id"]
    assert report["market_data_evidence"]["artifact_digest"] == (
        f"sha256:{review_digest}"
    )
    assert report["review_artifact"] == {
        "artifact_digest": f"sha256:{review_digest}",
        "path": (
            f"data/reports/daily/2026-09-04/{DAILY_REPORT_ID}/reviews/{REVIEW_ID}.json"
        ),
        "review_id": REVIEW_ID,
    }
    assert report["artifact_digest"].startswith("sha256:")

    paper = build_paper_report_from_decision_reports(
        (decision,), settlement_reports=(report,)
    )
    assert paper["promotion_paper_trade_count"] == 1


@pytest.mark.parametrize("result", ["pending", "review_blocked"])
def test_paper_settlement_cli_rejects_unsettled_review(result, tmp_path, capsys):
    module = __import__("tools.paper_settlement", fromlist=["main"])
    decision_path = tmp_path / "decision" / "report.json"
    _dump(decision_path, _decision_report(report_id="decision-unsettled"))
    review_path = _write_persisted_review(
        tmp_path,
        _review_report(result=result, complete=False),
    )

    exit_code = module.main(
        [
            "--decision-report",
            str(decision_path),
            "--review-report",
            str(review_path),
            "--output",
            str(tmp_path / "settlement"),
            "--refresh",
            "none",
        ],
        project_root=tmp_path,
    )

    assert exit_code != 0
    assert "review outcome is not settled" in capsys.readouterr().err


def test_paper_settlement_cli_rejects_external_forged_review(tmp_path, capsys):
    module = __import__("tools.paper_settlement", fromlist=["main"])
    decision_path = tmp_path / "decision" / "report.json"
    forged_review_path = tmp_path / "forged-review.json"
    _dump(decision_path, _decision_report(report_id="decision-forged-review"))
    _dump(forged_review_path, _review_report())

    exit_code = module.main(
        [
            "--decision-report",
            str(decision_path),
            "--review-report",
            str(forged_review_path),
            "--output",
            str(tmp_path / "settlement"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert (
        "review artifact must be inside the daily report root"
        in capsys.readouterr().err
    )


def test_paper_settlement_cli_rejects_external_decision_before_read(
    tmp_path, monkeypatch, capsys
):
    module = __import__("tools.paper_settlement", fromlist=["main"])
    project_root = tmp_path / "project"
    external_decision = tmp_path / "external" / "report.json"
    review_path = _write_persisted_review(project_root, _review_report())
    _dump(external_decision, _decision_report(report_id="decision-external"))
    original_read_bytes = Path.read_bytes

    def guarded_read_bytes(path: Path) -> bytes:
        if path.resolve() == external_decision.resolve():
            raise AssertionError("external decision report was read")
        return original_read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", guarded_read_bytes)

    exit_code = module.main(
        [
            "--decision-report",
            str(external_decision),
            "--review-report",
            str(review_path),
            "--output",
            str(project_root / "settlement"),
        ],
        project_root=project_root,
    )

    assert exit_code == 1
    assert "decision report must be inside project root" in capsys.readouterr().err


@pytest.mark.parametrize(
    "review_reason_codes",
    [
        ("review_gap_above_entry",),
        ("review_never_reached_entry",),
    ],
)
def test_paper_settlement_marks_unfilled_open_as_missed(
    review_reason_codes, tmp_path, capsys
):
    module = __import__("tools.paper_settlement", fromlist=["main"])
    decision_path = tmp_path / "decision" / "report.json"
    decision = _decision_report(report_id="decision-unfilled")
    review = _review_report(review_reason_codes=review_reason_codes)
    review_path = _write_persisted_review(tmp_path, review)
    _dump(decision_path, decision)

    assert (
        module.main(
            [
                "--decision-report",
                str(decision_path),
                "--review-report",
                str(review_path),
                "--output",
                str(tmp_path / "settlement"),
            ],
            project_root=tmp_path,
        )
        == 0
    )
    assert capsys.readouterr().err == ""
    settlement = json.loads(
        (tmp_path / "settlement" / "report.json").read_text(encoding="utf-8")
    )
    assert settlement["settlements"][0]["forward_window"]["outcome"] == "missed"

    paper = build_paper_report_from_decision_reports(
        (decision,), settlement_reports=(settlement,)
    )
    assert paper["promotion_paper_trade_count"] == 0


def test_paper_settlement_rejects_open_without_fill_evidence(tmp_path, capsys):
    module = __import__("tools.paper_settlement", fromlist=["main"])
    decision_path = tmp_path / "decision" / "report.json"
    review_path = _write_persisted_review(
        tmp_path,
        _review_report(review_reason_codes=()),
    )
    _dump(decision_path, _decision_report(report_id="decision-no-fill-evidence"))

    exit_code = module.main(
        [
            "--decision-report",
            str(decision_path),
            "--review-report",
            str(review_path),
            "--output",
            str(tmp_path / "settlement"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert "review fill evidence is missing" in capsys.readouterr().err


def test_paper_report_production_cli_does_not_accept_root_override():
    module = __import__("tools.paper_report", fromlist=["parse_args"])

    with pytest.raises(SystemExit):
        module.parse_args(
            [
                "--empty-manifest",
                "manifest.json",
                "--output",
                "paper",
                "--root",
                "/tmp/forged-root",
            ]
        )


def test_lifecycle_report_rejects_same_legacy_source_for_backtest_and_oos(
    tmp_path, capsys
):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    shared_path = tmp_path / "shared" / "report.json"
    paper_path = tmp_path / "paper" / "report.json"
    _dump(
        shared_path,
        _legacy_split_report(report_tag="shared"),
    )
    decision_report = _decision_report(report_id="decision-1")
    _dump(
        paper_path,
        build_paper_report_from_decision_reports((decision_report,)),
    )
    manifest_path = _write_validation_manifest(
        tmp_path=tmp_path,
        backtest_path=shared_path,
        oos_path=shared_path,
        paper_path=paper_path,
    )

    exit_code = module.main(
        [
            "--input-manifest",
            str(manifest_path),
            "--backtest-report",
            str(shared_path),
            "--oos-report",
            str(shared_path),
            "--paper-report",
            str(paper_path),
            "--output",
            str(tmp_path / "lifecycle"),
        ],
        project_root=tmp_path,
    )

    assert exit_code != 0
    assert "backtest and OOS sources must be distinct" in capsys.readouterr().err


def test_lifecycle_report_rejects_pre_digested_evaluation_artifact(tmp_path, capsys):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    backtest_path = tmp_path / "backtest" / "report.json"
    oos_path = tmp_path / "oos" / "report.json"
    paper_path = tmp_path / "paper" / "report.json"
    backtest = _legacy_backtest_report(trades=100)
    backtest.update(
        {
            "report_id": "caller-signed-backtest",
            "input_manifest_hash": "sha256:" + "2" * 64,
            "offline": True,
        }
    )
    _dump(backtest_path, _with_digest(backtest))
    _dump(oos_path, _legacy_split_report(report_tag="oos"))
    decision_report = _decision_report(report_id="decision-1")
    _dump(paper_path, build_paper_report_from_decision_reports((decision_report,)))
    manifest_path = _write_validation_manifest(
        tmp_path=tmp_path,
        backtest_path=backtest_path,
        oos_path=oos_path,
        paper_path=paper_path,
    )

    exit_code = module.main(
        [
            "--input-manifest",
            str(manifest_path),
            "--backtest-report",
            str(backtest_path),
            "--oos-report",
            str(oos_path),
            "--paper-report",
            str(paper_path),
            "--output",
            str(tmp_path / "lifecycle"),
        ],
        project_root=tmp_path,
    )

    assert exit_code != 0
    assert "pre-digested backtest evidence is not accepted" in capsys.readouterr().err


def test_lifecycle_report_records_project_relative_source_paths():
    module = __import__("tools.lifecycle_report", fromlist=["_source_path"])
    assert module.__file__ is not None
    project_file = Path(module.__file__).resolve().parents[1] / "data" / "report.json"

    assert module._source_path(project_file) == "data/report.json"


def test_lifecycle_report_rejects_legacy_mode_relabeling(tmp_path, capsys):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    backtest_path = tmp_path / "backtest" / "report.json"
    oos_path = tmp_path / "oos" / "report.json"
    paper_path = tmp_path / "paper" / "report.json"
    backtest = _legacy_backtest_report(trades=50)
    backtest["mode"] = "paper"
    _dump(backtest_path, backtest)
    _dump(oos_path, _legacy_split_report(report_tag="oos"))
    decision_report = _decision_report(report_id="decision-1")
    _dump(paper_path, build_paper_report_from_decision_reports((decision_report,)))
    manifest_path = _write_validation_manifest(
        tmp_path=tmp_path,
        backtest_path=backtest_path,
        oos_path=oos_path,
        paper_path=paper_path,
    )

    exit_code = module.main(
        [
            "--input-manifest",
            str(manifest_path),
            "--backtest-report",
            str(backtest_path),
            "--oos-report",
            str(oos_path),
            "--paper-report",
            str(paper_path),
            "--output",
            str(tmp_path / "lifecycle"),
        ],
        project_root=tmp_path,
    )

    assert exit_code != 0
    assert "legacy backtest source mode is invalid" in capsys.readouterr().err


def test_direct_lifecycle_mapping_cannot_retire_or_promote():
    decision_report = _decision_report(report_id="decision-profitable")
    paper = build_paper_report_from_decision_reports(
        (decision_report,),
        settlement_reports=(_settlement_report(decision_report),),
    )
    oos = _lifecycle_artifact(mode="oos", report_id="oos-risky", trades=1)
    oos_without_digest = {
        key: value for key, value in oos.items() if key != "artifact_digest"
    }
    evaluation = cast(dict[str, object], oos_without_digest["evaluation"])
    evaluation["false_positive_count"] = 1
    oos = _with_digest(oos_without_digest)
    policy = LifecyclePolicy(
        min_backtest_trades=1,
        min_oos_trades=1,
        min_paper_trades=1,
        min_profitable_samples=1,
        retire_false_positive_rate=0.60,
    )

    result = evaluate_lifecycle_artifacts(
        backtest_report=_lifecycle_artifact(
            mode="backtest", report_id="backtest-1", trades=100
        ),
        oos_report=oos,
        paper_report=paper,
        policy=policy,
    )

    assert result.status == "candidate"
    assert result.metrics["false_positive_rate"] == 1.0
    assert "retirement_triggered" in result.reason_codes
    assert "persisted_artifact_validation_required" in result.reason_codes


def test_lifecycle_split_sources_ignore_forged_top_level_performance(tmp_path, capsys):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    backtest_path = tmp_path / "backtest" / "report.json"
    oos_path = tmp_path / "oos" / "report.json"
    paper_path = tmp_path / "paper" / "report.json"
    _dump(
        backtest_path,
        _legacy_split_report(report_tag="backtest", top_level_trade_count=888),
    )
    _dump(
        oos_path,
        _legacy_split_report(report_tag="oos", top_level_trade_count=888),
    )
    decision_report = _decision_report(report_id="decision-split-source")
    _dump(paper_path, build_paper_report_from_decision_reports((decision_report,)))
    manifest_path = _write_validation_manifest(
        tmp_path=tmp_path,
        backtest_path=backtest_path,
        oos_path=oos_path,
        paper_path=paper_path,
    )

    assert (
        module.main(
            [
                "--input-manifest",
                str(manifest_path),
                "--backtest-report",
                str(backtest_path),
                "--oos-report",
                str(oos_path),
                "--paper-report",
                str(paper_path),
                "--output",
                str(tmp_path / "lifecycle"),
            ],
            project_root=tmp_path,
        )
        == 0
    )
    assert capsys.readouterr().err == ""
    report = json.loads(
        (tmp_path / "lifecycle" / "report.json").read_text(encoding="utf-8")
    )
    assert report["metrics"]["trades"] == 4
    assert report["metrics"]["oos_trades"] == 0


def test_lifecycle_report_rejects_untraceable_split_oos_source(tmp_path, capsys):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    backtest_path = tmp_path / "backtest" / "report.json"
    oos_path = tmp_path / "oos" / "report.json"
    paper_path = tmp_path / "paper" / "report.json"
    _dump(backtest_path, _legacy_backtest_report(trades=4))
    _dump(
        oos_path,
        {
            "schema_version": 2,
            "mode": "split",
            "research_only": True,
            "strategy": "ma5_pullback_right_side",
            "segments": [
                {
                    "label": "out_of_sample",
                    "segment": {"trading_start": "2026-09-03"},
                    "performance": {"trade_count": 20, "max_drawdown_pct": 1.0},
                }
            ],
        },
    )
    decision_report = _decision_report(report_id="decision-untraceable-oos")
    _dump(paper_path, build_paper_report_from_decision_reports((decision_report,)))
    manifest_path = _write_validation_manifest(
        tmp_path=tmp_path,
        backtest_path=backtest_path,
        oos_path=oos_path,
        paper_path=paper_path,
    )

    exit_code = module.main(
        [
            "--input-manifest",
            str(manifest_path),
            "--backtest-report",
            str(backtest_path),
            "--oos-report",
            str(oos_path),
            "--paper-report",
            str(paper_path),
            "--output",
            str(tmp_path / "lifecycle"),
        ],
        project_root=tmp_path,
    )

    assert exit_code != 0
    assert "OOS split source is invalid" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("attack", "expected_error"),
    [
        ("missing_in_sample", "OOS split source is invalid"),
        (
            "in_sample_segment_end_drift",
            "OOS input does not match validation manifest",
        ),
        ("in_sample_data_end_drift", "OOS input does not match validation manifest"),
        ("in_sample_strategy_drift", "OOS input does not match validation manifest"),
        ("duplicate_in_sample", "OOS split source is invalid"),
    ],
)
def test_lifecycle_report_binds_oos_split_to_frozen_training_boundary(
    attack, expected_error, tmp_path, capsys
):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _lifecycle_cli_sources(tmp_path)
    oos = json.loads(paths["oos"].read_text(encoding="utf-8"))
    segments = cast(list[dict[str, object]], oos["segments"])
    in_sample = next(item for item in segments if item["label"] == "in_sample")

    if attack == "missing_in_sample":
        oos["segments"] = [item for item in segments if item["label"] != "in_sample"]
    elif attack == "in_sample_segment_end_drift":
        segment = cast(dict[str, object], in_sample["segment"])
        segment["data_end"] = "2026-09-01"
    elif attack == "in_sample_data_end_drift":
        data = cast(dict[str, object], in_sample["data"])
        data["end"] = "2026-09-01"
    elif attack == "in_sample_strategy_drift":
        in_sample["strategy"] = "trend_breakout_pullback"
    else:
        segments.append(dict(in_sample))
    _dump(paths["oos"], oos)

    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    strategy_reports = cast(dict[str, object], manifest["strategy_reports"])
    strategy_entry = cast(
        dict[str, object], strategy_reports["ma5_pullback_right_side"]
    )
    oos_entry = cast(dict[str, object], strategy_entry["oos"])
    oos_entry["sha256"] = hashlib.sha256(paths["oos"].read_bytes()).hexdigest()
    _dump(paths["manifest"], manifest)

    exit_code = module.main(
        [
            "--input-manifest",
            str(paths["manifest"]),
            "--backtest-report",
            str(paths["backtest"]),
            "--oos-report",
            str(paths["oos"]),
            "--paper-report",
            str(paths["paper"]),
            "--output",
            str(tmp_path / "lifecycle-rejected"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert expected_error in capsys.readouterr().err


def test_lifecycle_cli_requires_and_binds_frozen_strategy_manifest(tmp_path, capsys):
    module = __import__("tools.lifecycle_report", fromlist=["main", "parse_args"])
    root = Path(__file__).resolve().parents[1]
    evidence = root / "docs/v2/implementation-plan/evidence/task7-forward"
    manifest_path = evidence / "input-slice-manifest.json"
    output = tmp_path / "lifecycle"
    # The slices are bound to immutable export artifacts (not the live database)
    # since a corporate action rewrote the forward-adjusted series after the
    # original freeze.  The tool verifies the exports, so the frozen evaluation
    # survives the next dividend.  PANFENG_FORCE_STALE_SLICE_DIGEST=1 is no
    # longer needed and is ignored.
    assert (
        module.main(
            [
                "--input-manifest",
                str(manifest_path),
                "--backtest-report",
                str(evidence / "backtest-ma5/report.json"),
                "--oos-report",
                str(evidence / "forward-oos-ma5/report.json"),
                "--paper-report",
                str(evidence / "paper-ma5/report.json"),
                "--output",
                str(output),
                "--refresh",
                "none",
            ]
        )
        == 0
    )
    assert capsys.readouterr().err == ""
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    manifest_digest = f"sha256:{hashlib.sha256(manifest_path.read_bytes()).hexdigest()}"
    assert report["validation_manifest"] == {
        "path": "docs/v2/implementation-plan/evidence/task7-forward/input-slice-manifest.json",
        "artifact_digest": manifest_digest,
        "freeze_date": "2026-09-02",
        "evaluation_end": "2026-09-04",
        "strategy_id": "ma5_pullback_right_side",
        "strategy_version": "1.0.0",
    }
    assert report["decision"]["status"] == "candidate"
    assert (
        "aggregate_lifecycle_scope_not_promotable" in report["decision"]["reason_codes"]
    )

    local_paths = _lifecycle_cli_sources(tmp_path)
    copied = json.loads(local_paths["manifest"].read_text(encoding="utf-8"))
    copied["strategy_reports"]["ma5_pullback_right_side"]["backtest"]["sha256"] = (
        "0" * 64
    )
    invalid_manifest = tmp_path / "invalid-manifest.json"
    _dump(invalid_manifest, copied)
    assert (
        module.main(
            [
                "--input-manifest",
                str(invalid_manifest),
                "--backtest-report",
                str(local_paths["backtest"]),
                "--oos-report",
                str(local_paths["oos"]),
                "--paper-report",
                str(local_paths["paper"]),
                "--output",
                str(tmp_path / "invalid"),
            ],
            project_root=tmp_path,
        )
        == 1
    )
    assert "backtest source hash mismatch" in capsys.readouterr().err


def test_verify_slice_reads_immutable_export_instead_of_live_db(tmp_path):
    """A slice bound to an export artifact is verified against the file.

    This is what lets a frozen evaluation outlive a corporate action: the
    forward-adjusted series in the live table can be rewritten, but the export
    the manifest cites stays put.
    """
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    rows = [
        ["000426.SZ", "2026-01-02", 10.0, 11.0, 9.0, 10.5, 1000, "hithink", "forward"],
        ["000426.SZ", "2026-01-05", 10.6, 11.2, 10.2, 11.0, 1200, "hithink", "forward"],
    ]
    payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    artifact = tmp_path / "stock-slice-export.json"
    artifact.write_bytes(payload)
    spec = {
        "table": "daily_bars",
        "start": "2026-01-02",
        "end": "2026-01-05",
        "source": "hithink",
        "adjust": "forward",
        "row_count": 2,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "export_path": "stock-slice-export.json",
        "symbols": ["000426.SZ"],
    }
    # The connection is never touched on the export path.
    recovered = module._verify_slice(
        object(), spec, label="stock slice", project_root=tmp_path
    )
    assert recovered == rows


def test_tampered_slice_export_is_rejected(tmp_path, capsys):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    rows = [
        ["000426.SZ", "2026-01-02", 10.0, 11.0, 9.0, 10.5, 1000, "hithink", "forward"]
    ]
    payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    artifact = tmp_path / "stock-slice-export.json"
    artifact.write_bytes(payload)
    spec = {
        "table": "daily_bars",
        "start": "2026-01-02",
        "end": "2026-01-05",
        "source": "hithink",
        "adjust": "forward",
        "row_count": 1,
        # Digest of a different (tampered) payload, not the file on disk.
        "sha256": hashlib.sha256(b"tampered").hexdigest(),
        "export_path": "stock-slice-export.json",
        "symbols": ["000426.SZ"],
    }
    with pytest.raises(ValueError, match="export digest mismatch"):
        module._verify_slice(object(), spec, label="stock slice", project_root=tmp_path)


def test_verify_slice_legacy_path_still_queries_live_db(tmp_path):
    """Manifests without an export artifact keep verifying against the DB."""
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    db = tmp_path / "data" / "panfeng.duckdb"
    db.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db))
    con.execute(
        """
        CREATE TABLE daily_bars (
            thscode VARCHAR, trade_date DATE, open DOUBLE, high DOUBLE,
            low DOUBLE, close DOUBLE, volume DOUBLE, source VARCHAR, adjust VARCHAR
        )
        """
    )
    con.execute(
        "INSERT INTO daily_bars VALUES "
        "('000426.SZ', DATE '2026-01-02', 10.0, 11.0, 9.0, 10.5, 1000, 'hithink', 'forward'),"
        "('000426.SZ', DATE '2026-01-05', 10.6, 11.2, 10.2, 11.0, 1200, 'hithink', 'forward')"
    )
    con.close()
    spec = {
        "table": "daily_bars",
        "start": "2026-01-02",
        "end": "2026-01-05",
        "source": "hithink",
        "adjust": "forward",
        "row_count": 2,
        "sha256": "0" * 64,
        "symbols": ["000426.SZ"],
    }
    connection = duckdb.connect(str(db), read_only=True)
    try:
        # Compute the correct digest over the live rows, then verify the legacy
        # path returns them - proving it queries the database, not an export.
        live_rows = module._canonical_slice_rows(connection, spec, label="stock slice")
        spec["sha256"] = module._canonical_json_digest(live_rows)
        rows = module._verify_slice(
            connection, spec, label="stock slice", project_root=tmp_path
        )
    finally:
        connection.close()
    assert [r[0] for r in rows] == ["000426.SZ", "000426.SZ"]


def test_export_slices_reanchors_manifest_to_immutable_artifacts(tmp_path):
    """export-slices rewrites the manifest to cite export files, not the DB."""
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    db = tmp_path / "data" / "panfeng.duckdb"
    db.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db))
    con.execute(
        """
        CREATE TABLE daily_bars (
            thscode VARCHAR, trade_date DATE, open DOUBLE, high DOUBLE,
            low DOUBLE, close DOUBLE, volume DOUBLE, source VARCHAR, adjust VARCHAR
        );
        CREATE TABLE index_daily_bars (
            thscode VARCHAR, trade_date DATE, open DOUBLE, high DOUBLE,
            low DOUBLE, close DOUBLE, volume DOUBLE, source VARCHAR, adjust VARCHAR
        );
        """
    )
    con.execute(
        "INSERT INTO daily_bars VALUES "
        "('000426.SZ', DATE '2026-01-02', 10.0, 11.0, 9.0, 10.5, 1000, 'hithink', 'forward'),"
        "('000426.SZ', DATE '2026-01-05', 10.6, 11.2, 10.2, 11.0, 1200, 'hithink', 'forward')"
    )
    con.execute(
        "INSERT INTO index_daily_bars VALUES "
        "('000001.SH', DATE '2026-01-02', 3000.0, 3010.0, 2990.0, 3005.0, 1e6, 'hithink', 'none')"
    )
    con.close()
    evidence_dir = tmp_path / "evidence"
    evidence_dir.mkdir()
    manifest = {
        "schema_version": 1,
        "purpose": "task7_forward_validation_input",
        "freeze_date": "2026-01-02",
        "evaluation_end": "2026-01-05",
        "database_path": "data/panfeng.duckdb",
        "digest_contract": {
            "algorithm": "sha256",
            "encoding": "canonical-json-array",
            "columns": [
                "thscode",
                "trade_date",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "source",
                "adjust",
            ],
            "ordering": ["thscode", "trade_date"],
            "date_encoding": "ISO-8601",
        },
        "stock_slice": {
            "table": "daily_bars",
            "start": "2026-01-02",
            "end": "2026-01-05",
            "source": "hithink",
            "adjust": "forward",
            "row_count": 2,
            "sha256": "0" * 64,
            "symbols": ["000426.SZ"],
        },
        "benchmark_slice": {
            "table": "index_daily_bars",
            "start": "2026-01-02",
            "end": "2026-01-05",
            "source": "hithink",
            "adjust": "none",
            "row_count": 1,
            "sha256": "0" * 64,
            "symbols": ["000001.SH"],
        },
        "combined_slice_sha256": "0" * 64,
    }
    manifest_path = evidence_dir / "input-slice-manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    updated = module.export_slices(
        manifest_path, project_root=tmp_path, export_dir=evidence_dir
    )
    assert updated["stock_slice"]["export_path"] == "evidence/stock-slice-export.json"
    assert "export_path" in updated["benchmark_slice"]
    # The export files exist and their digests match what the manifest cites.
    stock_export = evidence_dir / "stock-slice-export.json"
    bench_export = evidence_dir / "benchmark-slice-export.json"
    assert stock_export.is_file() and bench_export.is_file()
    assert (
        hashlib.sha256(stock_export.read_bytes()).hexdigest()
        == updated["stock_slice"]["sha256"]
    )
    # Re-verifying the re-anchored manifest reads the exports, not the DB.
    connection = duckdb.connect(str(db), read_only=True)
    try:
        stock_rows = module._verify_slice(
            connection,
            updated["stock_slice"],
            label="stock slice",
            project_root=tmp_path,
        )
        benchmark_rows = module._verify_slice(
            connection,
            updated["benchmark_slice"],
            label="benchmark slice",
            project_root=tmp_path,
        )
    finally:
        connection.close()
    assert len(stock_rows) == 2 and len(benchmark_rows) == 1
    assert (
        module._canonical_json_digest([stock_rows, benchmark_rows])
        == updated["combined_slice_sha256"]
    )


def test_task7_forward_watchlist_is_independent_of_default_pool(tmp_path):
    """Expanding the default watchlist must not invalidate task7-forward.

    Regression for TODO 343. The frozen evaluation's watchlist is now an
    independent local manifest frozen alongside the evidence, not
    configs/watchlist.yaml. So expanding or editing the default pool cannot
    change the digest the manifest cites, and reproduction still passes.
    """
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    repo_root = Path(__file__).resolve().parents[1]
    evidence_dir = repo_root / "docs/v2/implementation-plan/evidence/task7-forward"
    manifest_path = evidence_dir / "input-slice-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    # The frozen evidence must not depend on the default config file.
    assert manifest["watchlist"]["path"] != "configs/watchlist.yaml"
    independent_path = repo_root / manifest["watchlist"]["path"]
    assert independent_path.is_file()

    stock_symbols = set(manifest["stock_slice"]["symbols"])
    # Real project: the frozen watchlist still verifies.
    module._verify_watchlist(
        manifest["watchlist"],
        stock_symbols=stock_symbols,
        project_root=repo_root,
    )

    # Build a temp project where the DEFAULT pool is expanded, but the
    # independent frozen watchlist and manifest are copied verbatim.
    proj = tmp_path / "proj"
    (proj / "configs").mkdir(parents=True)
    frozen_rel = Path(manifest["watchlist"]["path"])
    (proj / frozen_rel).parent.mkdir(parents=True, exist_ok=True)
    # Expanded default pool: extra symbols injected into every group.
    (proj / "configs" / "watchlist.yaml").write_text(
        "metals:\n"
        "  - 000603.SZ\n  - 000426.SZ\n  - 601899.SH\n  - 999001.SZ\n  - 999002.SZ\n"
        "technology_holdings:\n"
        "  - 002185.SZ\n  - 600183.SH\n  - 600584.SH\n  - 002156.SZ\n  - 999003.SZ\n"
        "communication_liquid_cooling:\n"
        "  - 002837.SZ\n  - 999004.SZ\n",
        encoding="utf-8",
    )
    # Copy the independent frozen watchlist verbatim.
    (proj / frozen_rel).write_bytes(independent_path.read_bytes())
    # Copy the manifest verbatim into the same evidence directory.
    copied_manifest_path = proj / frozen_rel.parent / "input-slice-manifest.json"
    copied_manifest_path.write_bytes(manifest_path.read_bytes())

    copied = json.loads(copied_manifest_path.read_text(encoding="utf-8"))
    # Even with the default pool expanded, the frozen watchlist verifies
    # because the manifest reads the independent file, not configs/watchlist.yaml.
    module._verify_watchlist(
        copied["watchlist"],
        stock_symbols=stock_symbols,
        project_root=proj,
    )


def test_lifecycle_cli_rejects_manifest_strategy_version_drift(tmp_path, capsys):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _lifecycle_cli_sources(tmp_path)
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    manifest["strategy_reports"]["ma5_pullback_right_side"]["strategy_version"] = (
        "9.9.9"
    )
    manifest_path = tmp_path / "version-drift.json"
    _dump(manifest_path, manifest)

    exit_code = module.main(
        [
            "--input-manifest",
            str(manifest_path),
            "--backtest-report",
            str(paths["backtest"]),
            "--oos-report",
            str(paths["oos"]),
            "--paper-report",
            str(paths["paper"]),
            "--output",
            str(tmp_path / "lifecycle"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert "validation manifest strategy version mismatch" in capsys.readouterr().err


def test_lifecycle_rejects_empty_daily_inventory_for_promotable_scope(tmp_path, capsys):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _promotable_lifecycle_cli_sources(tmp_path)
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    manifest["daily_monitoring_reports"] = []
    _dump(paths["manifest"], manifest)

    exit_code = module.main(
        [
            "--input-manifest",
            str(paths["manifest"]),
            *_preregistration_cli_args(paths),
            "--backtest-report",
            str(paths["backtest"]),
            "--oos-report",
            str(paths["oos"]),
            "--paper-report",
            str(paths["paper"]),
            "--output",
            str(tmp_path / "lifecycle"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert "daily monitoring reports are required" in capsys.readouterr().err


def test_lifecycle_rejects_legacy_promotable_scope_without_preregistration(
    tmp_path, capsys
):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _promotable_lifecycle_cli_sources(tmp_path)
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    manifest.pop("preregistration_artifact")
    manifest["strategy_reports"]["ma5_pullback_right_side"].pop(
        "preregistration_artifact"
    )
    _dump(paths["manifest"], manifest)

    exit_code = module.main(
        [
            "--input-manifest",
            str(paths["manifest"]),
            "--backtest-report",
            str(paths["backtest"]),
            "--oos-report",
            str(paths["oos"]),
            "--paper-report",
            str(paths["paper"]),
            "--output",
            str(tmp_path / "lifecycle"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert "legacy validation manifest must be aggregate" in capsys.readouterr().err


def test_lifecycle_reads_each_primary_source_once(
    tmp_path, capsys, monkeypatch: pytest.MonkeyPatch
):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _lifecycle_cli_sources(tmp_path)
    tracked = {
        paths["backtest"].resolve(): 0,
        paths["oos"].resolve(): 0,
        paths["paper"].resolve(): 0,
    }
    original = Path.read_bytes

    def read_bytes(path: Path) -> bytes:
        resolved = path.resolve()
        if resolved in tracked:
            tracked[resolved] += 1
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)

    exit_code = module.main(
        [
            "--input-manifest",
            str(paths["manifest"]),
            "--backtest-report",
            str(paths["backtest"]),
            "--oos-report",
            str(paths["oos"]),
            "--paper-report",
            str(paths["paper"]),
            "--output",
            str(tmp_path / "lifecycle"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 0
    assert capsys.readouterr().err == ""
    assert tracked == {path: 1 for path in tracked}


@pytest.mark.parametrize(
    ("trade_date", "expected_error"),
    [
        ("2026-09-02", "after freeze_date"),
        ("2026-09-05", "on or before evaluation_end"),
    ],
)
def test_lifecycle_rejects_daily_report_outside_validation_window(
    trade_date, expected_error, tmp_path, capsys
):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _lifecycle_cli_sources(tmp_path)
    report_id = f"{trade_date}-close-20260905T080000000000Z"
    daily_path = (
        tmp_path / "data" / "reports" / "daily" / trade_date / report_id / "report.json"
    )
    _dump(
        daily_path,
        _daily_inventory_report(report_id=report_id, trade_date=trade_date),
    )
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    manifest["daily_monitoring_reports"] = [
        {
            "path": str(daily_path.relative_to(tmp_path)),
            "sha256": hashlib.sha256(daily_path.read_bytes()).hexdigest(),
            "report_id": report_id,
            "trade_date": trade_date,
            "decision_status": "ready",
            "executable_action_count": 0,
        }
    ]
    _dump(paths["manifest"], manifest)

    exit_code = module.main(
        [
            "--input-manifest",
            str(paths["manifest"]),
            "--backtest-report",
            str(paths["backtest"]),
            "--oos-report",
            str(paths["oos"]),
            "--paper-report",
            str(paths["paper"]),
            "--output",
            str(tmp_path / "lifecycle"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert expected_error in capsys.readouterr().err


@pytest.mark.parametrize(
    ("field_path", "replacement", "expected_error"),
    [
        (("digest_contract", "columns"), ["thscode"], "digest contract is invalid"),
        (("stock_slice", "start"), "2025-01-03", "stock slice row count mismatch"),
        (("stock_slice", "row_count"), 999, "stock slice row count mismatch"),
        (("stock_slice", "sha256"), "0" * 64, "stock slice digest mismatch"),
        (
            ("benchmark_slice", "row_count"),
            999,
            "benchmark slice row count mismatch",
        ),
        (
            ("benchmark_slice", "sha256"),
            "0" * 64,
            "benchmark slice digest mismatch",
        ),
        (("combined_slice_sha256",), "0" * 64, "combined slice digest mismatch"),
        (("watchlist", "sha256"), "0" * 64, "watchlist hash mismatch"),
        (("watchlist", "groups"), ["unknown_group"], "watchlist group mismatch"),
        (
            ("raw_source_hashes_at_evaluation_end", "600000.SH"),
            "sha256:" + "0" * 64,
            "raw source provenance mismatch",
        ),
        (("database_path",), "../outside.duckdb", "database path escapes project root"),
    ],
)
def test_lifecycle_cli_rejects_manifest_provenance_drift(
    field_path, replacement, expected_error, tmp_path, capsys
):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _lifecycle_cli_sources(tmp_path)
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    _set_nested(manifest, field_path, replacement)
    manifest_path = tmp_path / "drifted-manifest.json"
    _dump(manifest_path, manifest)

    exit_code = module.main(
        [
            "--input-manifest",
            str(manifest_path),
            "--backtest-report",
            str(paths["backtest"]),
            "--oos-report",
            str(paths["oos"]),
            "--paper-report",
            str(paths["paper"]),
            "--output",
            str(tmp_path / "lifecycle"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert expected_error in capsys.readouterr().err


def test_lifecycle_cli_rejects_tampered_raw_source_file(tmp_path, capsys):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _lifecycle_cli_sources(tmp_path)
    raw_path = tmp_path / "data" / "raw" / "hithink" / "stock.json"
    raw_path.write_text("tampered\n", encoding="utf-8")

    exit_code = module.main(
        [
            "--input-manifest",
            str(paths["manifest"]),
            "--backtest-report",
            str(paths["backtest"]),
            "--oos-report",
            str(paths["oos"]),
            "--paper-report",
            str(paths["paper"]),
            "--output",
            str(tmp_path / "lifecycle"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert "raw source file digest mismatch" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("field", "replacement", "expected_error"),
    [
        ("sha256", "0" * 64, "daily monitoring report hash mismatch"),
        ("report_id", "other-report", "daily monitoring report path mismatch"),
        ("trade_date", "2026-09-03", "daily monitoring report path mismatch"),
        ("decision_status", "blocked", "daily monitoring report status mismatch"),
        (
            "executable_action_count",
            1,
            "daily monitoring executable action count mismatch",
        ),
    ],
)
def test_lifecycle_cli_rejects_daily_monitoring_manifest_drift(
    field, replacement, expected_error, tmp_path, capsys
):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _lifecycle_cli_sources(tmp_path)
    report_id = "2026-09-04-intraday-20260904T063346046634Z"
    report_path = (
        tmp_path
        / "data"
        / "reports"
        / "daily"
        / "2026-09-04"
        / report_id
        / "report.json"
    )
    _dump(
        report_path,
        _daily_inventory_report(report_id=report_id, trade_date="2026-09-04"),
    )
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    entry = {
        "path": f"data/reports/daily/2026-09-04/{report_id}/report.json",
        "report_id": report_id,
        "trade_date": "2026-09-04",
        "sha256": hashlib.sha256(report_path.read_bytes()).hexdigest(),
        "decision_status": "ready",
        "executable_action_count": 0,
    }
    entry[field] = replacement
    manifest["daily_monitoring_reports"] = [entry]
    manifest_path = tmp_path / "monitoring-drift.json"
    _dump(manifest_path, manifest)

    exit_code = module.main(
        [
            "--input-manifest",
            str(manifest_path),
            "--backtest-report",
            str(paths["backtest"]),
            "--oos-report",
            str(paths["oos"]),
            "--paper-report",
            str(paths["paper"]),
            "--output",
            str(tmp_path / "lifecycle"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert expected_error in capsys.readouterr().err


def test_lifecycle_cli_rejects_backtest_start_drift(tmp_path, capsys):
    module = __import__("tools.lifecycle_report", fromlist=["main"])
    paths = _lifecycle_cli_sources(tmp_path)
    backtest = json.loads(paths["backtest"].read_text(encoding="utf-8"))
    backtest_data = cast(dict[str, object], backtest["data"])
    backtest_data["start"] = "2025-01-03"
    _dump(paths["backtest"], backtest)
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    manifest["strategy_reports"]["ma5_pullback_right_side"]["backtest"]["sha256"] = (
        hashlib.sha256(paths["backtest"].read_bytes()).hexdigest()
    )
    manifest_path = tmp_path / "backtest-start-drift.json"
    _dump(manifest_path, manifest)

    exit_code = module.main(
        [
            "--input-manifest",
            str(manifest_path),
            "--backtest-report",
            str(paths["backtest"]),
            "--oos-report",
            str(paths["oos"]),
            "--paper-report",
            str(paths["paper"]),
            "--output",
            str(tmp_path / "lifecycle"),
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert (
        "backtest input does not match validation manifest" in capsys.readouterr().err
    )


def test_aggregate_scope_never_promotes_high_counts():
    decision = _decision_report(report_id="aggregate-scope")
    paper = build_paper_report_from_decision_reports(
        (decision,),
        settlement_reports=(_settlement_report(decision),),
    )
    backtest = _lifecycle_artifact(
        mode="backtest", report_id="backtest", trades=100, profitable_samples=2
    )
    oos = _lifecycle_artifact(mode="oos", report_id="oos", trades=100)
    for artifact in (backtest, oos):
        body = {
            key: value for key, value in artifact.items() if key != "artifact_digest"
        }
        body["validation_scope"] = {
            "kind": "aggregate",
            "promotion_eligible": False,
        }
        artifact.clear()
        artifact.update(_with_digest(body))

    result = evaluate_lifecycle_artifacts(
        backtest_report=backtest,
        oos_report=oos,
        paper_report=paper,
        policy=LifecyclePolicy(
            min_backtest_trades=1,
            min_oos_trades=1,
            min_paper_trades=1,
            min_profitable_samples=1,
        ),
    )

    assert result.status == "candidate"
    assert "aggregate_lifecycle_scope_not_promotable" in result.reason_codes


def test_empty_system_daily_inventory_is_not_strategy_paper_evidence():
    paper = build_empty_paper_report_from_manifest(
        {
            "config": {
                "strategy_id": "ma5_pullback_right_side",
                "strategy_version": "1.0.0",
                "freeze_date": "2026-09-02",
            },
            "orders": [],
            "source_inventory": [
                {
                    "report_id": "daily-1",
                    "trade_date": "2026-09-03",
                    "artifact_digest": "sha256:" + "a" * 64,
                    "classification": "monitored_no_signal",
                }
            ],
        },
        input_manifest_hash="sha256:" + "b" * 64,
    )
    result = evaluate_lifecycle_artifacts(
        backtest_report=_lifecycle_artifact(
            mode="backtest", report_id="backtest", trades=100, profitable_samples=2
        ),
        oos_report=_lifecycle_artifact(mode="oos", report_id="oos", trades=100),
        paper_report=paper,
        policy=LifecyclePolicy(
            min_backtest_trades=1,
            min_oos_trades=1,
            min_paper_trades=1,
            min_profitable_samples=1,
        ),
    )

    assert paper["paper_evidence_scope"] == {
        "kind": "system_daily_report_inventory",
        "strategy_attribution": "unavailable",
    }
    assert paper["strategy_identity"] is None
    assert result.status == "candidate"
    assert result.metrics["paper_trades"] == 0
    assert result.metrics["paper_inventory"] == 1
    assert "paper_system_inventory_not_strategy_attributed" in result.reason_codes


def test_registered_empty_inventory_uses_dynamic_freeze_without_counting_trade():
    root = Path(__file__).resolve().parents[1]
    binding = load_preregistration_binding(
        "docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json",
        project_root=root,
    )
    paper = build_empty_paper_report_from_manifest(
        {
            "config": {
                "strategy_id": binding.strategy_id,
                "strategy_version": binding.strategy_version,
                "freeze_date": binding.freeze_date.isoformat(),
            },
            "orders": [],
            "source_inventory": [
                {
                    "report_id": "2026-09-10-close-example",
                    "trade_date": "2026-09-10",
                    "artifact_digest": "sha256:" + "a" * 64,
                    "classification": "monitored_no_signal",
                }
            ],
        },
        input_manifest_hash="sha256:" + "b" * 64,
        preregistration_artifact=binding.reference(),
    )

    assert paper["strategy_identity"] == {
        "strategy_id": binding.strategy_id,
        "strategy_version": binding.strategy_version,
    }
    assert paper["lifecycle_scope"] == dict(binding.lifecycle_scope)
    assert paper["preregistration_artifact"] == binding.reference()
    assert paper["promotion_paper_trade_count"] == 0
    assert paper_report_source_chain_valid(paper) is True


def test_lifecycle_exposes_non_promotable_paper_outcome_counts():
    decisions = tuple(
        _decision_report(report_id=f"paper-{name}")
        for name in ("pending", "ambiguous", "missed", "blocked", "invalid")
    )
    settlements = (
        _settlement_report(decisions[1], outcome="ambiguous"),
        _settlement_report(decisions[2], outcome="missed"),
    )
    paper = build_paper_report_from_decision_reports(
        decisions, settlement_reports=settlements
    )
    observations = cast(list[dict[str, object]], paper["observations"])
    by_report_id = {
        cast(dict[str, object], item["source_decision"])["report_id"]: item
        for item in observations
    }
    by_report_id["paper-blocked"]["classification"] = "data_blocked"
    by_report_id["paper-invalid"]["classification"] = "invalid"
    paper = _with_digest(
        {key: value for key, value in paper.items() if key != "artifact_digest"}
    )

    result = evaluate_lifecycle_artifacts(
        backtest_report=_lifecycle_artifact(
            mode="backtest", report_id="backtest", trades=100, profitable_samples=2
        ),
        oos_report=_lifecycle_artifact(mode="oos", report_id="oos", trades=100),
        paper_report=paper,
    )

    assert result.metrics["paper_pending"] == 1
    assert result.metrics["paper_ambiguous"] == 1
    assert result.metrics["paper_missed"] == 1
    assert result.metrics["paper_blocked"] == 1
    assert result.metrics["paper_invalid"] == 1


def test_source_inventory_boundary_is_dynamic_not_hardcoded():
    """新绑定的新冻结日必须生效：旧冻结日之后的日期也可以是 pre-boundary。"""
    from datetime import date

    from panfeng.validation.paper_evidence import (
        FORWARD_FREEZE_DATE,
        _source_inventory,
    )

    assert FORWARD_FREEZE_DATE == date(2026, 9, 2)
    row = {
        "report_id": "daily-1",
        "trade_date": "2026-09-10",
        "artifact_digest": "sha256:" + "a" * 64,
        "classification": "monitored_no_signal",
    }
    # 2026-09-10 在旧冻结日之后、但在新绑定冻结日（2026-09-12）之前：
    # 必须按新边界拒绝，而不是按硬编码旧日期放过。
    with pytest.raises(ValueError, match="post-freeze"):
        _source_inventory([row], boundary=date(2026, 9, 12))
    accepted = _source_inventory(
        [{**row, "trade_date": "2026-09-15"}], boundary=date(2026, 9, 12)
    )
    assert accepted[0]["trade_date"] == "2026-09-15"
