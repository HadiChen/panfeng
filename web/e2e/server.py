"""Serve the production dashboard against disposable E2E artifacts."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from typing import Any

import duckdb


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from panfeng.dashboard.account_api import AccountQueryService  # noqa: E402
from panfeng.dashboard.api import create_dashboard_app  # noqa: E402
from panfeng.dashboard.config import DashboardConfig  # noqa: E402
from panfeng.dashboard.decision_api import (  # noqa: E402
    DecisionBundleStore,
    DecisionProjectionService,
)
from panfeng.dashboard.lifecycle_api import (  # noqa: E402
    PaperCalendarService,
    PoolLifecycleService,
    TodayRunsService,
)
from panfeng.reports.artifacts import make_report_id  # noqa: E402
from panfeng.reports.decision_bundle import build_decision_bundle  # noqa: E402
from tests.dashboard_fixtures import (  # noqa: E402
    build_dashboard_artifacts,
    build_dashboard_index,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=18765)
    return parser.parse_args()


def _position_action(
    *, trade_date: str, decision_status: str, reason_codes: list[str]
) -> dict[str, Any]:
    """A canonical ActionPlan.

    ``build_decision_bundle`` normalizes every position action through
    ``ActionPlan.from_dict`` and then requires its ``action_plan_id`` to be one
    of the ``canonical_objects`` ids, so the fixture cannot use ad-hoc keys
    (an unknown key such as ``code`` is rejected outright).
    """
    stamp = f"{trade_date}T01:00:00+00:00"
    return {
        "object_type": "action_plan",
        "action_plan_id": "action-600460",
        "candidate_id": "candidate-600460",
        "account_id": None,
        "action_type": "no_action",
        "classification": "watch_only",
        "decision_status": decision_status,
        "structure_stage": "downtrend",
        "setup_type": "watch_or_reject",
        "risk_overlay": "none",
        "evidence_status": "single_source",
        "generated_at": stamp,
        "as_of": stamp,
        "source": "v2_minimal_pipeline",
        "data_date": trade_date,
        "confidence": 1.0,
        "is_hard_constraint": False,
        "executable": False,
        "entry_band": None,
        "no_chase": True,
        "current_price": None,
        "chase_forbidden_above": None,
        "pressure": None,
        "invalidation": None,
        "position_precondition": "none",
        "sellable_quantity": 500,
        "locked_quantity": 100,
        "reason_codes": reason_codes,
        "research_only": True,
        "evidence_refs": ["#/canonical_objects/0"],
    }


def build_decision_artifacts(root: Path) -> None:
    payload: dict[str, Any] = {
        "data_integrity": {
            "status": "partial",
            "source_gates": {"intraday": {"status": "single_source", "allowed": False}},
            "reason_codes": ["intraday_confirmation_missing"],
        },
        # ``regime``/``stage`` are kept because DecisionPage still renders them;
        # ``status``/``trade_date`` are what the pipeline actually writes and
        # what the v2 overview reads.
        "market_state": {"regime": "risk_on", "status": "risk_on"},
        "sector_state": {"stage": "rotation", "status": "rotation"},
        # Canonical StrategyCandidate shape (P2-1c batch 3): the flat ``code``
        # key stays only because DecisionPage's identity fallback reads it.
        # ``classification`` carries the account-action value;
        # ``candidate_classification`` carries the time-validity value - the
        # fixture used to store the time-validity value under
        # ``classification``, which is exactly the mixing TODO.md:95 forbids.
        "strategy_candidates": [
            {
                "object_type": "strategy_candidate",
                "candidate_id": "candidate-600460",
                "code": "600460.SH",
                "symbol": "600460.SH",
                "strategy_id": "trend_breakout_pullback",
                "strategy_version": "1.0.0",
                "signal_stage": "prelaunch_turn",
                "current_price": 24.3,
                "pressure": 26.8,
                "invalidation": 22.7,
                "invalidation_price": 22.7,
                "trigger_price": 25.9,
                "chase_forbidden_above": 26.35,
                "entry_band": {"low": 24.1, "high": 24.5},
                "ma5": 23.9,
                "atr": 0.92,
                "atr_pct": 0.038,
                "volume_ma5": 41230000,
                "candidate_classification": "tomorrow_confirm",
                "classification": "watch_only",
                "setup": {"setup_type": "trend_breakout_pullback"},
                "evidence_refs": ["#/canonical_objects/0"],
                "trade_date": "2026-09-04",
                "generated_at": "2026-09-04T07:30:00+00:00",
                "asset_type": "stock",
                # P0-3: canonical SignalEvidence riding the candidate.
                "evidence": [
                    {
                        "object_type": "signal_evidence",
                        "evidence_id": "ev:600460.SH:2026-09-04:structure",
                        "kind": "structure",
                        "status": "available",
                        "as_of": "2026-09-04T07:30:00+00:00",
                        "generated_at": "2026-09-04T07:30:00+00:00",
                        "source": "signal_input",
                        "data_date": "2026-09-04",
                        "confidence": 0.8,
                        "is_hard_constraint": False,
                        "evidence_refs": ["fact:signal_input:2026-09-04:600460.SH"],
                        "research_only": True,
                    }
                ],
                "risk_overlay": {
                    "status": "downgrade",
                    "reason_codes": ["divergence_warning"],
                },
                # 批次 56：setup 条件清单 / 阶段流水 / 风险快照，形状对照
                # 2026-10-30 intraday 真实工件。
                "setup_evaluation": {
                    "status": "watch",
                    "setup_type": "trend_breakout_pullback",
                    "t1_required": True,
                    "trigger_price": 25.9,
                    "invalidation_price": 22.7,
                    "no_chase": False,
                    "exit_record": None,
                    "reason_codes": [],
                    "required": ["core_setup_confirmed"],
                    "supporting": ["volume_confirm"],
                    "veto": ["source_conflict"],
                    "conditions": [
                        {
                            "name": "core_setup_confirmed",
                            "state": "passed",
                            "required": True,
                            "reason_code": "condition_passed:core_setup_confirmed",
                            "evidence_refs": [
                                "fact:600460.SH:2026-09-04",
                            ],
                        },
                        {
                            "name": "volume_confirm",
                            "state": "missing",
                            "required": False,
                            "reason_code": "missing_required:volume_confirm",
                            "evidence_refs": [],
                        },
                    ],
                },
                "risk_snapshot": {
                    "top_structure": False,
                    "high_volume_stalling": False,
                    "bearish_divergence": False,
                    "acceleration_risk": "none",
                },
                "structure_snapshot": {
                    "structure_rule": "trend_reclaim",
                    "structure_transition": "stage_confirmed",
                    "trigger_price": 25.9,
                },
                "transition_history": [
                    {
                        "stage": "pre_launch",
                        "transition": "stage_confirmed",
                        "rule": "trend_reclaim",
                    },
                ],
                "sector_id": "885430.TI",
                "sector_stage": "rotation",
            }
        ],
        "position_actions": [
            _position_action(
                trade_date="2026-09-04",
                decision_status="partial",
                reason_codes=["intraday_confirmation_missing"],
            )
        ],
        "execution_plan": {
            "action_type": "no_action",
            "entry_band": None,
            "no_chase": True,
            "pressure": None,
            "invalidation": None,
            "size": 0,
            "sellable_quantity": 500,
            "locked_quantity": 100,
            "intraday_evidence_status": "single_source",
            "next_day_plan": "flat_open",
            # No ``next_day_paths`` here on purpose: no backend path emits it.
            # The mock used to supply it, which is how the page kept reading a
            # field the real payload never carries and silently rendered three
            # empty rows in production.
            "canonical_action": "no_action",
            "executable": False,
            "reason_codes": ["intraday_confirmation_missing"],
        },
        "t1_plan": {
            "high_open": {
                "trigger": "追踪压力位，不追高",
                "wait": "等待换手确认",
                "cancel": "跌回区间内取消",
                "invalidation": "跌破失效位",
                "becomes_sellable": "次日可卖",
            },
            "flat_open": {
                "trigger": "等待确认",
                "wait": "观察 VWAP 与 MA5",
                "cancel": "失守则取消",
                "invalidation": "跌破失效位",
                "becomes_sellable": "次日可卖",
            },
            "low_open": {
                "trigger": "跌破失效位则减仓",
                "wait": "等待企稳",
                "cancel": "站回失效位上方",
                "invalidation": "继续新低",
                "becomes_sellable": "次日可卖",
            },
        },
        # 批次 56：每标的执行计划 / 审阅阶段，形状对照真实工件。
        "execution_plans": [
            {
                "symbol": "600460.SH",
                "plan": {
                    "action_type": "hold",
                    "order_side": "hold",
                    "size": 500,
                    "entry_band": {"low": 24.1, "high": 24.5},
                    "pressure": 26.8,
                    "invalidation": 22.7,
                    "trigger_price": 25.9,
                    "no_chase": True,
                    "position_ratio": 0.1,
                    "intraday_evidence_status": "single_source",
                    "next_day_plan": "flat_open",
                    "strategy_conditions": {
                        "required": ["core_setup_confirmed"],
                        "supporting": [],
                        "veto": [],
                    },
                    "reason_codes": ["intraday_confirmation_missing"],
                },
            }
        ],
        "pipeline_stage": "review_pending",
        "review_hooks": {"review_due": "2026-09-08", "horizon": 3},
        "canonical_objects": [
            {"object_type": "action_plan", "object_id": "action-600460"}
        ],
        "source_dates": {"daily": "2026-09-04", "intraday": "2026-09-04"},
        "evidence_refs": ["#/strategy_candidates/0"],
        "transition_history": [
            {"from": "candidate", "to": "setup_confirmed", "at": "2026-09-04"}
        ],
        "account_constraints": {
            "cash_available": 100000,
            "sellable_quantity": 500,
            "locked_quantity": 100,
            "positions": [
                {
                    "symbol": "600460.SH",
                    "role": "trading_position",
                    "total_quantity": 500,
                    "sellable_quantity": 500,
                    "locked_quantity": 100,
                    "strategy_id": "trend_breakout_pullback",
                    "lot_ids": ["lot-0001", "lot-0002"],
                }
            ],
            "budget_decisions": [
                {
                    "symbol": "600460.SH",
                    "status": "rejected",
                    "proposed_quantity": 0,
                    "cash_delta": "0",
                    "exposure_delta": "0",
                    "binding_cap": None,
                    "reason_codes": ["no_budget_leg"],
                }
            ],
        },
        # 批次 56：行为纪律提醒（只读展示件）。
        "behavioral_reminders": [
            {
                "kind": "confirmation_bias",
                "trigger": "conflicting_evidence_present",
                "counter_evidence": (
                    "conflicting sources were adjudicated; re-read veto "
                    "reasons before acting"
                ),
                "evidence": "#/conflict_resolutions",
                "invalidation_ref": "#/execution_plan",
                "next_day_plan_ref": "#/t1_plan",
            }
        ],
    }
    # `latest` only honors ids built by make_report_id; the E2E fixture must use
    # the production naming contract or /decisions would have nothing to show.
    for trade_date, status, reason in (
        ("2026-09-04", "partial", "intraday_confirmation_missing"),
        ("2026-09-03", "blocked", "source_conflict"),
    ):
        report_id = make_report_id(
            date.fromisoformat(trade_date),
            "close",
            datetime(2026, 9, int(trade_date[-2:]), 1, 0, tzinfo=timezone.utc),
        )
        artifact_payload = {
            **payload,
            "position_actions": [
                _position_action(
                    trade_date=trade_date,
                    decision_status=status,
                    reason_codes=[reason],
                )
            ],
        }
        if status == "blocked":
            artifact_payload = {
                **artifact_payload,
                "data_integrity": {
                    **payload["data_integrity"],
                    "status": "blocked",
                    "reason_codes": [reason],
                },
                "execution_plan": {
                    **payload["execution_plan"],
                    "reason_codes": [reason],
                },
            }
        bundle = build_decision_bundle(
            report_id=report_id,
            input_manifest_hash=f"sha256:{report_id}",
            status=status,
            payload=artifact_payload,
        )
        report_dir = root / report_id
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(
            json.dumps(bundle.to_dict(), ensure_ascii=False, sort_keys=True, indent=2)
            + "\n",
            encoding="utf-8",
        )


PAPER_ROUND_ARTIFACT = {
    "schema_version": 1,
    "research_only": True,
    "trade_date": "2026-09-04",
    "session_clock": "close",
    "fill_batches": [
        {
            "trade_date": "2026-09-04",
            "fills": [
                {
                    "fill_id": "pf-e2e-1",
                    "symbol": "600460.SH",
                    "side": "buy",
                    "quantity": 500,
                    "price": "20.02",
                    "gross": "10010.00",
                    "fee": "5",
                    "executed_at": "2026-09-04T14:57:00+08:00",
                    "fill_basis": "close",
                }
            ],
            "rejections": [],
        }
    ],
    "reconciliation": {
        "consistent": True,
        "counts": {
            "executed": 1,
            "fills": 1,
            "orders": 2,
            "plans_actionable": 3,
            "refused": 1,
            "replayed": 0,
            "violations": 0,
        },
        "refused": [
            {
                "symbol": "000426.SZ",
                "action_type": "open",
                "stage": "match",
                "reason_code": "price_above_entry_band",
                "report_id": "2026-09-04-intraday-e2e",
            }
        ],
        "violations": [],
    },
    "warnings": [],
}


def build_paper_account_fixture(
    connection: duckdb.DuckDBPyConnection, decision_root: Path
) -> None:
    """Seed paper account tables + one paper round artifact for the /paper E2E."""
    connection.execute(
        """
        CREATE TABLE holding_accounts (
            account_id VARCHAR, starting_cash DECIMAL(18,6),
            cash_available DECIMAL(18,6), cash_reserved DECIMAL(18,6),
            total_equity DECIMAL(18,6), risk_budget DECIMAL(18,6),
            total_risk_budget DECIMAL(18,6), used_risk_budget DECIMAL(18,6),
            peak_equity DECIMAL(18,6), snapshot_at TIMESTAMP WITH TIME ZONE,
            version BIGINT, reconciliation_status VARCHAR
        )
        """
    )
    connection.execute(
        """
        INSERT INTO holding_accounts VALUES (
            'paper-account-001', 100000, 90000, 5000, 101000, 2000, 3000, 300,
            102000, '2026-09-04T15:05:00+08:00', 3, 'reconciled'
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE position_lots (
            lot_id VARCHAR, account_id VARCHAR, symbol VARCHAR,
            transaction_id VARCHAR, opened_at TIMESTAMP WITH TIME ZONE,
            opened_quantity BIGINT, remaining_quantity BIGINT,
            cost_basis DECIMAL(18,6), available_on DATE, sellability VARCHAR,
            role VARCHAR, holding_horizon VARCHAR, strategy_id VARCHAR,
            status VARCHAR
        )
        """
    )
    connection.execute(
        """
        INSERT INTO position_lots VALUES
            ('lot-e2e-1', 'paper-account-001', '600460.SH', 'tx-e2e-1',
             '2026-09-04T14:57:00+08:00', 500, 500, 20.0, '2026-09-07',
             'sellable_position', 'trading_position', 'swing_position',
             'range_pullback', 'open'),
            ('lot-e2e-closed', 'paper-account-001', '000426.SZ', 'tx-e2e-closed',
             '2026-08-20T14:57:00+08:00', 100, 0, 10.0, '2026-08-21',
             'sellable_position', 'trading_position', 'swing_position',
             'range_pullback', 'closed'),
            ('lot-e2e-real', 'real-ths-account-001', '600183.SH', 'tx-e2e-real',
             '2026-08-20T14:57:00+08:00', 200, 200, 30.0, '2026-08-21',
             'sellable_position', 'trading_position', 'swing_position',
             'range_pullback', 'open')
        """
    )
    connection.execute(
        """
        CREATE TABLE portfolio_transactions (
            transaction_id VARCHAR, symbol VARCHAR, side VARCHAR,
            quantity BIGINT, price DECIMAL(18,6), executed_at TIMESTAMP WITH TIME ZONE,
            role VARCHAR, strategy_id VARCHAR, reconciliation_source VARCHAR,
            account_id VARCHAR, holding_horizon VARCHAR, source_action_id VARCHAR,
            fee DECIMAL(18,6)
        )
        """
    )
    connection.execute(
        """
        INSERT INTO portfolio_transactions VALUES
            ('tx-e2e-1', '600460.SH', 'buy', 500, 20.02,
             '2026-09-04T14:57:00+08:00', 'trading_position', 'range_pullback',
             'paper_simulation', 'paper-account-001', 'swing_position',
             'act-e2e-1', 5),
            ('tx-e2e-real', '601899.SH', 'buy', 100, 18.0,
             '2026-08-20T14:57:00+08:00', 'trading_position', 'range_pullback',
             'paper_simulation', 'real-ths-account-001', 'swing_position',
             'act-e2e-real', 5)
        """
    )
    connection.execute(
        """
        CREATE TABLE daily_bars (
            thscode VARCHAR, trade_date DATE, open DOUBLE, high DOUBLE,
            low DOUBLE, close DOUBLE, volume BIGINT, turnover DOUBLE,
            source VARCHAR, adjust VARCHAR
        )
        """
    )
    connection.execute(
        """
        INSERT INTO daily_bars (thscode, trade_date, open, high, low, close,
            volume, turnover, source, adjust)
        VALUES ('600460.SH', DATE '2026-09-04', 20.5, 21.2, 20.3, 21.0,
            1000, 21000, 'hithink', 'forward')
        """
    )
    paper_dir = decision_root / "2026-09-04-paper"
    paper_dir.mkdir(parents=True, exist_ok=True)
    (paper_dir / "paper_round.json").write_text(
        json.dumps(PAPER_ROUND_ARTIFACT, ensure_ascii=False, sort_keys=True, indent=2)
        + "\n",
        encoding="utf-8",
    )


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _build_lifecycle_fixture(root: Path, *, today: str) -> frozenset[date]:
    """Deterministic fixture for pool lifecycle, P&L calendar and today's runs."""
    configs = root / "configs"
    configs.mkdir(parents=True, exist_ok=True)
    (configs / "watchlist.yaml").write_text(
        """version: 1
881141.TI:
  - symbol: "000423.SZ"
    added_on: "2026-09-04"
    reason: "三层规则通过"
    rule_snapshot: "pool-screener-2026-09-04.json"
    sector: "881141.TI"
881155.TI:
  - symbol: "600000.SH"
    added_on: "2026-09-04"
    reason: "三层规则通过"
    rule_snapshot: "pool-screener-2026-09-04.json"
    sector: "881155.TI"
indices: []
etfs: []
sector_indices: []
change_log:
  - version: 1
    as_of: "2026-09-04"
    rule_snapshot: "pool-screener-2026-09-04.json"
    entries_in: ["000423.SZ", "600000.SH"]
    entries_out: ["000538.SZ"]
    entries_held_locked: ["601919.SH"]
""",
        encoding="utf-8",
    )
    (configs / "automation.yaml").write_text(
        """sector_by_symbol:
  "000423.SZ": "881141.TI"
  "600000.SH": "881155.TI"
industry_by_symbol:
  "000423.SZ": "中药"
core_symbols_by_sector: {}
""",
        encoding="utf-8",
    )
    _write_json(
        root
        / "docs"
        / "v2"
        / "implementation-plan"
        / "evidence"
        / "pool-rotation-diff-2026-09-11.json",
        {
            "as_of": "2026-09-11",
            "screener": "docs/v2/implementation-plan/evidence/batch-61-64/pool-screener-2026-09-11.json",
            "rules": {"min_turnover": 200000000.0, "per_sector": 4},
            "entries_in": [
                {
                    "symbol": "000423.SZ",
                    "sector": "881141.TI",
                    "reason": "三层规则通过",
                }
            ],
            "entries_out": [
                {
                    "symbol": "000538.SZ",
                    "sector": "881141.TI",
                    "reason": "排名未进前4",
                }
            ],
            "entries_kept": [
                {
                    "symbol": "600000.SH",
                    "sector": "881155.TI",
                    "reason": "保持",
                }
            ],
            "entries_held_locked": [
                {
                    "symbol": "601919.SH",
                    "sector": "881148.TI",
                    "reason": "当前持仓锁定保留",
                }
            ],
            "new_industry_unlabelled": ["600000.SH"],
        },
    )
    v2 = root / "data" / "reports" / "v2"
    _write_json(
        v2 / "2026-09-03-paper" / "paper_round.json",
        {
            "settlement": {
                "total_equity": 100000,
                "fills": 0,
                "account_id": "paper-account-001",
            },
            "pnl": {"realized_pnl": 0},
            "reconciliation": {"violations": []},
        },
    )
    _write_json(
        v2 / "2026-09-04-paper" / "paper_round.json",
        {
            "settlement": {
                "total_equity": 101000,
                "fills": 1,
                "account_id": "paper-account-001",
            },
            "pnl": {"realized_pnl": 1000},
            "fill_batches": [
                {
                    "trade_date": "2026-09-04",
                    "fills": [
                        {
                            "symbol": "600460.SH",
                            "side": "buy",
                            "quantity": 100,
                            "price": "10.0",
                            "fee": "5",
                            "fill_basis": "close",
                            "executed_at": "2026-09-04T14:57:00+08:00",
                        }
                    ],
                }
            ],
            "reconciliation": {"violations": []},
        },
    )
    (v2 / "2026-09-04-paper" / "paper_round.md").write_text(
        "# 2026-09-04 paper round\n", encoding="utf-8"
    )
    _write_json(
        v2 / "2026-09-04-preopen-20260904T010000000000Z" / "report.json",
        {
            "status": "completed",
            "payload": {
                "mode": "preopen",
                "run_id": "2026-09-04-preopen-20260904T010000000000Z",
                "execution_plans": [
                    {
                        "symbol": "600460.SH",
                        "plan": {"action_type": "open", "executable": True},
                    },
                    {
                        "symbol": "600519.SH",
                        "plan": {"action_type": "no_action", "executable": False},
                    },
                ],
            },
        },
    )
    _write_json(
        v2 / f"{today}-preopen-20260904T010000000000Z" / "report.json",
        {
            "status": "completed",
            "payload": {
                "mode": "preopen",
                "run_id": f"{today}-preopen-20260904T010000000000Z",
                "execution_plans": [
                    {
                        "symbol": "600460.SH",
                        "plan": {"action_type": "open", "executable": True},
                    },
                    {
                        "symbol": "600519.SH",
                        "plan": {"action_type": "no_action", "executable": False},
                    },
                ],
            },
        },
    )
    _write_json(
        v2 / f"{today}-paper" / "paper_round.json",
        {
            "settlement": {
                "total_equity": 101000,
                "fills": 1,
                "account_id": "paper-account-001",
            },
            "pnl": {"realized_pnl": 1000},
            "reconciliation": {"violations": []},
        },
    )
    return frozenset({date(2026, 9, 3), date(2026, 9, 4)})


def main() -> int:
    import uvicorn

    args = parse_args()
    if not 1 <= args.port <= 65535:
        raise SystemExit("port must be between 1 and 65535")

    static_root = REPOSITORY_ROOT / "web" / "dist"
    if not (static_root / "index.html").is_file():
        raise SystemExit("production dashboard is not built; run pnpm run build")

    with TemporaryDirectory(prefix="panfeng-dashboard-e2e-") as temporary:
        fixture_root = Path(temporary)
        index = build_dashboard_index(
            fixture_root / "index.duckdb", include_artifact_cases=True
        )
        reports_root = fixture_root / "reports" / "daily"
        build_dashboard_artifacts(reports_root, index=index)
        decision_root = fixture_root / "reports" / "v2"
        build_decision_artifacts(decision_root)
        with duckdb.connect(str(index["path"])) as connection:
            connection.execute(
                "UPDATE report_runs SET generated_at = TIMESTAMP '2099-01-01 00:00:00' "
                "WHERE report_id = ?",
                ["2026-08-29-close-20260829T070000000000Z"],
            )
            # P3-3 / 797: frozen minute bars so the read-only time-series page has
            # a persisted series to render. Timestamps precede the 2026-09-04
            # decision's generated_at (01:00Z) so the future-data guard keeps them.
            connection.execute(
                """
                CREATE TABLE minute_bars (
                    thscode VARCHAR, timestamp TIMESTAMP, open DOUBLE, high DOUBLE,
                    low DOUBLE, close DOUBLE, volume DOUBLE, turnover DOUBLE,
                    source VARCHAR
                )
                """
            )
            connection.executemany(
                "INSERT INTO minute_bars VALUES (?,?,?,?,?,?,?,?,?)",
                [
                    # Prior trading day close -> overnight gap reference.
                    (
                        "600460.SH",
                        datetime(2026, 9, 3, 6, 0),
                        9.9,
                        10.1,
                        9.8,
                        10.0,
                        500.0,
                        5000.0,
                        "hithink",
                    ),
                    (
                        "600460.SH",
                        datetime(2026, 9, 4, 0, 30),
                        10.5,
                        10.6,
                        10.4,
                        10.5,
                        1000.0,
                        10500.0,
                        "hithink",
                    ),
                    (
                        "600460.SH",
                        datetime(2026, 9, 4, 0, 40),
                        10.5,
                        10.7,
                        10.5,
                        10.6,
                        1000.0,
                        10600.0,
                        "hithink",
                    ),
                    (
                        "600460.SH",
                        datetime(2026, 9, 4, 0, 50),
                        10.6,
                        10.8,
                        10.6,
                        10.7,
                        1000.0,
                        10700.0,
                        "hithink",
                    ),
                ],
            )
            # ML 观察期影子账本：按生产迁移 026 建表并塞 2 日 4 行样本，
            # 让研究页「ML 观察期」的进度区有可断言的聚合读数。
            ledger_sql = (
                REPOSITORY_ROOT
                / "panfeng"
                / "storage"
                / "migrations"
                / "026_ml_shadow_ledger.sql"
            ).read_text(encoding="utf-8")
            for statement in ledger_sql.split(";"):
                if statement.strip():
                    connection.execute(statement)
            connection.executemany(
                """INSERT INTO ml_shadow_ledger (
                    trade_date, candidate_id, symbol, strategy_id, setup_type,
                    classification, action_type, executable, blocked_reason_codes,
                    market_regime, model_version, model_probability, model_rank,
                    model_percentile, model_risk, forward_return_1d,
                    forward_return_3d, forward_return_5d, forward_return_10d,
                    outcome_updated_at, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                [
                    (
                        date(2026, 12, 30),
                        "600460.SH:2026-12-30:breakout_follow",
                        "600460.SH",
                        "breakout_follow",
                        "breakout_follow",
                        "buy_candidate",
                        "open",
                        True,
                        "[]",
                        "range",
                        "f62bd65bfe523f3a",
                        0.31,
                        120,
                        0.0225,
                        0.69,
                        0.01,
                        0.02,
                        0.03,
                        0.05,
                        datetime(2026, 12, 31, 9, 30),
                        datetime(2026, 12, 30, 9, 30),
                    ),
                    (
                        date(2026, 12, 30),
                        "600519.SH:2026-12-30:watch_or_reject",
                        "600519.SH",
                        "range_pullback",
                        "watch_or_reject",
                        "watch_only",
                        "no_action",
                        False,
                        '["condition_failed:market_tailwind"]',
                        "range",
                        "f62bd65bfe523f3a",
                        0.2,
                        400,
                        0.075,
                        0.8,
                        None,
                        None,
                        None,
                        None,
                        None,
                        datetime(2026, 12, 30, 9, 30),
                    ),
                    (
                        date(2026, 12, 31),
                        "601899.SH:2026-12-31:breakout_follow",
                        "601899.SH",
                        "breakout_follow",
                        "breakout_follow",
                        "watch_only",
                        "no_action",
                        False,
                        '["veto:sector_retreat"]',
                        "risk_on",
                        "f62bd65bfe523f3a",
                        None,
                        None,
                        None,
                        None,
                        None,
                        None,
                        None,
                        None,
                        None,
                        datetime(2026, 12, 31, 9, 30),
                    ),
                    (
                        date(2026, 12, 31),
                        "000426.SZ:2026-12-31:range_pullback",
                        "000426.SZ",
                        "range_pullback",
                        "range_pullback",
                        "buy_candidate",
                        "open",
                        False,
                        '["budget:strategy_cap"]',
                        "risk_on",
                        "f62bd65bfe523f3a",
                        0.4,
                        90,
                        0.0168,
                        0.6,
                        None,
                        None,
                        None,
                        None,
                        None,
                        datetime(2026, 12, 31, 9, 30),
                    ),
                ],
            )
            build_paper_account_fixture(connection, decision_root)
        lifecycle_root = fixture_root / "lifecycle"
        trading_day_set = _build_lifecycle_fixture(
            lifecycle_root, today=date.today().isoformat()
        )
        config = DashboardConfig(
            project_root=REPOSITORY_ROOT,
            database_path=index["path"],
            daily_reports_root=reports_root,
            static_root=static_root,
            host="127.0.0.1",
            port=args.port,
        )
        uvicorn.run(
            create_dashboard_app(
                config,
                decision_service=DecisionProjectionService(
                    DecisionBundleStore(decision_root)
                ),
                account_service=AccountQueryService(
                    index["path"], v2_reports_root=decision_root
                ),
                pool_service=PoolLifecycleService(lifecycle_root),
                calendar_service=PaperCalendarService(
                    lifecycle_root, trading_day_set=trading_day_set
                ),
                today_runs_service=TodayRunsService(lifecycle_root),
            ),
            host=config.host,
            port=config.port,
            access_log=False,
            log_level="warning",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
