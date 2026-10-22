from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
from concurrent.futures import ThreadPoolExecutor

import duckdb
import pytest

from panfeng.backtesting.engine import strategy_code_identity
from panfeng.reports.decision_bundle import build_decision_bundle
from panfeng.validation.paper_evidence import build_empty_paper_report_from_manifest
from panfeng.validation.preregistration import load_preregistration_binding
from panfeng.validation.paper_evidence import build_paper_report_from_decision_reports
from tools import scoped_promotion


FREEZE_DATE = "2026-09-08"
EVALUATION_END = "2026-09-09"
POST_CLOSE = datetime(2026, 9, 8, 7, 31, tzinfo=timezone.utc)
NEXT_POST_CLOSE = datetime(2026, 9, 9, 7, 31, tzinfo=timezone.utc)


def test_registered_empty_inventory_is_valid_scoped_paper_input(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    binding = load_preregistration_binding(
        "docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json",
        project_root=root,
    )
    manifest: dict[str, object] = {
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
    }
    raw = json.dumps(
        manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    paper = build_empty_paper_report_from_manifest(
        manifest,
        input_manifest_hash="sha256:" + hashlib.sha256(raw).hexdigest(),
        preregistration_artifact=binding.reference(),
    )
    source = scoped_promotion.SourceJson(
        path=tmp_path / "paper-manifest.json",
        raw=raw,
        sha256=hashlib.sha256(raw).hexdigest(),
        payload=manifest,
    )

    scoped_promotion._validate_paper_sources(
        paper_input_source=source,
        paper_input=manifest,
        paper=paper,
        binding=binding,
    )

    assert paper["promotion_paper_trade_count"] == 0


def _json_bytes(payload: object) -> bytes:
    return (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode()


def _dump(path: Path, payload: object) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = _json_bytes(payload)
    path.write_bytes(raw)
    return raw


def _commit_preregistration(path: Path) -> str:
    root = path.parents[1]
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(
        ["git", "config", "user.email", "tests@example.com"], cwd=root, check=True
    )
    subprocess.run(["git", "config", "user.name", "Tests"], cwd=root, check=True)
    subprocess.run(["git", "add", path.relative_to(root)], cwd=root, check=True)
    env = {
        **os.environ,
        "GIT_AUTHOR_DATE": "2026-09-08T15:09:11+08:00",
        "GIT_COMMITTER_DATE": "2026-09-08T15:09:11+08:00",
    }
    subprocess.run(
        ["git", "commit", "-qm", "anchor preregistration"],
        cwd=root,
        env=env,
        check=True,
    )
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        text=True,
        capture_output=True,
        check=True,
    ).stdout.strip()


def _preregistration_payload() -> dict[str, object]:
    return {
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
        "registration_date": FREEZE_DATE,
        "evidence_boundary": {
            "freeze_date": FREEZE_DATE,
            "forward_start_after": FREEZE_DATE,
        },
    }


def _setup_project(tmp_path: Path) -> dict[str, Path]:
    watchlist = tmp_path / "configs" / "watchlist.yaml"
    watchlist.parent.mkdir(parents=True)
    watchlist.write_text(
        "group_a:\n  - 600000.SH\ngroup_b:\n  - 000001.SZ\n",
        encoding="utf-8",
    )
    preregistration = tmp_path / "docs" / "preregistration.json"
    _dump(preregistration, _preregistration_payload())
    _commit_preregistration(preregistration)
    backtest = tmp_path / "evidence" / "backtest" / "report.json"
    _dump(
        backtest,
        {
            "schema_version": 2,
            "research_only": True,
            "strategy": "ma5_pullback_right_side",
            "strategy_version": "1.0.0",
            "strategy_code": strategy_code_identity("ma5_pullback_right_side"),
            "strategy_params": {"allowed_market_regimes": ["trend", "range"]},
            "assumptions": {"allowed_market_regimes": ["trend", "range"]},
            "performance": {"trade_count": 0},
            "by_regime": {
                "trend": {"trade_count": 0},
                "range": {"trade_count": 0},
                "weak": {"trade_count": 0},
            },
            "data": {
                "start": "2025-01-02",
                "end": FREEZE_DATE,
                "source": "hithink",
                "adjust": "forward",
            },
            "tradable_symbols": ["000001.SZ", "600000.SH"],
        },
    )
    db = tmp_path / "data" / "panfeng.duckdb"
    db.parent.mkdir(parents=True)
    raw_dir = tmp_path / "data" / "raw" / "hithink"
    rows = {
        "600000.SH": (10.0, 11.0),
        "000001.SZ": (20.0, 21.0),
        "000001.SH": (3000.0, 3010.0),
    }
    connection = duckdb.connect(str(db))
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
        connection.execute(
            """
            CREATE TABLE fact_provenance (
              thscode VARCHAR, asset_type VARCHAR, data_kind VARCHAR,
              source VARCHAR, checked_at TIMESTAMP, data_date DATE,
              effective_adjust VARCHAR, raw_path VARCHAR,
              raw_content_hash VARCHAR, reason_codes_json VARCHAR
            )
            """
        )
        for symbol, (first, second) in rows.items():
            table = "index_daily_bars" if symbol == "000001.SH" else "daily_bars"
            adjust = "none" if table == "index_daily_bars" else "forward"
            connection.executemany(
                f"INSERT INTO {table} VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        symbol,
                        "2025-01-02",
                        first,
                        first,
                        first,
                        first,
                        100,
                        "hithink",
                        adjust,
                    ),
                    (
                        symbol,
                        FREEZE_DATE,
                        second,
                        second,
                        second,
                        second,
                        200,
                        "hithink",
                        adjust,
                    ),
                    (
                        symbol,
                        EVALUATION_END,
                        second + 1,
                        second + 1,
                        second + 1,
                        second + 1,
                        300,
                        "hithink",
                        adjust,
                    ),
                ],
            )
            raw_path = raw_dir / f"{symbol}-{FREEZE_DATE}.json"
            raw = _dump(raw_path, {"symbol": symbol, "data_date": FREEZE_DATE})
            connection.execute(
                "INSERT INTO fact_provenance VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    symbol,
                    "index" if table == "index_daily_bars" else "stock",
                    "daily_history",
                    "hithink",
                    POST_CLOSE.replace(tzinfo=None),
                    FREEZE_DATE,
                    adjust,
                    str(raw_path),
                    "sha256:" + hashlib.sha256(raw).hexdigest(),
                    "[]",
                ],
            )
    finally:
        connection.close()
    return {
        "watchlist": watchlist,
        "preregistration": preregistration,
        "backtest": backtest,
        "db": db,
        "freeze": tmp_path / "evidence" / "freeze.json",
    }


def _add_forward_provenance(paths: dict[str, Path]) -> None:
    raw_dir = paths["db"].parent / "raw" / "hithink"
    connection = duckdb.connect(str(paths["db"]))
    try:
        for symbol in ("600000.SH", "000001.SZ", "000001.SH"):
            raw_path = raw_dir / f"{symbol}-{EVALUATION_END}.json"
            raw = _dump(raw_path, {"symbol": symbol, "data_date": EVALUATION_END})
            connection.execute(
                "INSERT INTO fact_provenance VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    symbol,
                    "index" if symbol == "000001.SH" else "stock",
                    "daily_history",
                    "hithink",
                    NEXT_POST_CLOSE.replace(tzinfo=None),
                    EVALUATION_END,
                    "none" if symbol == "000001.SH" else "forward",
                    str(raw_path),
                    "sha256:" + hashlib.sha256(raw).hexdigest(),
                    "[]",
                ],
            )
    finally:
        connection.close()


def _freeze_args(paths: dict[str, Path]) -> list[str]:
    return [
        "freeze",
        "--db",
        str(paths["db"]),
        "--watchlist",
        str(paths["watchlist"]),
        "--watchlist-groups",
        "group_a,group_b",
        "--benchmark-symbol",
        "000001.SH",
        "--preregistration-artifact",
        str(paths["preregistration"]),
        "--backtest-report",
        str(paths["backtest"]),
        "--output",
        str(paths["freeze"]),
    ]


def test_preregister_is_idempotent_and_conflicts_fail_closed(tmp_path: Path) -> None:
    output = tmp_path / "docs" / "preregistration.json"
    args = [
        "preregister",
        "--strategy",
        "ma5_pullback_right_side",
        "--strategy-version",
        "1.0.0",
        "--market-regime",
        "trend_or_range",
        "--sector-stage",
        "not_applicable",
        "--setup",
        "ma5_pullback_right_side",
        "--position",
        "starter_only",
        "--registration-date",
        FREEZE_DATE,
        "--freeze-date",
        FREEZE_DATE,
        "--output",
        str(output),
    ]

    assert scoped_promotion.main(args, project_root=tmp_path) == 0
    before = output.read_bytes()
    assert scoped_promotion.main(args, project_root=tmp_path) == 0
    assert output.read_bytes() == before
    conflicting = [*args]
    conflicting[conflicting.index("starter_only")] = "full_position"
    assert scoped_promotion.main(conflicting, project_root=tmp_path) == 1
    assert output.read_bytes() == before


def test_freeze_writes_complete_immutable_manifest(tmp_path: Path) -> None:
    paths = _setup_project(tmp_path)

    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 0
    )
    raw = paths["freeze"].read_bytes()
    manifest = json.loads(raw)
    assert manifest["purpose"] == "task7_scoped_promotion_freeze"
    assert (
        manifest["preregistration_artifact"]["sha256"]
        == hashlib.sha256(paths["preregistration"].read_bytes()).hexdigest()
    )
    assert manifest["watchlist"]["groups"] == ["group_a", "group_b"]
    assert manifest["stock_slice"]["symbols"] == ["000001.SZ", "600000.SH"]
    assert manifest["stock_slice"]["row_count"] == 4
    assert manifest["benchmark_slice"]["row_count"] == 2
    assert len(manifest["combined_slice_sha256"]) == 64
    assert set(manifest["raw_source_provenance_at_freeze"]) == {
        "000001.SH",
        "000001.SZ",
        "600000.SH",
    }
    assert manifest["backtest"]["allowed_market_regimes"] == ["trend", "range"]
    assert manifest["preregistration_artifact"]["git_commit_sha"]
    assert manifest["preregistration_artifact"]["git_commit_time"] == (
        "2026-09-08T15:09:11+08:00"
    )
    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 0
    )
    assert paths["freeze"].read_bytes() == raw


def test_freeze_rejects_execution_before_market_close(tmp_path: Path) -> None:
    paths = _setup_project(tmp_path)
    before_close = datetime(2026, 9, 8, 6, 59, tzinfo=timezone.utc)

    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=before_close
        )
        == 1
    )
    assert not paths["freeze"].exists()


def test_freeze_immutable_conflict_preserves_original_bytes(tmp_path: Path) -> None:
    paths = _setup_project(tmp_path)
    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 0
    )
    before = paths["freeze"].read_bytes()
    connection = duckdb.connect(str(paths["db"]))
    try:
        connection.execute(
            "UPDATE daily_bars SET close = close + 1 WHERE trade_date = ? AND thscode = '600000.SH'",
            [FREEZE_DATE],
        )
    finally:
        connection.close()

    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 1
    )
    assert paths["freeze"].read_bytes() == before


@pytest.mark.parametrize(
    "attack",
    [
        "intraday",
        "missing_raw",
        "raw_escape",
        "hash_drift",
        "reason_codes",
        "missing_symbol",
    ],
)
def test_freeze_rejects_invalid_provenance_without_writing(
    tmp_path: Path, attack: str
) -> None:
    paths = _setup_project(tmp_path)
    outside: Path | None = None
    connection = duckdb.connect(str(paths["db"]))
    try:
        if attack == "intraday":
            connection.execute(
                "UPDATE fact_provenance SET checked_at = ? WHERE data_date = ?",
                [datetime(2026, 9, 8, 7, 0), FREEZE_DATE],
            )
        elif attack == "reason_codes":
            connection.execute(
                "UPDATE fact_provenance SET reason_codes_json = '[\"partial\"]' WHERE data_date = ? AND thscode = '600000.SH'",
                [FREEZE_DATE],
            )
        elif attack == "missing_symbol":
            connection.execute(
                "DELETE FROM fact_provenance WHERE data_date = ? AND thscode = '600000.SH'",
                [FREEZE_DATE],
            )
        else:
            row = connection.execute(
                "SELECT raw_path FROM fact_provenance WHERE data_date = ? AND thscode = '600000.SH'",
                [FREEZE_DATE],
            ).fetchone()
            assert row is not None
            raw_path = Path(row[0])
            if attack == "missing_raw":
                raw_path.unlink()
            elif attack == "raw_escape":
                outside = tmp_path.parent / f"{tmp_path.name}-raw.json"
                outside.write_bytes(raw_path.read_bytes())
                connection.execute(
                    "UPDATE fact_provenance SET raw_path = ? WHERE data_date = ? AND thscode = '600000.SH'",
                    [str(outside), FREEZE_DATE],
                )
            elif attack == "hash_drift":
                raw_path.write_text("changed", encoding="utf-8")
    finally:
        connection.close()
    try:
        assert (
            scoped_promotion.main(
                _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
            )
            == 1
        )
        assert not paths["freeze"].exists()
    finally:
        if outside is not None:
            outside.unlink(missing_ok=True)


def test_freeze_rejects_backtest_artifact_drift_and_incomplete_bars(
    tmp_path: Path,
) -> None:
    paths = _setup_project(tmp_path)
    report = json.loads(paths["backtest"].read_text())
    report["tradable_symbols"] = ["600000.SH"]
    _dump(paths["backtest"], report)

    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 1
    )
    assert not paths["freeze"].exists()


def test_freeze_rejects_persisted_regime_counts_outside_scope(tmp_path: Path) -> None:
    paths = _setup_project(tmp_path)
    report = json.loads(paths["backtest"].read_text())
    report["performance"]["trade_count"] = 1
    report["by_regime"]["weak"]["trade_count"] = 1
    _dump(paths["backtest"], report)

    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 1
    )
    assert not paths["freeze"].exists()


def test_freeze_rejects_backtest_without_persisted_strategy_version(
    tmp_path: Path,
) -> None:
    paths = _setup_project(tmp_path)
    report = json.loads(paths["backtest"].read_text())
    report.pop("strategy_version")
    _dump(paths["backtest"], report)

    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 1
    )
    assert not paths["freeze"].exists()


def test_conflicting_concurrent_immutable_writers_never_overwrite(
    tmp_path: Path,
) -> None:
    output = tmp_path / "evidence" / "artifact.json"

    def write(raw: bytes) -> str:
        try:
            scoped_promotion._write_immutable(output, raw)
        except ValueError:
            return "conflict"
        return "written"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, (b"first\n", b"second\n")))

    assert sorted(results) == ["conflict", "written"]
    assert output.read_bytes() in {b"first\n", b"second\n"}


def _forward_sources(tmp_path: Path) -> dict[str, Path]:
    oos = tmp_path / "evidence" / "forward" / "oos" / "report.json"
    paper_input = tmp_path / "evidence" / "forward" / "paper-input.json"
    paper = tmp_path / "evidence" / "forward" / "paper" / "report.json"
    daily = (
        tmp_path
        / "data"
        / "reports"
        / "daily"
        / EVALUATION_END
        / f"{EVALUATION_END}-close-20260909T080000000000Z"
        / "report.json"
    )
    common = {
        "schema_version": 2,
        "research_only": True,
        "strategy": "ma5_pullback_right_side",
        "strategy_version": "1.0.0",
        "strategy_code": strategy_code_identity("ma5_pullback_right_side"),
        "strategy_params": {"allowed_market_regimes": ["trend", "range"]},
        "assumptions": {
            "allowed_market_regimes": ["trend", "range"],
            "t_plus_one": True,
            "next_bar_open_execution": True,
            "sealed_limit_rejection": True,
            "zero_volume_rejection": True,
        },
        "performance": {"trade_count": 0, "max_drawdown_pct": 0.0},
        "by_regime": {
            "trend": {"trade_count": 0},
            "range": {"trade_count": 0},
            "weak": {"trade_count": 0},
        },
        "tradable_symbols": ["000001.SZ", "600000.SH"],
    }
    _dump(
        oos,
        {
            "schema_version": 2,
            "research_only": True,
            "strategy": "ma5_pullback_right_side",
            "strategy_version": "1.0.0",
            "mode": "split",
            "segments": [
                {
                    **common,
                    "label": "in_sample",
                    "data": {
                        "start": "2025-01-02",
                        "end": FREEZE_DATE,
                        "source": "hithink",
                        "adjust": "forward",
                    },
                    "segment": {
                        "trading_start": "2025-01-02",
                        "data_start": "2025-01-02",
                        "data_end": FREEZE_DATE,
                    },
                    "closed_trades": [],
                },
                {
                    **common,
                    "label": "out_of_sample",
                    "strategy_params": {
                        "allowed_market_regimes": ["trend", "range"],
                        "trading_start": EVALUATION_END,
                    },
                    "data": {
                        "start": "2025-01-02",
                        "end": EVALUATION_END,
                        "source": "hithink",
                        "adjust": "forward",
                    },
                    "segment": {
                        "trading_start": EVALUATION_END,
                        "data_start": "2025-01-02",
                        "data_end": EVALUATION_END,
                    },
                    "closed_trades": [],
                },
            ],
        },
    )
    from panfeng.risk.action_plan import build_action_plan

    action = build_action_plan(
        action_plan_id="action:600000.SH:1",
        candidate_id="candidate:600000.SH:1",
        action="no_action",
        classification="watch_only",
        decision_status="ready",
        structure_stage="unknown",
        setup_type="unknown",
        risk_overlay="none",
        evidence_status="available",
        entry_band=None,
        no_chase=False,
        pressure=None,
        invalidation=None,
        position_precondition="flat",
        evidence_refs=("evidence:entry",),
    )
    decision = build_decision_bundle(
        report_id="decision-scoped-forward",
        input_manifest_hash="sha256:" + "1" * 64,
        status="ready",
        payload={
            "data_integrity": {"status": "ready", "reason_codes": []},
            "market_state": {"trade_date": EVALUATION_END, "status": "trend"},
            "sector_state": {"trade_date": EVALUATION_END, "status": "not_applicable"},
            "strategy_candidates": [
                {
                    "object_type": "strategy_candidate",
                    "candidate_id": "candidate:600000.SH:1",
                    "strategy_id": "ma5_pullback_right_side",
                    "strategy_version": "1.0.0",
                    "market_regime": "trend_or_range",
                    "sector_stage": "not_applicable",
                    "setup": "ma5_pullback_right_side",
                    "position": "starter_only",
                    "version": 2,
                }
            ],
            "position_actions": [action],
            "execution_plan": {
                "action_type": "no_action",
                "entry_band": [10.0, 10.5],
                "trigger_price": 10.0,
                "size": 100,
                "executable": False,
                "reason_codes": [],
            },
            "t1_plan": {"high_open": "hold"},
            "review_hooks": [
                {
                    "hook_id": "paper:forward",
                    "signal_at": f"{EVALUATION_END}T09:35:00+08:00",
                    "forward_window": {
                        "start": EVALUATION_END,
                        "end": EVALUATION_END,
                        "status": "pending",
                    },
                }
            ],
            "canonical_objects": [
                {
                    "object_type": "action_plan",
                    "object_id": action.action_plan_id,
                    "symbol": "600000.SH",
                    "version": 2,
                }
            ],
            "source_dates": {"signal": EVALUATION_END},
            "evidence_refs": ["#/strategy_candidates/0", "evidence:entry"],
            "transition_history": [],
            "account_constraints": {},
        },
    ).to_dict()
    paper_payload = build_paper_report_from_decision_reports((decision,))
    paper_input_payload = {
        "source_decisions": paper_payload["source_decisions"],
        "settlement_artifacts": paper_payload["settlement_artifacts"],
    }
    paper_input.parent.mkdir(parents=True, exist_ok=True)
    paper_input_raw = json.dumps(
        paper_input_payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    paper_input.write_bytes(paper_input_raw)
    assert paper_payload["input_manifest_hash"] == (
        "sha256:" + hashlib.sha256(paper_input_raw).hexdigest()
    )
    _dump(paper, paper_payload)
    _dump(
        daily,
        {
            "schema_version": 1,
            "report_type": "daily_decision_report",
            "research_only": True,
            "offline": True,
            "report_id": daily.parent.name,
            "trade_date": EVALUATION_END,
            "decision_status": "no_action",
            "final_actions": [],
        },
    )
    return {"oos": oos, "paper_input": paper_input, "paper": paper, "daily": daily}


def _validation_args(
    paths: dict[str, Path], sources: dict[str, Path], output: Path
) -> list[str]:
    return [
        "validation-manifest",
        "--freeze-manifest",
        str(paths["freeze"]),
        "--db",
        str(paths["db"]),
        "--evaluation-end",
        EVALUATION_END,
        "--oos-report",
        str(sources["oos"]),
        "--paper-input-manifest",
        str(sources["paper_input"]),
        "--paper-report",
        str(sources["paper"]),
        "--daily-report",
        str(sources["daily"]),
        "--output",
        str(output),
    ]


def test_validation_manifest_extends_freeze_without_mutating_it(tmp_path: Path) -> None:
    paths = _setup_project(tmp_path)
    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 0
    )
    freeze_before = paths["freeze"].read_bytes()
    _add_forward_provenance(paths)
    sources = _forward_sources(tmp_path)
    output = tmp_path / "evidence" / "forward" / "input-slice-manifest.json"

    assert (
        scoped_promotion.main(
            _validation_args(paths, sources, output), project_root=tmp_path
        )
        == 0
    )
    manifest = json.loads(output.read_text())
    assert paths["freeze"].read_bytes() == freeze_before
    assert manifest["purpose"] == "task7_forward_validation_input"
    assert manifest["evaluation_end"] == EVALUATION_END
    assert manifest["stock_slice"]["row_count"] == 6
    entry = manifest["strategy_reports"]["ma5_pullback_right_side"]
    assert entry["scope"]["promotion_eligible"] is True
    assert entry["backtest"] == {
        "path": "evidence/backtest/report.json",
        "sha256": hashlib.sha256(paths["backtest"].read_bytes()).hexdigest(),
    }
    assert entry["oos"]["path"] == "evidence/forward/oos/report.json"
    assert entry["paper_input_manifest"]["path"] == (
        "evidence/forward/paper-input.json"
    )
    assert entry["paper_report"]["path"] == "evidence/forward/paper/report.json"
    assert manifest["daily_monitoring_reports"][0]["report_id"] == (
        sources["daily"].parent.name
    )


def test_validation_manifest_requires_daily_monitoring_evidence(tmp_path: Path) -> None:
    paths = _setup_project(tmp_path)
    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 0
    )
    _add_forward_provenance(paths)
    sources = _forward_sources(tmp_path)
    output = tmp_path / "evidence" / "forward" / "input-slice-manifest.json"
    args = _validation_args(paths, sources, output)
    daily_index = args.index("--daily-report")
    del args[daily_index : daily_index + 2]

    assert scoped_promotion.main(args, project_root=tmp_path) == 1
    assert not output.exists()


def test_backtest_descriptor_uses_the_same_bytes_that_were_validated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = _setup_project(tmp_path)
    original = Path.read_bytes
    reads = 0

    def read_bytes(path: Path) -> bytes:
        nonlocal reads
        raw = original(path)
        if path.resolve() == paths["backtest"].resolve():
            reads += 1
            if reads > 1:
                return raw + b" "
        return raw

    monkeypatch.setattr(Path, "read_bytes", read_bytes)

    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 0
    )
    manifest = json.loads(original(paths["freeze"]))
    assert reads == 1
    assert (
        manifest["backtest"]["sha256"]
        == hashlib.sha256(original(paths["backtest"])).hexdigest()
    )


def test_scoped_validation_manifest_flows_into_lifecycle_with_its_own_boundary(
    tmp_path: Path,
) -> None:
    from tools import lifecycle_report

    paths = _setup_project(tmp_path)
    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 0
    )
    _add_forward_provenance(paths)
    sources = _forward_sources(tmp_path)
    manifest = tmp_path / "evidence" / "forward" / "input-slice-manifest.json"
    assert (
        scoped_promotion.main(
            _validation_args(paths, sources, manifest), project_root=tmp_path
        )
        == 0
    )

    assert (
        lifecycle_report.main(
            [
                "--input-manifest",
                str(manifest),
                "--backtest-report",
                str(paths["backtest"]),
                "--oos-report",
                str(sources["oos"]),
                "--paper-report",
                str(sources["paper"]),
                "--output",
                str(tmp_path / "lifecycle-missing-binding"),
            ],
            project_root=tmp_path,
        )
        == 1
    )

    assert (
        lifecycle_report.main(
            [
                "--input-manifest",
                str(manifest),
                "--preregistration-artifact",
                str(paths["preregistration"]),
                "--backtest-report",
                str(paths["backtest"]),
                "--oos-report",
                str(sources["oos"]),
                "--paper-report",
                str(sources["paper"]),
                "--output",
                str(tmp_path / "lifecycle"),
            ],
            project_root=tmp_path,
        )
        == 0
    )
    report = json.loads((tmp_path / "lifecycle" / "report.json").read_text())
    assert report["validation_manifest"]["freeze_date"] == FREEZE_DATE
    assert report["validation_manifest"]["preregistration_artifact"]["sha256"] == (
        hashlib.sha256(paths["preregistration"].read_bytes()).hexdigest()
    )


def test_validation_uses_recorded_freeze_provenance_after_later_resync(
    tmp_path: Path,
) -> None:
    paths = _setup_project(tmp_path)
    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 0
    )
    raw_path = tmp_path / "data" / "raw" / "hithink" / "600000.SH-resync.json"
    raw = _dump(raw_path, {"symbol": "600000.SH", "resync": True})
    connection = duckdb.connect(str(paths["db"]))
    try:
        connection.execute(
            "INSERT INTO fact_provenance VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                "600000.SH",
                "stock",
                "daily_history",
                "hithink",
                datetime(2026, 9, 8, 8, 0),
                FREEZE_DATE,
                "forward",
                str(raw_path),
                "sha256:" + hashlib.sha256(raw).hexdigest(),
                "[]",
            ],
        )
    finally:
        connection.close()
    _add_forward_provenance(paths)
    sources = _forward_sources(tmp_path)
    output = tmp_path / "evidence" / "forward" / "input-slice-manifest.json"

    assert (
        scoped_promotion.main(
            _validation_args(paths, sources, output), project_root=tmp_path
        )
        == 0
    )
    assert output.exists()


def test_validation_manifest_immutable_conflict_preserves_original_bytes(
    tmp_path: Path,
) -> None:
    paths = _setup_project(tmp_path)
    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 0
    )
    _add_forward_provenance(paths)
    sources = _forward_sources(tmp_path)
    output = tmp_path / "evidence" / "forward" / "input-slice-manifest.json"
    args = _validation_args(paths, sources, output)
    assert scoped_promotion.main(args, project_root=tmp_path) == 0
    before = output.read_bytes()
    daily = json.loads(sources["daily"].read_text())
    daily["decision_status"] = "ready"
    _dump(sources["daily"], daily)

    assert scoped_promotion.main(args, project_root=tmp_path) == 1
    assert output.read_bytes() == before


def test_validation_manifest_rejects_equal_boundary_and_freeze_drift(
    tmp_path: Path,
) -> None:
    paths = _setup_project(tmp_path)
    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 0
    )
    _add_forward_provenance(paths)
    sources = _forward_sources(tmp_path)
    output = tmp_path / "evidence" / "forward" / "input-slice-manifest.json"
    equal_args = _validation_args(paths, sources, output)
    equal_args[equal_args.index(EVALUATION_END)] = FREEZE_DATE
    assert scoped_promotion.main(equal_args, project_root=tmp_path) == 1
    assert not output.exists()

    freeze = json.loads(paths["freeze"].read_text())
    freeze["combined_slice_sha256"] = "0" * 64
    paths["freeze"].write_bytes(_json_bytes(freeze))
    assert (
        scoped_promotion.main(
            _validation_args(paths, sources, output), project_root=tmp_path
        )
        == 1
    )
    assert not output.exists()


def test_validation_manifest_rejects_oos_regime_counts_outside_scope(
    tmp_path: Path,
) -> None:
    paths = _setup_project(tmp_path)
    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 0
    )
    _add_forward_provenance(paths)
    sources = _forward_sources(tmp_path)
    oos = json.loads(sources["oos"].read_text())
    oos["segments"][1]["performance"]["trade_count"] = 1
    oos["segments"][1]["by_regime"]["weak"]["trade_count"] = 1
    _dump(sources["oos"], oos)
    output = tmp_path / "evidence" / "forward" / "input-slice-manifest.json"

    assert (
        scoped_promotion.main(
            _validation_args(paths, sources, output), project_root=tmp_path
        )
        == 1
    )
    assert not output.exists()


def test_validation_manifest_rejects_oos_without_persisted_strategy_version(
    tmp_path: Path,
) -> None:
    paths = _setup_project(tmp_path)
    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 0
    )
    _add_forward_provenance(paths)
    sources = _forward_sources(tmp_path)
    report = json.loads(sources["oos"].read_text())
    report.pop("strategy_version")
    _dump(sources["oos"], report)
    output = tmp_path / "evidence" / "forward" / "input-slice-manifest.json"

    assert (
        scoped_promotion.main(
            _validation_args(paths, sources, output), project_root=tmp_path
        )
        == 1
    )
    assert not output.exists()


def test_validation_manifest_rejects_paper_artifact_digest_drift(
    tmp_path: Path,
) -> None:
    paths = _setup_project(tmp_path)
    assert (
        scoped_promotion.main(
            _freeze_args(paths), project_root=tmp_path, now=POST_CLOSE
        )
        == 0
    )
    _add_forward_provenance(paths)
    sources = _forward_sources(tmp_path)
    paper = json.loads(sources["paper"].read_text())
    paper["source_decisions"] = [{"path": "injected"}]
    _dump(sources["paper"], paper)
    output = tmp_path / "evidence" / "forward" / "input-slice-manifest.json"

    assert (
        scoped_promotion.main(
            _validation_args(paths, sources, output), project_root=tmp_path
        )
        == 1
    )
    assert not output.exists()


def test_strategy_code_identity_verifies_and_rejects_drift(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    from tools.scoped_promotion import _verify_strategy_code

    identity = strategy_code_identity("ma5_pullback_right_side")
    assert identity["module"].startswith("panfeng/backtesting/strategies/")
    _verify_strategy_code({"strategy_code": identity}, root=root)

    drifted = {**identity, "sha256": "0" * 64}
    with pytest.raises(ValueError, match="digest drift"):
        _verify_strategy_code({"strategy_code": drifted}, root=root)

    escaped = {**identity, "module": "../../etc/passwd"}
    with pytest.raises(ValueError, match="in-repo"):
        _verify_strategy_code({"strategy_code": escaped}, root=root)

    with pytest.raises(ValueError, match="not found"):
        _verify_strategy_code(
            {"strategy_code": {**identity, "module": "panfeng/missing.py"}}, root=root
        )
