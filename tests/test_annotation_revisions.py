"""P1-1: correcting a business annotation without rebuilding the database.

Before this, the repository hashed a transaction's facts and its annotations
into one digest, so changing a lot's ``role`` was indistinguishable from
falsifying a fill: both came back as ``transaction_id conflict``.  The only way
to fix a mislabelled lot was to back up the database and re-import it, which is
what actually happened on 2026-09-22 for ``588060.SH``.

The fix separates the two.  Facts are still immutable - a disagreement is still
refused - while annotations get their own append-only revision channel that
keeps the previous value, the new value, the reason and the timestamp.

Two properties are load-bearing and asserted throughout:

1. **The trade facts are never touched.**  A revision adds a row; it does not
   update ``portfolio_transactions``.
2. **A change is never silent.**  Passing different annotations to ``save()``
   does not quietly win - it is refused and pointed at the revision channel, so
   an accidental relabel stays distinguishable from a deliberate one.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.account import (
    PortfolioRepository,
    import_account_snapshot,
)
from panfeng.storage.duckdb_store import DuckDBStore


SYMBOL = "588060.SH"
ACCOUNT = "paper-account-001"


def calendar() -> TradingCalendar:
    return TradingCalendar(
        {
            "2026-09-21": ("close",),
            "2026-09-22": ("preopen", "intraday", "close"),
            "2026-09-23": ("preopen", "intraday", "close"),
        }
    )


def ts(day: int, hour: int = 10) -> datetime:
    return datetime(2026, 9, day, hour, tzinfo=timezone.utc)


def payload(*, role: str = "trading", horizon: str = "swing_position") -> dict:
    return {
        "account": {
            "account_id": ACCOUNT,
            "starting_cash": "100000",
            "cash_available": "97000",
            "cash_reserved": "0",
            "total_equity": "100000",
            "risk_budget": "2000",
            "used_risk_budget": "0",
            "snapshot_at": ts(21, 15).isoformat(),
            "version": 1,
            "reconciliation_status": "reconciled",
        },
        "transactions": [
            {
                "transaction_id": "tx-etf",
                "symbol": SYMBOL,
                "side": "buy",
                "quantity": 300,
                "price": "10",
                "executed_at": ts(21, 10).isoformat(),
                "role": role,
                "strategy_id": "swing_trade",
                "reconciliation_source": "broker_import",
                "account_id": ACCOUNT,
                "holding_horizon": horizon,
                "source_action_id": None,
                "fee": "0",
            }
        ],
    }


def seed(path) -> None:
    with DuckDBStore(path) as store:
        PortfolioRepository(store).save(
            import_account_snapshot(payload(), calendar=calendar())
        )


def loaded_role(path) -> str:
    with DuckDBStore(path) as store:
        restored = PortfolioRepository(store).load(ACCOUNT, calendar=calendar())
    return restored.portfolio.transactions[0].role


# --------------------------------------------------------------------------- #
# The correction the TODO actually needed
# --------------------------------------------------------------------------- #


def test_a_role_can_be_corrected_without_rebuilding_the_database(tmp_path) -> None:
    """The 588060.SH case: a lot was mislabelled and had to be re-imported.

    Now the corrected value is simply what a subsequent load reports.
    """
    path = tmp_path / "portfolio.duckdb"
    seed(path)
    assert loaded_role(path) == "trading_position"

    with DuckDBStore(path) as store:
        revisions = PortfolioRepository(store).revise_annotations(
            account_id=ACCOUNT,
            transaction_id="tx-etf",
            role="core",
            reason="这个 ETF 是长期底仓，之前误标为机动仓",
            revised_at=ts(22, 11),
            revised_by="operator",
        )

    assert len(revisions) == 1
    assert loaded_role(path) == "core_position"


def test_the_correction_records_both_values_and_why(tmp_path) -> None:
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        repo.revise_annotations(
            account_id=ACCOUNT,
            transaction_id="tx-etf",
            role="core",
            reason="长期底仓",
            revised_at=ts(22, 11),
            revised_by="operator",
        )
        audit = repo.annotation_revisions("tx-etf")

    assert len(audit) == 1
    entry = audit[0]
    assert entry["field"] == "role"
    # The audit records the value that took effect, which is the canonical one.
    # Recording the alias would leave the trail disagreeing with the record.
    assert entry["previous_value"] == "trading_position"
    assert entry["new_value"] == "core_position"
    assert entry["reason"] == "长期底仓"
    assert entry["revised_by"] == "operator"
    assert entry["revised_at"]


def test_several_annotations_can_be_corrected_in_one_call(tmp_path) -> None:
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        revisions = repo.revise_annotations(
            account_id=ACCOUNT,
            transaction_id="tx-etf",
            role="core",
            holding_horizon="cycle_position",
            reason="改为长期底仓",
            revised_at=ts(22, 11),
        )
        restored = repo.load(ACCOUNT, calendar=calendar())

    assert len(revisions) == 2
    transaction = restored.portfolio.transactions[0]
    assert transaction.role == "core_position"
    assert transaction.holding_horizon == "cycle_position"


# --------------------------------------------------------------------------- #
# Facts stay immutable
# --------------------------------------------------------------------------- #


def test_a_revision_does_not_touch_the_trade_facts(tmp_path) -> None:
    """The quantity recorded is still the quantity traded."""
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        repo.revise_annotations(
            account_id=ACCOUNT,
            transaction_id="tx-etf",
            role="core",
            reason="修正角色",
            revised_at=ts(22, 11),
        )
        restored = repo.load(ACCOUNT, calendar=calendar())
        row = store.connection.execute(
            """SELECT quantity, price FROM portfolio_transactions
               WHERE transaction_id = 'tx-etf'"""
        ).fetchone()

    assert row == (300, Decimal("10"))
    assert restored.portfolio.transactions[0].quantity == 300


def test_a_quantity_disagreement_is_still_refused(tmp_path) -> None:
    """Annotations became revisable; facts did not."""
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    tampered = payload()
    tampered["transactions"][0]["quantity"] = 500
    tampered["account"]["cash_available"] = "95000"

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        with pytest.raises(ValueError, match="transaction_id conflict"):
            repo.save(import_account_snapshot(tampered, calendar=calendar()))


def test_the_revision_api_cannot_express_a_fact_change(tmp_path) -> None:
    """No parameter exists for it, so it cannot be done by accident."""
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        with pytest.raises(TypeError):
            repo.revise_annotations(  # type: ignore[call-arg]
                account_id=ACCOUNT,
                transaction_id="tx-etf",
                quantity=500,  # type: ignore[call-arg]
                reason="试图改数量",
                revised_at=ts(22, 11),
            )


# --------------------------------------------------------------------------- #
# A change is never silent
# --------------------------------------------------------------------------- #


def test_saving_different_annotations_directly_is_refused(tmp_path) -> None:
    """It must point at the revision channel, not quietly win.

    Accepting it silently would make an accidental relabel indistinguishable
    from a deliberate one - the same problem the single digest had, inverted.
    """
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        with pytest.raises(ValueError, match="revise_annotations"):
            repo.save(
                import_account_snapshot(payload(role="core"), calendar=calendar())
            )
        # The persisted value is unchanged by the refused attempt.
        assert (
            repo.load(ACCOUNT, calendar=calendar()).portfolio.transactions[0].role
            == "trading_position"
        )


def test_after_a_revision_the_original_payload_conflicts_and_says_why(
    tmp_path,
) -> None:
    """Re-importing the pre-correction payload no longer silently round-trips.

    The annotation in force is the revised one, so the old payload genuinely
    disagrees with the record - and the message says which channel to use.
    """
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        repo.revise_annotations(
            account_id=ACCOUNT,
            transaction_id="tx-etf",
            role="core",
            reason="修正角色",
            revised_at=ts(22, 11),
        )
        with pytest.raises(ValueError, match="revise_annotations"):
            repo.save(import_account_snapshot(payload(), calendar=calendar()))


def test_saving_the_revised_annotation_is_idempotent(tmp_path) -> None:
    """A payload that agrees with the effective annotations saves cleanly."""
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        repo.revise_annotations(
            account_id=ACCOUNT,
            transaction_id="tx-etf",
            role="core",
            reason="修正角色",
            revised_at=ts(22, 11),
        )
        repo.save(
            import_account_snapshot(payload(role="core_position"), calendar=calendar())
        )
        assert (
            repo.load(ACCOUNT, calendar=calendar()).portfolio.transactions[0].role
            == "core_position"
        )


# --------------------------------------------------------------------------- #
# Semantics of "not provided" versus "cleared"
# --------------------------------------------------------------------------- #


def test_an_unset_field_is_left_alone(tmp_path) -> None:
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        repo.revise_annotations(
            account_id=ACCOUNT,
            transaction_id="tx-etf",
            role="core",
            reason="只改角色",
            revised_at=ts(22, 11),
        )
        restored = repo.load(ACCOUNT, calendar=calendar())

    assert restored.portfolio.transactions[0].holding_horizon == "swing_position"


def test_an_optional_field_can_be_cleared_explicitly(tmp_path) -> None:
    """``None`` clears; the sentinel default is what leaves it alone.

    ``source_action_id`` is genuinely optional, so it is the field that can be
    cleared.  ``strategy_id`` cannot - see the test below.
    """
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        repo.revise_annotations(
            account_id=ACCOUNT,
            transaction_id="tx-etf",
            source_action_id=None,
            reason="不再引用任何来源动作",
            revised_at=ts(22, 11),
        )
        restored = repo.load(ACCOUNT, calendar=calendar())

    assert restored.portfolio.transactions[0].source_action_id is None


def test_a_required_annotation_cannot_be_cleared(tmp_path) -> None:
    """Refused here, with a message about this call.

    Letting it through would fail later inside the importer complaining that
    ``strategy_id`` must be a non-empty string - a true statement about a
    different layer, which is a confusing way to report a bad revision.
    """
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        with pytest.raises(ValueError, match="strategy_id cannot be cleared"):
            repo.revise_annotations(
                account_id=ACCOUNT,
                transaction_id="tx-etf",
                strategy_id=None,
                reason="试图清空策略归属",
                revised_at=ts(22, 11),
            )
        for field in ("role", "holding_horizon"):
            with pytest.raises(ValueError, match=f"{field} cannot be cleared"):
                repo.revise_annotations(
                    account_id=ACCOUNT,
                    transaction_id="tx-etf",
                    reason="试图清空必填标注",
                    revised_at=ts(22, 11),
                    **{field: None},
                )


def test_revising_to_the_same_value_records_nothing(tmp_path) -> None:
    """No change is no revision: the audit trail stays free of non-events."""
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        revisions = repo.revise_annotations(
            account_id=ACCOUNT,
            transaction_id="tx-etf",
            role="trading",
            reason="想改但值没变",
            revised_at=ts(22, 11),
        )
        audit = repo.annotation_revisions("tx-etf")

    assert revisions == ()
    assert audit == ()


def test_later_revisions_win_and_all_are_kept(tmp_path) -> None:
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        repo.revise_annotations(
            account_id=ACCOUNT,
            transaction_id="tx-etf",
            role="core",
            reason="第一次修正",
            revised_at=ts(22, 11),
        )
        repo.revise_annotations(
            account_id=ACCOUNT,
            transaction_id="tx-etf",
            role="trading",
            reason="第二次修正：其实是机动仓",
            revised_at=ts(23, 11),
        )
        audit = repo.annotation_revisions("tx-etf")

    assert loaded_role(path) == "trading_position"
    # Both corrections survive, in order - the history is the point.
    assert [item["new_value"] for item in audit] == [
        "core_position",
        "trading_position",
    ]
    assert [item["reason"] for item in audit] == [
        "第一次修正",
        "第二次修正：其实是机动仓",
    ]


# --------------------------------------------------------------------------- #
# Guards
# --------------------------------------------------------------------------- #


def test_a_reason_is_required(tmp_path) -> None:
    """An unexplained relabel is what this channel exists to prevent."""
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        with pytest.raises(ValueError, match="reason must be a non-empty string"):
            repo.revise_annotations(
                account_id=ACCOUNT,
                transaction_id="tx-etf",
                role="core",
                reason="   ",
                revised_at=ts(22, 11),
            )


def test_an_unknown_transaction_is_refused(tmp_path) -> None:
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        with pytest.raises(ValueError, match="transaction not found"):
            repo.revise_annotations(
                account_id=ACCOUNT,
                transaction_id="tx-nope",
                role="core",
                reason="不存在",
                revised_at=ts(22, 11),
            )


def test_a_naive_timestamp_is_refused(tmp_path) -> None:
    """An audit line that cannot be placed in time is not an audit line."""
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        with pytest.raises(ValueError, match="timezone-aware"):
            repo.revise_annotations(
                account_id=ACCOUNT,
                transaction_id="tx-etf",
                role="core",
                reason="无时区",
                revised_at=datetime(2026, 9, 22, 11),  # noqa: DTZ001
            )


def test_a_non_string_annotation_is_refused(tmp_path) -> None:
    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        repo = PortfolioRepository(store)
        with pytest.raises(ValueError, match="must be a string or None"):
            repo.revise_annotations(
                account_id=ACCOUNT,
                transaction_id="tx-etf",
                role=123,  # type: ignore[arg-type]
                reason="类型错误",
                revised_at=ts(22, 11),
            )


def test_revisions_are_readable_through_the_read_only_payload_path(
    tmp_path,
) -> None:
    """The heartbeat account bridge reads via ``load_account_payload``.

    A correction the repository can see but that path cannot would mean the
    run and the record disagree about which role a lot plays.
    """
    from panfeng.portfolio.account import load_account_payload

    path = tmp_path / "portfolio.duckdb"
    seed(path)

    with DuckDBStore(path) as store:
        PortfolioRepository(store).revise_annotations(
            account_id=ACCOUNT,
            transaction_id="tx-etf",
            role="core",
            reason="修正角色",
            revised_at=ts(22, 11),
        )
        raw = load_account_payload(store.connection, ACCOUNT)

    transactions = raw["transactions"]
    assert isinstance(transactions, list)
    first = transactions[0]
    assert isinstance(first, dict)
    assert first["role"] == "core_position"
