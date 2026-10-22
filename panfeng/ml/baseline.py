"""Dependency-free logistic baseline (batch 41, P3-1e).

No sklearn/scipy: L2-regularised logistic regression by plain batch gradient
descent, vectorised with numpy (already a pandas dependency).  Standardisation
statistics come **only from the training fold** — fitting them on the full
sample would be a lookahead by construction.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

CLIP_EPSILON = 1e-6
DEFAULT_ROUNDS = 300
DEFAULT_LR = 0.5
DEFAULT_L2 = 1e-3


def fit_logistic(
    features: pd.DataFrame,
    labels: Any,
    *,
    l2: float = DEFAULT_L2,
    learning_rate: float = DEFAULT_LR,
    rounds: int = DEFAULT_ROUNDS,
) -> dict[str, Any]:
    """Fit on one fold; returns a plain, auditable parameter dict."""

    frame = features.reset_index(drop=True)
    target = pd.Series(list(labels), dtype="float64").reset_index(drop=True)
    # 行完整性：标签存在 **且** 全部特征存在。特征 NaN 直接进矩阵会把
    # 梯度污染成 NaN（静默产出垃圾模型），必须先剔除。
    mask = target.notna() & frame.notna().all(axis=1)
    frame = frame[mask].astype(float)
    target = target[mask]

    mean = {column: float(frame[column].mean()) for column in frame.columns}
    std = {
        column: (float(frame[column].std(ddof=0)) or 1.0) for column in frame.columns
    }
    columns = list(frame.columns)
    matrix = np.array(frame.to_numpy(dtype="float64"), copy=True)
    for index, column in enumerate(columns):
        deviation = std[column] if std[column] > 0 else 1.0
        matrix[:, index] = (matrix[:, index] - mean[column]) / deviation
    values = target.to_numpy(dtype="float64")

    weights = np.zeros(len(columns), dtype="float64")
    bias = 0.0
    if len(values) == 0:
        return {
            "weights": {column: 0.0 for column in columns},
            "bias": bias,
            "mean": mean,
            "std": std,
        }

    count = len(values)
    for _ in range(rounds):
        predictions = 1.0 / (1.0 + np.exp(-(matrix @ weights + bias)))
        errors = predictions - values
        gradient_w = (matrix.T @ errors) / count + l2 * weights
        gradient_b = float(errors.sum()) / count
        weights -= learning_rate * gradient_w
        bias -= learning_rate * gradient_b

    return {
        "weights": {
            column: float(weights[index]) for index, column in enumerate(columns)
        },
        "bias": float(bias),
        "mean": mean,
        "std": std,
    }


def predict_proba(model: dict[str, Any], features: pd.DataFrame) -> pd.Series:
    """Probabilities in (0, 1); the caller clips to the declared band."""

    frame = features.reset_index(drop=True).astype(float)
    columns = list(frame.columns)
    mean = model["mean"]
    std = model["std"]
    weights = model["weights"]
    matrix = np.array(frame.to_numpy(dtype="float64"), copy=True)
    for index, column in enumerate(columns):
        deviation = std.get(column, 1.0) or 1.0
        matrix[:, index] = (matrix[:, index] - mean.get(column, 0.0)) / deviation
    weight_vector = np.array([weights.get(column, 0.0) for column in columns])
    scores = matrix @ weight_vector + model["bias"]
    probabilities = 1.0 / (1.0 + np.exp(-scores))
    clipped = np.clip(probabilities, CLIP_EPSILON, 1.0 - CLIP_EPSILON)
    return pd.Series(clipped, index=frame.index)
