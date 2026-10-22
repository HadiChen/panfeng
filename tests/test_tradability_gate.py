"""P1-5: the market's own refusal comes before any risk verdict.

TODO line 422 asked for 涨停不可买 / 跌停不可卖 / 停牌 to be *in* the plan rather
than reported beside it.  Until this batch the data was in the database —
``limit_up_pool``, ``suspension_events`` — and the execution-risk assessment
computed a worst case, but nothing in the chain refused an order the market
would not accept.  A halted name could be judged executable.

Three things are pinned here:

- refusal is by **evidence**, not by absence of it: an unknown suspends
  nothing, and a missing table refuses nothing;
- the refusal is directional (a sealed limit-up board blocks buys, not sells);
- suspension is absolute, because neither side of an order can be filled.

What is *not* claimed: deriving one pool from the other.  Since 2026-10-12 the
ingestion stores a limit-down pool of its own (口径决策：与涨停池同源接入)，
and ``limit_down`` reads only that pool — a name in the up pool is not a name
at limit down, and a missing down-pool table yields an empty set, never a
refusal invented from the up pool.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest

from panfeng.contracts import ActionType
from panfeng.portfolio.tradability import (
    TradabilityEvidence,
    load_tradability,
    refuse_untradable,
)


# --------------------------------------------------------------------------- #
# The refusal rules
# --------------------------------------------------------------------------- #


def test_a_halted_symbol_cannot_place_any_order() -> None:
    evidence = TradabilityEvidence(suspended=True)

    for action in (
        ActionType.OPEN,
        ActionType.ADD,
        ActionType.REDUCE,
        ActionType.EXIT,
        ActionType.POSITIVE_T,
        ActionType.INVERSE_T,
    ):
        assert "symbol_suspended" in refuse_untradable(action, evidence), action


def test_managing_or_declining_places_no_order_so_nothing_is_refused() -> None:
    evidence = TradabilityEvidence(suspended=True, limit_up=True, limit_down=True)

    for action in (ActionType.HOLD, ActionType.NO_ACTION):
        assert refuse_untradable(action, evidence) == ()


def test_a_sealed_limit_up_board_blocks_buys_and_not_sells() -> None:
    """Directional: the board is sealed on one side, not closed."""
    evidence = TradabilityEvidence(limit_up=True)

    assert "limit_up_buy_refused" in refuse_untradable(ActionType.OPEN, evidence)
    assert "limit_up_buy_refused" in refuse_untradable(ActionType.ADD, evidence)
    assert refuse_untradable(ActionType.REDUCE, evidence) == ()
    assert refuse_untradable(ActionType.EXIT, evidence) == ()


def test_unknown_evidence_refuses_nothing() -> None:
    """Unknown is not clear, but it is also not a refusal."""
    evidence = TradabilityEvidence(suspended=None, limit_up=None, limit_down=None)

    assert refuse_untradable(ActionType.OPEN, evidence) == ()
    # And no evidence at all refuses nothing too.
    assert refuse_untradable(ActionType.OPEN, None) == ()


def test_limit_down_comes_only_from_its_own_pool(store: Any) -> None:
    """The up pool cannot be inverted into a down pool — the down pool is its
    own evidence.

    600183.SH is in the up-pool fixture and in neither: ``limit_down`` reads
    False (checked, not sealed), never True.  000426.SZ sits in the down-pool
    fixture and refuses sells.
    """
    evidence = load_tradability(store.connection, trade_date="2026-09-24")

    assert evidence["600183.SH"].limit_up is True
    assert evidence["600183.SH"].limit_down is False
    assert evidence["000426.SZ"].limit_down is True
    assert "limit_down_sell_refused" in refuse_untradable(
        ActionType.REDUCE, evidence["000426.SZ"]
    )
    assert refuse_untradable(ActionType.OPEN, evidence["000426.SZ"]) == ()


# --------------------------------------------------------------------------- #
# Loading from the real tables
# --------------------------------------------------------------------------- #


@pytest.fixture()
def store(tmp_path: Path) -> Any:
    from panfeng.storage.duckdb_store import DuckDBStore

    store = DuckDBStore(tmp_path / "tradability.duckdb")
    store.initialize()
    try:
        store.connection.execute(
            "INSERT INTO limit_up_pool (trade_date, thscode, name, last_price, source, "
            "ingested_at) VALUES ('2026-09-24', '600183.SH', 'test', 54.03, "
            "'hithink', '2026-09-24T15:00:00+08:00')"
        )
        store.connection.execute(
            "INSERT INTO limit_down_pool (trade_date, thscode, name, last_price, "
            "source, ingested_at) VALUES ('2026-09-24', '000426.SZ', 'down', 8.11, "
            "'hithink', '2026-09-24T15:00:00+08:00')"
        )
        store.connection.execute(
            "INSERT INTO suspension_events "
            "(symbol, start_date, end_date, source, observed_at) "
            "VALUES ('002185.SZ', '2026-09-24', '2026-09-26', 'hithink', "
            "'2026-09-24T15:00:00+08:00')"
        )
        yield store
    finally:
        store.connection.close()


def test_the_loader_reads_suspension_and_the_limit_up_pool(store: Any) -> None:
    evidence = load_tradability(store.connection, trade_date="2026-09-24")

    assert evidence["600183.SH"].limit_up is True
    assert evidence["002185.SZ"].suspended is True


def test_a_symbol_with_no_evidence_is_not_in_the_result(store: Any) -> None:
    """Absence from the result means unknown — not clear."""
    evidence = load_tradability(store.connection, trade_date="2026-09-24")

    assert "600360.SH" not in evidence


def test_a_date_with_no_evidence_yields_an_empty_map(store: Any) -> None:
    evidence = load_tradability(store.connection, trade_date="2020-01-02")

    assert evidence == {}


def test_a_missing_table_refuses_nothing(tmp_path: Path) -> None:
    """An unreadable pool is the absence of evidence, not a halt."""
    from panfeng.storage.duckdb_store import DuckDBStore

    store = DuckDBStore(tmp_path / "empty.duckdb")
    store.initialize()
    store.connection.execute("DROP TABLE IF EXISTS limit_up_pool")

    evidence = load_tradability(store.connection, trade_date="2026-09-24")

    assert all(item.limit_up is False for item in evidence.values())


def test_an_unreadable_calendar_leaves_suspension_unknown(
    store: Any, monkeypatch: Any
) -> None:
    """A calendar that could not be read is not a calendar that said no.

    The store has a limit-up row for 600183.SH.  With the calendar unavailable,
    that symbol must be recorded as *unknown* on suspension rather than being
    handed a clearance nobody established — the one failure the three-valued
    design exists to prevent.
    """
    from panfeng.portfolio import tradability

    monkeypatch.setattr(tradability, "_load_calendar", lambda connection: None)

    evidence = load_tradability(store.connection, trade_date="2026-09-24")

    assert "600183.SH" in evidence
    assert evidence["600183.SH"].suspended is None
    # The limit-up fact is still reported: it came from a different store.
    assert evidence["600183.SH"].limit_up is True


def test_a_suspended_candidate_is_refused_in_the_chain(tmp_path: Path) -> None:
    """End to end: the gate refuses before any risk verdict is consulted."""
    from tests.test_entry_levels_in_chain import candidate, run_chain

    payload = run_chain(
        tmp_path,
        cand=candidate(desired_quantity=500),
        tradability={"600000.SH": TradabilityEvidence(suspended=True)},
    )

    action = payload["position_actions"][0]
    assert "symbol_suspended" in action["reason_codes"]
    assert action["executable"] is False


def test_a_tradable_candidate_is_untouched(tmp_path: Path) -> None:
    from tests.test_entry_levels_in_chain import candidate, run_chain

    payload = run_chain(
        tmp_path,
        cand=candidate(desired_quantity=500),
        tradability={"600000.SH": TradabilityEvidence(suspended=False)},
    )

    assert "symbol_suspended" not in payload["position_actions"][0]["reason_codes"]
    # The evidence is carried verbatim, including what is unknown: limit_up
    # was never checked here, so the report says so rather than inventing a
    # clearance.
    assert payload["strategy_candidates"][0]["tradability"] == {
        "suspended": False,
        "limit_up": None,
        "limit_down": None,
    }


def test_a_date_object_is_accepted_by_the_loader(store: Any) -> None:
    evidence = load_tradability(store.connection, trade_date=date(2026, 9, 24))

    assert evidence["600183.SH"].limit_up is True
