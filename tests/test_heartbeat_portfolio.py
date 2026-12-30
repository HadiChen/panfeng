"""Heartbeat must consume the persisted real account instead of staying pending.

Before this wiring the run produced a structurally valid bundle whose every
action carried ``portfolio_resolution_pending``: the ledger could hold a real
replayed account, but nothing in the heartbeat ever read it.

Two behaviours are pinned here:

* with a binding, the run publishes real account constraints and the T+1
  sellability of the held lot reaches the published action;
* when the binding is configured but the account cannot be read, the run
  degrades loudly with a bounded, path-free reason instead of quietly behaving
  like an unbound run.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from typing import Any

import pytest

from panfeng.automation.heartbeat import run_heartbeat
from panfeng.automation.signal_input import load_automation_config
from panfeng.config import load_watchlist
from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot
from panfeng.portfolio.budget import BudgetPolicy
from panfeng.portfolio.resolution import PortfolioBinding
from panfeng.storage.duckdb_store import DuckDBStore
from tests.test_heartbeat_automation import _HeartbeatRunner

ROOT = Path(__file__).resolve().parents[1]
RUN_ID = "2026-08-27-close-20260827T030000000000Z"
TRADE_DATE = "2026-08-27"
GENERATED_AT = datetime(2026, 8, 27, 3, 0, tzinfo=timezone.utc)
ACCOUNT_ID = "broker-account-001"
HELD_SYMBOL = "000426.SZ"
BAR_DATES = ("2026-08-25", "2026-08-26")
# The candidate projection does not emit role/strategy_id yet, so a lot only
# matches its own candidate when it is annotated with the defaults it will use.
CANDIDATE_DEFAULT_ROLE = "trading"
CANDIDATE_DEFAULT_STRATEGY = "unassigned"


class _PortfolioRunner(_HeartbeatRunner):
    """The stock fixture plus the structure fields the candidate stage needs."""

    STRUCTURE_FIELDS = {
        "close": 10.0,
        "ma5": 9.9,
        "ma20": 9.8,
        "ma60": 9.7,
        "ma5_slope_pct_5d": 0.5,
        "ma20_slope_pct_5d": 0.3,
        "ma60_slope_pct_5d": 0.1,
        "ma_convergence_score": 0.4,
    }

    def run(self, argv, *, cwd):
        result = super().run(argv, cwd=cwd)
        joined = " ".join(argv)
        if "build_signal_input.py" in joined:
            output = Path(argv[argv.index("--output-json") + 1])
            payload = json.loads(output.read_text(encoding="utf-8"))
            # The run directory is automation/<trade_date>/<run_id>, so the
            # trade date the heartbeat is actually running for lives in the
            # run_dir parent - do not hardcode the module constant, or a run
            # for a different date fails the frozen-input identity check.
            trade_date = self.run_dir.parent.name
            for row in payload.get("rows", []):
                row["trade_date"] = trade_date
                row.update(self.STRUCTURE_FIELDS)
            output.write_text(json.dumps(payload), encoding="utf-8")
        return result


def account_payload(
    *,
    role: str = CANDIDATE_DEFAULT_ROLE,
    snapshot_at: str = "2026-08-26T15:00:00+08:00",
) -> dict[str, Any]:
    """One lot bought on the snapshot session: locked then, sellable on 08-27."""

    snapshot_day = snapshot_at.split("T", 1)[0]
    return {
        "account": {
            "account_id": ACCOUNT_ID,
            "starting_cash": "20000",
            "cash_available": "15000",
            "cash_reserved": "0",
            "total_equity": "20000",
            "risk_budget": "4000",
            "used_risk_budget": "0",
            "snapshot_at": snapshot_at,
            "version": 1,
            "reconciliation_status": "reconciled",
        },
        "transactions": [
            {
                "transaction_id": "deal-0001",
                "symbol": HELD_SYMBOL,
                "side": "buy",
                "quantity": 500,
                "price": "10",
                "executed_at": f"{snapshot_day}T10:00:00+08:00",
                "role": role,
                "strategy_id": CANDIDATE_DEFAULT_STRATEGY,
                "reconciliation_source": "broker_statement",
                "holding_horizon": "swing_position",
                "fee": "0",
            }
        ],
    }


def binding() -> PortfolioBinding:
    return PortfolioBinding(
        account_id=ACCOUNT_ID,
        budget_policy=BudgetPolicy(
            symbol_cap=Decimal("30000"),
            strategy_cap=Decimal("60000"),
            sector_cap=Decimal("80000"),
            correlation_cap=Decimal("30000"),
            hard_risk_cash_reserve=Decimal("1000"),
        ),
        sector_by_symbol={},
    )


def database_with_account(
    tmp_path: Path, *, role: str = CANDIDATE_DEFAULT_ROLE
) -> Path:
    database = tmp_path / "db.duckdb"
    with DuckDBStore(database) as store:
        for trade_date in BAR_DATES:
            store.connection.execute(
                """INSERT INTO daily_bars
                (thscode, trade_date, open, high, low, close, volume, turnover,
                 source, adjust, ingested_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, current_timestamp)""",
                [
                    HELD_SYMBOL,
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
        calendar = TradingCalendar(
            {trade_date: ("preopen", "intraday", "close") for trade_date in BAR_DATES}
        )
        PortfolioRepository(store).save(
            import_account_snapshot(account_payload(role=role), calendar=calendar)
        )
    return database


def run(
    tmp_path: Path,
    *,
    configured: PortfolioBinding | None,
    trade_date: str = TRADE_DATE,
    generated_at: datetime = GENERATED_AT,
) -> dict[str, Any]:
    run_dir = tmp_path / "automation" / trade_date / RUN_ID
    runner = _PortfolioRunner(run_dir)
    return run_heartbeat(
        trade_date=trade_date,
        session="close",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        run_dir=run_dir,
        generated_at=generated_at,
        max_probe_candidates=0,
        runner=runner,
        portfolio_binding=configured,
    )


WIDE_BAR_DATES = (
    "2026-08-17",
    "2026-08-18",
    "2026-08-19",
    "2026-08-20",
    "2026-08-21",
    "2026-08-24",
    "2026-08-25",
    "2026-08-26",
    "2026-08-27",
)


def database_with_account_wide(tmp_path: Path) -> Path:
    """Persist an 2026-08-17 snapshot against a calendar that runs to 08-27.

    The decision date stays at the harness default (2026-08-27), so the v2
    pipeline runs unchanged; only the snapshot is dated eight sessions earlier,
    past the five-session staleness limit, so the binding must refuse to ground.
    """

    snapshot_at = "2026-08-17T15:00:00+08:00"
    database = tmp_path / "db.duckdb"
    with DuckDBStore(database) as store:
        for trade_date in WIDE_BAR_DATES:
            store.connection.execute(
                """INSERT INTO daily_bars
                (thscode, trade_date, open, high, low, close, volume, turnover,
                 source, adjust, ingested_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, current_timestamp)""",
                [
                    HELD_SYMBOL,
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
        calendar = TradingCalendar(
            {
                trade_date: ("preopen", "intraday", "close")
                for trade_date in WIDE_BAR_DATES
            }
        )
        PortfolioRepository(store).save(
            import_account_snapshot(
                account_payload(snapshot_at=snapshot_at), calendar=calendar
            )
        )
    return database


def v2_payload(root: Path, result: dict[str, Any]) -> dict[str, Any]:
    relative = result["artifacts"]["v2_decision"]
    return json.loads((root / relative).read_text(encoding="utf-8"))["payload"]


def test_a_bound_run_publishes_a_holdings_first_report(tmp_path: Path) -> None:
    """The holdings section comes from the persisted account, not the scan.

    This is the P1-6 acceptance shape: a real heartbeat, a real account in the
    database, and a report whose holdings describe what is actually owned -
    including the quantities read back from the lot ledger.
    """
    database_with_account(tmp_path)

    result = run(tmp_path, configured=binding())

    assert result["status"] == "completed"
    assert "holdings" in result["artifacts"]
    report = json.loads((tmp_path / result["artifacts"]["holdings"]).read_text())
    assert report["research_only"] is True

    holdings = report["holdings"]
    assert holdings, "a bound account with a position must produce a holding"
    first = holdings[0]
    assert first["symbol"]
    # Quantities come from the ledger, and T+1 is reflected rather than assumed.
    assert first["total_quantity"] > 0
    assert (
        first["sellable_quantity"] + first["locked_quantity"]
        == (first["total_quantity"])
    )
    # A lot bought today cannot be sold today.
    if first["locked_quantity"] > 0:
        assert "t1_unlock" in first["monitoring"]


def test_the_holdings_report_carries_the_reduction_order(tmp_path: Path) -> None:
    """If the book goes over a limit, the report already says what gets cut."""
    database_with_account(tmp_path)

    result = run(tmp_path, configured=binding())

    report = json.loads((tmp_path / result["artifacts"]["holdings"]).read_text())
    assert "reduction_order" in report
    order = report["reduction_order"]
    assert isinstance(order["targets"], list)
    assert isinstance(order["needs_human_decision"], bool)


def test_an_unbound_run_publishes_no_holdings_section(tmp_path: Path) -> None:
    """No account means no holdings, so the section is absent rather than empty."""
    result = run(tmp_path, configured=None)

    assert result["status"] == "completed"
    assert "holdings" not in result["artifacts"]


def test_without_a_binding_the_run_stays_unbound(tmp_path: Path):
    result = run(tmp_path, configured=None)

    assert result["status"] == "completed"
    assert result["errors"] == []
    payload = v2_payload(tmp_path, result)
    assert payload["account_constraints"] == {
        "cash_available": 0,
        "sellable_quantity": 0,
        "locked_quantity": 0,
    }
    # 未绑定时逐标的的可卖量为 0，这个事实留在 v2 工件里。信封的
    # final_actions 只带交易意图，不复制整份报告。
    assert payload["position_actions"][0]["sellable_quantity"] == 0


def test_a_persisted_account_supplies_the_run_constraints(tmp_path: Path):
    database_with_account(tmp_path)

    result = run(tmp_path, configured=binding())

    assert result["status"] == "completed"
    assert result["errors"] == []
    payload = v2_payload(tmp_path, result)
    constraints = payload["account_constraints"]
    assert Decimal(constraints["cash_available"]) == Decimal("15000")
    assert constraints["cash_reserved"] == "1000"
    assert constraints["positions"] == [
        {
            "symbol": HELD_SYMBOL,
            "role": "trading_position",
            "strategy_id": CANDIDATE_DEFAULT_STRATEGY,
            "lot_ids": ["deal-0001:lot"],
            "total_quantity": 500,
            "sellable_quantity": 500,
            "locked_quantity": 0,
        }
    ]


def test_t1_sellability_reaches_the_position_action(tmp_path: Path):
    # The lot was bought on 2026-08-26 and the run date is 2026-08-27, so the
    # position action must expose all 500 shares as sellable.  It is read from
    # the v2 artifact rather than the envelope: the row is still a no_action
    # row, and the envelope carries intent only.
    database_with_account(tmp_path)

    result = run(tmp_path, configured=binding())

    action = v2_payload(tmp_path, result)["position_actions"][0]
    assert action["sellable_quantity"] == 500
    assert action["locked_quantity"] == 0


def test_a_lot_does_not_match_a_candidate_with_a_different_role(tmp_path: Path):
    # Documented boundary: a lot bought under a different role stays zero
    # sellable for this candidate.  The candidate now states its own role
    # (trading) and its strategy, so this is a deliberate boundary between
    # roles - not a field nobody filled in.
    database_with_account(tmp_path, role="core")

    result = run(tmp_path, configured=binding())

    assert v2_payload(tmp_path, result)["position_actions"][0]["sellable_quantity"] == 0


def test_a_missing_account_degrades_with_a_bounded_reason(tmp_path: Path):
    # The binding is configured but nothing was ever imported: the run must say
    # so rather than quietly behave like an unbound run.
    result = run(tmp_path, configured=binding())

    assert result["status"] == "degraded"
    assert result["failed_layer"] == "portfolio"
    codes = [item.split(":", 1)[0] for item in result["errors"]]
    assert "portfolio_resolution_failed" in codes
    for item in result["errors"]:
        assert "/" not in item


def test_a_missing_account_reason_says_what_to_do(tmp_path: Path):
    result = run(tmp_path, configured=binding())

    reason = next(
        item for item in result["errors"] if item.startswith("portfolio_resolution_")
    )
    assert "import an account snapshot" in reason
    assert len(reason) <= 240


def test_a_database_without_the_portfolio_schema_degrades(tmp_path: Path):
    # Real deployments reach this state when the binding is enabled before the
    # import entry point has ever run: the migration exists but nothing applied it.
    import duckdb

    connection = duckdb.connect(str(tmp_path / "db.duckdb"))
    connection.execute("CREATE TABLE placeholder (x INTEGER)")
    connection.close()

    result = run(tmp_path, configured=binding())

    assert result["status"] == "degraded"
    assert result["failed_layer"] == "portfolio"
    reason = next(
        item for item in result["errors"] if item.startswith("portfolio_resolution_")
    )
    assert "portfolio schema is missing" in reason


def test_a_stale_snapshot_degrades_to_research_mode(tmp_path: Path):
    # The binding is configured and the account exists, but the snapshot is dated
    # 2026-08-17 while the decision stays at the harness default 2026-08-27 -
    # eight trading sessions later, past the five-session staleness limit.  The
    # run must refuse to ground decisions on the stale snapshot (no phantom cash,
    # no phantom shares) and fall back to research mode rather than crash or
    # quietly pretend it knows.
    database_with_account_wide(tmp_path)

    result = run(tmp_path, configured=binding())

    assert result["status"] == "degraded", result["errors"]
    assert result["failed_layer"] == "portfolio"
    reason = next(
        item for item in result["errors"] if item.startswith("portfolio_resolution_")
    )
    assert "too stale" in reason
    # Degraded means the decision still runs, but the account layer does not
    # ground it: no real cash or sellable lots reach the published bundle.
    payload = v2_payload(tmp_path, result)
    assert payload["account_constraints"] == {
        "cash_available": 0,
        "sellable_quantity": 0,
        "locked_quantity": 0,
    }


def test_automation_config_parses_the_portfolio_section(tmp_path: Path):
    body = (ROOT / "configs" / "automation.yaml").read_text(encoding="utf-8")
    body += (
        "portfolio:\n"
        f"  account_id: {ACCOUNT_ID}\n"
        "  budget_policy:\n"
        '    symbol_cap_ratio: "0.30"\n'
        '    strategy_cap_ratio: "0.60"\n'
        '    sector_cap_ratio: "0.80"\n'
        '    correlation_cap_ratio: "0.30"\n'
        '    hard_risk_cash_reserve: "1000"\n'
    )
    config_path = tmp_path / "automation.yaml"
    config_path.write_text(body, encoding="utf-8")

    config = load_automation_config(
        config_path,
        watchlist=load_watchlist(root=ROOT),
        project_root=ROOT,
    )

    assert config.portfolio is not None
    assert config.portfolio.account_id == ACCOUNT_ID
    assert config.portfolio.budget_policy.symbol_cap_ratio == Decimal("0.30")
    assert config.portfolio.budget_policy.hard_risk_cash_reserve == Decimal("1000")
    assert config.portfolio.sector_by_symbol == dict(config.sector_by_symbol)


def test_shipped_automation_config_has_no_live_portfolio_binding():
    # What this pins is the **published** config: a fresh checkout has never
    # imported an account, so a live binding here would degrade every run.
    # A sibling `automation.local.yaml` may overlay a binding for local
    # development, so it is explicitly excluded here — otherwise this test would
    # pass or fail depending on whether the developer happens to have one.
    # The override mechanism itself is pinned separately in
    # `tests/test_automation_local_override.py`.
    config = load_automation_config(
        ROOT / "configs" / "automation.yaml",
        watchlist=load_watchlist(root=ROOT),
        project_root=ROOT,
        local_path=ROOT / "configs" / "automation.local.disabled.yaml",
    )

    assert config.portfolio is None


def test_automation_config_rejects_an_unsupported_portfolio_key(tmp_path: Path):
    body = (ROOT / "configs" / "automation.yaml").read_text(encoding="utf-8")
    body += (
        "portfolio:\n"
        f"  account_id: {ACCOUNT_ID}\n"
        "  budget_policy:\n"
        '    symbol_cap_ratio: "0.2"\n'
        '    strategy_cap_ratio: "0.2"\n'
        '    sector_cap_ratio: "0.2"\n'
        '    correlation_cap_ratio: "0.2"\n'
        '    mystery: "1"\n'
    )
    config_path = tmp_path / "automation.yaml"
    config_path.write_text(body, encoding="utf-8")

    with pytest.raises(ValueError, match="portfolio"):
        load_automation_config(
            config_path,
            watchlist=load_watchlist(root=ROOT),
            project_root=ROOT,
        )
