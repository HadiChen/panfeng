"""Screening domain (v2.1): candidate pool (batch 36) + factor ranking (batch 37).

Research-only outputs only: never buy points, position sizes, stops or any
account action.
"""

from panfeng.screening.cross_section import screen_cross_section
from panfeng.screening.factor_rank import build_factor_ranking
from panfeng.screening.pool import build_candidate_pool
from panfeng.screening.sector_map import build_sector_map
from panfeng.screening.universe import fetch_universe

__all__ = [
    "build_candidate_pool",
    "build_factor_ranking",
    "build_sector_map",
    "fetch_universe",
    "screen_cross_section",
]
