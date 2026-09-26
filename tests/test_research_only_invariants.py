"""The last gate: research only, offline, no broker, no orders.

TODO 第一节 names this as a completion condition in its own right, and explicitly
says what does *not* count as evidence for it — unit tests passing among them.
So this file proves it three ways, none of which trusts the others:

1. **The contract refuses to lie.** An ``ActionPlan`` with ``research_only``
   false cannot be constructed at all — not "defaults back to true", refused.
2. **Every real artifact tells the truth.** All shipped v2 reports and
   heartbeats are scanned; a single ``research_only`` that is not literally
   ``True`` fails the suite.
3. **No code path can submit an order.** The import graph is scanned for the
   libraries that would be needed to reach a broker.  Reading a broker
   *statement* file offline is allowed — that is how the paper account gets
   its history — and is distinguished from talking to one.

Scanning shipped artifacts makes this test depend on the repository's data
directory.  That is deliberate: the same trick the batch-22 entry-level test
uses, because a claim about real artifacts is only provable against real
artifacts.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from panfeng.contracts import (
    ActionType,
    Classification,
    DecisionStatus,
    EvidenceStatus,
    RiskOverlay,
    SetupType,
    StructureStage,
)

ROOT = Path(__file__).resolve().parents[1]
GENERATED_AT = __import__("datetime").datetime(
    2026, 9, 22, 7, 30, tzinfo=__import__("datetime").timezone.utc
)


# --------------------------------------------------------------------------- #
# 1. The contract refuses to lie
# --------------------------------------------------------------------------- #


def _plan(**overrides: Any):
    from panfeng.contracts import ActionPlan

    values: dict[str, Any] = {
        "action_type": ActionType.OPEN,
        "classification": Classification.CONFIRMED_ENTRY,
        "decision_status": DecisionStatus.READY,
        "structure_stage": StructureStage.TREND_EXTENSION,
        "setup_type": SetupType.MA_PULLBACK_CONFIRM,
        "risk_overlay": RiskOverlay.NONE,
        "evidence_status": EvidenceStatus.AVAILABLE,
        "generated_at": GENERATED_AT,
        "as_of": GENERATED_AT,
        "source": "test",
        "data_date": "2026-09-22",
        "confidence": 1.0,
        "is_hard_constraint": False,
        "evidence_refs": ("evidence:test",),
    }
    values.update(overrides)
    return ActionPlan(**values)


def test_an_action_plan_cannot_be_built_research_only_false() -> None:
    """Not "defaults to true" — refused."""
    with pytest.raises(ValueError, match="research_only"):
        _plan(research_only=False)


def test_research_only_cannot_be_smuggled_past_validation() -> None:
    """Every road into the field goes through the same check."""
    plan = _plan()
    with pytest.raises((ValueError, AttributeError, TypeError)):
        object.__setattr__(plan, "research_only", False)
        plan.to_dict()


# --------------------------------------------------------------------------- #
# 2. Every real artifact tells the truth
# --------------------------------------------------------------------------- #


def _reports(pattern: str, key: str) -> list[tuple[str, object]]:
    found: list[tuple[str, object]] = []
    for path in sorted(ROOT.glob(pattern)):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        found.append((str(path.relative_to(ROOT)), payload.get(key)))
    return found


def test_every_v2_report_is_research_only() -> None:
    reports = _reports("data/reports/v2/*/report.json", "research_only")
    assert reports, "no v2 reports found to check"
    offenders = [name for name, value in reports if value is not True]
    assert offenders == []


def test_every_heartbeat_is_research_only() -> None:
    beats = _reports("data/reports/automation/*/*/heartbeat.json", "research_only")
    assert beats, "no heartbeats found to check"
    offenders = [name for name, value in beats if value is not True]
    assert offenders == []


def test_no_artifact_carries_a_broker_or_order_section() -> None:
    """A report that grew an orders section would be a new code path speaking."""
    offenders: list[str] = []
    for pattern in ("data/reports/v2/*/report.json",):
        for path in sorted(ROOT.glob(pattern)):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            text = json.dumps(payload, ensure_ascii=False)
            for marker in ("order_id", "broker_order", "submission_url"):
                if marker in text:
                    offenders.append(f"{path.name}:{marker}")
    assert offenders == []


# --------------------------------------------------------------------------- #
# 3. No code path can submit an order
# --------------------------------------------------------------------------- #


def test_no_module_imports_an_order_submission_library() -> None:
    """The import graph is the honest witness: nothing reaches a broker.

    ``statement.py`` reads a broker *statement* the user exported themselves —
    offline, no network — so its name appears in a comment but never as an
    import of a trading client.
    """
    banned = (
        "import easytrader",
        "import xtquant",
        "from xtquant",
        "import ptrade",
        "import ths_trader",
        "from easytrader",
    )
    offenders: list[str] = []
    for path in sorted((ROOT / "panfeng").rglob("*.py")):
        text = path.read_text(encoding="utf-8", errors="replace")
        for marker in banned:
            if marker in text:
                offenders.append(f"{path.relative_to(ROOT)}:{marker}")
    assert offenders == []


def test_the_offline_claim_is_stated_where_it_can_be_checked() -> None:
    """The modules that touch accounts say so in their docstrings.

    Weak as documentation is as proof, its absence would make the stronger
    checks above look accidental rather than intended.
    """
    statement = (ROOT / "panfeng" / "portfolio" / "statement.py").read_text(
        encoding="utf-8"
    )
    assert "no broker" in statement
    assert "no network" in statement
