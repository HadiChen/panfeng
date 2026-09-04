from datetime import datetime, timezone

import pytest

from panfeng.validation.paper import record_paper_order


def test_paper_order_tracks_signal_fill_and_pending_ambiguous_states():
    at = datetime(2026, 9, 4, 9, 35, tzinfo=timezone.utc)
    assert (
        record_paper_order(
            signal_at=at, symbol="000001.SZ", side="buy", quantity=100, fill=10.0
        ).status
        == "filled"
    )
    assert (
        record_paper_order(
            signal_at=at, symbol="000001.SZ", side="buy", quantity=100, fill=None
        ).status
        == "pending"
    )
    assert (
        record_paper_order(
            signal_at=at,
            symbol="000001.SZ",
            side="buy",
            quantity=100,
            fill=None,
            next_day_path="ambiguous",
        ).status
        == "ambiguous"
    )


def test_paper_order_tracks_t1_lock_next_day_path_and_blocks_live_calls():
    at = datetime(2026, 9, 4, 9, 35, tzinfo=timezone.utc)
    order = record_paper_order(
        signal_at=at,
        symbol="000001.SZ",
        side="buy",
        quantity=100,
        fill=10.0,
        t1_locked_quantity=100,
        next_day_path="hold",
        live_order_calls=0,
    )

    assert order.t1_locked_quantity == 100
    assert order.next_day_path == "hold"
    assert order.live_order_calls == 0


def test_paper_order_rejects_live_order_calls():
    at = datetime(2026, 9, 4, 9, 35, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        record_paper_order(
            signal_at=at,
            symbol="000001.SZ",
            side="buy",
            quantity=100,
            fill=10.0,
            live_order_calls=1,
        )
