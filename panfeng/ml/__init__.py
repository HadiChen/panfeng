"""Machine-learning family (batch 41, P3-1e).

Research-only: readiness gating (TODO:738), dependency-free logistic
baseline and the TODO:739 checks.  Nothing here produces account actions.
"""

from panfeng.ml.baseline import fit_logistic, predict_proba
from panfeng.ml.features import (
    build_feature_panel,
    make_labels,
    rank_features_by_day,
)
from panfeng.ml.readiness import evaluate_ml_readiness
from panfeng.ml.validation import check_future_leakage

__all__ = [
    "build_feature_panel",
    "rank_features_by_day",
    "check_future_leakage",
    "evaluate_ml_readiness",
    "fit_logistic",
    "make_labels",
    "predict_proba",
]
