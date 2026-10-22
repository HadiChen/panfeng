"""Review & lifecycle layer for the v2 decision chain.

This is the ninth layer of the unified pipeline (TODO.md:70): it turns a finished
decision run into the pending review scaffolding the post-hoc
``tools/review_signals.py`` later completes.  The decision chain cannot perform
the review itself -- review needs realized bars that only exist after the fact --
so this layer's job is to *register* the review intent (a pending ``ReviewRecord``
keyed by ``{run_id}:review`` plus a ``review_hook`` canonical object) so the
lifecycle is owned by the orchestrator rather than left as an anonymous inline
dict in the bundle builder.

Before this module existed the orchestrator emitted the review hooks as a
hand-rolled literal in ``_payload``; the review/lifecycle layer was therefore
"zero call" from the main chain (P0-1 closure gap).  Now ``_payload`` delegates
to ``build_review_lifecycle`` / ``review_hook_object`` below.
"""

from __future__ import annotations

from typing import Any, Mapping

from panfeng.contracts import DecisionStatus, ReviewRecord


def build_review_lifecycle(
    run_id: str,
    status: DecisionStatus,
    reason_codes: tuple[str, ...],
) -> list[dict[str, Any]]:
    """Produce the bundle's ``review_hooks`` section.

    One pending (or blocked) review is registered per decision run, keyed by
    ``{run_id}:review``.  This is what the orchestrator emits at the
    ``review_pending`` stage; ``tools/review_signals.py`` consumes it later to
    write the completed ``review_record``.

    P0-2 (TODO.md:113): the section is now the canonical ``ReviewRecord``
    serialization (via :func:`make_pending_review_record`) instead of an
    anonymous 3-key literal, so the bundle carries the record's identity
    (``decision_run_id``) and contract ``version`` with it.
    """
    return [make_pending_review_record(run_id, status, reason_codes).to_dict()]


def review_hook_object(run_id: str) -> dict[str, Any]:
    """Canonical object entry registering the pending review hook."""
    return {
        "object_type": "review_hook",
        "object_id": f"{run_id}:review",
        "version": 2,
    }


def make_pending_review_record(
    run_id: str,
    status: DecisionStatus,
    reason_codes: tuple[str, ...],
    *,
    created_at: str | None = None,
    candidate_id: str | None = None,
    action_plan_id: str | None = None,
    review_date: str | None = None,
    expected_path: Mapping[str, Any] | None = None,
    actual_path: Mapping[str, Any] | None = None,
    bundle_summary: Mapping[str, Any] | None = None,
    market_source_refs: tuple[str, ...] = (),
    period: str | None = None,
) -> ReviewRecord:
    """Typed pending (or blocked) ``ReviewRecord`` produced by this layer.

    P0-2 (TODO.md:113): the pending record now carries the identity and audit
    scaffolding the post-hoc review needs (bound candidate / action-plan, the
    expected path, the original ``DecisionBundle`` summary, the realized
    market-source traceability and the review period).  The after-the-fact fields
    (``outcome`` / ``miss_reason`` / issue attribution / ``lessons``) stay unset
    until ``tools/review_signals.py`` completes the record.
    """
    lifecycle_status = "pending" if status is DecisionStatus.READY else "blocked"
    return ReviewRecord(
        review_id=f"{run_id}:review",
        decision_run_id=run_id,
        status=lifecycle_status,
        reason_codes=tuple(reason_codes),
        created_at=created_at,
        candidate_id=candidate_id,
        action_plan_id=action_plan_id,
        review_date=review_date,
        expected_path=expected_path,
        actual_path=actual_path,
        bundle_summary=bundle_summary,
        market_source_refs=tuple(market_source_refs),
        period=period,
    )
