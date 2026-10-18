"""Candidate pool construction (v2.1 提前接入, batch 36).

L0 universe → L1 cross-section screen → L2 sector map → L3 structure
admission → frozen ``candidate-pool-YYYYMMDD`` artifact.  The pool is an
additional observation universe only: it never emits buy points, position
sizes, stops or any account action.
"""

from panfeng.screening.cross_section import screen_cross_section
from panfeng.screening.pool import build_candidate_pool
from panfeng.screening.sector_map import build_sector_map
from panfeng.screening.universe import fetch_universe

__all__ = [
    "build_candidate_pool",
    "build_sector_map",
    "fetch_universe",
    "screen_cross_section",
]
