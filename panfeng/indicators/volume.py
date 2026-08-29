"""Volume ratios used by the phase-3 state engine."""

from __future__ import annotations

import pandas as pd


def volume_features(volume: pd.Series) -> pd.DataFrame:
    values = pd.to_numeric(volume, errors="coerce")
    volume_ma5 = values.rolling(5, min_periods=5).mean()
    previous_5_average = values.shift(5).rolling(5, min_periods=5).mean()
    recent_5_average = values.rolling(5, min_periods=5).mean()
    return pd.DataFrame(
        {
            "volume_ma5": volume_ma5,
            "volume_ratio_5": values / volume_ma5,
            "volume_5_vs_prev5_ratio": recent_5_average / previous_5_average,
        },
        index=volume.index,
    )
