"""ML enablement gate (batch 41, TODO:738).

Four gates must all pass before a model may claim to be *enabled*: feature
stability, label clarity, strict time split (purge + embargo) and sample
size.  Any failure => ``ready=false`` and the model stays a research-only
candidate (fail-closed, never a silent "looks fine").
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from panfeng.ml.features import LABEL_COLUMNS

DEFAULT_FOLDS = 3
DEFAULT_EMBARGO_DAYS = 1
DEFAULT_MIN_SAMPLES_PER_FOLD = 200
DEFAULT_MIN_POSITIVES_PER_FOLD = 20
DEFAULT_PSI_THRESHOLD = 0.25
DEFAULT_MISSING_RATE_THRESHOLD = 0.20
LABEL_RATE_BOUNDS = (0.01, 0.90)
PSI_BINS = 10


def _psi(train: pd.Series, live: pd.Series, bins: int = PSI_BINS) -> float | None:
    """Population stability index, self-implemented (no scipy)."""

    train_values = train.dropna()
    live_values = live.dropna()
    if len(train_values) < bins or len(live_values) < bins:
        return None
    edges = [train_values.quantile(position / bins) for position in range(1, bins)]
    total = 0.0
    previous = float("-inf")
    for edge in edges + [float("inf")]:
        train_share = ((train_values > previous) & (train_values <= edge)).sum() / len(
            train_values
        )
        live_share = ((live_values > previous) & (live_values <= edge)).sum() / len(
            live_values
        )
        previous = float(edge)
        if train_share <= 0:
            # empty train bin is a binning artifact (quantile ties), not drift
            continue
        if live_share <= 0:
            # live mass left this bin entirely — the classic drift shape.
            # Skipping it would understate PSI (fail-open); charge the full
            # penalty with an epsilon floor instead.
            total += (1e-6 - train_share) * _log(1e-6 / train_share)
            continue
        total += (live_share - train_share) * _log(live_share / train_share)
    return total


def _log(value: float) -> float:
    import math

    return math.log(value)


def _feature_stability(panel: pd.DataFrame) -> dict[str, Any]:
    days = sorted(panel["trade_date"].dropna().unique())
    if len(days) < 4:
        return {
            "status": "unavailable",
            "reason": f"only {len(days)} distinct days",
            "unstable_features": [],
            "missing_rate": {},
        }
    midpoint = len(days) // 2
    first = panel[panel["trade_date"].isin(days[:midpoint])]
    second = panel[panel["trade_date"].isin(days[midpoint:])]
    psi_values: dict[str, float | None] = {}
    # 缺失率按**整个面板**算（预热占比是面板级属性，只看前半段会系统性偏高）；
    # PSI 才需要前后半段对比。只评估面板里实际存在的特征（支持子集复检）。
    missing_rate: dict[str, float] = {}
    # 评估**调用方给定的**特征面：rank 模式（rank_features_by_day 原地覆盖
    # ret_5d 等列名）与 raw 模式共用此门，列名以面板实际出现的非标签/
    # 非标识列为准，而不是全局默认常量。
    identity = {
        "thscode",
        "trade_date",
        "close",
        "label",
        "label_realized_at",
        # 原始行情列是输入而非特征，不得进稳定性评估。
        "open",
        "high",
        "low",
        "volume",
        "turnover",
    }
    present = [
        name
        for name in panel.columns
        if name not in identity
        and name not in LABEL_COLUMNS
        and pd.api.types.is_numeric_dtype(panel[name])
    ]
    for name in present:
        psi_values[name] = _psi(first[name], second[name])
        missing_rate[name] = round(float(panel[name].isna().mean()), 4)
    unstable = [
        name
        for name, value in psi_values.items()
        if value is not None and value > DEFAULT_PSI_THRESHOLD
    ]
    # "cannot evaluate drift" is a failure, not an exemption (fail-closed):
    # a feature whose PSI is None (too few non-null values on either half)
    # is surfaced separately and fails the stability gate.
    unevaluated = [name for name, value in psi_values.items() if value is None]
    evaluated = list(present)
    missing = [
        name
        for name, rate in missing_rate.items()
        if rate > DEFAULT_MISSING_RATE_THRESHOLD
    ]
    return {
        "status": "available",
        "evaluated_features": evaluated,
        "psi_threshold": DEFAULT_PSI_THRESHOLD,
        "psi": psi_values,
        "missing_rate": missing_rate,
        "unstable_features": sorted(set(unstable)),
        "unevaluated_features": sorted(set(unevaluated)),
        "high_missing_features": sorted(set(missing)),
    }


def _folds(
    panel: pd.DataFrame, *, folds: int, embargo_days: int, horizon: int
) -> list[dict[str, Any]]:
    days = sorted({pd.Timestamp(value).date() for value in panel["trade_date"]})
    if len(days) < folds + 1:
        return []
    chunk = max(1, len(days) // (folds + 1))
    result: list[dict[str, Any]] = []
    for index in range(1, folds + 1):
        test_days = days[index * chunk : (index + 1) * chunk] or days[-chunk:]
        if not test_days:
            continue
        test_start = test_days[0]
        cutoff_position = days.index(test_start) - embargo_days - horizon
        if cutoff_position <= 0:
            continue
        train_end = days[max(cutoff_position - 1, 0)]
        train_frame = panel[
            panel["trade_date"].map(lambda value: pd.Timestamp(value).date())
            <= train_end
        ]
        test_frame = panel[
            panel["trade_date"]
            .map(lambda value: pd.Timestamp(value).date())
            .isin(set(test_days))
        ]
        result.append(
            {
                "fold": index,
                "train_start": str(days[0]),
                "train_end": str(train_end),
                "test_start": str(test_start),
                "test_end": str(test_days[-1]),
                "purge_days": horizon,
                "embargo_days": embargo_days,
                "n_train": int(train_frame["label"].notna().sum()),
                "n_test": int(test_frame["label"].notna().sum()),
                "n_train_positives": int((train_frame["label"] == 1.0).sum()),
                "n_test_positives": int((test_frame["label"] == 1.0).sum()),
            }
        )
    return result


def evaluate_ml_readiness(
    panel: pd.DataFrame,
    *,
    min_samples_per_fold: int = DEFAULT_MIN_SAMPLES_PER_FOLD,
    min_positives_per_fold: int = DEFAULT_MIN_POSITIVES_PER_FOLD,
    folds: int = DEFAULT_FOLDS,
    embargo_days: int = DEFAULT_EMBARGO_DAYS,
    horizon: int = 5,
) -> dict[str, Any]:
    """Run the four enablement gates; fail-closed on any unmet gate."""

    frame = panel.sort_values(["thscode", "trade_date"]).reset_index(drop=True)
    stability = _feature_stability(frame)
    fold_rows = _folds(frame, folds=folds, embargo_days=embargo_days, horizon=horizon)

    labelled = frame[frame["label"].notna()]
    positive_rate = float((labelled["label"] == 1.0).mean()) if len(labelled) else None
    # A labelled row without label_realized_at is itself an alignment
    # violation: NaT silently compares False and would be exempted.
    realized_dates = labelled["label_realized_at"].map(
        lambda value: pd.Timestamp(value).date() if pd.notna(value) else None
    )
    trade_dates = labelled["trade_date"].map(lambda value: pd.Timestamp(value).date())
    alignment_violations = int(realized_dates.isna().sum()) + int(
        sum(
            1
            for realized, traded in zip(realized_dates, trade_dates)
            if realized is not None and realized <= traded
        )
    )
    label_gate: dict[str, Any] = {
        "positive_rate": positive_rate,
        "bounds": list(LABEL_RATE_BOUNDS),
        "n_labelled": int(len(labelled)),
        "alignment_violations": alignment_violations,
    }

    failed: list[str] = []
    if (
        stability["status"] != "available"
        or stability["unstable_features"]
        or stability.get("unevaluated_features")
        or stability.get("high_missing_features")
    ):
        failed.append("feature_stability")
    if (
        positive_rate is None
        or not LABEL_RATE_BOUNDS[0] <= positive_rate <= LABEL_RATE_BOUNDS[1]
        or label_gate["alignment_violations"] > 0
    ):
        failed.append("label_clarity")
    if not fold_rows or any(
        fold["n_train"] < min_samples_per_fold for fold in fold_rows
    ):
        failed.append("sample_size")
    if any(fold["n_train_positives"] < min_positives_per_fold for fold in fold_rows):
        failed.append("label_clarity")
    # Requested OOS coverage must actually materialise: a panel too short for
    # the requested fold count must fail, not silently shrink to fewer folds.
    if len(fold_rows) != folds or any(fold["n_test"] <= 0 for fold in fold_rows):
        failed.append("time_split")

    return {
        "ready": not failed,
        "failed_gates": sorted(set(failed)),
        "min_samples_per_fold": min_samples_per_fold,
        "min_positives_per_fold": min_positives_per_fold,
        "feature_stability": stability,
        "label_clarity": label_gate,
        "folds": fold_rows,
        "label_columns": list(LABEL_COLUMNS),
    }
