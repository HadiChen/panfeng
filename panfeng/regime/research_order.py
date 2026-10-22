"""Pinned research/execution ordering (TODO.md:175).

Research runs coarse-to-fine (industry cycle -> market -> sector -> MA60 ->
MA20 -> MA5 -> intraday); execution checks fine-to-coarse (intraday/VWAP ->
MA5 -> MA20 -> MA60 -> the long-cycle research thesis).  The main chain's
aggregation order (``signal_input`` computes market regime before sector stage
before per-symbol structure; ``v2_decision`` aggregates market, then sector,
then runs the frozen pipeline) and the setup specs' condition order (VWAP
conditions listed before the MAs they gate) are pinned by
``tests/test_p0_5_research_execution_order.py``.

Stated limitation: the industry-cycle stage is a documented research
prerequisite (``docs/v2/macro-research-foundation.md``), not an automated
module — the automated research chain starts at the market regime.  The
constant keeps the slot so wiring the cycle in later does not renumber
anything.
"""

from __future__ import annotations

RESEARCH_ORDER = (
    "industry_cycle",
    "market",
    "sector",
    "ma60",
    "ma20",
    "ma5",
    "intraday",
)

EXECUTION_ORDER = (
    "intraday_vwap",
    "ma5",
    "ma20",
    "ma60",
    "long_cycle_thesis",
)

__all__ = ["EXECUTION_ORDER", "RESEARCH_ORDER"]
