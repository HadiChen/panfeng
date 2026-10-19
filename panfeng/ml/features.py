"""Point-in-time ML feature panel (batch 41, P3-1e).

Features are computed from frozen daily bars with trailing windows only —
never shifted backwards.  Labels live in a *separate* forward-looking column
(``forward_return_5d``) that is the supervised target, explicitly whitelisted
by the leakage checker (a target may look forward; a feature may not).
"""

from __future__ import annotations

from typing import Any

import pandas as pd

FEATURE_NAMES: tuple[str, ...] = (
    "ret_5d",
    "ret_20d",
    "distance_ma5_pct",
    "distance_ma20_pct",
    "distance_ma60_pct",
    "vol_20d",
    "atr_pct_20",
    "volume_ratio_20",
)

#: Forward-looking columns that are *labels*, not features.
LABEL_COLUMNS: tuple[str, ...] = ("forward_return_5d",)

DEFAULT_HORIZON = 5
DEFAULT_THRESHOLD = 0.03


def _rolling_mean(frame: pd.DataFrame, window: int, column: str) -> pd.Series:
    return frame.groupby("thscode", sort=False)[column].transform(
        lambda series: series.rolling(window, min_periods=window).mean()
    )


def build_feature_panel(bars: pd.DataFrame) -> pd.DataFrame:
    """Trailing-window features per symbol (no lookahead, no NaN filling)."""

    frame = bars.sort_values(["thscode", "trade_date"]).reset_index(drop=True).copy()
    close = pd.to_numeric(frame["close"], errors="coerce")
    frame["close_num"] = close

    for window in (5, 20, 60):
        frame[f"ma{window}"] = _rolling_mean(frame, window, "close_num")

    grouped = frame.groupby("thscode", sort=False)["close_num"]
    frame["ret_5d"] = grouped.transform(lambda s: s / s.shift(5) - 1.0)
    frame["ret_20d"] = grouped.transform(lambda s: s / s.shift(20) - 1.0)
    for window in (5, 20, 60):
        frame[f"distance_ma{window}_pct"] = (
            (frame["close_num"] - frame[f"ma{window}"]) / frame[f"ma{window}"] * 100.0
        )

    returns = grouped.transform(lambda s: s / s.shift(1) - 1.0)
    frame["vol_20d"] = returns.groupby(frame["thscode"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=20).std()
    )

    # 前一收盘必须**按标的**取：全局 shift 会把上一只股票的最后一根收盘
    # 混进下一只股票的第一根 TR（跨标的数据污染）。
    previous_close = grouped.shift(1)
    true_range = pd.concat(
        [
            frame["high"] - frame["low"],
            (frame["high"] - previous_close).abs(),
            (frame["low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    frame["atr_pct_20"] = (
        true_range.groupby(frame["thscode"], sort=False).transform(
            lambda s: s.rolling(20, min_periods=20).mean()
        )
        / frame["close_num"]
        * 100.0
    )

    volume = pd.to_numeric(frame["volume"], errors="coerce")
    frame["volume_ratio_20"] = volume / volume.groupby(
        frame["thscode"], sort=False
    ).transform(lambda s: s.rolling(20, min_periods=20).mean())

    return frame[["thscode", "trade_date", "close"] + [name for name in FEATURE_NAMES]]


def make_labels(
    panel: pd.DataFrame,
    *,
    horizon: int = DEFAULT_HORIZON,
    threshold: float = DEFAULT_THRESHOLD,
) -> pd.DataFrame:
    """Attach the forward-return label (target only, never a feature)."""

    frame = panel.sort_values(["thscode", "trade_date"]).reset_index(drop=True).copy()
    grouped = frame.groupby("thscode", sort=False)
    forward = grouped["close"].transform(lambda s: s.shift(-horizon))
    frame["forward_return_5d"] = forward / frame["close"] - 1.0
    frame["label_realized_at"] = grouped["trade_date"].transform(
        lambda s: s.shift(-horizon)
    )
    label: Any = frame["forward_return_5d"].map(
        lambda value: None if value != value else (1.0 if value > threshold else 0.0)
    )
    frame["label"] = label
    return frame


def complete_labelled_rows(frame: pd.DataFrame) -> pd.DataFrame:
    """Rows with a label **and** every feature present — the only subset a
    fitter may consume (features and labels stay row-aligned by construction).

    过滤口径不一致（特征侧 dropna 与标签侧 dropna 各删各的）会让按位置
    配对的拟合把特征和标签错行对齐——本函数是唯一入口，杜绝该错位。
    """

    columns = ["label", *FEATURE_NAMES]
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"frame is missing columns: {missing}")
    return frame.dropna(subset=columns)
