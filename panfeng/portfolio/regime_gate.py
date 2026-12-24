"""Broad-market regime -> portfolio-level position cap (batch 60).

Design boundary (hard):

* This module maps a market regime label to a **multiplicative cap** on an
  already-computed per-share risk position.  It can only tighten (cap <= 1).
  It is NOT a decision source: it never emits buy/sell, never opens exposure,
  and never sets ``desired_quantity`` on its own.
* The single factor with a positive contribution in the 12-16 study was the
  broad market MA20 state (+0.41%).  This gate turns that observation into a
  risk control: full planned size only in a confirmed ``trend``; half in
  ``range``; no new exposure in ``weak``.
* Missing / unknown / mis-cased regime fails closed to ZERO (no new exposure).
  A gate gap must never be read as permission to trade.
* Uses ``Decimal`` throughout so position sizing stays exact.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

#: Multiplicative cap on the risk-sized position.  Only values in [0, 1].
REGIME_POSITION_CAP: dict[str, Decimal] = {
    "trend": Decimal("1"),
    "range": Decimal("0.5"),
    "weak": Decimal("0"),
}

_ZERO = Decimal("0")


def regime_position_cap(regime: Any) -> Decimal:
    """Exact cap for ``regime``; anything not explicitly known fails closed to 0."""
    if not isinstance(regime, str):
        return _ZERO
    # No str normalization: an unexpected spelling is a contract gap, not a
    # reason to guess.  Only the exact canonical labels are recognized.
    return REGIME_POSITION_CAP.get(regime, _ZERO)


def apply_regime_cap(quantity: Any, regime: Any) -> Decimal:
    """Apply the cap to an already-sized risk quantity; never increases it."""
    if isinstance(quantity, bool) or not isinstance(quantity, Decimal):
        return _ZERO
    if quantity <= 0:
        return _ZERO
    cap = regime_position_cap(regime)
    return quantity * cap


_SCALE_LABEL = {
    "trend": "full",
    "range": "range_half",
    "weak": "weak_blocked",
}


def apply_regime_cap_to_candidate(
    candidate: dict[str, Any], *, new_exposure_only: bool = False
) -> None:
    """Tighten a sized candidate's ``desired_quantity`` by the market cap.

    In-place by design: the chained pipeline passes candidate dicts through
    stages.  Only ``desired_quantity`` and the audit label are touched — this
    function never sets an action, never unlocks a blocked candidate, and
    never changes an existing position's reduction/exit quantity when
    ``new_exposure_only`` is set.
    """
    if new_exposure_only and candidate.get("position_role") == "existing":
        return
    if "desired_quantity" not in candidate:
        return
    regime = candidate.get("market_regime")
    raw = candidate.get("desired_quantity")
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
        candidate["desired_quantity"] = 0
        return
    capped = apply_regime_cap(Decimal(raw), regime)
    candidate["desired_quantity"] = int(capped)
    if regime in _SCALE_LABEL:
        candidate["regime_position_scale"] = _SCALE_LABEL[regime]
