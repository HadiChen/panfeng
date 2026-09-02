"""A-share-specific broker and commission models for Backtrader."""

from __future__ import annotations

from datetime import date
import math
from typing import Any, cast

import backtrader as bt

from panfeng.symbols import normalize_thscode


DEFAULT_COMMISSION_RATE = 0.0003
DEFAULT_MINIMUM_COMMISSION = 5.0
DEFAULT_STAMP_TAX_RATE = 0.001
DEFAULT_LIMIT_PCT = 0.10
ROUND_LOT_SIZE = 100
_EPSILON = 1e-12
_LOT_EPSILON = 1e-12


class AShareCommissionInfo(bt.CommInfoBase):
    """Apply A-share cash-equity commissions, stamp tax, and lot sizing."""

    params = (
        ("commission", DEFAULT_COMMISSION_RATE),
        ("commission_rate", DEFAULT_COMMISSION_RATE),
        ("minimum_commission", DEFAULT_MINIMUM_COMMISSION),
        ("stamp_tax_rate", DEFAULT_STAMP_TAX_RATE),
        ("stocklike", True),
        ("commtype", bt.CommInfoBase.COMM_PERC),
        ("percabs", True),
    )

    def __init__(self):
        self._validate_nonnegative("commission_rate", self.p.commission_rate)
        self._validate_nonnegative("minimum_commission", self.p.minimum_commission)
        self._validate_nonnegative("stamp_tax_rate", self.p.stamp_tax_rate)
        self.p.commission = self.p.commission_rate
        super().__init__()

    def round_lot_size(self, size: float) -> int:
        """Round share quantity down to a 100-share A-share lot."""

        if not _is_finite_positive(size):
            return 0
        lot_units = size / ROUND_LOT_SIZE
        next_lot = math.ceil(lot_units)
        if next_lot > 0 and next_lot - lot_units <= _LOT_EPSILON:
            return next_lot * ROUND_LOT_SIZE
        return math.floor(lot_units) * ROUND_LOT_SIZE

    def getsize(self, price: float, cash: float) -> int:
        """Return the maximum buy size that still fits available cash."""

        if not _is_finite_positive(price) or not _is_finite_positive(cash):
            return 0

        size = self.round_lot_size(cash / price)
        while size > 0:
            total_cost = self.getoperationcost(size, price) + self.getcommission(
                size, price
            )
            if total_cost <= cash + _EPSILON:
                return size
            size -= ROUND_LOT_SIZE
        return 0

    def _getcommission(self, size: float, price: float, pseudoexec: bool) -> float:
        del pseudoexec
        if not size or not _is_finite_positive(price):
            return 0.0

        trade_value = abs(size) * price
        commission = max(
            trade_value * self.p.commission_rate, self.p.minimum_commission
        )
        if size < 0:
            commission += trade_value * self.p.stamp_tax_rate
        return commission

    @staticmethod
    def _validate_nonnegative(name: str, value: float) -> None:
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"{name} must be a finite nonnegative number")


class AShareBroker(bt.brokers.BackBroker):
    """Backtrader broker that enforces conservative A-share trading rules."""

    params = (
        ("limit_pct", DEFAULT_LIMIT_PCT),
        ("symbol_limit_pcts", None),
        ("commission_rate", DEFAULT_COMMISSION_RATE),
        ("minimum_commission", DEFAULT_MINIMUM_COMMISSION),
        ("stamp_tax_rate", DEFAULT_STAMP_TAX_RATE),
    )

    def __init__(self):
        super().__init__()
        self._validate_limit_pct("limit_pct", self.p.limit_pct)
        self._symbol_limit_pcts = self._normalize_symbol_limit_pcts(
            self.p.symbol_limit_pcts
        )
        self._last_buy_dates: dict[str, date] = {}
        self._bar_start_position_sizes: dict[str, int] = {}
        commission_info_cls = cast(Any, AShareCommissionInfo)
        self.addcommissioninfo(
            commission_info_cls(
                commission_rate=self.p.commission_rate,
                minimum_commission=self.p.minimum_commission,
                stamp_tax_rate=self.p.stamp_tax_rate,
            )
        )

    def next(self):
        self._bar_start_position_sizes = {
            self._data_symbol(data): position.size
            for data, position in self.positions.items()
            if position.size
        }
        super().next()

    def submit(self, order, check=True):
        if abs(order.created.size) <= 0:
            return self._reject_order(order, "order size must be positive")
        if order.isbuy():
            if abs(order.created.size) % ROUND_LOT_SIZE != 0:
                return self._reject_order(
                    order, "buy orders must use 100-share round lots"
                )
            if self.getposition(order.data).size > 0:
                return self._reject_order(
                    order,
                    "pyramiding is not allowed when a live position already exists",
                )
        return super().submit(order, check=check)

    def _try_exec(self, order):
        reject_reason = self._get_reject_reason(order)
        if reject_reason is not None:
            self._reject_order(order, reject_reason)
            return
        super()._try_exec(order)

    def _execute(
        self, order, ago=None, price=None, cash=None, position=None, dtcoc=None
    ):
        result = super()._execute(
            order, ago=ago, price=price, cash=cash, position=position, dtcoc=dtcoc
        )
        if ago is not None and order.status == order.Completed and order.isbuy():
            self._last_buy_dates[self._order_symbol(order)] = _bar_date(order.data)
        return result

    def _get_reject_reason(self, order) -> str | None:
        if _bar_volume(order.data) <= 0:
            return "volume<=0 blocked order execution"

        if order.isbuy():
            existing_size = self.getposition(order.data).size
            if existing_size > 0:
                if self._started_bar_with_position(order.data):
                    return (
                        "pyramiding is not allowed when a live position already exists"
                    )
                return "pyramiding is not allowed once a buy has filled at this execution time"
            if self._is_one_word_limit_bar(order.data, is_buy=True):
                return "limit-up open blocked market buy order"
            return None

        if self._would_open_short(order):
            return "naked short selling is not allowed"
        if self._is_same_day_sell(order):
            return "T+1 blocked same-day sell after buy fill"
        if self._is_one_word_limit_bar(order.data, is_buy=False):
            return "limit-down open blocked market sell order"
        return None

    def _would_open_short(self, order) -> bool:
        position = self.getposition(order.data)
        return position.size < abs(order.created.size)

    def _is_same_day_sell(self, order) -> bool:
        symbol = self._order_symbol(order)
        last_buy_date = self._last_buy_dates.get(symbol)
        return last_buy_date is not None and _bar_date(order.data) <= last_buy_date

    def _is_one_word_limit_bar(self, data, *, is_buy: bool) -> bool:
        open_price = float(data.open[0])
        high_price = float(data.high[0])
        low_price = float(data.low[0])
        close_price = float(data.close[0])
        if not (
            math.isclose(open_price, high_price, rel_tol=0.0, abs_tol=_EPSILON)
            and math.isclose(open_price, low_price, rel_tol=0.0, abs_tol=_EPSILON)
            and math.isclose(open_price, close_price, rel_tol=0.0, abs_tol=_EPSILON)
        ):
            return False
        if len(data) < 2:
            return False

        previous_close = float(data.close[-1])
        if not _is_finite_positive(previous_close):
            return False

        limit_pct = self._limit_pct_for_data(data)
        move_pct = open_price / previous_close - 1.0
        threshold = limit_pct - _EPSILON
        if is_buy:
            return move_pct >= threshold
        return move_pct <= -threshold

    def _limit_pct_for_data(self, data) -> float:
        symbol = self._data_symbol(data)
        limit_pct = self._symbol_limit_pcts.get(symbol)
        if limit_pct is None:
            limit_pct = float(self.p.limit_pct)
        self._validate_limit_pct(f"limit_pct[{symbol}]", limit_pct)
        return limit_pct

    def _reject_order(self, order, reason: str):
        order.addinfo(reject_reason=reason)
        order.reject(self)
        self.notify(order)
        return order

    def _data_symbol(self, data) -> str:
        raw_symbol = getattr(data, "panfeng_symbol", getattr(data, "_name", ""))
        return _normalize_stock_symbol(raw_symbol)

    def _started_bar_with_position(self, data) -> bool:
        return self._bar_start_position_sizes.get(self._data_symbol(data), 0) > 0

    def _order_symbol(self, order) -> str:
        return self._data_symbol(order.data)

    @classmethod
    def _normalize_symbol_limit_pcts(
        cls, overrides: dict[str, float] | None
    ) -> dict[str, float]:
        if overrides is None:
            return {}
        normalized: dict[str, float] = {}
        for raw_symbol, limit_pct in overrides.items():
            try:
                symbol = _normalize_stock_symbol(raw_symbol)
            except ValueError as exc:
                raise ValueError(
                    f"symbol_limit_pcts contains an invalid symbol: {raw_symbol}"
                ) from exc
            cls._validate_limit_pct(f"symbol_limit_pcts[{symbol}]", limit_pct)
            normalized[symbol] = limit_pct
        return normalized

    @staticmethod
    def _validate_limit_pct(name: str, value: float) -> None:
        if not math.isfinite(value) or value <= 0 or value >= 1:
            raise ValueError(f"{name} must be a finite percentage between 0 and 1")


def _normalize_stock_symbol(raw_symbol: str) -> str:
    inferred = normalize_thscode(raw_symbol)
    if inferred.asset_type != "stock" and not (
        inferred.asset_type == "index"
        and inferred.market == "SZ"
        and inferred.ticker.startswith("000")
    ):
        raise ValueError(
            f"symbol_limit_pcts only supports stock symbols, got {inferred.thscode} ({inferred.asset_type})"
        )
    symbol = normalize_thscode(raw_symbol, asset_type="stock")
    if symbol.asset_type != "stock":
        raise ValueError(
            f"symbol_limit_pcts only supports stock symbols, got {symbol.thscode} ({symbol.asset_type})"
        )
    return symbol.thscode


def _bar_date(data) -> date:
    return bt.num2date(data.datetime[0]).date()


def _bar_volume(data) -> float:
    volume = float(data.volume[0])
    if not math.isfinite(volume):
        return 0.0
    return volume


def _is_finite_positive(value: float) -> bool:
    return math.isfinite(value) and value > 0


__all__ = [
    "AShareBroker",
    "AShareCommissionInfo",
    "DEFAULT_COMMISSION_RATE",
    "DEFAULT_LIMIT_PCT",
    "DEFAULT_MINIMUM_COMMISSION",
    "DEFAULT_STAMP_TAX_RATE",
    "ROUND_LOT_SIZE",
]
