"""Broker statement -> account-snapshot contract conversion.

The batch-6 real-account acceptance needs a desensitised real statement, but no
broker on this machine offers a CSV/Excel export (the macOS 同花顺 client ships
no export code path at all).  So the supported input is whatever the user can
actually get out of their broker: a copied table, a screenshot OCR, or a CSV.

These tests pin the conversion semantics that make such a paste usable:
column auto-detection, symbol/quantity normalisation, fee summation, the
starting-cash derivation and -- most importantly -- that the produced payload
is accepted by ``import_account_snapshot`` and reconciles.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest

from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.account import import_account_snapshot
from panfeng.portfolio.statement import (
    StatementDefaults,
    build_account_payload,
    derive_starting_cash,
    parse_statement,
)


def calendar() -> TradingCalendar:
    return TradingCalendar(
        {
            "2026-09-09": ("preopen", "intraday", "close"),
            "2026-09-10": ("preopen", "intraday", "close"),
            "2026-09-11": ("preopen", "intraday", "close"),
            "2026-09-14": ("preopen", "intraday", "close"),
            "2026-09-15": ("preopen", "intraday", "close"),
        }
    )


# A realistic 交割单 paste: leading title rows, tab separated, fee split into
# commission + stamp duty + transfer fee, direction written in Chinese.
STATEMENT = (
    "历史成交明细\n"
    "资金账号：12345678\n"
    "\n"
    "成交日期\t证券代码\t证券名称\t买卖标志\t成交数量\t成交价格\t"
    "成交金额\t佣金\t印花税\t过户费\n"
    "2026-09-10 09:35:12\t600183.SH\t生益科技\t证券买入\t500\t18.600\t"
    "9300.00\t4.65\t0.00\t0.09\n"
    "2026-09-14 14:02:31\t600183.SH\t生益科技\t证券卖出\t500\t19.800\t"
    "9900.00\t4.95\t9.90\t0.10\n"
)

# Same shape, comma separated, direction in a 业务名称 column.
CSV_STATEMENT = (
    "成交日期,证券代码,证券名称,业务名称,成交数量,成交价格,手续费\n"
    "2026-09-10 09:35:12,000603.SZ,盛达资源,买入,300,12.500,3.75\n"
    "2026-09-12 10:01:00,000603.SZ,盛达资源,卖出,300,13.100,3.93\n"
)


def defaults(**overrides: object) -> StatementDefaults:
    payload: dict[str, object] = {
        "strategy_id": "trend_core",
        "reconciliation_source": "broker_statement_2026Q3",
    }
    payload.update(overrides)
    return StatementDefaults(**payload)  # type: ignore[arg-type]


def test_parses_a_tab_separated_chinese_statement() -> None:
    result = parse_statement(STATEMENT, defaults=defaults())

    assert result.rejected == ()
    assert [item.side for item in result.transactions] == ["buy", "sell"]
    assert [item.symbol for item in result.transactions] == [
        "600183.SH",
        "600183.SH",
    ]
    assert [item.quantity for item in result.transactions] == [500, 500]
    assert [item.price for item in result.transactions] == [
        Decimal("18.600"),
        Decimal("19.800"),
    ]


def test_parses_a_comma_separated_statement() -> None:
    result = parse_statement(CSV_STATEMENT, defaults=defaults())

    assert result.rejected == ()
    assert [item.side for item in result.transactions] == ["buy", "sell"]
    assert [item.symbol for item in result.transactions] == [
        "000603.SZ",
        "000603.SZ",
    ]
    assert [item.quantity for item in result.transactions] == [300, 300]


def test_sums_every_fee_column_into_one_fee() -> None:
    result = parse_statement(STATEMENT, defaults=defaults())

    assert [item.fee for item in result.transactions] == [
        Decimal("4.74"),
        Decimal("14.95"),
    ]


def test_infers_the_exchange_from_the_code_prefix() -> None:
    text = (
        "成交日期,证券代码,证券名称,业务名称,成交数量,成交价格,手续费\n"
        "2026-09-10,600000,浦发银行,买入,100,10.000,5.00\n"
        "2026-09-10,000001,平安银行,买入,100,11.000,5.00\n"
        "2026-09-10,300750,宁德时代,买入,100,180.000,5.00\n"
        "2026-09-10,430047,诺思兰德,买入,100,6.000,5.00\n"
    )
    result = parse_statement(text, defaults=defaults())

    assert [item.symbol for item in result.transactions] == [
        "600000.SH",
        "000001.SZ",
        "300750.SZ",
        "430047.BJ",
    ]


def test_keeps_an_already_normalised_thscode() -> None:
    text = (
        "成交日期,证券代码,业务名称,成交数量,成交价格,手续费\n"
        "2026-09-10,600183.SH,买入,100,18.600,5.00\n"
        "2026-09-10,sh600000,买入,100,10.000,5.00\n"
    )
    result = parse_statement(text, defaults=defaults())

    assert [item.symbol for item in result.transactions] == [
        "600183.SH",
        "600000.SH",
    ]


def test_rejects_a_quantity_that_is_not_a_whole_lot() -> None:
    text = (
        "成交日期,证券代码,业务名称,成交数量,成交价格,手续费\n"
        "2026-09-10,600183.SH,买入,150,18.600,5.00\n"
    )
    result = parse_statement(text, defaults=defaults())

    assert result.transactions == ()
    assert len(result.rejected) == 1
    assert "lot" in result.rejected[0].reason


def test_rejects_a_row_without_a_positive_price() -> None:
    text = (
        "成交日期,证券代码,业务名称,成交数量,成交价格,手续费\n"
        "2026-09-10,600183.SH,买入,100,0,5.00\n"
    )
    result = parse_statement(text, defaults=defaults())

    assert result.transactions == ()
    assert len(result.rejected) == 1
    assert "price" in result.rejected[0].reason


def test_derives_the_price_from_the_amount_when_price_is_absent() -> None:
    text = (
        "成交日期,证券代码,业务名称,成交数量,成交金额,手续费\n"
        "2026-09-10,600183.SH,买入,500,9300.00,4.74\n"
    )
    result = parse_statement(text, defaults=defaults())

    assert [item.price for item in result.transactions] == [Decimal("18.6")]


def test_derives_the_side_from_the_amount_sign_when_no_direction_column() -> None:
    text = (
        "成交日期,证券代码,证券名称,成交数量,成交价格,发生金额,手续费\n"
        "2026-09-10,600183.SH,生益科技,500,18.600,-9304.74,4.74\n"
        "2026-09-14,600183.SH,生益科技,500,19.800,9885.05,14.95\n"
    )
    result = parse_statement(text, defaults=defaults())

    assert [item.side for item in result.transactions] == ["buy", "sell"]
    assert any("sign" in warning for warning in result.warnings)


def test_warns_when_no_fee_column_can_be_found() -> None:
    text = (
        "成交日期,证券代码,业务名称,成交数量,成交价格\n"
        "2026-09-10,600183.SH,买入,100,18.600\n"
    )
    result = parse_statement(text, defaults=defaults())

    assert len(result.transactions) == 1
    assert result.transactions[0].fee == Decimal("0")
    assert any("fee" in warning for warning in result.warnings)


def test_transaction_ids_are_stable_across_parses_and_unique_within_one() -> None:
    first = parse_statement(STATEMENT, defaults=defaults())
    second = parse_statement(STATEMENT, defaults=defaults())

    ids = [item.transaction_id for item in first.transactions]
    assert ids == [item.transaction_id for item in second.transactions]
    assert len(set(ids)) == len(ids)


def test_reports_names_that_have_no_code_so_a_human_can_fill_them_in() -> None:
    text = (
        "成交日期,证券名称,业务名称,成交数量,成交价格,手续费\n"
        "2026-09-10,生益科技,买入,500,18.600,4.74\n"
    )
    result = parse_statement(text, defaults=defaults())

    assert result.transactions == ()
    assert "生益科技" in result.unresolved_names


def test_annotations_override_role_strategy_and_horizon_per_symbol() -> None:
    result = parse_statement(
        CSV_STATEMENT,
        defaults=defaults(),
        annotations={
            "symbol:000603.SZ": {
                "role": "trading",
                "strategy_id": "sector_rotation",
                "holding_horizon": "tactical_position",
            }
        },
    )

    assert {item.role for item in result.transactions} == {"trading"}
    assert {item.strategy_id for item in result.transactions} == {"sector_rotation"}
    assert {item.holding_horizon for item in result.transactions} == {
        "tactical_position"
    }


def test_defaults_apply_when_no_annotation_matches() -> None:
    result = parse_statement(CSV_STATEMENT, defaults=defaults())

    assert {item.role for item in result.transactions} == {"core"}
    assert {item.strategy_id for item in result.transactions} == {"trend_core"}
    assert {item.holding_horizon for item in result.transactions} == {"swing_position"}
    assert {item.reconciliation_source for item in result.transactions} == {
        "broker_statement_2026Q3"
    }


def test_timestamps_are_timezone_aware_and_carry_the_market_offset() -> None:
    result = parse_statement(STATEMENT, defaults=defaults())

    for item in result.transactions:
        assert item.executed_at.tzinfo is not None
    assert result.transactions[0].executed_at == datetime.fromisoformat(
        "2026-09-10T09:35:12+08:00"
    )


def test_derive_starting_cash_backs_out_the_fees() -> None:
    result = parse_statement(STATEMENT, defaults=defaults())

    starting = derive_starting_cash(
        result.transactions, cash_available=Decimal("100000")
    )

    # 100000 + (9300 + 4.74) - (9900 - 14.95)
    assert starting == Decimal("99419.69")


def test_derived_payload_reconciles_through_the_real_importer() -> None:
    result = parse_statement(STATEMENT, defaults=defaults())
    payload = build_account_payload(
        account_id="broker-account-001",
        snapshot_at="2026-09-15T15:00:00+08:00",
        cash_available="100000",
        transactions=result.transactions,
    )

    imported = import_account_snapshot(payload, calendar=calendar())

    assert imported.portfolio.cash_balance == Decimal("100000")
    assert len(imported.portfolio.transactions) == 2
    # The sell happened after a buy, so it consumes the lot the buy created.
    assert imported.portfolio.positions == ()


def test_explicit_starting_cash_is_reported_as_reconciled() -> None:
    result = parse_statement(STATEMENT, defaults=defaults())
    payload = build_account_payload(
        account_id="broker-account-001",
        snapshot_at="2026-09-15T15:00:00+08:00",
        cash_available="100000",
        starting_cash="99419.69",
        transactions=result.transactions,
    )

    assert payload["account"]["starting_cash"] == "99419.69"
    assert payload["account"]["reconciliation_status"] == "reconciled"


def test_derived_starting_cash_is_flagged_as_unverified() -> None:
    result = parse_statement(STATEMENT, defaults=defaults())
    payload = build_account_payload(
        account_id="broker-account-001",
        snapshot_at="2026-09-15T15:00:00+08:00",
        cash_available="100000",
        transactions=result.transactions,
    )

    assert payload["account"]["starting_cash"] == "99419.69"
    assert payload["account"]["reconciliation_status"] == "pending"
    assert any("derived" in warning for warning in payload["warnings"])


def test_payload_rejects_a_derivation_that_would_go_negative() -> None:
    result = parse_statement(STATEMENT, defaults=defaults())

    # Net sells exceed the closing cash, so the implied opening cash is < 0.
    with pytest.raises(ValueError):
        build_account_payload(
            account_id="broker-account-001",
            snapshot_at="2026-09-15T15:00:00+08:00",
            cash_available="100",
            transactions=result.transactions,
        )


def test_empty_input_is_rejected_loudly() -> None:
    with pytest.raises(ValueError):
        parse_statement("这是标题行\n没有表头\n", defaults=defaults())


# --- regressions found by adversarial spot-checking -------------------------


def test_quoted_thousands_separators_do_not_shift_later_columns() -> None:
    """A quoted "9,300.00" must not be split into two cells.

    Brokers quote any field containing a thousands separator.  A naive split on
    the comma shifts every later column, which silently turned the fee of this
    row into 300.00 instead of 4.74.
    """

    text = (
        "成交日期,证券代码,证券名称,买卖标志,成交数量,成交价格,成交金额,手续费\n"
        '2026/09/10,\'600183.SH,生益科技,买入,"500",18.600,"9,300.00",4.74\n'
        '2026/09/14,\'600183.SH,生益科技,卖出,500,19.800,"9,900.00",14.95\n'
    )
    result = parse_statement(text, defaults=defaults())

    assert result.rejected == ()
    assert [item.quantity for item in result.transactions] == [500, 500]
    assert [item.fee for item in result.transactions] == [
        Decimal("4.74"),
        Decimal("14.95"),
    ]


def test_separate_date_and_time_columns_are_combined() -> None:
    """The time column must not be swallowed by the date column.

    Both headers end in 时间/日期, and dropping the time silently collapses every
    same-day trade to midnight, which destroys the intraday ordering the ledger
    sorts by.
    """

    text = (
        "成交日期,成交时间,证券代码,买卖标志,成交数量,成交价格,手续费\n"
        "2026-09-10,09:35:12,600183.SH,买入,500,18.600,4.74\n"
        "2026-09-10,14:02:31,600183.SH,卖出,500,19.800,14.95\n"
    )
    result = parse_statement(text, defaults=defaults())

    assert [item.executed_at.hour for item in result.transactions] == [9, 14]
    assert [item.executed_at.minute for item in result.transactions] == [35, 2]


def test_a_row_with_the_wrong_column_count_is_rejected_not_misaligned() -> None:
    text = (
        "成交日期,证券代码,证券名称,买卖标志,成交数量,成交价格,手续费\n"
        "2026-09-10,600183.SH,生益科技,买入,500,18.600,4.74\n"
        "2026-09-14,600183.SH,生益科技,卖出\n"
    )
    result = parse_statement(text, defaults=defaults())

    assert len(result.transactions) == 1
    assert len(result.rejected) == 1
    assert "column count mismatch" in result.rejected[0].reason


def test_non_trade_cash_movements_are_rejected_with_a_reason() -> None:
    """A bank transfer or dividend has no buy/sell representation.

    Dropping it silently would leave cash reconciliation unexplainable, so it must
    surface so the user can fold it into starting_cash.
    """

    text = (
        "成交日期,证券代码,证券名称,业务名称,成交数量,成交价格,发生金额,手续费\n"
        "2026-09-10,600183.SH,生益科技,证券买入,500,18.600,-9304.74,4.74\n"
        "2026-09-11,999999,银证转账,银行转帐,100,1.000,50000.00,0\n"
        "2026-09-12,600183.SH,生益科技,红利入账,100,1.000,120.00,0\n"
    )
    result = parse_statement(text, defaults=defaults())

    assert len(result.transactions) == 1
    reasons = [row.reason for row in result.rejected]
    assert len(reasons) == 2
    assert all("non-trade cash movement" in reason for reason in reasons)


def test_a_non_a_share_code_is_rejected_with_the_raw_value() -> None:
    text = (
        "成交日期,证券代码,买卖标志,成交数量,成交价格,手续费\n"
        "2026-09-10,00700,买入,100,300.000,50.00\n"
    )
    result = parse_statement(text, defaults=defaults())

    assert result.transactions == ()
    assert len(result.rejected) == 1
    assert "00700" in result.rejected[0].reason
