"""Offline validation and paper-tracking primitives."""

from .evaluation import (
    EvaluationResult,
    ValidationWindow,
    build_rolling_windows,
    build_train_test_windows,
    evaluate_returns,
)
from .lifecycle import LifecycleDecision, LifecyclePolicy, score_lifecycle
from .paper import (
    PaperOrder,
    PaperReport,
    build_paper_report,
    build_paper_report_from_manifest,
    record_paper_order,
)
from .universe import (
    UniverseExclusion,
    UniverseMember,
    UniverseSelection,
    build_validation_universe,
    point_in_time_universe,
)

__all__ = [
    "EvaluationResult",
    "LifecycleDecision",
    "LifecyclePolicy",
    "PaperOrder",
    "PaperReport",
    "UniverseExclusion",
    "UniverseMember",
    "UniverseSelection",
    "ValidationWindow",
    "build_paper_report",
    "build_paper_report_from_manifest",
    "build_rolling_windows",
    "build_train_test_windows",
    "build_validation_universe",
    "evaluate_returns",
    "point_in_time_universe",
    "record_paper_order",
    "score_lifecycle",
]
