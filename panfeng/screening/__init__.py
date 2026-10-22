"""Screening domain (v2.1): candidate pool (36) + factor rank (37) + sector
strength (38) + event/intraday plan (40).

Research-only outputs only: never buy points, position sizes, stops or any
account action.
"""

from panfeng.screening.cross_section import screen_cross_section
from panfeng.screening.event_intraday import build_event_intraday_plan
from panfeng.screening.factor_rank import build_factor_ranking
from panfeng.screening.intraday_validation import (
    check_t1_violations,
    validate_intraday_assumptions,
)
from panfeng.screening.minute_alignment import (
    band_classification,
    offset_diagnosis,
    session_bucket_density,
)
from panfeng.screening.pool import build_candidate_pool
from panfeng.screening.sector_map import build_sector_map
from panfeng.screening.universe import fetch_universe

__all__ = [
    "band_classification",
    "build_candidate_pool",
    "build_event_intraday_plan",
    "build_factor_ranking",
    "build_sector_map",
    "check_t1_violations",
    "fetch_universe",
    "offset_diagnosis",
    "screen_cross_section",
    "session_bucket_density",
    "validate_intraday_assumptions",
]
