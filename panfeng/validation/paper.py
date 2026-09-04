from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class PaperOrder:
    signal_at: datetime
    symbol: str
    side: str
    quantity: int
    hypothetical_fill: float | None
    status: str
    reason: str | None = None


def record_paper_order(
    *,
    signal_at: datetime,
    symbol: str,
    side: str,
    quantity: int,
    fill: float | None,
    next_day_path: str | None = None,
) -> PaperOrder:
    if signal_at.tzinfo is None or quantity <= 0:
        raise ValueError(
            "paper order requires timezone-aware signal and positive quantity"
        )
    status = "pending" if fill is None else "filled"
    reason = "ambiguous_next_day_path" if next_day_path == "ambiguous" else None
    if reason:
        status = "ambiguous"
    return PaperOrder(signal_at, symbol, side, quantity, fill, status, reason)
