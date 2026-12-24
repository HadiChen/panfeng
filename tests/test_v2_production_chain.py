"""Batch-8 v2 production-chain invariants.

These tests lock the heartbeat's decision source at the envelope level.  The
v1 scan still runs, but only to select intraday probe candidates -- it must
never reach ``final_actions``.  Every executable decision the heartbeat
publishes comes from the unified v2 decision service
(``panfeng.automation.v2_decision.run_v2_decision``), and when that service
cannot produce a decision the run degrades to ``failed`` with empty actions
rather than reaching for a v1 executable action.

The fake runner lives in ``test_heartbeat_automation`` and is reused here so
the production-chain tests exercise the exact child-process call order the real
heartbeat drives.
"""

from datetime import datetime, timezone
from decimal import Decimal

from test_heartbeat_automation import _HeartbeatRunner

from panfeng.automation.heartbeat import run_heartbeat
from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot
from panfeng.portfolio.budget import BudgetPolicy
from panfeng.portfolio.resolution import PortfolioBinding
from panfeng.storage.duckdb_store import DuckDBStore


_RUN_ID = "2026-08-27-close-20260827T030000000000Z"
_TRADE_DATE = "2026-08-27"
_GENERATED_AT = datetime(2026, 8, 27, 3, tzinfo=timezone.utc)


def _with_action_binding(tmp_path) -> PortfolioBinding:
    """A minimal flat account snapshot + binding so sizing can produce a real plan.

    Without a binding, ``_size_candidate`` is skipped, the action plan stays
    ``portfolio_resolution_pending`` and the heartbeat envelope (which only
    projects executable / ``execution_plan_pending`` rows) correctly drops it.
    Callers that assert a non-empty ``final_actions`` must bind an account.
    """

    calendar = TradingCalendar(
        {"2026-08-26": ("preopen", "intraday", "close"), _TRADE_DATE: ("close",)}
    )
    payload = {
        "account": {
            "account_id": "broker-account-001",
            "starting_cash": "20000",
            "cash_available": "20000",
            "cash_reserved": "0",
            "total_equity": "20000",
            "risk_budget": "4000",
            "used_risk_budget": "0",
            "snapshot_at": "2026-08-26T15:00:00+08:00",
            "version": 1,
            "reconciliation_status": "reconciled",
        },
        "transactions": [],
    }
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        # resolve_run_portfolio derives the trading calendar from local bars,
        # so the snapshot window needs at least one bar day before the run.
        for trade_date in ("2026-08-26", _TRADE_DATE):
            store.connection.execute(
                """INSERT INTO daily_bars
                (thscode, trade_date, open, high, low, close, volume, turnover,
                 source, adjust, ingested_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, current_timestamp)""",
                [
                    "000426.SZ",
                    trade_date,
                    10.0,
                    10.0,
                    10.0,
                    10.0,
                    100,
                    1000.0,
                    "hithink",
                    "none",
                ],
            )
        PortfolioRepository(store).save(
            import_account_snapshot(payload, calendar=calendar)
        )
    return PortfolioBinding(
        account_id="broker-account-001",
        budget_policy=BudgetPolicy(
            symbol_cap=Decimal("30000"),
            strategy_cap=Decimal("60000"),
            sector_cap=Decimal("80000"),
            correlation_cap=Decimal("30000"),
            hard_risk_cash_reserve=Decimal("1000"),
        ),
        sector_by_symbol={},
    )


def _run_chain(tmp_path, *, with_binding: bool = False, **runner_kwargs):
    run_dir = tmp_path / "automation" / "2026-08-27" / _RUN_ID
    runner = _HeartbeatRunner(run_dir, **runner_kwargs)
    result = run_heartbeat(
        trade_date=_TRADE_DATE,
        session="close",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        run_dir=run_dir,
        generated_at=_GENERATED_AT,
        max_probe_candidates=0,
        runner=runner,
        portfolio_binding=_with_action_binding(tmp_path) if with_binding else None,
    )
    return result, runner


def _available_gates() -> dict:
    """The historical default source gates, copied verbatim from the fixture."""
    return {
        "daily": {
            "status": "available",
            "allowed": True,
            "reason": "daily source is available",
            "observations": [
                {
                    "source": "hithink",
                    "provider": "hithink-finance",
                    "last_success_at": "2026-08-27T02:55:00+00:00",
                    "data_date": "2026-08-27",
                    "effective_adjust": "forward",
                    "error": None,
                }
            ],
        },
        "intraday": {
            "status": "available",
            "allowed": True,
            "reason": "intraday source is available",
        },
    }


def _with_action_row() -> dict:
    """A signal-input row that the v2 candidate builder turns into a real action.

    The MA geometry yields ``prelaunch_turn`` -> ``REVERSAL_STARTER`` with every
    required setup condition satisfied (including the TODO 185 momentum/volume
    confirmation, via a positive MACD histogram), so ``evaluate_setup`` returns
    ``signal`` and the candidate is classified ``starter_only`` carrying an
    ``open`` action.
    This is the only way to reach a non-``no_action`` ``final_actions`` with a
    bound account: the action stays research-only because the binding is a
    replayed test account, not a live broker connection.
    """
    return {
        "code": "000426.SZ",
        "asset_type": "stock",
        "trade_date": _TRADE_DATE,
        "market_regime": "trend",
        "close": 10.0,
        "high_20": 10.2,  # yields the `pressure` level required for an open action plan
        "ma5": 9.9,
        "ma20": 9.95,
        "ma60": 10.5,
        "ma5_slope_pct_5d": 1.0,
        "ma20_slope_pct_5d": 0.5,
        "ma60_slope_pct_5d": -0.2,
        "ma_convergence_score": 0.5,
        "invalidation_price": 9.0,
        "macd_histogram": 0.2,
        "action_type": "open",
        "has_position": False,
        "sector_stage": "pre_launch",
        "gates": _available_gates(),
    }


def test_v2_production_chain_v1_scan_output_has_no_influence_on_final_actions(tmp_path):
    """Replacing ``scan_records`` output must not move ``final_actions``.

    The batch-8 red-light asked to prove v1 could no longer control the final
    result.  Here two runs use completely different v1 pre-scan candidates
    (different symbols, one even claiming a legacy ``execute`` classification)
    and their published ``final_actions`` must be byte-identical -- sourced
    solely from v2.
    """
    left, _ = _run_chain(
        tmp_path,
        v1_candidates=[
            {
                "code": "600000.SH",
                "classification": "tomorrow_confirm",
                "reason_codes": ["intraday_confirmation_missing"],
            }
        ],
    )
    right, _ = _run_chain(
        tmp_path,
        v1_candidates=[
            {
                "code": "000001.SZ",
                "classification": "execute",
                "reason_codes": ["legacy_v1_executable_signal"],
            }
        ],
    )

    # The published actions are identical regardless of what v1 emitted ...
    assert left["final_actions"] == right["final_actions"]
    # ... and nothing from either v1 candidate ever reaches the envelope.
    symbols = {
        action.get("symbol") or action.get("candidate_id", "").split(":")[0]
        for action in left["final_actions"]
    }
    assert "600000.SH" not in symbols
    assert "000001.SZ" not in symbols
    # The default no-structure row resolves to a v2 no-action decision.
    assert left["final_actions"] == []
    assert left["decision_status"] == "ready"


def test_v2_production_chain_healthy_no_action_form(tmp_path):
    """A quiet frozen day: v2 decides, and the only action is none."""
    result, _ = _run_chain(tmp_path)

    assert result["status"] == "completed"
    assert result["decision_status"] == "ready"
    # No v1 executable action leaks in; the run is entirely v2 no-action.
    assert result["final_actions"] == []
    assert "v2_decision" in result["artifacts"]
    # The v2 report still records the per-symbol conclusion (no_action rows are
    # kept in the report even though they are not "actions" for the envelope).
    v2_path = tmp_path / "data" / "reports" / "v2" / _RUN_ID / "report.json"
    payload = __import__("json").loads(v2_path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 2


def test_v2_production_chain_with_action_form(tmp_path):
    """A frozen day whose candidate clears setup/risk: a real action is published.

    This is the production form the batch-8 gate asks for -- the v2 pipeline ran
    setup, risk, and (absent a binding) portfolio-resolution, and the resulting
    action reaches ``final_actions``.  Without a real account the action cannot
    be executable, but it is a genuine v2 decision, not a v1 fallback.
    """
    result, _ = _run_chain(
        tmp_path, with_binding=True, signal_input_rows=[_with_action_row()]
    )

    assert result["status"] == "completed"
    assert result["decision_status"] == "ready"
    assert len(result["final_actions"]) >= 1

    first = result["final_actions"][0]
    # The action is real (not no_action) and belongs to the v2 candidate ...
    assert first["action_type"] != "no_action"
    symbol = first.get("symbol") or first.get("candidate_id", "").split(":")[0]
    assert symbol == "000426.SZ"
    # ... and the dedicated v2 decision artifact was written and referenced.
    assert "v2_decision" in result["artifacts"]
    v2_path = tmp_path / "data" / "reports" / "v2" / _RUN_ID / "report.json"
    payload = __import__("json").loads(v2_path.read_text(encoding="utf-8"))
    actions = payload["payload"]["position_actions"]
    assert any(item["action_type"] != "no_action" for item in actions)


def test_v2_production_chain_data_blocked_form_no_v1_fallback(tmp_path):
    """A blocked v2 run degrades to failed with empty actions -- never v1.

    When the pre-scan fails there is no frozen signal input and therefore no v2
    bundle, so the heartbeat must not invent a decision or adopt a v1 executable
    action.  This is the fail-closed production form.
    """
    result, _ = _run_chain(
        tmp_path,
        pre_scan_failure=True,
        v1_candidates=[
            {
                "code": "600000.SH",
                "classification": "execute",
                "reason_codes": ["legacy_v1_executable_signal"],
            }
        ],
    )

    assert result["status"] == "failed"
    assert result["decision_status"] == "unavailable"
    assert result["failed_layer"] == "pre_scan"
    # No decision, and absolutely no v1 executable action adopted.
    assert result["final_actions"] == []
    symbols = {
        action.get("symbol") or action.get("candidate_id", "").split(":")[0]
        for action in result["final_actions"]
    }
    assert "600000.SH" not in symbols
    assert result["data_integrity"]["status"] == "blocked"
    assert "v2_decision_failed" in result["data_integrity"]["reason_codes"]
