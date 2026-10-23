"""TODO:739 checks + frozen ML artifact (batch 41, P3-1e).

Lookahead, overfit, feature drift, style change and extreme-output checks,
plus a research-only artifact that carries probability / rank / risk
estimate only.  The artifact declares that structure-invalidation, budget,
position and execution constraints stay **downstream** — the model never
routes around them.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timezone
import json
import math
from typing import Any

import numpy as np
import pandas as pd

from panfeng.ml.baseline import fit_logistic, predict_proba
from panfeng.ml.features import LABEL_COLUMNS

ML_ARTIFACT_SCHEMA_VERSION = 1
DEFAULT_CLIP_LOW = 0.01
DEFAULT_CLIP_HIGH = 0.99
PERMUTATION_ROUNDS = 5
PERMUTATION_MARGIN = 0.005
DEFAULT_AUC_MIN = 0.52
DEFAULT_LIFT_MIN = 0.0
FORBIDDEN_PREFIXES = ("future_", "forward_")


class MLValidationError(RuntimeError):
    """Raised when an ML artifact or input violates the declared discipline."""


def check_future_leakage(panel: pd.DataFrame) -> dict[str, Any]:
    """Feature-level lookahead check (the label column is whitelisted)."""

    violations: list[dict[str, str]] = []
    for column in panel.columns:
        if column in LABEL_COLUMNS:
            continue
        if str(column).startswith(FORBIDDEN_PREFIXES):
            violations.append(
                {
                    "field": str(column),
                    "reason": "feature name declares a forward-looking window",
                }
            )
    if "label_realized_at" in panel.columns and "trade_date" in panel.columns:
        realised = pd.to_datetime(panel["label_realized_at"], errors="coerce")
        as_of = pd.to_datetime(panel["trade_date"], errors="coerce")
        bad = int((realised <= as_of).sum())
        if bad:
            violations.append(
                {
                    "field": "label_realized_at",
                    "reason": f"{bad} rows where the label realises at or before as_of",
                }
            )
    return {"violations": violations, "whitelisted_label_columns": list(LABEL_COLUMNS)}


def _fit_auc(
    features: pd.DataFrame, labels: Sequence[float] | np.ndarray, rounds: int
) -> float | None:
    """In-sample rank AUC of the fitted model (training-only, no leakage)."""

    fit_frame = features.drop(
        columns=[name for name in ("trade_date",) if name in features.columns]
    )
    model = fit_logistic(fit_frame, labels, rounds=rounds)
    probabilities = predict_proba(model, fit_frame)
    target = np.asarray([float(value) for value in labels], dtype="float64")
    return _auc(target.tolist(), probabilities.to_numpy().tolist())


def label_permutation_control(
    features: pd.DataFrame, labels: Sequence[float], *, rounds: int = PERMUTATION_ROUNDS
) -> dict[str, Any]:
    """If shuffled labels fit as well, the model is memorising noise.

    口径：只用 **in-sample AUC** 对比真实标签与确定性置换标签。不能按
    ``probability >= 0.5`` 算 accuracy——真实标签是不平衡二分类，全猜负类
    就有约 66% 准确率，会把无信号误判为"高准确"；也不能先把标签按日去均值
    再套 0.5 阈值（去均值后标签是连续值且大部分为正，阈值失去语义）。
    置换按交易日逐日轮转：每日样本数不变、类别分布不变，只打断特征-标签
    对应关系，避免把"类先验/日期效应"混进 margin。
    """

    frame = features.reset_index(drop=True)
    target = np.asarray([float(value) for value in labels], dtype="float64")
    if "trade_date" in frame.columns:
        days = frame["trade_date"].to_numpy()
    else:
        days = np.zeros(len(target), dtype="int64")

    def _rotate_within_days(values: np.ndarray, rotation: int) -> np.ndarray:
        result = values.copy()
        for day in pd.unique(days):
            positions = np.flatnonzero(days == day)
            if len(positions) > 1:
                result[positions] = np.roll(
                    values[positions], rotation % len(positions)
                )
        return result

    real_auc = _fit_auc(frame, target, rounds=300)
    permuted: list[float] = []
    for rotation in _rotations(len(target)):
        shuffled = _rotate_within_days(target, rotation)
        value = _fit_auc(frame, shuffled, rounds=300)
        if value is not None:
            permuted.append(value)
    mean_permuted = sum(permuted) / len(permuted) if permuted else 0.0
    if real_auc is None:
        return {
            "real_auc": None,
            "permuted_mean_auc": round(mean_permuted, 4),
            "permuted_aucs": [round(value, 4) for value in permuted],
            "margin": None,
            "verdict": "suspect",
        }
    margin = real_auc - mean_permuted
    return {
        "real_auc": round(real_auc, 4),
        "permuted_mean_auc": round(mean_permuted, 4),
        "permuted_aucs": [round(value, 4) for value in permuted],
        "margin": round(margin, 4),
        "verdict": "ok" if margin > PERMUTATION_MARGIN else "suspect",
    }


def _rotations(length: int) -> list[int]:
    """Deterministic coprime rotations (no random source => replayable)."""

    result: list[int] = []
    candidate = 2
    while len(result) < PERMUTATION_ROUNDS and candidate < length:
        if math.gcd(candidate, length) == 1:
            result.append(candidate)
        candidate += 1
    return result or [1]


def overfit_gap(
    in_sample: float, out_of_sample: float, *, tolerance: float = 0.10
) -> dict[str, Any]:
    gap = in_sample - out_of_sample
    return {
        "in_sample": in_sample,
        "out_of_sample": out_of_sample,
        "gap": round(gap, 4),
        "tolerance": tolerance,
        "overfit_suspect": gap > tolerance,
    }


def feature_drift_report(
    train: pd.DataFrame, live: pd.DataFrame, *, threshold: float = 0.1, bins: int = 10
) -> dict[str, Any]:
    from panfeng.ml.readiness import _psi

    psi_values: dict[str, float | None] = {}
    for column in train.columns:
        if column in live.columns:
            psi_values[column] = _psi(train[column], live[column], bins=bins)
    drifted = [
        column
        for column, value in psi_values.items()
        if value is not None and value > threshold
    ]
    return {
        "threshold": threshold,
        "psi": psi_values,
        "drifted_features": sorted(drifted),
    }


def regime_breakdown(scores: Mapping[str, tuple[float, float]]) -> dict[str, Any]:
    return {
        regime: {
            "in_sample": values[0],
            "out_of_sample": values[1],
            # values = (in_sample, out_of_sample): "OOS better" means the
            # out-of-sample reading strictly exceeds the in-sample one.
            "sample_oos_better": values[1] > values[0],
        }
        for regime, values in scores.items()
    }


def _auc(labels: Sequence[float], probabilities: Sequence[float]) -> float | None:
    """Rank AUC (self-implemented, ties handled by average rank)."""

    target = [float(value) for value in labels]
    scores = [float(value) for value in probabilities]
    if len(target) != len(scores) or not all(math.isfinite(value) for value in scores):
        return None
    positives = sum(1 for value in target if value >= 0.5)
    negatives = len(target) - positives
    if positives == 0 or negatives == 0:
        return None
    ranks = pd.Series(scores).rank(method="average").to_numpy()
    positive_rank_sum = sum(
        float(ranks[index]) for index, value in enumerate(target) if value >= 0.5
    )
    return (positive_rank_sum - positives * (positives + 1) / 2) / (
        positives * negatives
    )


def discrimination_gate(
    *,
    aucs: Sequence[float | None],
    permutation: Mapping[str, Any],
    top_quantile_lift: Sequence[float | None],
    auc_min: float = DEFAULT_AUC_MIN,
    lift_min: float = DEFAULT_LIFT_MIN,
) -> dict[str, Any]:
    """Post-enablement signal audit: probability ranking must beat chance.

    四道启用门只保证数据/标签/切分/样本合规（可以安全地"试"），不证明
    模型输出有判别力。启用后必须再过这层审查：OOS AUC、置换对照、
    顶部分位 forward-return lift。任何一项不达标 => research-only，
    工件落 ``discrimination.verdict=insufficient_signal``。
    """

    failed: list[str] = []
    # 判别力必须每一折都有有限读数且均值达阈值：只看「任意一折达标」会让
    # 单折侥幸掩盖其余折失效；NaN 也不能被比较运算当成通过。
    finite_aucs = [
        float(value)
        for value in aucs
        if value is not None and math.isfinite(float(value))
    ]
    auc_complete = bool(aucs) and len(finite_aucs) == len(aucs)
    auc_mean = sum(finite_aucs) / len(finite_aucs) if auc_complete else None
    if auc_mean is None or auc_mean < auc_min:
        failed.append("auc")
    if permutation.get("verdict") != "ok":
        failed.append("permutation_control")
    # lift 同理必须**全折有限且均值达标**。原实现是"任一折 > 0 即过"：
    # 真实全市场跑出 [+0.0002, +0.0006, -0.0012]（均值 -0.0001）也会通过，
    # 等于用一折的正噪声掩盖整体没有超额。均值 ≤ lift_min（默认 0）即拒。
    lifts = [
        float(value)
        for value in top_quantile_lift
        if value is not None and math.isfinite(float(value))
    ]
    lifts_complete = bool(top_quantile_lift) and len(lifts) == len(top_quantile_lift)
    lift_mean = sum(lifts) / len(lifts) if lifts_complete else None
    if lift_mean is None or lift_mean <= lift_min:
        failed.append("top_quantile_lift")
    return {
        "auc_min": auc_min,
        "auc_mean": None if auc_mean is None else round(auc_mean, 4),
        "lift_min": lift_min,
        "lift_mean": None if lift_mean is None else round(lift_mean, 6),
        "aucs": [
            None
            if value is None or not math.isfinite(float(value))
            else round(float(value), 4)
            for value in aucs
        ],
        "top_quantile_lift": [
            None if value is None else round(float(value), 4)
            for value in top_quantile_lift
        ],
        "permutation_verdict": permutation.get("verdict"),
        "failed_checks": failed,
        "passed": not failed,
        "verdict": "sufficient_signal" if not failed else "insufficient_signal",
    }


def extreme_output_report(
    probabilities: Sequence[float],
    *,
    clip_low: float = DEFAULT_CLIP_LOW,
    clip_high: float = DEFAULT_CLIP_HIGH,
) -> dict[str, Any]:
    total = len(probabilities)
    extreme = sum(
        1 for value in probabilities if value <= clip_low or value >= clip_high
    )
    clipped_low = sum(1 for value in probabilities if value <= clip_low)
    clipped_high = sum(1 for value in probabilities if value >= clip_high)
    if total:
        values = [
            min(max(float(value), clip_low), clip_high) for value in probabilities
        ]
        summary: dict[str, Any] = {
            "count": total,
            "clipped_at_low": clipped_low,
            "clipped_at_high": clipped_high,
            "min": round(min(values), 6),
            "max": round(max(values), 6),
            "mean": round(sum(values) / total, 6),
        }
    else:
        summary = {
            "count": 0,
            "clipped_at_low": 0,
            "clipped_at_high": 0,
            "min": None,
            "max": None,
            "mean": None,
        }
    # 只落摘要统计：逐值 clipped 列表曾把全部 437 万个裁剪后概率原样写进
    # 工件（124MB），摘要（计数/触边数/极值/均值）已覆盖该检查的全部语义。
    return {
        "clip_low": clip_low,
        "clip_high": clip_high,
        "clipped_summary": summary,
        "extreme_share": round(extreme / total, 4) if total else 0.0,
    }


def build_ml_artifact(
    *,
    as_of: date,
    run_id: str,
    readiness: Mapping[str, Any],
    rows: Sequence[Mapping[str, Any]],
    validation: Mapping[str, Any],
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Research-only ML artifact: probability / rank / risk estimate only."""

    stamp = generated_at or datetime.now(timezone.utc).isoformat()
    return {
        "schema_version": ML_ARTIFACT_SCHEMA_VERSION,
        "run_id": run_id,
        "as_of_date": as_of.isoformat(),
        "generated_at": stamp,
        "readiness": dict(readiness),
        "validation": dict(validation),
        "rows": [dict(row) for row in rows],
        "constraint_boundaries": {
            "structure_invalidation": "downstream",
            "budget": "downstream",
            "position": "downstream",
            "execution": "downstream",
            "note": "model outputs probability/rank/risk only; it never routes "
            "around structure, budget, position or execution constraints",
        },
        "research_only": True,
        "offline": True,
    }


def load_ml_artifact(path: str) -> dict[str, Any]:
    """Fail-closed load: research-only + observation-only."""

    from pathlib import Path

    from panfeng.screening.guards import (
        ObservationOnlyViolation,
        validate_observation_only,
    )

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise MLValidationError("ml artifact is not an object")
    required = {
        "schema_version",
        "run_id",
        "as_of_date",
        "readiness",
        "validation",
        "rows",
        "constraint_boundaries",
        "research_only",
        "offline",
    }
    if set(payload) < required:
        raise MLValidationError("ml artifact is missing required fields")
    if payload.get("research_only") is not True or payload.get("offline") is not True:
        raise MLValidationError("ml artifact must be research-only offline")
    boundaries = payload.get("constraint_boundaries")
    if not isinstance(boundaries, dict) or not set(boundaries) >= {
        "structure_invalidation",
        "budget",
        "position",
        "execution",
    }:
        raise MLValidationError("ml artifact must declare constraint boundaries")
    try:
        validate_observation_only(payload)
    except ObservationOnlyViolation as exc:
        raise MLValidationError(str(exc)) from exc
    return payload
