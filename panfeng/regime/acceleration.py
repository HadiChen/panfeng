"""Independent acceleration-risk detection.

Acceleration risk is deliberately *not* a structure stage and never vetoes an
action: it only reduces the cost-effectiveness of adding a new position and
the size of that position (TODO P0-5).  A name can be in ``trend_extension``
and still carry acceleration risk - the stage says where price is, this says
how expensive it is to chase.

Grades:
- ``confirmed``  - extended well beyond MA5 with independent overheating
  evidence (RSI extremes or a close outside the upper Bollinger band).
- ``suspected``  - extended beyond the MA5 deadband or RSI extreme alone;
  one family of evidence, not enough to confirm.
- ``none``       - measurable inputs, none of the thresholds crossed.
- ``unknown``    - the distance input is missing; without it nothing can be
  said, and missing evidence must not silently read as "no risk".

Consecutive-acceleration, tail-end chasing and top-divergence signals need
series-level or intraday evidence that the daily snapshot does not carry;
they are not yet evaluated here and their absence is documented rather than
faked through the existing thresholds.
"""

from __future__ import annotations

import math
from numbers import Real

UNKNOWN = "unknown"

#: Distance from MA5 (percent) at which chasing stops being cheap.
SUSPECTED_DISTANCE_MA5_PCT = 8.0
#: Distance (percent) that on its own confirms overheating.
CONFIRMED_DISTANCE_MA5_PCT = 10.0
#: RSI14 level treated as an overheating family on its own.
RSI_OVERHEAT = 80.0


def assess_acceleration_risk(
    *,
    distance_ma5_pct: object,
    rsi14: object = None,
    bollinger_percent_b: object = None,
) -> str:
    """Grade acceleration risk from daily snapshot evidence only."""

    distance = _finite(distance_ma5_pct)
    if distance is None:
        return UNKNOWN
    rsi = _finite(rsi14)
    percent_b = _finite(bollinger_percent_b)
    overheated = (rsi is not None and rsi >= RSI_OVERHEAT) or (
        percent_b is not None and percent_b >= 1.0
    )
    if distance >= CONFIRMED_DISTANCE_MA5_PCT or (
        distance >= SUSPECTED_DISTANCE_MA5_PCT and overheated
    ):
        return "confirmed"
    if distance >= SUSPECTED_DISTANCE_MA5_PCT or (
        rsi is not None and rsi >= RSI_OVERHEAT
    ):
        return "suspected"
    return "none"


def _finite(value: object) -> float | None:
    if (
        value is None
        or value == UNKNOWN
        or isinstance(value, bool)
        or not isinstance(value, Real)
    ):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number
