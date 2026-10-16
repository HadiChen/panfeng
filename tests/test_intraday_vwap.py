"""P2-4 / TODO 552: intraday VWAP bound to real minute bars.

The producer must bind its readings to real minute data, the window, the trade
date and the source status, and output the day VWAP, the window VWAP, whether
price left the session low, and whether the tail repaired.

This suite pins the semantics on deterministic bars and replays one real frozen
session (002185.SZ, 2026-10-16, akshare) field for field offline.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from panfeng.indicators.intraday_vwap import (
    INTRADAY_VWAP_ALGORITHM_VERSION,
    intraday_vwap,
)
from panfeng.indicators.protocol import IndicatorResult

EVIDENCE_DIR = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "v2"
    / "implementation-plan"
    / "end-to-end"
    / "evidence"
    / "p2-4-intraday-vwap"
)

DAY = "2026-10-16"


def _frame(rows: list[dict]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(
            {
                column: pd.Series(dtype="object")
                for column in (
                    "timestamp",
                    "high",
                    "low",
                    "close",
                    "volume",
                    "turnover",
                    "source",
                )
            }
        )
    return pd.DataFrame(rows)


def _run(
    frame: pd.DataFrame,
    *,
    window: int = 30,
    data_date: str = DAY,
    with_turnover: bool = True,
    with_source: bool = True,
) -> IndicatorResult:
    return intraday_vwap(
        timestamp=frame["timestamp"],
        high=frame["high"],
        low=frame["low"],
        close=frame["close"],
        volume=frame["volume"],
        turnover=frame["turnover"] if with_turnover else None,
        source=frame["source"] if with_source else None,
        window=window,
        data_date=data_date,
        adjustment_mode="forward",
    )


def _bars(n: int, *, start: int = 0) -> list[dict]:
    """Flat 10.0 close, 100 volume, 1000 turnover -> VWAP 10.0 per bar."""

    return [
        {
            "timestamp": f"{DAY}T09:{30 + i // 60:02d}:{i % 60:02d}:00",
            "high": 10.0 + start,
            "low": 9.0 + start,
            "close": 10.0 + start,
            "volume": 100,
            "turnover": 1000.0 * (10.0 + start) / 10.0,
            "source": "akshare",
        }
        for i in range(n)
    ]


# --------------------------------------------------------------------------
# semantics
# --------------------------------------------------------------------------


def test_day_and_window_vwap_use_traded_value():
    bars = _bars(40)
    # Last 10 bars trade at 12.0 with 200 volume -> tail VWAP is 12.0.
    for index, bar in enumerate(bars):
        if index >= 30:
            bar.update({"high": 12.0, "low": 12.0, "close": 12.0})
            bar["volume"] = 200
            bar["turnover"] = 2400.0
    result = _run(_frame(bars), window=10)
    assert result.status.value == "ok" if hasattr(result.status, "value") else True
    assert result.values["vwap_basis"] == "turnover"
    # Day VWAP: 30*1000 + 10*2400 over 30*100 + 10*200.
    assert result.values["day_vwap"] == pytest.approx((30_000 + 24_000) / 5_000)
    # Window VWAP over the last 10 bars: 2400/200.
    assert result.values["window_vwap"] == pytest.approx(12.0)
    assert result.values["window_bars"] == 10


def test_typical_price_fallback_is_reported_as_the_basis():
    bars = _bars(5)
    result = _run(_frame(bars), with_turnover=False)
    assert result.values["vwap_basis"] == "typical_price"
    assert result.values["day_vwap"] == pytest.approx((10.0 + 9.0 + 10.0) / 3)


def test_left_low_is_false_when_price_sits_on_the_session_low():
    bars = _bars(5)
    bars[-1].update({"low": 9.0, "close": 9.0})
    result = _run(_frame(bars))
    assert result.values["session_low"] == 9.0
    assert result.values["left_low"] is False


def test_left_low_is_true_when_price_has_left_the_session_low():
    bars = _bars(5)
    result = _run(_frame(bars))
    assert result.values["left_low"] is True


def test_tail_repaired_when_the_tail_recovers_onto_the_day_vwap():
    bars = _bars(40)
    # Early session flat at 10.0; the tail dips to 9.0 and then recovers to 12.0,
    # so the tail opens below the day VWAP and closes above it.
    for index, bar in enumerate(bars):
        if index == 30:
            bar.update({"high": 9.0, "low": 9.0, "close": 9.0})
            bar["turnover"] = 900.0
        elif index > 30:
            bar.update({"high": 12.0, "low": 12.0, "close": 12.0})
            bar["turnover"] = 1200.0
    result = _run(_frame(bars), window=10)
    day_vwap = result.values["day_vwap"]
    assert bars[30]["close"] < day_vwap <= bars[-1]["close"]
    assert result.values["tail_repaired"] is True
    assert result.values["last_above_vwap"] is True


def test_tail_that_never_slipped_below_vwap_is_not_a_repair():
    bars = _bars(10)
    result = _run(_frame(bars))
    assert result.values["tail_repaired"] is False
    assert result.values["last_above_vwap"] is True


def test_readings_are_facts_not_verdicts():
    result = _run(_frame(_bars(5)))
    assert "action" not in result.values and "verdict" not in result.values


# --------------------------------------------------------------------------
# fail-closed
# --------------------------------------------------------------------------


def test_empty_slice_is_unknown():
    result = _run(_frame([]))
    assert str(result.status) == "unknown"
    assert "empty" in (result.error or "")


def test_mixing_two_sources_is_fail_closed():
    bars = _bars(5)
    for bar in bars[:2]:
        bar["source"] = "tencent"
    result = _run(_frame(bars))
    assert str(result.status) == "unknown"
    assert "diverged" in (result.error or "")
    assert "tencent" in (result.error or "") and "akshare" in (result.error or "")


def test_bars_from_another_session_are_rejected():
    bars = _bars(5)
    bars[0]["timestamp"] = "2026-10-15T09:30:00"
    result = _run(_frame(bars))
    assert str(result.status) == "unknown"
    assert "outside" in (result.error or "")


def test_zero_volume_is_unknown_not_a_division_artefact():
    bars = _bars(5)
    for bar in bars:
        bar["volume"] = 0
    result = _run(_frame(bars))
    assert str(result.status) == "unknown"


def test_single_bar_cannot_support_a_window_reading():
    result = _run(_frame(_bars(1)))
    assert str(result.status) == "unknown"
    assert "warm-up" in (result.error or "")


def test_invalid_parameters_raise():
    with pytest.raises(ValueError):
        _run(_frame(_bars(5)), window=0)
    with pytest.raises(ValueError):
        _run(_frame(_bars(5)), data_date="  ")


# --------------------------------------------------------------------------
# real frozen session
# --------------------------------------------------------------------------


def _artifact() -> dict:
    sums = (EVIDENCE_DIR / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    pinned = {line.split()[1]: line.split()[0] for line in sums if line.strip()}
    on_disk = {path.name for path in EVIDENCE_DIR.glob("p2_4_*.json")}
    assert on_disk == set(pinned), f"unpinned or stale: {on_disk ^ set(pinned)}"
    name = next(iter(sorted(pinned)))
    raw = (EVIDENCE_DIR / name).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == pinned[name]
    return json.loads(raw)


ARTIFACT = _artifact()


def test_frozen_session_replays_field_for_field():
    frame = _frame(ARTIFACT["input_slice"])
    fresh = intraday_vwap(
        timestamp=frame["timestamp"],
        high=frame["high"],
        low=frame["low"],
        close=frame["close"],
        volume=frame["volume"],
        turnover=frame["turnover"],
        source=frame["source"],
        window=ARTIFACT["window"],
        data_date=ARTIFACT["trade_date"],
        adjustment_mode=ARTIFACT["adjustment_mode"],
    )
    frozen = dict(ARTIFACT["intraday_vwap"])
    fresh_dict = fresh.to_dict()
    frozen.pop("calculated_at")
    fresh_dict.pop("calculated_at")
    assert frozen == fresh_dict


def test_frozen_session_binds_window_trade_date_and_source_status():
    values = ARTIFACT["intraday_vwap"]["values"]
    assert ARTIFACT["intraday_vwap"]["data_date"] == ARTIFACT["trade_date"]
    assert ARTIFACT["intraday_vwap"]["window"] == ARTIFACT["window"]
    assert values["window_bars"] == ARTIFACT["window"]
    assert values["source_status"] == "single_source"
    assert values["sources"] == [ARTIFACT["source"]]
    # Every reading the TODO asks for is present and typed.
    assert isinstance(values["day_vwap"], float)
    assert isinstance(values["window_vwap"], float)
    assert isinstance(values["left_low"], bool)
    assert isinstance(values["tail_repaired"], bool)


def test_frozen_session_records_the_divergent_guard():
    guard = ARTIFACT["divergent_guard"]
    assert guard["status"] == "unknown"
    assert "diverged" in guard["error"]
    assert len(guard["sources"]) > 1


MINUTE_VWAP_FIELDS = (
    "minute_vwap_day",
    "minute_vwap_window",
    "minute_vwap_basis",
    "minute_vwap_left_low",
    "minute_vwap_tail_repaired",
    "minute_vwap_last_above",
    "minute_vwap_bars",
    "minute_vwap_source",
    "minute_vwap_status",
)


def test_minute_vwap_readings_are_auxiliary_and_never_risk_inputs():
    # The safety invariant of the TODO 552 wiring: these readings come from a
    # single-source minute slice that has not passed the probe's two-source
    # cross-validation, so they may be displayed but must never move a decision.
    from panfeng.automation.v2_pipeline import (
        _AUXILIARY_EVIDENCE_FIELDS,
        _RISK_INPUT_FIELDS,
    )

    for field in MINUTE_VWAP_FIELDS:
        assert field in _AUXILIARY_EVIDENCE_FIELDS, field
        assert field not in _RISK_INPUT_FIELDS, field


def test_frozen_session_algorithm_version_is_current():
    assert (
        ARTIFACT["intraday_vwap_algorithm_version"] == INTRADAY_VWAP_ALGORITHM_VERSION
    )
    assert (
        ARTIFACT["intraday_vwap"]["algorithm_version"]
        == INTRADAY_VWAP_ALGORITHM_VERSION
    )


# --------------------------------------------------------------------------
# production wiring (report-only auxiliary evidence)
# --------------------------------------------------------------------------


def _daily_history(days: int = 80) -> pd.DataFrame:
    dates = pd.date_range(end=pd.Timestamp(DAY), periods=days, freq="D")
    return pd.DataFrame(
        {
            "trade_date": [d.strftime("%Y-%m-%d") for d in dates],
            "open": [10.0 + index * 0.01 for index in range(days)],
            "high": [10.5 + index * 0.01 for index in range(days)],
            "low": [9.5 + index * 0.01 for index in range(days)],
            "close": [10.0 + index * 0.01 for index in range(days)],
            "volume": [1000.0] * days,
        }
    )


def test_extended_fields_carry_the_minute_readings_when_bars_exist():
    from panfeng.automation.signal_input import _extended_indicator_fields

    fields = _extended_indicator_fields(
        _daily_history(),
        code="002185.SZ",
        data_date=DAY,
        adjust="forward",
        source="hithink",
        minute_bars=_frame(_bars(60)),
    )
    # 60 bars, each 100 volume / 1000 turnover -> VWAP 10.0.
    assert fields["minute_vwap_day"] == pytest.approx(10.0)
    assert fields["minute_vwap_window"] == pytest.approx(10.0)
    assert fields["minute_vwap_basis"] == "turnover"
    assert fields["minute_vwap_left_low"] is True
    assert fields["minute_vwap_last_above"] is True
    assert fields["minute_vwap_bars"] == 60
    # Readings present means no "unavailable" stamp: absence is never faked.
    assert "minute_vwap_status" not in fields


def test_missing_low_only_unknowns_left_low_and_never_raises():
    # tencent rows carry no low at all. The VWAP must still be produced and only
    # left_low may go unknown - and it must never raise, because this runs in the
    # production path where an exception would break the daily run.
    frame = _frame(_bars(5))
    frame["low"] = None
    result = _run(frame)
    assert str(result.status) == "ok"
    assert result.values["day_vwap"] == pytest.approx(10.0)
    assert result.values["window_vwap"] == pytest.approx(10.0)
    assert result.values["last_above_vwap"] is True
    assert isinstance(result.values["tail_repaired"], bool)
    assert result.values["left_low"] is None
    assert result.values["session_low"] is None


def test_extended_fields_stamp_unavailable_without_minute_bars():
    from panfeng.automation.signal_input import _extended_indicator_fields

    fields = _extended_indicator_fields(
        _daily_history(),
        code="002185.SZ",
        data_date=DAY,
        adjust="forward",
        source="hithink",
        minute_bars=None,
    )
    assert fields["minute_vwap_status"] == "unavailable"
    for field in MINUTE_VWAP_FIELDS:
        if field != "minute_vwap_status":
            assert field not in fields, field
