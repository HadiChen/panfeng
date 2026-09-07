"""Offline validation and paper-tracking primitives."""

from .evaluation import (
    EvaluationResult,
    ValidationWindow,
    build_rolling_windows,
    build_train_test_windows,
    evaluate_returns,
)
from .lifecycle import (
    ArtifactLifecycleDecision,
    LifecycleDecision,
    LifecyclePolicy,
    evaluate_lifecycle_artifacts,
    score_lifecycle,
)
from .paper import (
    PaperOrder,
    PaperReport,
    build_paper_report,
    build_paper_report_from_manifest,
    record_paper_order,
)
from .paper_evidence import (
    build_empty_paper_report_from_manifest,
    build_paper_report_from_decision_reports,
    build_paper_settlement_from_review,
    paper_report_source_chain_valid,
    validate_persisted_paper_review_chain,
    validate_persisted_settlement_review,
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
    "ArtifactLifecycleDecision",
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
    "build_empty_paper_report_from_manifest",
    "build_paper_report_from_decision_reports",
    "build_paper_settlement_from_review",
    "paper_report_source_chain_valid",
    "validate_persisted_paper_review_chain",
    "validate_persisted_settlement_review",
    "build_rolling_windows",
    "build_train_test_windows",
    "build_validation_universe",
    "evaluate_returns",
    "evaluate_lifecycle_artifacts",
    "point_in_time_universe",
    "record_paper_order",
    "score_lifecycle",
]
