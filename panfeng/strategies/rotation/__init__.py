"""Rotation family (P2-1): industry relative-strength ranking + drill-down.

Task 0 calibre (registered in the 2026-10-22 business evaluation P2-1): THS
industry indices (881xxx L1 / 884xxx L2) are the ranking anchor; ETFs are only
a tradability map.  This package therefore ranks **industry indices** and
drills into member stocks via the existing trend family; the ETF layer lives
in ``panfeng.rotation.etf`` and is data-blocked until a real mapping exists.
"""

from __future__ import annotations

from .backtest import (
    IndustryRotationReplayer,
    RotationReplayConfig,
    RotationReplayResult,
)
from .drilldown import DrilldownReport, drill_down
from .ranking import (
    IndustryRanking,
    IndustryRankingBlockedError,
    build_industry_ranking,
)

__all__ = [
    "IndustryRanking",
    "IndustryRankingBlockedError",
    "build_industry_ranking",
    "DrilldownReport",
    "drill_down",
    "IndustryRotationReplayer",
    "RotationReplayConfig",
    "RotationReplayResult",
]
