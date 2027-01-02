"""批次 57：研究族只读端点（UI 优化批次 C-1，后端）。

夹具按真实工件形状构造（字段名/嵌套与 data/reports/factors、rotation、
docs/v2/implementation-plan/evidence 实测一致），期望值由测试内独立参考实现
复算，不硬编码。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import DashboardConfig
from panfeng.dashboard.research_api import (
    ResearchArtifactStore,
    ResearchProjectionService,
)

FACTOR_DATE = "2026-10-22"
ROTATION_DATE = "2026-10-22"


# --------------------------------------------------------------------------- #
# 工件夹具（真实形状）
# --------------------------------------------------------------------------- #


def _factor_rows() -> list[dict[str, Any]]:
    """5 行 × 3 因子，含一个 None 百分位与不同 evidence_status。"""

    def row(
        thscode: str,
        momentum: float | None,
        value: float | None,
        status: str = "complete",
    ) -> dict[str, Any]:
        return {
            "thscode": thscode,
            "factor_values": {
                "momentum_20d": momentum,
                "volatility_20d": value,
            },
            "factor_percentiles": {
                "momentum_20d": None if momentum is None else momentum / 10.0,
                "volatility_20d": None if value is None else value / 10.0,
            },
            "evidence_status": status,
        }

    return [
        row("600460.SH", 8.0, 2.0),
        row("002185.SZ", 2.0, 9.0),
        row("601899.SH", None, 4.0, "partial"),
        row("000426.SZ", 5.0, 1.0),
        row("600183.SH", -3.0, 7.0, "partial"),
    ]


def _factor_payload(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "as_of_date": FACTOR_DATE,
        "family": "cross_sectional_factor",
        "schema_version": 1,
        "status": "complete",
        "blocked_reason": None,
        "content_digest": "sha256:factor",
        "rejected_counts": {"insufficient_history": 218},
        "fundamentals_source": "hithink_pit_restated",
        "fundamentals_asof_note": "法定最晚披露日 as-of 的重述值口径。",
        "rows": rows,
    }


def _rotation_payload(
    rows: list[dict[str, Any]], replay: dict[str, Any]
) -> dict[str, Any]:
    return {
        "as_of_date": ROTATION_DATE,
        "run_id": "industry-rotation-2026-10-22",
        "family": "industry_rotation",
        "schema_version": 1,
        "status": "complete",
        "blocked_reason": None,
        "research_only": True,
        "offline": True,
        "composite_score": None,
        "composite_note": "no composite score by design (v2.1)",
        "coverage": {
            "benchmark": "000001.SH",
            "benchmark_in_scope": True,
            "indices_in_scope": 334,
            "indices_insufficient_history": [],
            "indices_rankable": 334,
            "note": "coverage is the in-DB index set, not the full 320 catalog",
        },
        "rows": rows,
        "rotation_replay": replay,
    }


def _rotation_rows() -> list[dict[str, Any]]:
    def row(
        thscode: str, rank: int, tier: str, excess: float | None, status: str
    ) -> dict[str, Any]:
        return {
            "thscode": thscode,
            "name": "unknown",
            "rank": rank,
            "tier": tier,
            "dimension_values": {"excess": excess, "momentum_60d": 0.25},
            "dimension_percentiles": {"excess": 1.0, "momentum_60d": 0.25},
            "reason_codes": [f"tier:{tier}", f"evidence:{status}"],
            "evidence_status": status,
        }

    return [
        row("884176.TI", 1, "lead", 0.19, "partial"),
        row("881153.TI", 2, "middle", 0.05, "partial"),
        row("881101.TI", 3, "lag", -0.08, "complete"),
        row("884001.TI", 4, "lead", None, "partial"),
    ]


def _replay_payload(point_count: int = 1157) -> dict[str, Any]:
    return {
        "config": {"top_n": 3},
        "equity_curve": [
            [f"d{index}", 1000000.0 + index] for index in range(point_count)
        ],
        "max_drawdown": 0.626485,
        "rebalance_count": 56,
        "scope_note": "industry indices are a research anchor, not tradable",
        "skipped": [{"reason": "no_closes", "trade_date": "2024-06-17"}],
        "total_return": -0.473232,
        "trades": [{"notional": 200000.0, "side": "buy", "thscode": "881153.TI"}],
        "turnover": 96.717552,
    }


def _stop_baseline_payload() -> dict[str, Any]:
    def summary(net_pnl: float, wrong: int, early: int) -> dict[str, Any]:
        return {
            "positions": 95,
            "exit_signals": 78,
            "horizon_exits": 17,
            "net_pnl": net_pnl,
            "wrong_exit_count": wrong,
            "wrong_exit_fraction": round(wrong / 78, 4),
            "sold_too_early_count": early,
            "sold_too_early_fraction": round(early / 78, 4),
            "avg_extra_loss_vs_fixed2_bps": None,
            "execution_failures": 0,
        }

    def position(baseline: str, symbol: str, pnl: float) -> dict[str, Any]:
        return {
            "segment": "walk_forward_1",
            "symbol": symbol,
            "entry_date": "2024-02-08",
            "entry_price": 10.64,
            "size": 1800,
            "entry_regime": "range",
            "group": "metals",
            "exit_date": "2024-04-16",
            "exit_price": 16.34,
            "exit_reason": "horizon_end",
            "net_pnl": pnl,
            "wrong_exit": False,
            "sold_too_early": False,
            "post_exit_min_low_10d": 15.4,
            "baseline": baseline,
        }

    return {
        "manifest": {
            "experiment_id": "stop-baseline-replay-2026-10-22",
            "symbols": ["601899.SH", "000426.SZ"],
            "date_range": ["2024-01-30", "2026-10-22"],
            "market_regime": "mixed",
            "data_sources": ["hithink daily bars (forward adjust)"],
            "adjustment_mode": "forward",
            "decision_interval": "daily close evaluation, next-day open execution",
        },
        "entries_replayed": 95,
        "per_baseline_summary": {
            "fixed_pct_2": summary(92512.7, 40, 34),
            "fixed_pct_3": summary(88000.0, 30, 20),
            "close_below_ma5": summary(101000.0, 20, 10),
            "close_below_ma20": summary(95000.0, 25, 15),
            "daily_structure_only": summary(70000.0, 10, 5),
        },
        "per_position_results": {
            "fixed_pct_2": [position("fixed_pct_2", "601899.SH", 10216.02)],
            "fixed_pct_3": [position("fixed_pct_3", "000426.SZ", 5000.0)],
            "close_below_ma5": [],
            "close_below_ma20": [],
            "daily_structure_only": [],
        },
    }


def _walk_forward_payload() -> dict[str, Any]:
    def segment(label: str, trades: int, ret: float, dd: float) -> dict[str, Any]:
        return {
            "schema_version": 2,
            "research_only": True,
            "strategy": "ma5_pullback_right_side",
            "strategy_params": {"position_cash_pct": 0.2, "max_positions": 3},
            "data": {"start": "2023-11-06", "end": "2024-08-08", "source": "hithink"},
            "summary": {
                "start_cash": 100000.0,
                "end_cash": 100000.0 * (1 + ret / 100),
                "total_return_pct": ret,
            },
            "performance": {
                "trade_count": trades,
                "win_rate_pct": 22.22222222222222,
                "net_pnl": 13461.89,
                "profit_factor": 2.727036717280292,
                "max_drawdown_pct": dd,
            },
            "annual": {},
            "by_symbol": {},
            "by_group": {},
            "by_regime": {},
            "orders": [],
            "assumptions": {},
            "data_limitations": ["research-only output"],
            "strategy_version": "1.0.0",
            "benchmark_symbol": "000001.SH",
            "tradable_symbols": ["000426.SZ"],
            "groups_by_symbol": {"000426.SZ": "metals"},
            "segment": {"label": label},
            "strategy_code": {"module": "x.py", "sha256": "abc"},
            "label": label,
        }

    return {
        "strategy": "ma5_pullback_right_side",
        "strategy_version": "1.0.0",
        "strategy_code": {"module": "x.py", "sha256": "abc"},
        "benchmark_symbol": "000001.SH",
        "tradable_symbols": ["000426.SZ", "601899.SH"],
        "groups_by_symbol": {"000426.SZ": "metals", "601899.SH": "metals"},
        "selection": {"symbols": [], "watchlist_groups": ["metals"]},
        "mode": "walk_forward",
        "schema_version": 2,
        "research_only": True,
        "segments": [
            segment("walk_forward_1", 18, 13.46, 5.02),
            segment("walk_forward_2", 12, 1.81, 8.45),
        ],
        "aggregate": {
            "trade_count": 30,
            "rejected_count": 0,
            "segments": [
                {
                    "label": "walk_forward_1",
                    "trade_count": 18,
                    "total_return_pct": 13.46,
                },
                {
                    "label": "walk_forward_2",
                    "trade_count": 12,
                    "total_return_pct": 1.81,
                },
            ],
        },
    }


def _ml_readiness_payload(as_of: str, generated_at: str, auc: float) -> dict[str, Any]:
    return {
        "as_of_date": as_of,
        "run_id": "ml-readiness-20261016",
        "schema_version": 1,
        "research_only": True,
        "offline": True,
        "generated_at": generated_at,
        "rows": [],
        "readiness": {
            "ready": True,
            "failed_gates": [],
            "label_columns": ["forward_return_5d"],
            "min_samples_per_fold": 200,
            "min_positives_per_fold": 20,
            "label_clarity": {"status": "available"},
            "feature_stability": {"status": "available", "psi_threshold": 0.25},
            "folds": [
                {
                    "fold": 1,
                    "train_start": "2022-01-04",
                    "train_end": "2023-03-07",
                    "test_start": "2023-03-16",
                    "test_end": "2024-05-27",
                    "n_train": 1278798,
                    "n_train_positives": 339969,
                    "n_test": 1433404,
                    "n_test_positives": 345748,
                    "purge_days": 5,
                    "embargo_days": 1,
                }
            ],
        },
        "validation": {
            "feature_mode": "rank",
            "features": ["rank_ret_5d", "rank_ret_20d"],
            "model_status": "research-only",
            "label_definition": {"column": "forward_return_5d"},
            "future_leakage": {"verdict": "ok"},
            "overfit": {"verdict": "ok"},
            "feature_drift": {"verdict": "ok"},
            "stability_recheck": {"verdict": "ok"},
            "extreme_output": {"verdict": "ok"},
            "permutation_control": {"verdict": "ok"},
            "regime_breakdown": {},
            "discrimination": {
                "auc_mean": auc,
                "auc_min": auc,
                "aucs": [auc, auc],
                "lift_mean": -0.000129,
                "lift_min": 0.0,
                "top_quantile_lift": [0.0002, -0.0012],
                "permutation_verdict": "ok",
                "failed_checks": ["top_quantile_lift"],
                "passed": False,
                "verdict": "insufficient_signal",
            },
        },
        "constraint_boundaries": {"budget": "downstream", "position": "downstream"},
    }


def _event_capabilities() -> list[dict[str, Any]]:
    return [
        {
            "id": "symbol.search",
            "command": "symbol search",
            "window": "none",
            "paging": "none",
        },
        {
            "id": "daily.bars",
            "command": "daily bars",
            "window": "date",
            "paging": "offset",
        },
    ]


def _attribution_payload(kind: str) -> dict[str, Any]:
    return {
        "summary": {
            "since": "2026-09-24",
            "n_days": 12,
            "n_candidate_days": 96,
            "kind": kind,
        },
        "candidate_records": [{"key": "a"}, {"key": "b"}, {"key": "c"}],
    }


# --------------------------------------------------------------------------- #
# app 装配
# --------------------------------------------------------------------------- #


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def _ledger_row(
    *,
    trade_date: str,
    candidate_id: str,
    symbol: str = "600460.SH",
    executable: bool | None = False,
    market_regime: str | None = "range",
    probability: float | None = 0.31,
    version: str = "f62bd65bfe523f3a",
    forward_return_10d: float | None = None,
) -> dict[str, Any]:
    from datetime import datetime, timezone

    return {
        "trade_date": trade_date,
        "candidate_id": candidate_id,
        "symbol": symbol,
        "strategy_id": "range_pullback",
        "setup_type": "watch_or_reject",
        "classification": "watch_only",
        "action_type": "no_action",
        "executable": executable,
        "blocked_reason_codes": ["condition_failed:market_tailwind"],
        "market_regime": market_regime,
        "model_version": version,
        "model_probability": probability,
        "model_rank": 120 if probability is not None else None,
        "model_percentile": 0.2 if probability is not None else None,
        "model_risk": 1.0 - probability if probability is not None else None,
        "forward_return_10d": forward_return_10d,
        "created_at": datetime(2026, 12, 31, 9, 30, tzinfo=timezone.utc),
    }


def _build(
    tmp_path: Path, *, ledger_rows: list[dict[str, Any]] | None = None
) -> tuple[TestClient, dict[str, Path]]:
    factor_root = tmp_path / "factors"
    rotation_root = tmp_path / "rotation"
    event_root = tmp_path / "event"
    evidence_root = tmp_path / "evidence"

    factor_path = _write_json(
        factor_root / FACTOR_DATE / "ranking.json", _factor_payload(_factor_rows())
    )
    rotation_path = _write_json(
        rotation_root / ROTATION_DATE / "industry-ranking.json",
        _rotation_payload(_rotation_rows(), _replay_payload()),
    )
    _write_json(
        evidence_root / "stop-baseline-replay-2026-10-22" / "replay-results.json",
        _stop_baseline_payload(),
    )
    _write_json(
        evidence_root / "walk-forward-2026-10-16" / "report.json",
        _walk_forward_payload(),
    )
    _write_json(
        evidence_root / "batch-41-ml-2026-10-18" / "ml-readiness-20261016.json",
        _ml_readiness_payload("2026-10-16", "2026-10-18T00:00:00+00:00", 0.5155),
    )
    _write_json(
        evidence_root / "batch-50-ml-rank-2026-10-22" / "ml-readiness-20261016.json",
        _ml_readiness_payload("2026-10-16", "2026-10-22T00:00:00+00:00", 0.563),
    )
    _write_json(
        evidence_root
        / "event-family"
        / "data-feasibility"
        / "hithink-capabilities.json",
        _event_capabilities(),
    )
    _write_json(
        evidence_root / "rejection-attribution-2026-10-22" / "attribution.json",
        _attribution_payload("rejection"),
    )
    _write_json(
        evidence_root / "trend-regime-attribution-2026-10-22" / "attribution.json",
        _attribution_payload("trend-regime"),
    )
    _write_json(
        evidence_root / "silence-window-2026-10-22" / "silence-window.json",
        _attribution_payload("silence-window"),
    )

    database_path = tmp_path / "missing.duckdb"
    if ledger_rows:
        database_path = tmp_path / "research.duckdb"
        from panfeng.storage.duckdb_store import DuckDBStore

        with DuckDBStore(database_path) as store:
            store.record_ml_shadow_rows(ledger_rows)
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=database_path,
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    service = ResearchProjectionService(
        ResearchArtifactStore(
            factor_root=factor_root,
            rotation_root=rotation_root,
            event_root=event_root,
            evidence_root=evidence_root,
        ),
        database_path=database_path,
    )
    app = create_dashboard_app(config, research_service=service)
    return TestClient(app), {
        "factor": factor_path,
        "rotation": rotation_path,
        "event": event_root,
        "evidence": evidence_root,
    }


# --------------------------------------------------------------------------- #
# 独立参考实现（期望值复算）
# --------------------------------------------------------------------------- #


def _expected_order(
    rows: list[dict[str, Any]], factor: str, descending: bool
) -> list[str]:
    def key(row: dict[str, Any]) -> tuple[int, float]:
        value = row["factor_values"].get(factor)
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return (1, 0.0)  # 缺失恒排末尾
        return (0, -float(value) if descending else float(value))

    return [row["thscode"] for row in sorted(rows, key=key)]


def _expected_sample(curve: list[Any], limit: int) -> tuple[list[Any], bool]:
    if len(curve) <= limit:
        return list(curve), False
    last = len(curve) - 1
    return [curve[index * last // (limit - 1)] for index in range(limit)], True


# --------------------------------------------------------------------------- #
# 正常路径
# --------------------------------------------------------------------------- #


def test_factor_ranking_projects_top_rows_with_declared_truncation(tmp_path):
    client, paths = _build(tmp_path)
    before = hashlib.sha256(paths["factor"].read_bytes()).hexdigest()

    response = client.get("/api/v2/research/factor-ranking", params={"top": 3})
    assert response.status_code == 200
    body = response.json()

    assert body["as_of_date"] == FACTOR_DATE
    assert body["family"] == "cross_sectional_factor"
    assert body["status"] == "complete"
    assert body["blocked_reason"] is None
    assert body["rejected_counts"] == {"insufficient_history": 218}
    # 财报快照源与法定披露口径说明必须如实透传（选项 B 披露约定）。
    assert body["fundamentals_source"] == "hithink_pit_restated"
    assert body["fundamentals_asof_note"] == "法定最晚披露日 as-of 的重述值口径。"
    assert body["total_rows"] == 5
    assert body["returned_rows"] == 3
    assert body["truncated"] is True
    assert body["sort_by"] == "momentum_20d"
    assert body["sort_direction"] == "desc"
    assert set(body["factor_names"]) == {"momentum_20d", "volatility_20d"}
    assert [row["thscode"] for row in body["rows"]] == _expected_order(
        _factor_rows(), "momentum_20d", True
    )[:3]
    assert body["rows"][0]["factor_values"]["momentum_20d"] == 8.0
    assert hashlib.sha256(paths["factor"].read_bytes()).hexdigest() == before


def test_factor_ranking_orders_missing_values_last_and_sorts_ascending(tmp_path):
    client, _ = _build(tmp_path)

    descending = client.get(
        "/api/v2/research/factor-ranking", params={"sort": "momentum_20d:desc"}
    ).json()
    ascending = client.get(
        "/api/v2/research/factor-ranking", params={"sort": "momentum_20d:asc"}
    ).json()

    assert [row["thscode"] for row in descending["rows"]] == _expected_order(
        _factor_rows(), "momentum_20d", True
    )
    assert [row["thscode"] for row in ascending["rows"]] == _expected_order(
        _factor_rows(), "momentum_20d", False
    )
    # 缺失值恒末尾：降序/升序都在最后，且不填默认值。
    assert descending["rows"][-1]["thscode"] == "601899.SH"
    assert descending["rows"][-1]["factor_values"]["momentum_20d"] is None
    assert ascending["rows"][-1]["thscode"] == "601899.SH"
    assert ascending["sort_direction"] == "asc"


def test_factor_ranking_filters_by_evidence_status(tmp_path):
    client, _ = _build(tmp_path)

    response = client.get(
        "/api/v2/research/factor-ranking", params={"evidence_status": "partial"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total_rows"] == 5  # 分母是过滤前的工件行数
    assert body["returned_rows"] == 2
    assert {row["evidence_status"] for row in body["rows"]} == {"partial"}


def test_rotation_ranking_surfaces_null_composite_and_replay_summary(tmp_path):
    client, paths = _build(tmp_path)
    before = hashlib.sha256(paths["rotation"].read_bytes()).hexdigest()

    response = client.get("/api/v2/research/rotation-ranking")
    assert response.status_code == 200
    body = response.json()

    assert body["as_of_date"] == ROTATION_DATE
    assert body["run_id"] == "industry-rotation-2026-10-22"
    assert body["research_only"] is True
    assert body["offline"] is True
    # v2.1 设计：composite_score 恒 None，逐字直显，不美化。
    assert body["composite_score"] is None
    assert body["composite_note"] == "no composite score by design (v2.1)"
    assert "research anchor, not tradable" in body["replay"]["scope_note"]
    assert body["tier_counts"] == {"lead": 2, "middle": 1, "lag": 1}
    assert body["total_rows"] == 4
    assert [row["thscode"] for row in body["rows"]] == [
        "884176.TI",
        "881153.TI",
        "881101.TI",
        "884001.TI",
    ]
    assert body["rows"][3]["dimension_values"]["excess"] is None
    replay = body["replay"]
    assert replay["total_return"] == -0.473232
    assert replay["max_drawdown"] == 0.626485
    assert replay["rebalance_count"] == 56
    assert replay["turnover"] == 96.717552
    assert replay["trade_count"] == 1
    assert replay["skipped_count"] == 1
    assert hashlib.sha256(paths["rotation"].read_bytes()).hexdigest() == before


def test_rotation_ranking_samples_equity_curve_and_can_return_full(tmp_path):
    client, _ = _build(tmp_path)

    sampled = client.get("/api/v2/research/rotation-ranking").json()["replay"]
    expected, expected_sampled = _expected_sample(
        _replay_payload()["equity_curve"], 366
    )
    assert sampled["equity_curve_sampled"] is expected_sampled
    assert sampled["equity_curve"] == expected
    assert len(sampled["equity_curve"]) == 366
    # 抽样只挑点：首尾必须保留，中间点必须来自原曲线。
    assert sampled["equity_curve"][0] == ["d0", 1000000.0]
    assert sampled["equity_curve"][-1] == ["d1156", 1001156.0]

    full = client.get(
        "/api/v2/research/rotation-ranking", params={"full_equity_curve": "true"}
    ).json()["replay"]
    assert full["equity_curve_sampled"] is False
    assert len(full["equity_curve"]) == 1157


def test_stop_baseline_replay_lists_five_baselines(tmp_path):
    client, _ = _build(tmp_path)

    response = client.get("/api/v2/research/stop-baseline-replay")
    assert response.status_code == 200
    body = response.json()
    assert body["experiment_id"] == "stop-baseline-replay-2026-10-22"
    assert body["entries_replayed"] == 95
    # 基线键按字典序排列（确定性，与工件 dict 顺序无关）。
    assert body["baseline_keys"] == [
        "close_below_ma20",
        "close_below_ma5",
        "daily_structure_only",
        "fixed_pct_2",
        "fixed_pct_3",
    ]
    assert len(body["baselines"]) == 5
    fixed2 = next(item for item in body["baselines"] if item["key"] == "fixed_pct_2")
    assert fixed2["net_pnl"] == 92512.7
    assert fixed2["wrong_exit_count"] == 40
    assert fixed2["sold_too_early_fraction"] == 0.4359
    assert fixed2["avg_extra_loss_vs_fixed2_bps"] is None
    assert body["positions"] is None

    with_positions = client.get(
        "/api/v2/research/stop-baseline-replay", params={"include_positions": "true"}
    ).json()
    assert len(with_positions["positions"]) == 2
    assert with_positions["positions"][0]["baseline"] == "fixed_pct_2"
    assert with_positions["positions"][0]["net_pnl"] == 10216.02


def test_walk_forward_projects_segments_without_recomputing(tmp_path):
    client, _ = _build(tmp_path)

    response = client.get("/api/v2/research/walk-forward")
    assert response.status_code == 200
    body = response.json()
    assert body["strategy"] == "ma5_pullback_right_side"
    assert body["strategy_version"] == "1.0.0"
    assert body["benchmark_symbol"] == "000001.SH"
    assert body["mode"] == "walk_forward"
    assert body["research_only"] is True
    assert body["aggregate"]["trade_count"] == 30
    assert len(body["segments"]) == 2
    first = body["segments"][0]
    assert first["label"] == "walk_forward_1"
    assert first["start"] == "2023-11-06"
    assert first["end"] == "2024-08-08"
    assert first["trade_count"] == 18
    assert first["total_return_pct"] == 13.46
    assert first["max_drawdown_pct"] == 5.02
    assert first["profit_factor"] == 2.727036717280292
    assert first["data_limitations"] == ["research-only output"]


def test_ml_readiness_reads_newest_artifact_and_states_gate_facts(tmp_path):
    client, _ = _build(tmp_path)

    response = client.get("/api/v2/research/ml-readiness")
    assert response.status_code == 200
    body = response.json()
    # 两份工件（batch-41 auc 0.5155 / batch-50 auc 0.563）：取 generated_at 最新。
    assert body["as_of_date"] == "2026-10-16"
    assert body["research_only"] is True
    assert body["offline"] is True
    assert body["model_status"] == "research-only"
    assert body["discrimination"]["auc_mean"] == 0.563
    assert body["discrimination"]["passed"] is False
    assert body["discrimination"]["verdict"] == "insufficient_signal"
    assert body["discrimination"]["failed_checks"] == ["top_quantile_lift"]
    assert body["ready"] is True
    assert body["failed_gates"] == []
    assert len(body["folds"]) == 1
    assert body["folds"][0]["n_test"] == 1433404
    assert body["feature_mode"] == "rank"
    assert body["constraint_boundaries"]["budget"] == "downstream"


def test_ml_observation_is_empty_state_without_ledger_table(tmp_path):
    client, _ = _build(tmp_path)

    response = client.get("/api/v2/research/ml-observation")
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "observation"
    assert body["participates_in_decisions"] is False
    assert body["available"] is False
    assert body["candidate_rows"] == 0
    assert body["trade_days"] == 0
    assert body["regimes"] == 0
    assert body["thresholds"] == {
        "candidate_rows": 200,
        "trade_days": 60,
        "regimes": 2,
    }
    assert body["thresholds_met"] is False
    assert body["model_version"] is None


def test_ml_observation_aggregates_ledger_and_stays_observation_only(tmp_path):
    rows = [
        _ledger_row(
            trade_date="2026-12-30",
            candidate_id="002185.SZ:2026-12-30:breakout_follow",
            symbol="002185.SZ",
            executable=False,
            market_regime="range",
            probability=0.2,
        ),
        _ledger_row(
            trade_date="2026-12-30",
            candidate_id="601899.SH:2026-12-30:breakout_follow",
            symbol="601899.SH",
            executable=True,
            market_regime="range",
            probability=None,
        ),
        _ledger_row(
            trade_date="2026-12-31",
            candidate_id="000426.SZ:2026-12-31:range_pullback",
            symbol="000426.SZ",
            executable=None,
            market_regime="risk_on",
            probability=0.4,
            forward_return_10d=0.05,
        ),
        _ledger_row(
            trade_date="2026-12-31",
            candidate_id="600183.SH:2026-12-31:range_pullback",
            symbol="600183.SH",
            executable=False,
            market_regime="risk_on",
            probability=0.3,
        ),
    ]
    client, _ = _build(tmp_path, ledger_rows=rows)

    response = client.get("/api/v2/research/ml-observation")
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "observation"
    assert body["participates_in_decisions"] is False
    assert body["available"] is True
    assert body["model_version"] == "f62bd65bfe523f3a"
    assert body["first_trade_date"] == "2026-12-30"
    assert body["last_trade_date"] == "2026-12-31"
    assert body["candidate_rows"] == 4
    assert body["scored_rows"] == 3
    assert body["unscored_rows"] == 1
    assert body["executable_rows"] == 1
    assert body["blocked_rows"] == 2
    assert body["pending_outcome_rows"] == 3
    assert body["trade_days"] == 2
    assert body["regimes"] == 2
    assert body["thresholds_met"] is False


def test_ml_observation_thresholds_met_needs_samples_days_and_regimes(tmp_path):
    from datetime import date, timedelta

    rows: list[dict[str, Any]] = []
    start = date(2026, 1, 1)
    for offset in range(60):
        trade_date = (start + timedelta(days=offset)).isoformat()
        regime = "range" if offset % 2 == 0 else "risk_on"
        for index in range(4):
            rows.append(
                _ledger_row(
                    trade_date=trade_date,
                    candidate_id=f"60046{index}.SH:{trade_date}:probe",
                    symbol=f"60046{index}.SH",
                    executable=index == 0,
                    market_regime=regime,
                    probability=0.2 + index * 0.05,
                )
            )
    client, _ = _build(tmp_path, ledger_rows=rows)

    body = client.get("/api/v2/research/ml-observation").json()
    assert body["candidate_rows"] == 240
    assert body["trade_days"] == 60
    assert body["regimes"] == 2
    assert body["thresholds_met"] is True
    assert body["mode"] == "observation"
    assert body["participates_in_decisions"] is False


def test_event_gates_lists_capabilities_and_declares_unknown_task_gates(tmp_path):
    client, _ = _build(tmp_path)

    response = client.get("/api/v2/research/event-gates")
    assert response.status_code == 200
    body = response.json()
    assert body["capability_count"] == 2
    assert [item["id"] for item in body["capabilities"]] == [
        "symbol.search",
        "daily.bars",
    ]
    assert body["capabilities"][1]["paging"] == "offset"
    # 事件日内族无日更工件：门状态不可知，绝不猜"已开/未开"。
    assert body["task_gate_status"]["status"] == "unknown"
    assert body["task_gate_status"]["tasks"] == []
    assert body["task_gate_status"]["missing_artifact_note"]
    assert body["gate_status"] is None


def _gate_status_payload(date_value: str = "2026-12-31") -> dict[str, Any]:
    return {
        "schema_version": 1,
        "as_of_date": date_value,
        "generated_at": "2026-12-31T10:00:00Z",
        "research_only": True,
        "offline": True,
        "task0": {
            "decision": "forward_sample_accumulation",
            "decided_on": "2026-10-22",
            "note": "降级为前向样本积累。",
        },
        "auction_progress": {
            "accumulated_days": 3,
            "required_days": 20,
            "remaining_days": 17,
            "time_gate_passed": False,
            "first_date": "2026-12-25",
            "last_date": date_value,
            "total_rows": 16143,
            "latest_day_rows": 5381,
            "universe_size": 5381,
            "coverage_ratio": 1.0,
            "null_rates": {"auction_price": 0.0091},
            "history_backfill_days": 0,
        },
        "limit_up_observation": {
            "trade_date": date_value,
            "limit_up_count": 37,
            "consecutive_board_distribution": {"1": 30, "2": 5, "3": 2},
            "seal_money_null_rate": 0.0,
            "limit_up_time_null_rate": 0.0,
        },
        "execution_binding": "observation_only",
    }


def _write_gate_status(
    root: Path, payload: dict[str, Any], *, valid_digest: bool = True
) -> Path:
    path = _write_json(root / payload["as_of_date"] / "gate-status.json", payload)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if not valid_digest:
        digest = "0" * 64
    path.with_name("gate-status.json.sha256").write_text(
        f"{digest}\n", encoding="utf-8"
    )
    return path


def test_event_gates_projects_verified_gate_status_artifact(tmp_path):
    client, paths = _build(tmp_path)
    _write_gate_status(paths["event"], _gate_status_payload())

    response = client.get("/api/v2/research/event-gates")
    assert response.status_code == 200
    body = response.json()
    # 门依然不推断"已开/未开"，只投影可复核的攒样与观测事实。
    assert body["task_gate_status"]["status"] == "unknown"
    assert body["task_gate_status"]["missing_artifact_note"] == ""
    assert [task["task"] for task in body["task_gate_status"]["tasks"]] == [
        "task_0",
        "task_2_auction",
    ]
    gate = body["gate_status"]
    assert gate["as_of_date"] == "2026-12-31"
    assert gate["research_only"] is True
    assert gate["offline"] is True
    assert gate["task0"]["decision"] == "forward_sample_accumulation"
    assert gate["auction_progress"]["accumulated_days"] == 3
    assert gate["auction_progress"]["remaining_days"] == 17
    assert gate["auction_progress"]["null_rates"] == {"auction_price": 0.0091}
    assert gate["limit_up_observation"]["limit_up_count"] == 37
    assert gate["limit_up_observation"]["consecutive_board_distribution"] == {
        "1": 30,
        "2": 5,
        "3": 2,
    }


def test_event_gates_fails_closed_on_tampered_gate_status_without_falling_back(
    tmp_path,
):
    client, paths = _build(tmp_path)
    _write_gate_status(paths["event"], _gate_status_payload("2026-12-30"))
    _write_gate_status(
        paths["event"], _gate_status_payload("2026-12-31"), valid_digest=False
    )

    response = client.get("/api/v2/research/event-gates")
    assert response.status_code == 200
    body = response.json()
    assert body["gate_status"] is None
    assert body["task_gate_status"]["status"] == "unknown"
    assert body["task_gate_status"]["tasks"] == []
    assert "摘要校验失败" in body["task_gate_status"]["missing_artifact_note"]


def test_event_gates_fails_closed_when_research_flags_are_not_true(tmp_path):
    client, paths = _build(tmp_path)
    payload = _gate_status_payload()
    payload["research_only"] = False
    _write_gate_status(paths["event"], payload)

    response = client.get("/api/v2/research/event-gates")
    assert response.status_code == 200
    body = response.json()
    assert body["gate_status"] is None
    assert body["task_gate_status"]["status"] == "unknown"
    assert "标志不符" in body["task_gate_status"]["missing_artifact_note"]


def test_event_gates_marks_auction_gate_unknown_without_auction_progress(
    tmp_path,
):
    """工件合法但缺 auction_progress：时间门不推断成「攒样中」，报 unknown。"""
    client, paths = _build(tmp_path)
    payload = _gate_status_payload()
    del payload["auction_progress"]
    _write_gate_status(paths["event"], payload)

    response = client.get("/api/v2/research/event-gates")
    assert response.status_code == 200
    body = response.json()
    # limit_up_observation 仍在 → 工件本身合法可投影。
    assert body["gate_status"] is not None
    tasks = {task["task"]: task for task in body["task_gate_status"]["tasks"]}
    assert tasks["task_2_auction"]["status"] == "unknown"


def test_attribution_serves_each_kind_from_its_own_artifact(tmp_path):
    client, _ = _build(tmp_path)

    for kind, directory in (
        ("rejection", "rejection-attribution-2026-10-22"),
        ("trend-regime", "trend-regime-attribution-2026-10-22"),
        ("silence-window", "silence-window-2026-10-22"),
    ):
        response = client.get(f"/api/v2/research/attribution/{kind}")
        assert response.status_code == 200, kind
        body = response.json()
        assert body["kind"] == kind
        assert body["artifact_dir"] == directory
        assert body["summary"]["n_candidate_days"] == 96
        assert body["record_count"] == 3
        assert body["records_key"] == "candidate_records"
        assert body["records"] is None

    with_records = client.get(
        "/api/v2/research/attribution/rejection", params={"records": "true"}
    ).json()
    assert len(with_records["records"]) == 3


def test_attribution_surfaces_artifacts_without_detail_records(tmp_path):
    """真实 silence-window 工件是 market_anchor/live_observation，没有明细数组。"""

    client, paths = _build(tmp_path)
    _write_json(
        paths["evidence"] / "silence-window-2026-10-22" / "silence-window.json",
        {
            "market_anchor": {
                "definition": "close < MA20 且 MA20 下行",
                "spell_count": 70,
                "median_days": 3.0,
                "spells": [{"start": "2022-01-04", "days": 3}],
            },
            "live_observation": {
                "window": "2026-09-24 ~ 2026-10-22",
                "trading_days": 15,
                "signals": 0,
                "benchmark_return_pct": -5.77,
            },
        },
    )

    body = client.get("/api/v2/research/attribution/silence-window").json()
    # 不猜键名：顶层非列表键值原样透传，明细数组缺失就是没有。
    assert body["records_key"] is None
    assert body["record_count"] == 0
    assert body["records"] is None
    assert body["summary"]["market_anchor"]["spell_count"] == 70
    assert body["summary"]["live_observation"]["signals"] == 0


# --------------------------------------------------------------------------- #
# fail-closed 对抗
# --------------------------------------------------------------------------- #


def test_research_endpoints_are_get_only(tmp_path):
    client, _ = _build(tmp_path)

    for method in ("post", "put", "patch", "delete"):
        response = getattr(client, method)("/api/v2/research/factor-ranking")
        assert response.status_code == 405, method
    assert client.delete("/api/v2/research/attribution/rejection").status_code == 405


def test_factor_ranking_rejects_invalid_parameters(tmp_path):
    client, _ = _build(tmp_path)

    for params in (
        {"date": "2026-10-22T00:00:00"},
        {"date": "2026/10/22"},
        {"date": "../rotation"},
        {"date": "..%2F..%2Fetc"},
        {"top": 0},
        {"top": 501},
        {"top": "many"},
        {"sort": "not_a_factor"},
        {"sort": "momentum_20d:sideways"},
        {"evidence_status": "made_up"},
    ):
        response = client.get("/api/v2/research/factor-ranking", params=params)
        assert response.status_code == 422, params


def test_factor_ranking_missing_date_is_404_not_empty_shell(tmp_path):
    client, _ = _build(tmp_path)

    response = client.get(
        "/api/v2/research/factor-ranking", params={"date": "2026-10-21"}
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "artifact_missing"


def test_factor_ranking_skips_newer_date_dir_without_artifact(tmp_path):
    client, paths = _build(tmp_path)
    stray = paths["factor"].parent / "2026-12-14"
    stray.mkdir()
    (stray / "pool-screener.json").write_text('{"ok": true}', encoding="utf-8")

    response = client.get("/api/v2/research/factor-ranking")

    assert response.status_code == 200
    assert response.json()["as_of_date"] == FACTOR_DATE
    explicit = client.get(
        "/api/v2/research/factor-ranking", params={"date": "2026-12-14"}
    )
    assert explicit.status_code == 404
    assert explicit.json()["error"]["code"] == "artifact_missing"


def test_rotation_ranking_rejects_tampered_sidecar_digest(tmp_path):
    client, paths = _build(tmp_path)
    paths["rotation"].with_name("industry-ranking.json.sha256").write_text(
        "0" * 64 + "\n", encoding="utf-8"
    )

    response = client.get("/api/v2/research/rotation-ranking")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "artifact_invalid"


def test_rotation_ranking_rejects_non_research_artifact(tmp_path):
    client, paths = _build(tmp_path)
    payload = _rotation_payload(_rotation_rows(), _replay_payload())
    payload["research_only"] = False
    _write_json(paths["rotation"], payload)

    response = client.get("/api/v2/research/rotation-ranking")
    assert response.status_code == 422


def test_research_artifacts_reject_malformed_json_and_non_finite_numbers(tmp_path):
    client, paths = _build(tmp_path)

    paths["factor"].write_text("{not json", encoding="utf-8")
    assert client.get("/api/v2/research/factor-ranking").status_code == 422

    _write_json(paths["factor"], _factor_payload(_factor_rows()))
    raw = paths["factor"].read_text(encoding="utf-8").replace("8.0", "NaN", 1)
    paths["factor"].write_text(raw, encoding="utf-8")
    assert client.get("/api/v2/research/factor-ranking").status_code == 422


def test_attribution_rejects_unknown_kind_and_missing_artifact(tmp_path):
    client, paths = _build(tmp_path)

    assert client.get("/api/v2/research/attribution/made-up").status_code == 422

    (paths["evidence"] / "silence-window-2026-10-22").rename(
        paths["evidence"] / "zzz-moved"
    )
    assert client.get("/api/v2/research/attribution/silence-window").status_code == 404


def test_missing_evidence_artifacts_are_reported_not_guessed(tmp_path):
    client, paths = _build(tmp_path)
    for directory in paths["evidence"].iterdir():
        if directory.is_dir():
            for item in directory.rglob("*.json"):
                item.unlink()

    for path in (
        "/api/v2/research/stop-baseline-replay",
        "/api/v2/research/walk-forward",
        "/api/v2/research/ml-readiness",
    ):
        assert client.get(path).status_code == 404, path
    assert client.get("/api/v2/research/event-gates").status_code == 404
