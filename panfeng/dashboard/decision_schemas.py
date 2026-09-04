"""Stable API DTOs for the v2 read-only decision projection."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from panfeng.dashboard.schemas import DashboardModel, DecisionStatus


class DecisionSummary(DashboardModel):
    report_id: str
    schema_version: int
    input_manifest_hash: str
    status: DecisionStatus
    research_only: bool
    offline: bool


class DecisionDetail(DecisionSummary):
    data_integrity: dict[str, Any]
    market_state: dict[str, Any]
    sector_state: dict[str, Any]
    strategy_candidates: list[dict[str, Any]]
    position_actions: list[dict[str, Any]]
    execution_plan: dict[str, Any]
    t1_plan: dict[str, Any]
    review_hooks: dict[str, Any] | list[Any]
    canonical_objects: list[dict[str, Any]]
    source_dates: dict[str, Any]
    evidence_refs: list[str]
    transition_history: list[dict[str, Any]]
    account_constraints: dict[str, Any]


class DecisionListResponse(DashboardModel):
    items: list[DecisionSummary] = Field(default_factory=list)


class CandidateDetail(DashboardModel):
    report_id: str
    candidate_id: str
    index: int
    candidate: dict[str, Any]
    evidence_refs: list[str] = Field(default_factory=list)


class DecisionEvidence(DashboardModel):
    report_id: str
    data_integrity: dict[str, Any]
    source_dates: dict[str, Any]
    evidence_refs: list[str]


class DecisionAccountSnapshot(DashboardModel):
    report_id: str
    account_constraints: dict[str, Any]
    position_actions: list[dict[str, Any]]
    t1_plan: dict[str, Any]


class DecisionReviewHooks(DashboardModel):
    report_id: str
    review_hooks: dict[str, Any] | list[Any]
    transition_history: list[dict[str, Any]]


__all__ = [
    "CandidateDetail",
    "DecisionAccountSnapshot",
    "DecisionDetail",
    "DecisionEvidence",
    "DecisionListResponse",
    "DecisionReviewHooks",
    "DecisionSummary",
]
