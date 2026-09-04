from datetime import datetime, timezone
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
