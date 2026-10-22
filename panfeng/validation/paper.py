from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
import math
from typing import Mapping, Sequence
from panfeng.contracts import Side


@dataclass(frozen=True)
class PaperOrder:
    signal_at: datetime
    symbol: str
    side: str
    quantity: int
    hypothetical_fill: float | None
    status: str
    reason: str | None = None
    t1_locked_quantity: int = 0
    next_day_path: str | None = None
    live_order_calls: int = 0


@dataclass(frozen=True)
class PaperReport:
    report_id: str
    input_manifest_hash: str
    orders: tuple[PaperOrder, ...]
    status_counts: dict[str, int]
    missed: int
    false_positive: int
    ambiguous: int
    data_blocked: int
    research_only: bool = True


def record_paper_order(
    *,
    signal_at: datetime,
    symbol: str,
    side: str,
    quantity: int,
    fill: float | None,
    t1_locked_quantity: int = 0,
    next_day_path: str | None = None,
    live_order_calls: int = 0,
    data_status: str = "available",
) -> PaperOrder:
    if not isinstance(signal_at, datetime):
        raise ValueError("signal_at must be a datetime")
    if signal_at.tzinfo is None or signal_at.utcoffset() is None:
        raise ValueError("signal_at must be timezone-aware")
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol must be a non-empty string")
    if side not in frozenset(Side):
        raise ValueError("side must be buy or sell")
    if (
        not isinstance(quantity, int)
        or isinstance(quantity, bool)
        or quantity < 100
        or quantity % 100 != 0
    ):
        raise ValueError("quantity must be a positive 100-share lot")
    if live_order_calls != 0:
        raise ValueError("paper tracking must not call live orders")
    if (
        isinstance(t1_locked_quantity, bool)
        or not isinstance(t1_locked_quantity, int)
        or t1_locked_quantity < 0
        or t1_locked_quantity > quantity
        or t1_locked_quantity % 100 != 0
    ):
        raise ValueError("t1_locked_quantity must be non-negative")
    if fill is not None:
        if isinstance(fill, bool) or not isinstance(fill, (int, float)):
            raise ValueError("fill must be a finite number")
        if not math.isfinite(float(fill)) or float(fill) <= 0:
            raise ValueError("fill must be finite and positive")

    status = "pending" if fill is None else "filled"
    reason = None
    normalized_path = (
        next_day_path.strip().lower()
        if isinstance(next_day_path, str) and next_day_path.strip()
        else None
    )
    if not isinstance(data_status, str) or not data_status.strip():
        raise ValueError("data_status must be a non-empty string")
    normalized_data_status = data_status.strip().lower()
    if normalized_data_status not in {"available", "blocked", "data_blocked"}:
        raise ValueError("data_status must be available or blocked")
    if normalized_path == "ambiguous":
        status = "ambiguous"
        reason = "ambiguous_next_day_path"
    elif normalized_path == "missed":
        status = "missed"
        reason = "missed_next_day_path"
    elif normalized_path == "false_positive":
        status = "false_positive"
        reason = "false_positive_next_day_path"
    elif normalized_path == "blocked" or normalized_data_status in {
        "blocked",
        "data_blocked",
    }:
        status = "data_blocked"
        reason = "data_blocked"
    elif fill is None:
        status = "pending"

    locked = (
        quantity if side == "buy" and t1_locked_quantity == 0 else t1_locked_quantity
    )
    if side == "sell":
        locked = 0
    return PaperOrder(
        signal_at=signal_at,
        symbol=symbol.strip(),
        side=side,
        quantity=quantity,
        hypothetical_fill=fill,
        status=status,
        reason=reason,
        t1_locked_quantity=locked,
        next_day_path=normalized_path,
        live_order_calls=0,
    )


def build_paper_report(
    *,
    report_id: str,
    input_manifest_hash: str,
    orders: Sequence[PaperOrder],
) -> PaperReport:
    if not isinstance(report_id, str) or not report_id.strip():
        raise ValueError("report_id must be a non-empty string")
    if not isinstance(input_manifest_hash, str) or not input_manifest_hash.strip():
        raise ValueError("input_manifest_hash must be a non-empty string")
    frozen_orders = tuple(orders)
    counts = Counter(order.status for order in frozen_orders)
    return PaperReport(
        report_id=report_id.strip(),
        input_manifest_hash=input_manifest_hash.strip(),
        orders=frozen_orders,
        status_counts=dict(sorted(counts.items())),
        missed=counts.get("missed", 0),
        false_positive=counts.get("false_positive", 0),
        ambiguous=counts.get("ambiguous", 0),
        data_blocked=counts.get("data_blocked", 0),
    )


def build_paper_report_from_manifest(
    manifest: Mapping[str, object],
) -> dict[str, object]:
    report_id = str(manifest.get("report_id", "")).strip()
    input_manifest_hash = str(manifest.get("input_manifest_hash", "")).strip()
    orders = [
        record_paper_order(
            signal_at=_coerce_datetime(item.get("signal_at")),
            symbol=_text(item.get("symbol", "")),
            side=_text(item.get("side", "")),
            quantity=_coerce_int(item.get("quantity", 0)),
            fill=_coerce_optional_float(item.get("fill")),
            t1_locked_quantity=_coerce_int(item.get("t1_locked_quantity", 0)),
            next_day_path=_optional_text(item.get("next_day_path")),
            live_order_calls=_coerce_int(item.get("live_order_calls", 0)),
            data_status=_text(item.get("data_status", "available")),
        )
        for item in _sequence(manifest.get("orders", ()))
    ]
    report = build_paper_report(
        report_id=report_id,
        input_manifest_hash=input_manifest_hash,
        orders=orders,
    )
    return {
        "report_id": report.report_id,
        "input_manifest_hash": report.input_manifest_hash,
        "research_only": report.research_only,
        "orders": [_order_to_dict(order) for order in report.orders],
        "status_counts": dict(report.status_counts),
        "missed": report.missed,
        "false_positive": report.false_positive,
        "ambiguous": report.ambiguous,
        "data_blocked": report.data_blocked,
    }


def _coerce_datetime(value: object) -> datetime:
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        raise ValueError("signal_at must be a datetime")
    parsed = datetime.fromisoformat(value)
    if parsed.isoformat() != value and not value.endswith("+00:00"):
        raise ValueError("signal_at must be a datetime")
    return parsed


def _coerce_optional_float(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("fill must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("fill must be finite")
    return number


def _coerce_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("quantity fields must be integers")
    return value


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("text fields must be non-empty")
    return value.strip()


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("optional text fields must be strings")
    text = value.strip()
    return text or None


def _order_to_dict(order: PaperOrder) -> dict[str, object]:
    return {
        "signal_at": order.signal_at.isoformat(),
        "symbol": order.symbol,
        "side": order.side,
        "quantity": order.quantity,
        "hypothetical_fill": order.hypothetical_fill,
        "status": order.status,
        "reason": order.reason,
        "t1_locked_quantity": order.t1_locked_quantity,
        "next_day_path": order.next_day_path,
        "live_order_calls": order.live_order_calls,
    }


def _sequence(value: object) -> Sequence[Mapping[str, object]]:
    if value is None:
        return ()
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise ValueError("orders must be a sequence")
    result: list[Mapping[str, object]] = []
    for item in value:
        if not isinstance(item, Mapping):
            raise ValueError("orders must contain mappings")
        result.append(item)
    return tuple(result)
