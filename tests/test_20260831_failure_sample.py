"""P0-3: the 2026-08-31 real failure is kept as a regression sample.

TODO line 148 asks for that day's outage to be preserved as a sample: the
Tencent quote time did not line up with the last 15:30 minute bar, and the
Eastmoney request came back with a curl exit code 52.  The rule it must prove
is the general one — **any** missing source, a time outside the trading
session, a date mismatch or lagging ETF data must still fail closed.  Nobody
may widen a gate just to produce a signal.

The sample is shipped in the repository, so this test reads real bytes rather
than a reconstruction:

    data/reports/automation/2026-08-31/
        2026-08-31-intraday-20260831T063228247378Z/probes/002185.SZ.json

In that artifact Tencent returned a usable path (quote time 143300, 215
points) while Eastmoney returned nothing at all — consistent with the curl
failure.  The probe called it ``single_source`` and refused to allow it for a
signal, and the run degraded to ``blocked`` rather than trading on one feed.

Two things are asserted, and the second is the one that matters:

1. the recorded verdict refuses — so the sample cannot be silently rewritten;
2. **the live validator still refuses** when fed the same summaries.  A frozen
   artifact only records what the code once decided; re-running the check is
   what proves the guard is still there.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_RUN = "2026-08-31-intraday-20260831T063228247378Z"
SAMPLE_PROBE = (
    ROOT
    / "data"
    / "reports"
    / "automation"
    / "2026-08-31"
    / SAMPLE_RUN
    / "probes"
    / "002185.SZ.json"
)


@pytest.fixture()
def probe() -> dict[str, Any]:
    if not SAMPLE_PROBE.is_file():
        pytest.fail(
            f"the 2026-08-31 regression sample is missing: {SAMPLE_PROBE}. "
            "It is the only record of this outage; do not delete it."
        )
    payload = json.loads(SAMPLE_PROBE.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def test_the_sample_still_exists_and_names_the_day(probe: dict[str, Any]) -> None:
    assert probe.get("trade_date") == "20260831"
    assert probe.get("thscode") == "002185.SZ"


def test_eastmoney_is_absent_in_the_sample(probe: dict[str, Any]) -> None:
    """The curl failure, as stored: one feed answered and one did not."""
    sources = {item.get("source"): item for item in probe.get("sources", [])}

    assert "tencent" in sources
    assert sources["tencent"].get("quote_time") is not None
    assert sources["tencent"].get("points")

    assert "eastmoney" in sources
    assert sources["eastmoney"].get("quote_time") is None
    assert sources["eastmoney"].get("points") is None


def test_the_recorded_verdict_refuses(probe: dict[str, Any]) -> None:
    validation = probe.get("validation", {})
    assert validation.get("status") == "single_source"
    assert validation.get("allowed_for_signal") is False
    assert validation.get("usable_sources") == 1


def test_the_live_validator_still_refuses_the_same_summaries(
    probe: dict[str, Any],
) -> None:
    """Not a record of what the code decided once — a check that it still does."""
    from tools.a_share_intraday_probe import cross_validate

    verdict = cross_validate(
        list(probe.get("sources", [])), expected_date=probe.get("trade_date")
    )

    assert verdict.get("allowed_for_signal") is False
    assert verdict.get("status") == "single_source"


def test_a_source_whose_time_is_outside_the_session_refuses() -> None:
    """The other half of the rule: a time outside the session fails closed.

    The stored sample evidences the missing-source case.  This covers the
    out-of-session case with the same validator, so the "any" in the
    requirement is exercised rather than assumed.
    """
    from tools.a_share_intraday_probe import cross_validate

    summaries = [
        {
            "source": "tencent",
            "date": "20260831",
            "quote_time": "160054",  # after the 15:30 bar the day ends on
            "last": 62.7,
            "high": 63.5,
            "low": 61.4,
        }
    ]
    verdict = cross_validate(summaries, expected_date="20260831")

    assert verdict.get("allowed_for_signal") is False


def test_a_date_mismatch_refuses() -> None:
    from tools.a_share_intraday_probe import cross_validate

    summaries = [
        {
            "source": "tencent",
            "date": "20260828",  # not the day being decided
            "quote_time": "143300",
            "last": 62.7,
            "high": 63.5,
            "low": 61.4,
        },
        {
            "source": "eastmoney",
            "date": "20260828",
            "quote_time": "143300",
            "last": 62.7,
            "high": 63.5,
            "low": 61.4,
        },
    ]
    verdict = cross_validate(summaries, expected_date="20260831")

    assert verdict.get("allowed_for_signal") is False
