"""ML 观察模式（研究探针 / 风控过滤器观察）的红绿灯。

钉死的契约：
1. ``ml_shadow_ledger`` 迁移存在且幂等；账本读写幂等，已回填收益不被覆盖；
2. 冻结模型快照可加载、版本可复现；缺日线/横截面过薄时打分为 NULL（不猜）；
3. 候选账本行来自 v2 决策 bundle：是否可执行、拦截原因、regime 全量落账；
4. T+N 前向收益按「同标的第 N 根后续收盘」回填（口径同 features.make_labels）；
5. close 轮 heartbeat 自动执行观察层（不新增调度），失败只降级不影响决策；
6. **合同**：决策链模块不 import ``panfeng.ml``，也不引用账本表。
"""

from __future__ import annotations

import ast
from datetime import date, datetime, timedelta, timezone
import json
import math
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from panfeng.ml.observation import (
    build_ledger_rows,
    compute_outcome_updates,
    load_shadow_model,
    record_ml_observation,
    score_universe,
)
from panfeng.storage.duckdb_store import DuckDBStore

ROOT = Path(__file__).resolve().parents[1]
TZ = timezone.utc


def _business_days(start: date, count: int) -> list[date]:
    days: list[date] = []
    cursor = start
    while len(days) < count:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


def _synthetic_bars(symbols: list[str], dates: list[date]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for offset, symbol in enumerate(symbols):
        price = 10.0 + 1.5 * offset
        for index, trade_date in enumerate(dates):
            wave = math.sin((index + 2 * offset) / 5.0) * 0.12
            drift = 0.002 * ((index * (offset + 1)) % 5 - 2)
            close = round(price * (1.0 + wave * 0.1 + drift), 4)
            rows.append(
                {
                    "thscode": symbol,
                    "trade_date": trade_date,
                    "open": round(close * 0.995, 4),
                    "high": round(close * 1.006, 4),
                    "low": round(close * 0.994, 4),
                    "close": close,
                    "volume": 1000 + 10 * index + 37 * offset,
                    "turnover": close * 1000.0,
                }
            )
    return rows


def _bars_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def _seed_daily_bars(store: DuckDBStore, rows: list[dict[str, Any]]) -> None:
    store.connection.executemany(
        """
        INSERT INTO daily_bars (
            thscode, trade_date, open, high, low, close, volume, turnover,
            source, adjust, timestamp, ingested_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'hithink', 'forward', NULL, current_timestamp)
        """,
        [
            (
                row["thscode"],
                row["trade_date"],
                row["open"],
                row["high"],
                row["low"],
                row["close"],
                row["volume"],
                row["turnover"],
            )
            for row in rows
        ],
    )


def _report_payload(
    trade_date: str, *, candidates: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    return {
        "strategy_candidates": (
            candidates
            if candidates is not None
            else [
                {
                    "candidate_id": f"000001.SZ:{trade_date}:breakout_follow",
                    "symbol": "000001.SZ",
                    "trade_date": trade_date,
                    "strategy_id": "breakout_follow",
                    "setup_type": "breakout",
                    "classification": "watch_only",
                    "resolved_action_type": "no_action",
                    "reason_codes": [
                        "condition_failed:market_tailwind",
                        "veto:sector_retreat",
                    ],
                    "market_regime": "range",
                },
                {
                    "candidate_id": f"000002.SZ:{trade_date}:range_pullback",
                    "symbol": "000002.SZ",
                    "trade_date": trade_date,
                    "strategy_id": "range_pullback",
                    "setup_type": "pullback",
                    "classification": "starter_only",
                    "resolved_action_type": "open",
                    "reason_codes": [],
                    "market_regime": "range",
                },
                {
                    "candidate_id": f"999999.SZ:{trade_date}:watch",
                    "symbol": "999999.SZ",
                    "trade_date": trade_date,
                    "strategy_id": "watch_or_reject",
                    "setup_type": None,
                    "classification": "watch_only",
                    "resolved_action_type": "no_action",
                    "reason_codes": ["condition_unknown:reclaimed_vwap"],
                    "market_regime": "range",
                },
            ]
        ),
        "position_actions": [
            {
                "candidate_id": f"000001.SZ:{trade_date}:breakout_follow",
                "action_type": "no_action",
                "executable": False,
            },
            {
                "candidate_id": f"000002.SZ:{trade_date}:range_pullback",
                "action_type": "open",
                "executable": True,
            },
        ],
    }


# ---------------------------------------------------------------------------
# 1. migration + store
# ---------------------------------------------------------------------------


def test_ml_shadow_migration_creates_table_and_is_idempotent(tmp_path: Path):
    db = tmp_path / "db.duckdb"
    with DuckDBStore(db) as store:
        applied = store.connection.execute(
            "SELECT 1 FROM schema_migrations WHERE name = '026_ml_shadow_ledger.sql'"
        ).fetchone()
        assert applied is not None
        assert store.count("ml_shadow_ledger") == 0
    # Second open must not re-run or fail.
    with DuckDBStore(db) as store:
        assert store.count("ml_shadow_ledger") == 0


def test_store_ledger_roundtrip_is_idempotent_and_never_overwrites_outcomes(
    tmp_path: Path,
):
    created = datetime(2026, 9, 30, 9, 0, tzinfo=TZ)
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        row = {
            "trade_date": date(2026, 9, 30),
            "candidate_id": "000001.SZ:2026-09-30:breakout_follow",
            "symbol": "000001.SZ",
            "strategy_id": "breakout_follow",
            "setup_type": "breakout",
            "classification": "watch_only",
            "action_type": "no_action",
            "executable": False,
            "blocked_reason_codes": ["condition_failed:market_tailwind"],
            "market_regime": "range",
            "model_version": "deadbeefdeadbeef",
            "model_probability": 0.4123,
            "model_rank": 12,
            "model_percentile": 0.24,
            "model_risk": 0.5877,
            "created_at": created,
        }
        assert store.record_ml_shadow_rows([row]) == 1
        # Upsert same key converges instead of duplicating.
        assert store.record_ml_shadow_rows([row]) == 1
        assert store.count("ml_shadow_ledger") == 1

        # Backfill one horizon; a later rewrite of the same candidate row
        # (e.g. rerun of the same close day) must keep the realised value.
        assert (
            store.update_ml_shadow_outcomes(
                [
                    {
                        "trade_date": "2026-09-30",
                        "candidate_id": row["candidate_id"],
                        "forward_return_1d": 0.0123,
                        "outcome_updated_at": datetime(2026, 10, 2, 9, 0, tzinfo=TZ),
                    }
                ]
            )
            == 1
        )
        store.record_ml_shadow_rows([row])
        stored = store.read_ml_shadow_rows(trade_date="2026-09-30")
        assert len(stored) == 1
        assert stored[0]["forward_return_1d"] == pytest.approx(0.0123)
        assert stored[0]["model_probability"] == pytest.approx(0.4123)
        assert json.loads(stored[0]["blocked_reason_codes"]) == [
            "condition_failed:market_tailwind"
        ]
        pending = store.read_pending_ml_shadow_rows()
        assert [item["candidate_id"] for item in pending] == [row["candidate_id"]]


def test_store_ledger_rejects_malformed_rows(tmp_path: Path):
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        base = {
            "trade_date": date(2026, 9, 30),
            "candidate_id": "c:1",
            "symbol": "000001.SZ",
            "model_version": "v",
            "created_at": datetime(2026, 9, 30, 9, 0, tzinfo=TZ),
        }
        with pytest.raises(ValueError, match="symbol"):
            store.record_ml_shadow_rows([{**base, "symbol": "not-a-symbol"}])
        with pytest.raises(ValueError, match="model_rank"):
            store.record_ml_shadow_rows([{**base, "model_rank": 0}])
        with pytest.raises(ValueError, match="model_probability"):
            store.record_ml_shadow_rows([{**base, "model_probability": float("nan")}])


# ---------------------------------------------------------------------------
# 2. frozen snapshot + scoring fail-closed
# ---------------------------------------------------------------------------


def test_bundled_shadow_model_loads_and_version_is_content_hash():
    snapshot = load_shadow_model()
    assert snapshot["trained_through"] == "2026-12-23"
    assert len(snapshot["version"]) == 16
    assert snapshot["feature_names"]
    assert load_shadow_model()["version"] == snapshot["version"]


def test_load_shadow_model_rejects_wrong_feature_mode(tmp_path: Path):
    bogus = tmp_path / "bogus.json"
    bogus.write_text(
        json.dumps({"artifact_type": "ml_shadow_model", "feature_mode": "raw"}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="rank"):
        load_shadow_model(bogus)


def test_score_universe_scores_cross_section_and_fails_closed_when_thin():
    symbols = [f"00000{i}.SZ" for i in range(1, 7)]
    dates = _business_days(date(2026, 6, 1), 85)
    bars = _bars_frame(_synthetic_bars(symbols, dates))
    snapshot = load_shadow_model()
    as_of = dates[-1]

    scored = score_universe(bars, as_of=as_of, snapshot=snapshot, min_cross_section=5)
    assert len(scored) == 6
    assert list(scored["rank"]) == [1, 2, 3, 4, 5, 6]
    assert scored["probability"].is_monotonic_decreasing
    assert (scored["probability"] > 0).all() and (scored["probability"] < 1).all()
    assert (scored["risk"] == 1.0 - scored["probability"]).all()
    assert (scored["percentile"] == scored["rank"] / 6.0).all()

    # Cross-section below the minimum -> no scores at all (never partial guesses).
    assert score_universe(
        bars, as_of=as_of, snapshot=snapshot, min_cross_section=7
    ).empty
    # A date with no bars -> empty frame.
    assert score_universe(
        bars,
        as_of=date(2026, 1, 1),
        snapshot=snapshot,
        min_cross_section=5,
    ).empty


# ---------------------------------------------------------------------------
# 3. candidate ledger rows
# ---------------------------------------------------------------------------


def test_build_ledger_rows_projects_candidates_and_skips_foreign_rows():
    trade_date = date(2026, 9, 30)
    payload = _report_payload("2026-09-30")
    payload["strategy_candidates"].extend(
        [
            {
                "candidate_id": "999998.SZ:2026-09-29:breakout_follow",
                "symbol": "999998.SZ",
                "trade_date": "2026-09-29",
            },
            {"symbol": "NOPE.SZ"},  # missing candidate_id -> skipped
            dict(payload["strategy_candidates"][0]),  # duplicate id -> skipped
        ]
    )
    scores = pd.DataFrame(
        {
            "thscode": ["000001.SZ", "000002.SZ"],
            "probability": [0.62, 0.41],
            "rank": [1, 2],
            "percentile": [0.5, 1.0],
            "risk": [0.38, 0.59],
        }
    )
    rows, skipped = build_ledger_rows(
        payload,
        scores,
        trade_date=trade_date,
        model_version="deadbeefdeadbeef",
        created_at=datetime(2026, 9, 30, 9, 0, tzinfo=TZ),
    )
    assert skipped == 3
    assert len(rows) == 3
    by_symbol = {row["symbol"]: row for row in rows}
    blocked = by_symbol["000001.SZ"]
    assert blocked["executable"] is False
    assert blocked["action_type"] == "no_action"
    assert blocked["blocked_reason_codes"] == [
        "condition_failed:market_tailwind",
        "veto:sector_retreat",
    ]
    assert blocked["model_probability"] == pytest.approx(0.62)
    assert blocked["model_rank"] == 1
    assert blocked["market_regime"] == "range"
    assert by_symbol["000002.SZ"]["executable"] is True
    # Symbol with no score still lands in the ledger with NULL model columns.
    unscored = by_symbol["999999.SZ"]
    assert unscored["model_probability"] is None
    assert unscored["model_rank"] is None
    assert unscored["blocked_reason_codes"] == ["condition_unknown:reclaimed_vwap"]


# ---------------------------------------------------------------------------
# 4. outcome backfill semantics
# ---------------------------------------------------------------------------


def test_outcome_updates_follow_same_symbol_bar_count_and_never_overwrite():
    dates = _business_days(date(2026, 9, 1), 15)
    closes = [10.0 + index for index in range(len(dates))]
    bars = pd.DataFrame(
        {
            "thscode": ["000001.SZ"] * len(dates) + ["000002.SZ"] * len(dates),
            "trade_date": dates + dates,
            "open": closes + closes,
            "high": closes + closes,
            "low": closes + closes,
            "close": closes + [50.0] * len(dates),
            "volume": [100] * (2 * len(dates)),
            "turnover": [1000.0] * (2 * len(dates)),
        }
    )
    pending = [
        {
            "trade_date": dates[2],
            "candidate_id": "000001.SZ:2026-09-03:breakout_follow",
            "symbol": "000001.SZ",
            "forward_return_1d": 0.02,  # already realised: must be kept
            "forward_return_3d": None,
            "forward_return_5d": None,
            "forward_return_10d": None,
        },
        {
            "trade_date": dates[-3],
            "candidate_id": "000002.SZ:2026-09-10:watch",
            "symbol": "000002.SZ",
            "forward_return_1d": None,
            "forward_return_3d": None,
            "forward_return_5d": None,
            "forward_return_10d": None,
        },
    ]
    now = datetime(2026, 10, 1, 9, 0, tzinfo=TZ)
    updates = compute_outcome_updates(pending, bars, now=now)
    by_candidate = {item["candidate_id"]: item for item in updates}

    first = by_candidate["000001.SZ:2026-09-03:breakout_follow"]
    assert "forward_return_1d" not in first  # existing value untouched
    # dates[2] close = 12.0; dates[5] close = 15.0 -> +25%
    assert first["forward_return_3d"] == pytest.approx(15.0 / 12.0 - 1.0)
    assert first["forward_return_5d"] == pytest.approx(17.0 / 12.0 - 1.0)
    assert first["forward_return_10d"] == pytest.approx(22.0 / 12.0 - 1.0)

    second = by_candidate["000002.SZ:2026-09-10:watch"]
    # Only two bars after dates[-3]; 1d/3d unavailable except 1d? dates[-3]+1 = dates[-2] exists.
    assert second["forward_return_1d"] == pytest.approx(0.0)
    assert "forward_return_3d" not in second
    # Never reads another symbol's prices: AAA002 is flat at 50.
    assert second["forward_return_1d"] == pytest.approx(50.0 / 50.0 - 1.0)


def test_outcome_updates_empty_when_nothing_pending_or_no_bars():
    now = datetime(2026, 10, 1, 9, 0, tzinfo=TZ)
    assert compute_outcome_updates([], pd.DataFrame(), now=now) == []
    pending = [
        {
            "trade_date": date(2026, 9, 30),
            "candidate_id": "c:1",
            "symbol": "000001.SZ",
            "forward_return_1d": None,
            "forward_return_3d": None,
            "forward_return_5d": None,
            "forward_return_10d": None,
        }
    ]
    assert compute_outcome_updates(pending, pd.DataFrame(), now=now) == []


# ---------------------------------------------------------------------------
# 5. end-to-end record_ml_observation
# ---------------------------------------------------------------------------


def test_record_ml_observation_end_to_end_with_backfill(tmp_path: Path):
    db = tmp_path / "db.duckdb"
    symbols = [f"00000{i}.SZ" for i in range(1, 7)]
    dates = _business_days(date(2026, 6, 1), 95)
    as_of = dates[-1]
    bars = _synthetic_bars(symbols, dates)
    with DuckDBStore(db) as store:
        _seed_daily_bars(store, bars)

    report_path = tmp_path / "report.json"
    payload = _report_payload(as_of.isoformat())
    report_path.write_text(
        json.dumps({"schema_version": 2, "payload": payload}), encoding="utf-8"
    )
    generated = datetime(2026, 9, 30, 9, 0, tzinfo=TZ)
    summary = record_ml_observation(
        db_path=db,
        trade_date=as_of,
        report_path=report_path,
        generated_at=generated,
        min_cross_section=5,
    )
    assert summary["candidate_rows"] == 3
    assert summary["scored_rows"] == 2
    assert summary["unscored_rows"] == 1
    assert summary["cross_section"] == 6
    assert summary["outcomes_updated"] == 0
    assert summary["pending_rows"] == 3
    assert summary["model_version"] == load_shadow_model()["version"]

    # Rerun same close day: idempotent, still 3 ledger rows.
    record_ml_observation(
        db_path=db,
        trade_date=as_of,
        report_path=report_path,
        generated_at=generated,
        min_cross_section=5,
    )
    with DuckDBStore(db) as store:
        rows = store.read_ml_shadow_rows(trade_date=as_of)
        assert len(rows) == 3
        by_symbol = {row["symbol"]: row for row in rows}
        assert by_symbol["000001.SZ"]["model_probability"] is not None
        assert by_symbol["000001.SZ"]["model_rank"] >= 1
        assert by_symbol["999999.SZ"]["model_probability"] is None

    # Later close day: only backfill runs (empty candidate list), outcomes fill.
    future_dates = _business_days(dates[-1] + timedelta(days=1), 12)
    extra_symbols = ["000001.SZ", "000002.SZ", "999999.SZ"]
    future_bars = _synthetic_bars(extra_symbols, future_dates)
    with DuckDBStore(db) as store:
        store.connection.executemany(
            """
            INSERT INTO daily_bars (
                thscode, trade_date, open, high, low, close, volume, turnover,
                source, adjust, timestamp, ingested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'hithink', 'forward', NULL, current_timestamp)
            """,
            [
                (
                    row["thscode"],
                    row["trade_date"],
                    row["open"],
                    row["high"],
                    row["low"],
                    row["close"],
                    row["volume"],
                    row["turnover"],
                )
                for row in future_bars
            ],
        )
    later = future_dates[-1]
    empty_report = tmp_path / "report-empty.json"
    empty_report.write_text(
        json.dumps(
            {
                "schema_version": 2,
                "payload": _report_payload(later.isoformat(), candidates=[]),
            }
        ),
        encoding="utf-8",
    )
    second = record_ml_observation(
        db_path=db,
        trade_date=later,
        report_path=empty_report,
        generated_at=datetime(2026, 10, 20, 9, 0, tzinfo=TZ),
        min_cross_section=5,
    )
    assert second["candidate_rows"] == 0
    # Only the two candidates with a bar on the observation date can realise
    # forward returns; the symbol without any bar stays NULL and pending.
    assert second["outcomes_updated"] == 2
    assert second["pending_rows"] == 3
    with DuckDBStore(db) as store:
        filled = {
            row["symbol"]: row for row in store.read_ml_shadow_rows(trade_date=as_of)
        }
        for symbol in ("000001.SZ", "000002.SZ"):
            assert filled[symbol]["forward_return_1d"] is not None
            assert filled[symbol]["forward_return_5d"] is not None
            assert filled[symbol]["forward_return_10d"] is not None
        assert filled["999999.SZ"]["forward_return_1d"] is None
        pending_after = store.read_pending_ml_shadow_rows()
        assert [item["symbol"] for item in pending_after] == ["999999.SZ"]


def test_record_ml_observation_marks_unscored_when_no_bars(tmp_path: Path):
    db = tmp_path / "db.duckdb"
    with DuckDBStore(db):
        pass
    report_path = tmp_path / "report.json"
    report_path.write_text(
        json.dumps(
            {
                "payload": _report_payload(
                    "2026-09-30",
                    candidates=[
                        {
                            "candidate_id": "000001.SZ:2026-09-30:breakout_follow",
                            "symbol": "000001.SZ",
                            "trade_date": "2026-09-30",
                            "strategy_id": "breakout_follow",
                            "classification": "watch_only",
                            "reason_codes": ["condition_failed:market_tailwind"],
                        }
                    ],
                )
            }
        ),
        encoding="utf-8",
    )
    summary = record_ml_observation(
        db_path=db,
        trade_date="2026-09-30",
        report_path=report_path,
        generated_at=datetime(2026, 9, 30, 9, 0, tzinfo=TZ),
        min_cross_section=5,
    )
    assert summary["candidate_rows"] == 1
    assert summary["scored_rows"] == 0
    assert summary["unscored_rows"] == 1
    with DuckDBStore(db) as store:
        rows = store.read_ml_shadow_rows()
        assert len(rows) == 1
        assert rows[0]["model_probability"] is None
        assert rows[0]["model_rank"] is None
        assert rows[0]["model_version"] == load_shadow_model()["version"]


# ---------------------------------------------------------------------------
# 6. heartbeat wiring: close session runs the observation layer
# ---------------------------------------------------------------------------


def _run_close_heartbeat(
    tmp_path: Path, *, signal_input_rows: list[dict[str, object]] | None = None
):
    from panfeng.automation.heartbeat import run_heartbeat
    from test_heartbeat_automation import _HeartbeatRunner

    run_id = "2026-08-27-close-20260827T030000000000Z"
    run_dir = tmp_path / "automation" / "2026-08-27" / run_id
    runner = _HeartbeatRunner(run_dir, signal_input_rows=signal_input_rows)
    return run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        run_dir=run_dir,
        generated_at=datetime(2026, 8, 27, 3, tzinfo=TZ),
        max_probe_candidates=0,
        runner=runner,
    )


def test_close_heartbeat_records_ml_observation_after_decision(tmp_path: Path):
    from test_v2_production_chain import _with_action_row

    with DuckDBStore(tmp_path / "db.duckdb"):
        pass  # DB exists so the observation layer is allowed to run

    result = _run_close_heartbeat(tmp_path, signal_input_rows=[_with_action_row()])

    assert result["status"] == "completed"
    assert result["decision_status"] == "ready"
    layers = [step.get("layer") for step in result["steps"]]
    assert "ml_observation" in layers
    assert layers.index("v2_decision") < layers.index("ml_observation")
    step = next(
        item for item in result["steps"] if item.get("layer") == "ml_observation"
    )
    assert step["status"] == "succeeded"
    assert step["candidate_rows"] >= 1
    assert step["artifact_paths"] == [result["artifacts"]["ml_observation"]]

    artifact = json.loads(
        (tmp_path / result["artifacts"]["ml_observation"]).read_text(encoding="utf-8")
    )
    assert artifact["artifact_type"] == "ml_observation"
    assert artifact["trade_date"] == "2026-08-27"
    assert artifact["model_version"] == load_shadow_model()["version"]

    # Ledger was written by the hook and stays isolated from published actions.
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        rows = store.read_ml_shadow_rows(trade_date="2026-08-27")
    assert rows
    assert all(row["model_probability"] is None for row in rows)  # no bars -> no guess
    assert result["final_actions"] == []


def test_ml_observation_failure_degrades_without_touching_decisions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        "panfeng.ml.observation.record_ml_observation",
        lambda **_: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    failing_root = tmp_path / "failing"
    failing_root.mkdir()
    with DuckDBStore(failing_root / "db.duckdb"):
        pass  # DB exists, so the hook runs and takes the failure branch
    result = _run_close_heartbeat(failing_root)

    assert result["status"] == "completed"
    assert result["decision_status"] == "ready"
    assert "ml_observation_failed" in result["errors"]
    step = next(
        item for item in result["steps"] if item.get("layer") == "ml_observation"
    )
    assert step["status"] == "failed"
    assert "ml_observation" not in result["artifacts"]
    assert result["final_actions"] == []


# ---------------------------------------------------------------------------
# 7. contract: the decision chain never imports ML or touches the ledger
# ---------------------------------------------------------------------------

_DECISION_CHAIN_FILES = (
    "panfeng/automation/v2_decision.py",
    "panfeng/automation/v2_pipeline.py",
    "panfeng/automation/evidence.py",
    "panfeng/automation/signal_input.py",
    "panfeng/automation/position_add.py",
    "panfeng/automation/profit_reduce.py",
    "panfeng/automation/stop_exit.py",
    "panfeng/strategies/definitions.py",
    "panfeng/strategies/rules.py",
    "panfeng/strategies/setup_evaluator.py",
    "panfeng/execution/orders.py",
)


def test_decision_chain_never_imports_ml_or_references_shadow_ledger():
    for relative in _DECISION_CHAIN_FILES:
        path = ROOT / relative
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                assert not name.startswith("panfeng.ml"), (
                    f"{relative} must not import ML module: {name}"
                )
        assert "ml_shadow" not in source, (
            f"{relative} must not reference the shadow ledger"
        )
