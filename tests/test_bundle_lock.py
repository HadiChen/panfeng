"""Tests for the immutable-bundle file lock.

These pin one property that the rest of the suite could only observe
indirectly, and that used to depend on how fast the machine is:

* A contended lock must **retry at least once** before it gives up.

The old loop checked the deadline *before* waiting, so whenever
``LOCK_TIMEOUT_SECONDS`` was smaller than the cost of a single attempt the
retry never ran at all and the caller failed immediately.  On a machine where
one attempt costs ~60ms (as this one does) a 50ms budget therefore disabled
the retry path entirely -- which is a real defect, not just a slow-test
artifact: a caller that asked for a timeout got zero retries.

Every test here avoids sleeping and avoids asserting on wall-clock cost, so
the result does not move with machine speed.
"""

from __future__ import annotations

from pathlib import Path
import time

import pytest

from panfeng.reports import artifacts


def _calls(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Count ``_lock_wait`` invocations instead of sleeping on them."""
    seen: list[Path] = []

    def record(path: Path) -> None:
        seen.append(path)

    monkeypatch.setattr(artifacts, "_lock_wait", record)
    return seen


def test_a_contended_lock_retries_before_it_gives_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A budget of zero is the extreme case: there is no time to wait, yet the
    # lock must still go through the retry path once rather than aborting on
    # the first failed attempt.
    lock_path = tmp_path / "bundle.lock"
    waits = _calls(monkeypatch)
    monkeypatch.setattr(artifacts, "LOCK_TIMEOUT_SECONDS", 0)

    with artifacts._bundle_lock(lock_path):
        with pytest.raises(artifacts._BundleBusyError):
            with artifacts._bundle_lock(lock_path):
                pass

    assert len(waits) >= 1


def test_a_tiny_budget_still_produces_one_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_path = tmp_path / "bundle.lock"
    waits = _calls(monkeypatch)
    monkeypatch.setattr(artifacts, "LOCK_TIMEOUT_SECONDS", 0.001)

    with artifacts._bundle_lock(lock_path):
        with pytest.raises(artifacts._BundleBusyError):
            with artifacts._bundle_lock(lock_path):
                pass

    assert len(waits) >= 1


def test_the_retry_path_is_reached_even_when_a_single_attempt_is_slow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Simulate a filesystem where one failed attempt costs more than the whole
    # budget.  The deadline must not be consulted until after the first wait,
    # otherwise the retry loop is dead code on slow filesystems.
    lock_path = tmp_path / "bundle.lock"
    waits = _calls(monkeypatch)
    budget = 0.01
    monkeypatch.setattr(artifacts, "LOCK_TIMEOUT_SECONDS", budget)

    def slow_clear(path: Path) -> bool:
        # Deterministically cost more than the whole budget, the way a slow
        # filesystem does.  Sleeping is the only reliable way to make the
        # "one attempt costs more than the budget" condition reproducible.
        time.sleep(budget * 2)
        return False

    monkeypatch.setattr(artifacts, "_clear_stale_lock", slow_clear)

    with artifacts._bundle_lock(lock_path):
        with pytest.raises(artifacts._BundleBusyError):
            with artifacts._bundle_lock(lock_path):
                pass

    assert len(waits) >= 1


def test_an_uncontended_lock_never_waits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_path = tmp_path / "bundle.lock"
    waits = _calls(monkeypatch)

    with artifacts._bundle_lock(lock_path):
        pass

    assert waits == []


def test_a_released_lock_can_be_acquired_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_path = tmp_path / "bundle.lock"
    waits = _calls(monkeypatch)

    with artifacts._bundle_lock(lock_path):
        pass
    with artifacts._bundle_lock(lock_path):
        pass

    assert waits == []
