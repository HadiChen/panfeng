from __future__ import annotations

from datetime import date

import backtrader as bt
import pandas as pd
import pytest

from panfeng.backtesting.brokers import AShareBroker, AShareCommissionInfo


class ScriptedOrdersStrategy(bt.Strategy):
    params = (("actions", ()),)

    def __init__(self):
        self.order_events = []

    def next(self):
        today = self.datetime.date(0)
        for action in self.p.actions:
            if action["date"] != today:
                continue
            data = self.getdatabyname(action["symbol"])
            method = self.buy if action["side"] == "buy" else self.sell
            method(data=data, size=action["size"])

    def notify_order(self, order):
        if order.status in (order.Submitted, order.Accepted):
            return
        self.order_events.append(
            {
                "symbol": order.data._name,
                "side": "buy" if order.isbuy() else "sell",
                "status": order.getstatusname(),
                "reject_reason": order.info.get("reject_reason"),
                "executed_date": bt.num2date(order.executed.dt).date()
                if order.executed.dt
                else None,
                "executed_size": order.executed.size,
                "executed_price": order.executed.price,
            }
        )


class SameDayRoundTripStrategy(bt.Strategy):
    def __init__(self):
        self.order_events = []
        self.submitted = False

    def next_open(self):
        if self.submitted:
            return
        data = self.datas[0]
        self.buy(data=data, size=100)
        self.sell(data=data, size=100)
        self.submitted = True

    def notify_order(self, order):
        if order.status in (order.Submitted, order.Accepted):
            return
        self.order_events.append(
            {
                "symbol": order.data._name,
                "side": "buy" if order.isbuy() else "sell",
                "status": order.getstatusname(),
                "reject_reason": order.info.get("reject_reason"),
                "executed_date": bt.num2date(order.executed.dt).date()
                if order.executed.dt
                else None,
                "executed_size": order.executed.size,
            }
        )


class SameDayDoubleBuyStrategy(bt.Strategy):
    def __init__(self):
        self.order_events = []
        self.submitted = False

    def next_open(self):
        if self.submitted:
            return
        data = self.datas[0]
        self.buy(data=data, size=100)
        self.buy(data=data, size=100)
        self.submitted = True

    def notify_order(self, order):
        if order.status in (order.Submitted, order.Accepted):
            return
        self.order_events.append(
            {
                "symbol": order.data._name,
                "side": "buy" if order.isbuy() else "sell",
                "status": order.getstatusname(),
                "reject_reason": order.info.get("reject_reason"),
                "executed_date": bt.num2date(order.executed.dt).date()
                if order.executed.dt
                else None,
                "executed_size": order.executed.size,
            }
        )


def make_price_frame(
    symbol: str, rows: list[tuple[str, float, float, float, float, float]]
) -> pd.DataFrame:
    frame = pd.DataFrame(
        rows, columns=["trade_date", "open", "high", "low", "close", "volume"]
    )
    frame["trade_date"] = pd.to_datetime(frame["trade_date"])
    frame = frame.set_index("trade_date")
    frame["openinterest"] = 0.0
    frame.attrs["symbol"] = symbol
    return frame


def run_strategy(
    frames: dict[str, pd.DataFrame],
    strategy_cls: type[bt.Strategy],
    *,
    actions: tuple[dict[str, object], ...] | None = None,
    broker: AShareBroker | None = None,
    cash: float = 100_000.0,
    cheat_on_open: bool = False,
):
    cerebro = bt.Cerebro(cheat_on_open=cheat_on_open, stdstats=False)
    broker = broker or AShareBroker()
    broker.setcash(cash)
    if cheat_on_open:
        broker.set_coo(True)
    cerebro.setbroker(broker)
    for symbol, frame in frames.items():
        cerebro.adddata(bt.feeds.PandasData(dataname=frame), name=symbol)
    if actions is None:
        cerebro.addstrategy(strategy_cls)
    else:
        cerebro.addstrategy(strategy_cls, actions=actions)
    return cerebro.run()[0]


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"commission_rate": -0.1}, "commission_rate"),
        ({"minimum_commission": float("inf")}, "minimum_commission"),
        ({"stamp_tax_rate": -0.001}, "stamp_tax_rate"),
    ],
)
def test_commission_info_rejects_invalid_nonnegative_inputs(kwargs, message):
    with pytest.raises(ValueError, match=message):
        AShareCommissionInfo(**kwargs)


def test_commission_info_applies_minimum_commission_and_sell_stamp_tax():
    info = AShareCommissionInfo(
        commission_rate=0.0003, minimum_commission=5.0, stamp_tax_rate=0.001
    )

    assert info.getcommission(size=100, price=10.0) == pytest.approx(5.0)
    assert info.getcommission(size=-1_000, price=10.0) == pytest.approx(15.0)


def test_commission_info_uses_proportional_buy_commission_when_it_exceeds_the_minimum():
    info = AShareCommissionInfo(
        commission_rate=0.001, minimum_commission=5.0, stamp_tax_rate=0.001
    )

    assert info.getcommission(size=10_000, price=10.0) == pytest.approx(100.0)


def test_commission_info_uses_proportional_sell_commission_plus_stamp_tax_when_it_exceeds_the_minimum():
    info = AShareCommissionInfo(
        commission_rate=0.001, minimum_commission=5.0, stamp_tax_rate=0.001
    )

    assert info.getcommission(size=-10_000, price=10.0) == pytest.approx(200.0)


def test_round_lot_size_preserves_exact_lot_boundaries_despite_float_noise():
    info = AShareCommissionInfo(
        commission_rate=0.0003, minimum_commission=5.0, stamp_tax_rate=0.001
    )

    assert info.round_lot_size(299.99999999999994) == 300
    assert info.round_lot_size(299.999) == 200


@pytest.mark.parametrize(
    ("cash", "price", "expected_size"),
    [
        (10_049.0, 10.0, 1_000),
        (9_999.0, 10.0, 900),
        (10_000.0, 0.0, 0),
        (-1.0, 10.0, 0),
        (float("inf"), 10.0, 0),
    ],
)
def test_commission_info_getsize_rounds_down_to_a_share_lot_and_fails_closed(
    cash, price, expected_size
):
    info = AShareCommissionInfo(
        commission_rate=0.0003, minimum_commission=5.0, stamp_tax_rate=0.001
    )

    assert info.getsize(price=price, cash=cash) == expected_size
    assert info.round_lot_size(253) == 200


def test_commission_info_getsize_keeps_an_affordable_exact_lot_at_a_float_boundary():
    info = AShareCommissionInfo(
        commission_rate=0.0, minimum_commission=0.0, stamp_tax_rate=0.0
    )
    price = 3.427
    cash = price * 300

    assert info.getsize(price=price, cash=cash) == 300


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"limit_pct": 0.0}, "limit_pct"),
        ({"limit_pct": 1.0}, "limit_pct"),
        ({"symbol_limit_pcts": {"not-a-symbol": 0.2}}, "symbol_limit_pcts"),
        ({"symbol_limit_pcts": {"300001.SZ": 1.2}}, "symbol_limit_pcts"),
    ],
)
def test_broker_rejects_invalid_limit_configuration(kwargs, message):
    with pytest.raises(ValueError, match=message):
        AShareBroker(**kwargs)


def test_broker_accepts_zero_prefixed_shenzhen_stock_limit_override():
    broker = AShareBroker(symbol_limit_pcts={"000426.SZ": 0.20})

    assert broker._symbol_limit_pcts == {"000426.SZ": 0.20}


def test_broker_rejects_buy_when_next_bar_is_one_word_limit_up():
    strategy = run_strategy(
        {
            "600000.SH": make_price_frame(
                "600000.SH",
                [
                    ("2026-01-01", 10.0, 10.2, 9.9, 10.0, 1_000.0),
                    ("2026-01-02", 11.0, 11.0, 11.0, 11.0, 1_000.0),
                    ("2026-01-03", 11.1, 11.2, 11.0, 11.1, 1_000.0),
                ],
            )
        },
        ScriptedOrdersStrategy,
        actions=(
            {
                "date": date(2026, 1, 1),
                "symbol": "600000.SH",
                "side": "buy",
                "size": 100,
            },
        ),
    )

    assert strategy.order_events == [
        {
            "symbol": "600000.SH",
            "side": "buy",
            "status": "Rejected",
            "reject_reason": "limit-up open blocked market buy order",
            "executed_date": date(2026, 1, 2),
            "executed_size": 0,
            "executed_price": 0.0,
        }
    ]


@pytest.mark.parametrize("size", [50, 150])
def test_broker_rejects_buy_orders_that_are_not_round_lots(size):
    strategy = run_strategy(
        {
            "600000.SH": make_price_frame(
                "600000.SH",
                [
                    ("2026-01-01", 10.0, 10.2, 9.9, 10.0, 1_000.0),
                    ("2026-01-02", 10.1, 10.2, 10.0, 10.1, 1_000.0),
                    ("2026-01-03", 10.2, 10.3, 10.1, 10.2, 1_000.0),
                ],
            )
        },
        ScriptedOrdersStrategy,
        actions=(
            {
                "date": date(2026, 1, 1),
                "symbol": "600000.SH",
                "side": "buy",
                "size": size,
            },
        ),
    )

    assert strategy.order_events[0]["status"] == "Rejected"
    assert (
        strategy.order_events[0]["reject_reason"]
        == "buy orders must use 100-share round lots"
    )


def test_broker_allows_selling_existing_odd_lot_position():
    strategy = run_strategy(
        {
            "600000.SH": make_price_frame(
                "600000.SH",
                [
                    ("2026-01-01", 10.0, 10.2, 9.9, 10.0, 1_000.0),
                    ("2026-01-02", 10.1, 10.2, 10.0, 10.1, 1_000.0),
                    ("2026-01-03", 10.2, 10.3, 10.1, 10.2, 1_000.0),
                    ("2026-01-04", 10.3, 10.4, 10.2, 10.3, 1_000.0),
                ],
            )
        },
        ScriptedOrdersStrategy,
        actions=(
            {
                "date": date(2026, 1, 1),
                "symbol": "600000.SH",
                "side": "buy",
                "size": 100,
            },
            {
                "date": date(2026, 1, 2),
                "symbol": "600000.SH",
                "side": "sell",
                "size": 50,
            },
        ),
    )

    assert [event["status"] for event in strategy.order_events] == [
        "Completed",
        "Completed",
    ]
    assert strategy.order_events[1]["executed_size"] == -50
    assert strategy.order_events[1]["reject_reason"] is None


def test_broker_rejects_sell_when_next_bar_is_one_word_limit_down():
    strategy = run_strategy(
        {
            "600000.SH": make_price_frame(
                "600000.SH",
                [
                    ("2026-01-01", 10.0, 10.2, 9.9, 10.0, 1_000.0),
                    ("2026-01-02", 10.0, 10.3, 9.8, 10.0, 1_000.0),
                    ("2026-01-03", 9.0, 9.0, 9.0, 9.0, 1_000.0),
                    ("2026-01-04", 9.1, 9.2, 9.0, 9.1, 1_000.0),
                ],
            )
        },
        ScriptedOrdersStrategy,
        actions=(
            {
                "date": date(2026, 1, 1),
                "symbol": "600000.SH",
                "side": "buy",
                "size": 100,
            },
            {
                "date": date(2026, 1, 2),
                "symbol": "600000.SH",
                "side": "sell",
                "size": 100,
            },
        ),
    )

    assert [event["status"] for event in strategy.order_events] == [
        "Completed",
        "Rejected",
    ]
    assert (
        strategy.order_events[1]["reject_reason"]
        == "limit-down open blocked market sell order"
    )
    assert strategy.order_events[1]["executed_date"] == date(2026, 1, 3)


def test_broker_rejects_orders_when_bar_volume_is_zero():
    strategy = run_strategy(
        {
            "600000.SH": make_price_frame(
                "600000.SH",
                [
                    ("2026-01-01", 10.0, 10.2, 9.9, 10.0, 1_000.0),
                    ("2026-01-02", 10.1, 10.1, 10.1, 10.1, 0.0),
                    ("2026-01-03", 10.2, 10.3, 10.1, 10.2, 1_000.0),
                ],
            )
        },
        ScriptedOrdersStrategy,
        actions=(
            {
                "date": date(2026, 1, 1),
                "symbol": "600000.SH",
                "side": "buy",
                "size": 100,
            },
        ),
    )

    assert strategy.order_events[0]["status"] == "Rejected"
    assert (
        strategy.order_events[0]["reject_reason"] == "volume<=0 blocked order execution"
    )
    assert strategy.order_events[0]["executed_date"] == date(2026, 1, 2)


def test_broker_blocks_same_day_sell_after_a_buy_fill_under_t_plus_one():
    strategy = run_strategy(
        {
            "600000.SH": make_price_frame(
                "600000.SH",
                [
                    ("2026-01-01", 10.0, 10.2, 9.9, 10.0, 1_000.0),
                    ("2026-01-02", 10.1, 10.2, 10.0, 10.1, 1_000.0),
                    ("2026-01-03", 10.2, 10.3, 10.1, 10.2, 1_000.0),
                ],
            )
        },
        SameDayRoundTripStrategy,
        cheat_on_open=True,
        actions=None,
    )

    assert [event["status"] for event in strategy.order_events] == [
        "Completed",
        "Rejected",
    ]
    assert strategy.order_events[0]["side"] == "buy"
    assert strategy.order_events[1]["side"] == "sell"
    assert (
        strategy.order_events[1]["reject_reason"]
        == "T+1 blocked same-day sell after buy fill"
    )
    assert strategy.order_events[1]["executed_date"] == date(2026, 1, 2)


def test_broker_uses_per_symbol_limit_pct_override_without_affecting_other_symbols():
    strategy = run_strategy(
        {
            "600000.SH": make_price_frame(
                "600000.SH",
                [
                    ("2026-01-01", 10.0, 10.2, 9.9, 10.0, 1_000.0),
                    ("2026-01-02", 11.0, 11.0, 11.0, 11.0, 1_000.0),
                    ("2026-01-03", 11.1, 11.2, 11.0, 11.1, 1_000.0),
                ],
            ),
            "300001.SZ": make_price_frame(
                "300001.SZ",
                [
                    ("2026-01-01", 10.0, 10.2, 9.9, 10.0, 1_000.0),
                    ("2026-01-02", 11.0, 11.0, 11.0, 11.0, 1_000.0),
                    ("2026-01-03", 11.1, 11.2, 11.0, 11.1, 1_000.0),
                ],
            ),
        },
        ScriptedOrdersStrategy,
        actions=(
            {
                "date": date(2026, 1, 1),
                "symbol": "600000.SH",
                "side": "buy",
                "size": 100,
            },
            {
                "date": date(2026, 1, 1),
                "symbol": "300001.SZ",
                "side": "buy",
                "size": 100,
            },
        ),
        broker=AShareBroker(symbol_limit_pcts={"300001.SZ": 0.20}),
    )

    status_by_symbol = {event["symbol"]: event for event in strategy.order_events}
    assert status_by_symbol["600000.SH"]["status"] == "Rejected"
    assert (
        status_by_symbol["600000.SH"]["reject_reason"]
        == "limit-up open blocked market buy order"
    )
    assert status_by_symbol["300001.SZ"]["status"] == "Completed"
    assert status_by_symbol["300001.SZ"]["reject_reason"] is None
    assert status_by_symbol["300001.SZ"]["executed_date"] == date(2026, 1, 2)


def test_broker_rejects_buy_when_a_live_position_already_exists():
    strategy = run_strategy(
        {
            "600000.SH": make_price_frame(
                "600000.SH",
                [
                    ("2026-01-01", 10.0, 10.2, 9.9, 10.0, 1_000.0),
                    ("2026-01-02", 10.1, 10.2, 10.0, 10.1, 1_000.0),
                    ("2026-01-03", 10.2, 10.3, 10.1, 10.2, 1_000.0),
                    ("2026-01-04", 10.3, 10.4, 10.2, 10.3, 1_000.0),
                ],
            )
        },
        ScriptedOrdersStrategy,
        actions=(
            {
                "date": date(2026, 1, 1),
                "symbol": "600000.SH",
                "side": "buy",
                "size": 100,
            },
            {
                "date": date(2026, 1, 2),
                "symbol": "600000.SH",
                "side": "buy",
                "size": 100,
            },
        ),
    )

    assert [event["status"] for event in strategy.order_events] == [
        "Completed",
        "Rejected",
    ]
    assert (
        strategy.order_events[1]["reject_reason"]
        == "pyramiding is not allowed when a live position already exists"
    )


def test_broker_rejects_the_second_buy_at_the_same_execution_time():
    strategy = run_strategy(
        {
            "600000.SH": make_price_frame(
                "600000.SH",
                [
                    ("2026-01-01", 10.0, 10.2, 9.9, 10.0, 1_000.0),
                    ("2026-01-02", 10.1, 10.2, 10.0, 10.1, 1_000.0),
                    ("2026-01-03", 10.2, 10.3, 10.1, 10.2, 1_000.0),
                ],
            )
        },
        SameDayDoubleBuyStrategy,
        cheat_on_open=True,
        actions=None,
    )

    assert [event["status"] for event in strategy.order_events] == [
        "Completed",
        "Rejected",
    ]
    assert (
        strategy.order_events[1]["reject_reason"]
        == "pyramiding is not allowed once a buy has filled at this execution time"
    )
    assert strategy.order_events[1]["executed_date"] == date(2026, 1, 2)


def test_broker_rejects_naked_short_sell_orders():
    strategy = run_strategy(
        {
            "600000.SH": make_price_frame(
                "600000.SH",
                [
                    ("2026-01-01", 10.0, 10.2, 9.9, 10.0, 1_000.0),
                    ("2026-01-02", 10.1, 10.2, 10.0, 10.1, 1_000.0),
                    ("2026-01-03", 10.2, 10.3, 10.1, 10.2, 1_000.0),
                ],
            )
        },
        ScriptedOrdersStrategy,
        actions=(
            {
                "date": date(2026, 1, 1),
                "symbol": "600000.SH",
                "side": "sell",
                "size": 100,
            },
        ),
    )

    assert strategy.order_events[0]["status"] == "Rejected"
    assert (
        strategy.order_events[0]["reject_reason"]
        == "naked short selling is not allowed"
    )
    assert strategy.order_events[0]["executed_date"] == date(2026, 1, 2)
