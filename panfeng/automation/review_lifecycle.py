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

from typing import Any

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
    """
    review_id = f"{run_id}:review"
    lifecycle_status = "pending" if status is DecisionStatus.READY else "blocked"
    return [
        {
            "review_id": review_id,
            "status": lifecycle_status,
            "reason_codes": list(reason_codes),
        }
    ]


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
) -> ReviewRecord:
    """Typed pending (or blocked) ``ReviewRecord`` produced by this layer."""
    lifecycle_status = "pending" if status is DecisionStatus.READY else "blocked"
    return ReviewRecord(
        review_id=f"{run_id}:review",
        decision_run_id=run_id,
        status=lifecycle_status,
        reason_codes=tuple(reason_codes),
        created_at=created_at,
    )
