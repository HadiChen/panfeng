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
    frame["_close_num"] = close

    # 内部中间列一律下划线前缀：与特征列（或调用方注入的同名外部列）
    # 零冲突，最后统一 drop，绝不会把中间量泄漏成特征、也不会覆盖外部列。
    ma_names = {window: f"_ma{window}" for window in (5, 20, 60)}
    for window in (5, 20, 60):
        frame[ma_names[window]] = _rolling_mean(frame, window, "_close_num")

    grouped = frame.groupby("thscode", sort=False)["_close_num"]
    frame["ret_5d"] = grouped.transform(lambda s: s / s.shift(5) - 1.0)
    frame["ret_20d"] = grouped.transform(lambda s: s / s.shift(20) - 1.0)
    for window in (5, 20, 60):
        frame[f"distance_ma{window}_pct"] = (
            (frame["_close_num"] - frame[ma_names[window]])
            / frame[ma_names[window]]
            * 100.0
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
        / frame["_close_num"]
        * 100.0
    )

    volume = pd.to_numeric(frame["volume"], errors="coerce")
    frame["volume_ratio_20"] = volume / volume.groupby(
        frame["thscode"], sort=False
    ).transform(lambda s: s.rolling(20, min_periods=20).mean())

    # 内部列统一放 `_ml` 命名空间：与特征列、外部注入列零冲突。
    internals = [name for name in frame.columns if name.startswith("_")]
    frame = frame.drop(columns=internals)
    # 输出 = 输入列原样 + 当前 FEATURE_NAMES 中已计算的列。外部注入列
    # （在 bars 里但非原始行情字段）原样保留，调用方据此注入外部特征面。
    keep = [
        name for name in frame.columns if name in bars.columns or name in FEATURE_NAMES
    ]
    return frame[keep]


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


def rank_features_by_day(panel: pd.DataFrame) -> pd.DataFrame:
    """Cross-sectional per-day rank of every feature (regime-invariant form).

    波动率 regime 跨期切换会整体抬高/压低特征**水平**（2022–2026 真实数据
    上 `vol_20d`/`atr_pct_20` PSI≈0.59），逐日横截面排名对水平漂移不变，
    是"波动率标准化/分位化"的稳妥实现（同批拒掉的备选：相对基准 σ 的
    z-score，对波动率水平不变但**幅度**随市场 regime 缩放，真实复算
    PSI≈0.68 反而更差）。排名只用当日及之前的横截面，无未来信息。
    """

    frame = panel.copy()
    for name in FEATURE_NAMES:
        frame[name] = frame.groupby("trade_date", sort=False)[name].rank(pct=True)
    return frame
