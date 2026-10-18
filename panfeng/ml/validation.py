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
from typing import Any

import pandas as pd

from panfeng.ml.baseline import fit_logistic, predict_proba
from panfeng.ml.features import LABEL_COLUMNS

ML_ARTIFACT_SCHEMA_VERSION = 1
DEFAULT_CLIP_LOW = 0.01
DEFAULT_CLIP_HIGH = 0.99
PERMUTATION_ROUNDS = 5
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


def _accuracy(features: pd.DataFrame, labels: Sequence[float], rounds: int) -> float:
    model = fit_logistic(features, labels, rounds=rounds)
    probabilities = predict_proba(model, features)
    target = [float(value) for value in labels]
    correct = sum(
        1
        for probability, value in zip(probabilities, target)
        if (probability >= 0.5) == (value >= 0.5)
    )
    return correct / max(len(target), 1)


def label_permutation_control(
    features: pd.DataFrame, labels: Sequence[float], *, rounds: int = PERMUTATION_ROUNDS
) -> dict[str, Any]:
    """If shuffled labels fit as well, the model is memorising noise."""

    frame = features.reset_index(drop=True)
    target = [float(value) for value in labels]
    real_accuracy = _accuracy(frame, target, rounds=300)
    permuted: list[float] = []
    for index in range(rounds):
        shuffled = list(target)
        # 确定性置换：不引入随机源，保证工件可重放。
        rotation = index + 1
        shuffled = shuffled[rotation:] + shuffled[:rotation]
        permuted.append(_accuracy(frame, shuffled, rounds=300))
    mean_permuted = sum(permuted) / len(permuted) if permuted else 0.0
    return {
        "real_accuracy": round(real_accuracy, 4),
        "permuted_mean_accuracy": round(mean_permuted, 4),
        "permuted_accuracies": [round(value, 4) for value in permuted],
        "verdict": "ok" if real_accuracy > mean_permuted else "suspect",
    }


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
            "sample_oos_better": values[0] >= values[1],
        }
        for regime, values in scores.items()
    }


def extreme_output_report(
    probabilities: Sequence[float],
    *,
    clip_low: float = DEFAULT_CLIP_LOW,
    clip_high: float = DEFAULT_CLIP_HIGH,
) -> dict[str, Any]:
    clipped = [min(max(value, clip_low), clip_high) for value in probabilities]
    extreme = sum(
        1 for value in probabilities if value <= clip_low or value >= clip_high
    )
    return {
        "clip_low": clip_low,
        "clip_high": clip_high,
        "clipped": clipped,
        "extreme_share": round(extreme / len(probabilities), 4)
        if probabilities
        else 0.0,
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
