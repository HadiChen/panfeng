"""Backtesting strategy registry for phase-5 research rules."""

from .base import AShareStrategyBase
from .ma5_pullback_right_side import MA5PullbackRightSideStrategy
from .sector_prelaunch_starter import SectorPrelaunchStarterStrategy
from .trend_breakout_pullback import TrendBreakoutPullbackStrategy

__all__ = [
    "AShareStrategyBase",
    "MA5PullbackRightSideStrategy",
    "SectorPrelaunchStarterStrategy",
    "TrendBreakoutPullbackStrategy",
]
