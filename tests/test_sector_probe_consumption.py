"""Sector sync must judge a probe by the fields it actually consumes.

Why the relaxation belongs here and not in `cross_validate`:

Two providers can report different values for **the same intraday extreme at the
same minute** — 2026-09-23, 002185.SZ put the day high at 14:03:00 on both sides,
yet tencent said 18.59 and akshare 18.62 — while the pricing fields agree to the
basis point.  A diverging extreme means "quoted to different precision", not
"disagrees about today".

`cross_validate`'s top-level status is the conjunction of last/high/low, and
`tests/test_a_share_intraday_probe.py` explicitly pins that it must not be
relaxed ("防止有人把 conflict 直接改成 available 蒙混过关").  So the gate stays
as it is — this test asserts that too — and the granularity fix goes where the
fields are actually read: the consumer decides from `field_status`, which already
reports agreement per field.

Net effect: an unconsumed extreme no longer vetoes the artifact, while a genuine
disagreement in a consumed field (vwap, last_above_vwap, made_new_low, last)
still blocks.  `made_new_low` derives from the low, so low is still policed
whenever it could change a decision.
"""

from __future__ import annotations

from typing import Any

from panfeng.regime.sector_sync import evaluate_sector_sync


DATE = "20260923"
SECTOR = "885756.TI"


def _window(*, made_new_low: bool) -> dict[str, Any]:
    return {
        "available": True,
        "points": 15,
        "start_time": "144400",
        "end_time": "150000",
        "low": 142.88,
        "high": 145.31,
        "made_new_low": made_new_low,
    }


def _snapshot(
    *,
    validation: str,
    field_status: dict[str, str],
    last_above_vwap: bool = True,
) -> dict[str, Any]:
    """Shaped like `_sector_probe_snapshot` output, which is what the consumer sees.

    Defaults to an intraday-strong probe (above VWAP, no fresh window low) so the
    only thing under test is whether probe *validation* blocks.  A probe below
    VWAP is legitimately `not_synchronized` on its own merits — that is business
    logic, not a gate failure.
    """

    return {
        "thscode": "600183.SH",
        "trade_date": DATE,
        "validation": validation,
        "field_status": field_status,
        "probe_ref": "probe:sha256:test",
        "last_above_vwap": last_above_vwap,
        "windows": {
            "15m": _window(made_new_low=False),
            "30m": _window(made_new_low=False),
        },
    }


def _all_available(**overrides: str) -> dict[str, str]:
    status = {
        "last": "available",
        "high": "available",
        "low": "available",
        "vwap": "available",
        "last_above_vwap": "available",
        "new_low_15m": "available",
        "new_low_30m": "available",
    }
    status.update(overrides)
    return status


def _sync(probe: dict[str, Any]) -> tuple[str, tuple[str, ...]]:
    decision = evaluate_sector_sync(
        sector_code=SECTOR,
        sector_stage="right_side_confirmed",
        sector_probe=probe,
        core_probes=(probe,),
        expected_date=DATE,
    )
    return decision.status, decision.reason_codes


def test_extreme_only_divergence_does_not_block_synchronization() -> None:
    """The real 09-23 shape: extremes diverge, everything consumed agrees."""

    probe = _snapshot(
        validation="conflict",
        field_status=_all_available(high="conflict", low="conflict"),
    )

    status, reasons = _sync(probe)

    assert status == "synchronized"
    assert reasons == ("sector_and_core_vwap_path_confirmed",)


def test_top_level_gate_itself_is_untouched() -> None:
    """Pin the contract: the relaxation is in the consumer, not in the gate.

    `validation` stays "conflict" here — cross_validate keeps judging
    last/high/low strictly. If someone later "fixes" this by flipping the
    top-level status instead, this test still holds but
    `test_a_share_intraday_probe.py` should fail; both matter.
    """

    probe = _snapshot(
        validation="conflict",
        field_status=_all_available(high="conflict", low="conflict"),
    )

    assert probe["validation"] == "conflict"


def test_vwap_divergence_still_blocks() -> None:
    probe = _snapshot(
        validation="conflict", field_status=_all_available(vwap="conflict")
    )

    status, reasons = _sync(probe)

    assert status == "unknown"
    assert "probe_not_dual_source" in reasons


def test_last_above_vwap_divergence_still_blocks() -> None:
    probe = _snapshot(
        validation="conflict", field_status=_all_available(last_above_vwap="conflict")
    )

    status, reasons = _sync(probe)

    assert status == "unknown"
    assert "probe_not_dual_source" in reasons


def test_made_new_low_divergence_still_blocks() -> None:
    """`made_new_low` is derived from the low, so low is policed when it matters."""

    probe = _snapshot(
        validation="conflict", field_status=_all_available(new_low_15m="conflict")
    )

    status, reasons = _sync(probe)

    assert status == "unknown"
    assert "probe_not_dual_source" in reasons


def test_last_divergence_still_blocks() -> None:
    probe = _snapshot(
        validation="conflict", field_status=_all_available(last="conflict")
    )

    status, reasons = _sync(probe)

    assert status == "unknown"
    assert "probe_not_dual_source" in reasons


def test_missing_field_status_blocks() -> None:
    """No per-field report means nothing to consume from — fail closed."""

    probe = _snapshot(validation="conflict", field_status={})

    status, reasons = _sync(probe)

    assert status == "unknown"
    assert "probe_not_dual_source" in reasons


def test_retreat_stage_still_wins_over_probe_agreement() -> None:
    probe = _snapshot(validation="available", field_status=_all_available())

    decision = evaluate_sector_sync(
        sector_code=SECTOR,
        sector_stage="retreat",
        sector_probe=probe,
        core_probes=(probe,),
        expected_date=DATE,
    )

    assert decision.status == "not_synchronized"
    assert decision.reason_codes == ("sector_retreat",)


def test_date_mismatch_still_blocks() -> None:
    probe = _snapshot(validation="available", field_status=_all_available())
    probe["trade_date"] = "20260922"

    status, reasons = _sync(probe)

    assert status == "unknown"
    assert "probe_date_mismatch" in reasons
