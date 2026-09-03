from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from panfeng.data.source_status import (
    SourceGateError,
    evaluate_executable_gate,
    observe,
    require_executable_gate,
)


UTC = timezone.utc


def _checked() -> datetime:
    return datetime(2026, 9, 3, 7, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("observations", "required_sources", "expected_status"),
    [
        (
            [
                observe(
                    "hithink",
                    ok=True,
                    checked_at=_checked(),
                    data_date="2026-09-03",
                    content_hash="sha256:a",
                ),
                observe(
                    "akshare",
                    ok=True,
                    checked_at=_checked(),
                    data_date="2026-09-03",
                    content_hash="sha256:a",
                ),
            ],
            frozenset({"hithink", "akshare"}),
            "available",
        ),
        (
            [
                observe(
                    "hithink",
                    ok=True,
                    checked_at=_checked(),
                    last_success_at=_checked() - timedelta(days=2),
                    max_age=timedelta(days=1),
                    data_date="2026-09-01",
                )
            ],
            frozenset({"hithink"}),
            "stale",
        ),
        (
            [
                observe(
                    "tencent",
                    ok=True,
                    checked_at=_checked(),
                    data_date="2026-09-03",
                    content_hash="sha256:a",
                )
            ],
            frozenset({"tencent", "eastmoney"}),
            "single_source",
        ),
        (
            [
                observe(
                    "tencent",
                    ok=True,
                    checked_at=_checked(),
                    data_date="2026-09-03",
                    content_hash="sha256:a",
                ),
                observe(
                    "eastmoney",
                    ok=True,
                    checked_at=_checked(),
                    data_date="2026-09-03",
                    content_hash="sha256:b",
                ),
            ],
            frozenset({"tencent", "eastmoney"}),
            "diverged",
        ),
        (
            [
                observe(
                    "hithink",
                    ok=True,
                    checked_at=_checked(),
                    requested_adjust="qfq",
                    effective_adjust="none",
                )
            ],
            frozenset({"hithink"}),
            "conflict",
        ),
        (
            [
                observe(
                    "hithink", ok=False, checked_at=_checked(), error_message="timeout"
                )
            ],
            frozenset({"hithink"}),
            "unavailable",
        ),
    ],
)
def test_executable_source_truth_table(observations, required_sources, expected_status):
    gate = evaluate_executable_gate(observations, required_sources=required_sources)

    assert gate.status == expected_status
    assert gate.allowed is (expected_status == "available")


def test_diverged_intraday_gate_fails_closed():
    gate = evaluate_executable_gate(
        [
            observe(
                "tencent",
                ok=True,
                checked_at=_checked(),
                data_date="2026-09-03",
                content_hash="sha256:a",
            ),
            observe(
                "eastmoney",
                ok=True,
                checked_at=_checked(),
                data_date="2026-09-03",
                content_hash="sha256:b",
            ),
        ],
        required_sources=frozenset({"tencent", "eastmoney"}),
    )

    assert gate.status == "diverged"
    with pytest.raises(SourceGateError, match="diverged"):
        require_executable_gate(gate)
