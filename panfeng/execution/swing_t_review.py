"""Post-trade review helpers for swing T buyback commitments & probe slippage.

Kept separate from ``panfeng/reports/anomaly.py`` so the pinned 8-rule
``ANOMALY_RULES`` contract remains untouched.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from panfeng.execution.broker import Fill
from panfeng.execution.orders import PaperOrder

#: The four intraday probe slots the scheduler runs the minute probe at
#: (tools/a_share_intraday_probe.py via heartbeat).  A probe-slot price is the
#: minute close at one of these stamps inside ``minute_bars``.
PROBE_SESSION_TIMES: tuple[str, ...] = ("09:35", "10:30", "13:30", "14:30")


def check_buyback_commitments(
    orders: Sequence[PaperOrder],
    fills: Sequence[Fill],
    *,
    trade_date: str,
) -> list[dict[str, Any]]:
    """Flag any filled ``inverse_t`` sell leg lacking a matching buyback fill."""
    sold_by_key: dict[tuple[str, str], int] = {}
    bought_by_key: dict[tuple[str, str], int] = {}
    commitments: dict[tuple[str, str], Mapping[str, Any]] = {}

    order_by_id = {order.order_id: order for order in orders}
    for order in orders:
        if order.buyback_commitment is not None:
            commitments[(order.report_id, order.symbol)] = order.buyback_commitment

    for fill in fills:
        if fill.trade_date != trade_date:
            continue
        key = (fill.report_id, fill.symbol)
        matched_order = order_by_id.get(fill.order_id)
        if fill.intent == "t_sell" and (
            key in commitments
            or (
                matched_order is not None
                and matched_order.buyback_commitment is not None
            )
        ):
            sold_by_key[key] = sold_by_key.get(key, 0) + fill.quantity
        elif fill.intent == "t_buy":
            bought_by_key[key] = bought_by_key.get(key, 0) + fill.quantity

    anomalies: list[dict[str, Any]] = []
    for key, sold_qty in sorted(sold_by_key.items()):
        bought_qty = bought_by_key.get(key, 0)
        if bought_qty < sold_qty:
            report_id, symbol = key
            anomalies.append(
                {
                    "rule_id": "unfulfilled_buyback_commitment",
                    "symbol": symbol,
                    "report_id": report_id,
                    "trade_date": trade_date,
                    "sold_quantity": sold_qty,
                    "bought_back_quantity": bought_qty,
                    "shortfall_quantity": sold_qty - bought_qty,
                    "commitment": dict(commitments.get(key, {})),
                }
            )
    return anomalies


def probe_slippage_disclosure(
    fills: Sequence[Fill],
    close_bars: Mapping[str, Decimal],
) -> list[dict[str, Any]]:
    """Disclose probe fill price deviation against the session close price."""
    disclosures: list[dict[str, Any]] = []
    for fill in fills:
        if not fill.fill_basis.startswith("probe"):
            continue
        close_price = close_bars.get(fill.symbol)
        if close_price is None or close_price <= 0:
            continue
        diff = fill.market_price - close_price
        diff_pct = (diff / close_price) * Decimal("100")
        disclosures.append(
            {
                "fill_id": fill.fill_id,
                "symbol": fill.symbol,
                "side": fill.side,
                "intent": fill.intent,
                "fill_basis": fill.fill_basis,
                "probe_price": format(fill.market_price, "f"),
                "close_price": format(close_price, "f"),
                "diff": format(diff, "f"),
                "diff_pct": f"{diff_pct:.4f}",
            }
        )
    return disclosures


def disclose_probe_drift(
    probe_marks: Mapping[str, Mapping[str, Decimal]],
    close_bars: Mapping[str, Decimal],
    *,
    close_calibers: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Disclose held symbols' probe-slot prices against the session close.

    Observation-mode cost evidence for G3: swing T is off by default, so no
    probe *fills* exist yet.  What the observation period can already measure
    is how far each probe-slot price sits from the close — the drift a
    probe-basis T leg would have had to overcome on top of the fee+slippage
    floor.  Sign convention matches :func:`probe_slippage_disclosure`:
    ``diff = probe - close`` (positive = the slot price sat above the close).

    Caliber note: minute bars are raw prices; callers should supply raw closes
    (``minute_raw_close`` or ``adjust='none'`` ``daily_raw_close``) whenever
    available and avoid historical forward-adjusted closes.  When
    ``close_calibers`` is provided, each emitted row records its
    ``close_caliber`` provenance.  A symbol without a close mark is skipped —
    no drift is invented for it.
    """
    rows: list[dict[str, Any]] = []
    for symbol in sorted(probe_marks):
        close_price = close_bars.get(symbol)
        if close_price is None or close_price <= 0:
            continue
        caliber = close_calibers.get(symbol) if close_calibers is not None else None
        for probe_at in PROBE_SESSION_TIMES:
            probe_price = probe_marks[symbol].get(probe_at)
            if probe_price is None or probe_price <= 0:
                continue
            diff = probe_price - close_price
            diff_pct = (diff / close_price) * Decimal("100")
            row: dict[str, Any] = {
                "symbol": symbol,
                "probe_at": probe_at,
                "probe_price": format(probe_price, "f"),
                "close_price": format(close_price, "f"),
                "diff": format(diff, "f"),
                "diff_pct": f"{diff_pct:.4f}",
            }
            if caliber is not None:
                row["close_caliber"] = caliber
            rows.append(row)
    return rows
