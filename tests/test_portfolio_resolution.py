"""Bridge from a persisted real account to the decision-time v2 inputs.

The gap this file pins: the ledger could already hold a replayed real account,
but nothing turned that account into the ``portfolio_snapshot`` +
``budget_context`` + ``budget_policy`` triple the v2 pipeline consumes.  Two
properties matter most here and neither is cosmetic:

* T+1 must be evaluated at the *decision* time, not at the account's own
  ``snapshot_at``.  A share bought on the snapshot day is locked when the
  snapshot was taken but sellable on the next session.
* the Shanghai calendar date decides that, never the UTC date of the run
  timestamp (a preopen run is often the previous UTC day).
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from panfeng.automation.v2_pipeline import run_minimal_v2_pipeline
from panfeng.contracts import EvidenceStatus, SourceGate
from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot
from panfeng.portfolio.budget import BudgetPolicy
from panfeng.portfolio.resolution import (
    PortfolioBinding,
    _sessions_since_snapshot,
    parse_portfolio_binding,
    resolve_portfolio,
)
from panfeng.storage.duckdb_store import DuckDBStore

SHANGHAI = ZoneInfo("Asia/Shanghai")
ACCOUNT_ID = "broker-account-001"
SNAPSHOT_AT = "2026-09-15T15:00:00+08:00"
BAR_DATES = ("2026-09-14", "2026-09-15")


def account_payload() -> dict[str, Any]:
    """A two-lot account: one bought on the snapshot day, one the session before."""

    return {
        "account": {
            "account_id": ACCOUNT_ID,
            "starting_cash": "20000",
            "cash_available": "9000",
            "cash_reserved": "0",
            "total_equity": "20000",
            "risk_budget": "4000",
            "used_risk_budget": "0",
            "snapshot_at": SNAPSHOT_AT,
            "version": 1,
            "reconciliation_status": "reconciled",
        },
        "transactions": [
            {
                "transaction_id": "deal-0002",
                "symbol": "600000.SH",
                "side": "buy",
                "quantity": 500,
                "price": "10",
                "executed_at": "2026-09-15T10:00:00+08:00",
                "role": "core",
                "strategy_id": "trend_core",
                "reconciliation_source": "broker_statement",
                "holding_horizon": "cycle_position",
                "fee": "0",
            },
            {
                "transaction_id": "deal-0001",
                "symbol": "600183.SH",
                "side": "buy",
                "quantity": 300,
                "price": "20",
                "executed_at": "2026-09-14T10:00:00+08:00",
                "role": "trading",
                "strategy_id": "trend_tech",
                "reconciliation_source": "broker_statement",
                "holding_horizon": "swing_position",
                "fee": "0",
            },
        ],
    }


def policy(**overrides: object) -> BudgetPolicy:
    values: dict[str, object] = {
        "symbol_cap": Decimal("30000"),
        "strategy_cap": Decimal("60000"),
        "sector_cap": Decimal("80000"),
        "correlation_cap": Decimal("30000"),
        "hard_risk_cash_reserve": Decimal("1000"),
    }
    values.update(overrides)
    return BudgetPolicy(**values)  # type: ignore[arg-type]


def binding(**overrides: object) -> PortfolioBinding:
    values: dict[str, object] = {
        "account_id": ACCOUNT_ID,
        "budget_policy": policy(),
        "sector_by_symbol": {"600000.SH": "885530.TI", "600183.SH": "885756.TI"},
    }
    values.update(overrides)
    return PortfolioBinding(**values)  # type: ignore[arg-type]


def persisted_project(tmp_path: Path) -> Path:
    """Persist the account and leave the local calendar short of the run date."""

    database = tmp_path / "panfeng.duckdb"
    with DuckDBStore(database) as store:
        for trade_date in BAR_DATES:
            store.connection.execute(
                """INSERT INTO daily_bars
                (thscode, trade_date, open, high, low, close, volume, turnover,
                 source, adjust, ingested_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, current_timestamp)""",
                [
                    "600000.SH",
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
            import_account_snapshot(account_payload(), calendar=calendar)
        )
    return database


def persisted_project_wide(tmp_path: Path) -> Path:
    """Persist the account with a calendar that runs well past the snapshot.

    Used to exercise the staleness guard: the snapshot is dated 2026-09-15, so a
    decision on 2026-09-25 is far beyond the five-session default limit.
    """

    bar_dates = [f"2026-09-{day:02d}" for day in range(14, 26)]  # 09-14 .. 09-25
    database = tmp_path / "panfeng.duckdb"
    with DuckDBStore(database) as store:
        for trade_date in bar_dates:
            store.connection.execute(
                """INSERT INTO daily_bars
                (thscode, trade_date, open, high, low, close, volume, turnover,
                 source, adjust, ingested_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, current_timestamp)""",
                [
                    "600000.SH",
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
            {trade_date: ("preopen", "intraday", "close") for trade_date in bar_dates}
        )
        PortfolioRepository(store).save(
            import_account_snapshot(account_payload(), calendar=calendar)
        )
    return database


def resolve(
    database: Path,
    *,
    trade_date: date = date(2026, 9, 16),
    as_of: datetime | None = None,
    configured: PortfolioBinding | None = None,
) -> Any:
    moment = as_of or datetime(2026, 9, 16, 15, 0, tzinfo=SHANGHAI)
    with DuckDBStore(database, read_only=True) as store:
        return resolve_portfolio(
            connection=store.connection,
            binding=configured if configured is not None else binding(),
            trade_date=trade_date,
            as_of=moment,
        )


def position(resolution: Any, symbol: str) -> Any:
    return next(item for item in resolution.snapshot.positions if item.symbol == symbol)


# --------------------------------------------------------------------------- #
# T+1 is a property of the decision time, not of the snapshot time
# --------------------------------------------------------------------------- #


def test_snapshot_day_buy_is_locked_when_evaluated_at_the_snapshot(tmp_path: Path):
    resolution = resolve(
        persisted_project(tmp_path),
        trade_date=date(2026, 9, 15),
        as_of=datetime(2026, 9, 15, 15, 0, tzinfo=SHANGHAI),
    )

    same_day = position(resolution, "600000.SH")
    assert same_day.total_quantity == 500
    assert same_day.sellable_quantity == 0
    assert same_day.locked_quantity == 500


def test_snapshot_day_buy_becomes_sellable_on_the_next_session(tmp_path: Path):
    # BAR_DATES stops at 2026-09-15, so the only session that can unlock the
    # snapshot-day lot is the run date itself.  If the run date were missing from
    # the calendar, availability would fall back to date.max and the lot would
    # stay locked forever.
    resolution = resolve(persisted_project(tmp_path))

    same_day = position(resolution, "600000.SH")
    assert same_day.sellable_quantity == 500
    assert same_day.locked_quantity == 0
    assert position(resolution, "600183.SH").sellable_quantity == 300


def test_t1_uses_the_shanghai_calendar_date_not_the_utc_date(tmp_path: Path):
    # 2026-09-15T23:00Z is 07:00 on 2026-09-16 in Shanghai; a UTC-date reading
    # would keep the snapshot-day lot locked for one more session.
    resolution = resolve(
        persisted_project(tmp_path),
        as_of=datetime(2026, 9, 15, 23, 0, tzinfo=timezone.utc),
    )

    assert resolution.as_of.astimezone(SHANGHAI).date() == date(2026, 9, 16)
    assert position(resolution, "600000.SH").sellable_quantity == 500


def test_calendar_reaches_every_session_the_run_needs(tmp_path: Path):
    resolution = resolve(persisted_project(tmp_path))

    assert resolution.snapshot.position("600000.SH") is not None
    assert resolution.warnings == ()


# --------------------------------------------------------------------------- #
# Budget inputs
# --------------------------------------------------------------------------- #


def test_available_cash_matches_the_replayed_ledger(tmp_path: Path):
    resolution = resolve(persisted_project(tmp_path))

    assert resolution.snapshot.cash_balance == Decimal("9000")
    assert resolution.budget_context.available_cash == Decimal("9000")
    assert resolution.budget_context.as_of == datetime(
        2026, 9, 16, 15, 0, tzinfo=SHANGHAI
    )


def test_exposures_are_cost_basis_buckets_per_bucket_kind(tmp_path: Path):
    resolution = resolve(persisted_project(tmp_path))
    context = resolution.budget_context

    assert context.symbol_exposure == {
        "600000.SH": Decimal("5000"),
        "600183.SH": Decimal("6000"),
    }
    assert context.strategy_exposure == {
        "trend_core": Decimal("5000"),
        "trend_tech": Decimal("6000"),
    }
    assert context.sector_exposure == {
        "885530.TI": Decimal("5000"),
        "885756.TI": Decimal("6000"),
    }


def test_exposures_mark_to_market_when_latest_bars_differ_from_cost(tmp_path: Path):
    database = persisted_project(tmp_path)
    with DuckDBStore(database) as store:
        store.connection.execute(
            """INSERT INTO daily_bars
            (thscode, trade_date, open, high, low, close, volume, turnover,
             source, adjust, ingested_at)
            VALUES
              ('600000.SH', '2026-09-15', 14.0, 15.0, 14.0, 15.0, 100, 1500.0,
               'hithink', 'forward', current_timestamp),
              ('600183.SH', '2026-09-15', 18.0, 18.0, 18.0, 18.0, 100, 1800.0,
               'hithink', 'forward', current_timestamp)"""
        )

    resolution = resolve(
        database,
        configured=binding(
            correlation_by_symbol={"600000.SH": "bank_pair", "600183.SH": "tech_pair"}
        ),
    )
    context = resolution.budget_context

    assert context.symbol_exposure == {
        "600000.SH": Decimal("7500.0"),
        "600183.SH": Decimal("5400.0"),
    }
    assert context.strategy_exposure == {
        "trend_core": Decimal("7500.0"),
        "trend_tech": Decimal("5400.0"),
    }
    assert context.sector_exposure == {
        "885530.TI": Decimal("7500.0"),
        "885756.TI": Decimal("5400.0"),
    }
    assert context.correlation_exposure == {
        "bank_pair": Decimal("7500.0"),
        "tech_pair": Decimal("5400.0"),
    }


def test_exposures_ignore_future_bars_after_decision_date(tmp_path: Path):
    database = persisted_project(tmp_path)
    with DuckDBStore(database) as store:
        store.connection.execute(
            """INSERT INTO daily_bars
            (thscode, trade_date, open, high, low, close, volume, turnover,
             source, adjust, ingested_at)
            VALUES
              ('600000.SH', '2026-09-15', 12.0, 12.0, 12.0, 12.0, 100, 1200.0,
               'hithink', 'forward', current_timestamp),
              ('600000.SH', '2026-09-20', 99.0, 99.0, 99.0, 99.0, 100, 9900.0,
               'hithink', 'forward', current_timestamp)"""
        )

    resolution = resolve(database)

    assert resolution.budget_context.symbol_exposure["600000.SH"] == Decimal("6000.0")


def test_exposures_prefer_forward_adjust_and_support_fund_daily_bars(tmp_path: Path):
    database = persisted_project(tmp_path)
    with DuckDBStore(database) as store:
        store.connection.execute(
            """INSERT OR REPLACE INTO daily_bars
            (thscode, trade_date, open, high, low, close, volume, turnover,
             source, adjust, ingested_at)
            VALUES
              ('600000.SH', '2026-09-15', 11.0, 11.0, 11.0, 11.0, 100, 1100.0,
               'hithink', 'none', TIMESTAMP '2026-09-15 16:00:00'),
              ('600000.SH', '2026-09-15', 13.0, 13.0, 13.0, 13.0, 100, 1300.0,
               'hithink', 'forward', TIMESTAMP '2026-09-15 15:30:00')"""
        )
        store.connection.execute(
            """INSERT INTO fund_daily_bars
            (thscode, trade_date, open, high, low, close, volume, turnover,
             source, adjust, ingested_at)
            VALUES
              ('510300.SH', '2026-09-15', 2.5, 2.5, 2.5, 2.5, 100, 250.0,
               'hithink', 'none', TIMESTAMP '2026-09-15 15:30:00')"""
        )
        payload = account_payload()
        payload["account"]["cash_available"] = "7000"
        payload["account"]["version"] = 2
        payload["transactions"].append(
            {
                "transaction_id": "deal-0003",
                "symbol": "510300.SH",
                "side": "buy",
                "quantity": 1000,
                "price": "2.0",
                "executed_at": "2026-09-15T10:00:00+08:00",
                "role": "trading",
                "strategy_id": "etf_swing",
                "reconciliation_source": "broker_statement",
                "holding_horizon": "swing_position",
                "fee": "0",
            }
        )
        calendar = TradingCalendar(
            {trade_date: ("preopen", "intraday", "close") for trade_date in BAR_DATES}
        )
        PortfolioRepository(store).save(
            import_account_snapshot(payload, calendar=calendar)
        )

    resolution = resolve(database)

    assert resolution.budget_context.symbol_exposure["600000.SH"] == Decimal("6500.0")
    assert resolution.budget_context.symbol_exposure["510300.SH"] == Decimal("2500.0")


def test_exposures_fall_back_to_cost_without_warning_when_bar_missing(tmp_path: Path):
    resolution = resolve(persisted_project(tmp_path))

    # 600183.SH has no bar in persisted_project; falls back to lot cost 300 * 20.
    assert resolution.budget_context.symbol_exposure["600183.SH"] == Decimal("6000")
    assert resolution.warnings == ()


def test_exposure_correlation_bucket_stays_empty_without_declared_groups(
    tmp_path: Path,
):
    # 2026-12-30 口径修订：相关性帽只对显式 correlation_groups 生效，不再按板块
    # 指数兜底——兜底会让 correlation_cap 与 sector_cap 打在同一条敞口上，20% 永远
    # 先于 40% 生效，板块帽变成摆设。
    resolution = resolve(persisted_project(tmp_path))

    assert resolution.budget_context.correlation_exposure == {}
    assert resolution.budget_context.sector_exposure != {}


def test_exposure_correlation_bucket_aggregates_declared_groups_only(tmp_path: Path):
    resolution = resolve(
        persisted_project(tmp_path),
        configured=binding(
            correlation_by_symbol={"600000.SH": "bank_pair", "600183.SH": "tech_pair"}
        ),
    )

    assert resolution.budget_context.correlation_exposure == {
        "bank_pair": Decimal("5000"),
        "tech_pair": Decimal("6000"),
    }


def test_unmapped_symbols_fall_into_the_unknown_sector_bucket(tmp_path: Path):
    resolution = resolve(
        persisted_project(tmp_path),
        configured=binding(sector_by_symbol={}),
    )

    assert resolution.budget_context.sector_exposure == {"unknown": Decimal("11000")}


def test_policy_is_carried_through_unchanged(tmp_path: Path):
    configured = binding()
    resolution = resolve(persisted_project(tmp_path), configured=configured)

    assert resolution.budget_policy is configured.budget_policy


def test_resolved_policy_scales_exposure_ratios_to_equity(tmp_path: Path):
    parsed = parse_portfolio_binding(
        {
            "account_id": ACCOUNT_ID,
            "budget_policy": {
                "symbol_cap_ratio": "0.20",
                "strategy_cap_ratio": "0.80",
                "sector_cap_ratio": "0.40",
                "correlation_cap_ratio": "0.20",
            },
        },
        sector_by_symbol={},
    )
    assert parsed is not None

    resolution = resolve(persisted_project(tmp_path), configured=parsed)

    # 快照 total_equity = 20000 → 敞口帽 = 权益 × 比例（不再写死绝对金额）。
    assert resolution.budget_policy.symbol_cap == Decimal("4000.00")
    assert resolution.budget_policy.strategy_cap == Decimal("16000.00")
    assert resolution.budget_policy.sector_cap == Decimal("8000.00")
    assert resolution.budget_policy.correlation_cap == Decimal("4000.00")


# --------------------------------------------------------------------------- #
# Fail-closed refusals
# --------------------------------------------------------------------------- #


def test_rejects_a_snapshot_that_is_later_than_the_decision_time(tmp_path: Path):
    with pytest.raises(ValueError, match="later than the decision time"):
        resolve(
            persisted_project(tmp_path),
            as_of=datetime(2026, 9, 15, 9, 0, tzinfo=SHANGHAI),
        )


def test_rejects_a_naive_decision_time(tmp_path: Path):
    with pytest.raises(ValueError, match="timezone-aware"):
        resolve(persisted_project(tmp_path), as_of=datetime(2026, 9, 16, 15, 0))


def test_rejects_an_account_that_was_never_persisted(tmp_path: Path):
    with pytest.raises(ValueError, match="holding account not found"):
        resolve(persisted_project(tmp_path), configured=binding(account_id="missing"))


def test_rejects_a_window_without_a_local_trading_calendar(tmp_path: Path):
    # The account is persisted but no bars exist, so the ledger cannot decide
    # T+1 and must refuse rather than guess a calendar.
    database = tmp_path / "no-bars.duckdb"
    with DuckDBStore(database) as store:
        calendar = TradingCalendar(
            {trade_date: ("preopen", "intraday", "close") for trade_date in BAR_DATES}
        )
        PortfolioRepository(store).save(
            import_account_snapshot(account_payload(), calendar=calendar)
        )

    with pytest.raises(ValueError, match="no local trading calendar"):
        resolve(database)


# --------------------------------------------------------------------------- #
# Snapshot staleness guard
# --------------------------------------------------------------------------- #
#
# A real snapshot is a one-off reconciliation import, not a live feed: the user's
# holdings drift from it the instant they trade, and the system has no broker
# connection to notice.  Past the staleness limit the snapshot is refused so the
# caller falls back to research mode instead of grounding decisions on phantom
# cash or phantom shares.


def test_fresh_snapshot_within_staleness_still_grounds(tmp_path: Path):
    # Decision three sessions after the 2026-09-15 snapshot: well inside the
    # default five-session limit.
    resolution = resolve(
        persisted_project_wide(tmp_path),
        trade_date=date(2026, 9, 18),
        as_of=datetime(2026, 9, 18, 15, 0, tzinfo=SHANGHAI),
    )

    assert resolution.snapshot.cash_balance == Decimal("9000")


def test_rejects_a_snapshot_older_than_max_staleness_sessions(tmp_path: Path):
    # Decision on 2026-09-25 is ten sessions after the 2026-09-15 snapshot, far
    # past the default five-session limit.
    with pytest.raises(ValueError, match="too stale to ground decisions"):
        resolve(
            persisted_project_wide(tmp_path),
            trade_date=date(2026, 9, 25),
            as_of=datetime(2026, 9, 25, 15, 0, tzinfo=SHANGHAI),
        )


def test_larger_staleness_limit_accepts_an_older_snapshot(tmp_path: Path):
    configured = binding(max_staleness_sessions=20)
    resolution = resolve(
        persisted_project_wide(tmp_path),
        trade_date=date(2026, 9, 25),
        as_of=datetime(2026, 9, 25, 15, 0, tzinfo=SHANGHAI),
        configured=configured,
    )

    assert resolution.snapshot.cash_balance == Decimal("9000")


def test_sessions_since_snapshot_counts_only_after_the_snapshot_day():
    calendar = TradingCalendar(
        {
            "2026-09-14": ("close",),
            "2026-09-15": ("close",),
            "2026-09-16": ("close",),
            "2026-09-17": ("close",),
        }
    )
    snapshot = datetime(2026, 9, 15, 15, 0, tzinfo=SHANGHAI)

    assert (
        _sessions_since_snapshot(
            calendar, snapshot, datetime(2026, 9, 15, 15, 0, tzinfo=SHANGHAI)
        )
        == 0
    )
    assert (
        _sessions_since_snapshot(
            calendar, snapshot, datetime(2026, 9, 17, 15, 0, tzinfo=SHANGHAI)
        )
        == 2
    )


# --------------------------------------------------------------------------- #
# Configuration binding
# --------------------------------------------------------------------------- #


def test_absent_portfolio_section_disables_the_binding():
    assert parse_portfolio_binding(None, sector_by_symbol={}) is None


def test_binding_parses_exposure_ratios_and_scales_them_to_equity():
    parsed = parse_portfolio_binding(
        {
            "account_id": ACCOUNT_ID,
            "budget_policy": {
                "symbol_cap_ratio": "0.30",
                "strategy_cap_ratio": 0.60,
                "sector_cap_ratio": "0.80",
                "correlation_cap_ratio": "0.30",
                "hard_risk_cash_reserve": "1000",
            },
        },
        sector_by_symbol={"600000.SH": "885530.TI"},
    )

    assert isinstance(parsed, PortfolioBinding)
    assert parsed.account_id == ACCOUNT_ID
    assert parsed.budget_policy.symbol_cap_ratio == Decimal("0.30")
    assert parsed.budget_policy.strategy_cap_ratio == Decimal("0.60")
    assert parsed.budget_policy.sector_cap_ratio == Decimal("0.80")
    assert parsed.budget_policy.correlation_cap_ratio == Decimal("0.30")
    assert parsed.budget_policy.hard_risk_cash_reserve == Decimal("1000")
    assert parsed.sector_by_symbol == {"600000.SH": "885530.TI"}
    # 比例口径的绝对帽在 resolve 时按当日权益派生，不在解析时写死。
    scaled = parsed.budget_policy.scaled_to_equity(Decimal("100000"))
    assert scaled.symbol_cap == Decimal("30000.00")
    assert scaled.strategy_cap == Decimal("60000.00")
    assert scaled.sector_cap == Decimal("80000.00")
    assert scaled.correlation_cap == Decimal("30000.00")
    assert scaled.hard_risk_cash_reserve == Decimal("1000")


def test_binding_rejects_legacy_absolute_cap_keys():
    with pytest.raises(ValueError, match="ratios of total equity"):
        parse_portfolio_binding(
            {
                "account_id": ACCOUNT_ID,
                "budget_policy": {
                    "symbol_cap": "30000",
                    "strategy_cap": "60000",
                    "sector_cap": "80000",
                    "correlation_cap": "30000",
                },
            },
            sector_by_symbol={},
        )


def test_binding_defaults_the_hard_risk_reserve_to_zero():
    parsed = parse_portfolio_binding(
        {
            "account_id": ACCOUNT_ID,
            "budget_policy": {
                "symbol_cap_ratio": "0.2",
                "strategy_cap_ratio": "0.2",
                "sector_cap_ratio": "0.2",
                "correlation_cap_ratio": "0.2",
            },
        },
        sector_by_symbol={},
    )

    assert parsed is not None
    assert parsed.budget_policy.hard_risk_cash_reserve == Decimal("0")


@pytest.mark.parametrize(
    "body",
    [
        {
            "budget_policy": {
                "symbol_cap_ratio": "0.2",
                "strategy_cap_ratio": "0.2",
                "sector_cap_ratio": "0.2",
                "correlation_cap_ratio": "0.2",
            }
        },
        {"account_id": ACCOUNT_ID},
        {
            "account_id": ACCOUNT_ID,
            "budget_policy": {
                "symbol_cap_ratio": "0.2",
                "strategy_cap_ratio": "0.2",
                "sector_cap_ratio": "0.2",
            },
        },
        {
            "account_id": "",
            "budget_policy": {
                "symbol_cap_ratio": "0.2",
                "strategy_cap_ratio": "0.2",
                "sector_cap_ratio": "0.2",
                "correlation_cap_ratio": "0.2",
            },
        },
        {
            "account_id": ACCOUNT_ID,
            "budget_policy": {
                "symbol_cap_ratio": "0.2",
                "strategy_cap_ratio": "0.2",
                "sector_cap_ratio": "0.2",
                "correlation_cap_ratio": "0.2",
                "extra": "0.2",
            },
        },
        {
            "account_id": ACCOUNT_ID,
            "budget_policy": {
                "symbol_cap_ratio": "-0.2",
                "strategy_cap_ratio": "0.2",
                "sector_cap_ratio": "0.2",
                "correlation_cap_ratio": "0.2",
            },
        },
        {
            "account_id": ACCOUNT_ID,
            "budget_policy": {
                "symbol_cap_ratio": True,
                "strategy_cap_ratio": "0.2",
                "sector_cap_ratio": "0.2",
                "correlation_cap_ratio": "0.2",
            },
        },
        {
            "account_id": ACCOUNT_ID,
            "budget_policy": {
                "symbol_cap_ratio": "nope",
                "strategy_cap_ratio": "0.2",
                "sector_cap_ratio": "0.2",
                "correlation_cap_ratio": "0.2",
            },
        },
        {
            "account_id": ACCOUNT_ID,
            "budget_policy": {
                "symbol_cap_ratio": "1.5",
                "strategy_cap_ratio": "0.2",
                "sector_cap_ratio": "0.2",
                "correlation_cap_ratio": "0.2",
            },
        },
        {
            "account_id": ACCOUNT_ID,
            "budget_policy": {
                "symbol_cap_ratio": "0.2",
                "strategy_cap_ratio": "0.2",
                "sector_cap_ratio": "0.2",
                "correlation_cap_ratio": "0.2",
            },
            "extra": 1,
        },
        "not-a-mapping",
    ],
)
def test_binding_rejects_unsupported_shapes(body: object):
    with pytest.raises(ValueError):
        parse_portfolio_binding(body, sector_by_symbol={})


_UNSET = object()


def _raw_binding(*, max_staleness_sessions: object = _UNSET) -> dict[str, object]:
    raw: dict[str, object] = {
        "account_id": ACCOUNT_ID,
        "budget_policy": {
            "symbol_cap_ratio": "0.2",
            "strategy_cap_ratio": "0.2",
            "sector_cap_ratio": "0.2",
            "correlation_cap_ratio": "0.2",
        },
    }
    if max_staleness_sessions is not _UNSET:
        raw["max_staleness_sessions"] = max_staleness_sessions
    return raw


def test_binding_defaults_max_staleness_to_five():
    parsed = parse_portfolio_binding(_raw_binding(), sector_by_symbol={})
    assert parsed is not None

    assert parsed.max_staleness_sessions == 5


def test_binding_accepts_an_explicit_max_staleness():
    parsed = parse_portfolio_binding(
        _raw_binding(max_staleness_sessions=12), sector_by_symbol={}
    )
    assert parsed is not None

    assert parsed.max_staleness_sessions == 12


@pytest.mark.parametrize("bad", [0, -1, "x", 1.5, True])
def test_binding_rejects_a_non_positive_max_staleness(bad: object):
    with pytest.raises(ValueError):
        parse_portfolio_binding(
            _raw_binding(max_staleness_sessions=bad), sector_by_symbol={}
        )


def test_binding_defaults_drawdown_circuit_breaker_to_off():
    parsed = parse_portfolio_binding(_raw_binding(), sector_by_symbol={})
    assert parsed is not None

    assert parsed.drawdown_circuit_breaker is False


def test_binding_accepts_drawdown_circuit_breaker_switch():
    raw = _raw_binding()
    raw["drawdown_circuit_breaker"] = True
    parsed = parse_portfolio_binding(raw, sector_by_symbol={})
    assert parsed is not None

    assert parsed.drawdown_circuit_breaker is True


@pytest.mark.parametrize("bad", ["true", 1, None, "yes"])
def test_binding_rejects_non_boolean_drawdown_circuit_breaker(bad: object):
    raw = _raw_binding()
    raw["drawdown_circuit_breaker"] = bad
    with pytest.raises(ValueError, match="drawdown_circuit_breaker"):
        parse_portfolio_binding(raw, sector_by_symbol={})


# --------------------------------------------------------------------------- #
# End to end: the resolved trio actually drives the pipeline
# --------------------------------------------------------------------------- #


def candidate(symbol: str) -> dict[str, object]:
    return {
        "candidate_id": f"{symbol}:confirmed",
        "code": symbol,
        "structure_stage": "trend_reclaim",
        "setup_type": "trend_reclaim_vwap",
        "setup_status": "signal",
        "classification": "confirmed_entry",
        "action_type": "open",
        "entry_band": [9.8, 10.0],
        "pressure": 11.0,
        "invalidation": 9.5,
        "desired_quantity": 300,
        "current_price": 10.0,
        "role": "core",
        "strategy_id": "trend_core",
        "sector_id": "885530.TI",
        "correlation_id": symbol,
        "has_fresh_setup": True,
        "has_position": True,
        "evidence_refs": [f"evidence:{symbol}"],
    }


def test_resolved_portfolio_reaches_the_pipeline_account_constraints(tmp_path: Path):
    resolution = resolve(persisted_project(tmp_path))
    gate = SourceGate(
        gate_id="gate",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("source:sample",),
        data_date="2026-09-16",
    )

    result = run_minimal_v2_pipeline(
        run_id="run-real-account",
        trade_date="2026-09-16",
        generated_at=datetime(2026, 9, 16, 7, 0, tzinfo=timezone.utc),
        input_manifest_hash="sha256:" + "1" * 64,
        source_gate=gate,
        output_dir=tmp_path,
        candidate_provider=lambda: (candidate("600000.SH"),),
        portfolio_snapshot=resolution.snapshot,
        budget_context=resolution.budget_context,
        budget_policy=resolution.budget_policy,
    )

    payload = result.bundle.to_dict()["payload"]
    assert payload["pipeline_stage"] == "review_pending"
    assert [item["to"] for item in payload["transition_history"]].count(
        "portfolio_resolved"
    ) == 1

    constraints = payload["account_constraints"]
    assert Decimal(constraints["cash_available"]) == Decimal("9000")
    assert constraints["cash_reserved"] == "1000"
    assert constraints["positions"] == [
        {
            "symbol": "600000.SH",
            "role": "core_position",
            "strategy_id": "trend_core",
            # The lots behind the aggregate, so the report's quantities can be
            # traced to the records that produced them.
            "lot_ids": ["deal-0002:lot"],
            "total_quantity": 500,
            "sellable_quantity": 500,
            "locked_quantity": 0,
        }
    ]
    action = payload["position_actions"][0]
    assert action["sellable_quantity"] == 500
    assert action["locked_quantity"] == 0
