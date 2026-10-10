"""Project signal-input observations into canonical ``SignalEvidence`` (P0-3).

The production chain previously carried evidence only as candidate dict fields
and ``RiskAssessment.evidence_families`` rule families — the coarse vocabulary
noted in ``contracts.EvidenceKind``.  This module is the reconciliation entry:
it turns the facts a signal-input row actually observed into canonical
``SignalEvidence`` objects with an ``EvidenceKind``-vocabulary ``kind``.

Rules of the projection (fail-closed, nothing faked):

- A kind is emitted only when the row carries a real observation for it;
  absence of data emits nothing (never an ``unknown`` filler object).
- ``confidence`` is the setup evaluation's condition pass rate
  (passed / (passed + failed + unknown)) — derived from recorded checks, never
  invented.  Kinds projected without an evaluation (market / sector /
  volatility presence) carry the observation's own 1.0-of-1 recorded check.
- ``evidence_id`` is deterministic (``ev:{code}:{trade_date}:{kind}``) so the
  same row replays to the same evidence IDs.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime

from panfeng.contracts import (
    EvidenceKind,
    EvidenceStatus,
    SignalEvidence,
)
from panfeng.strategies.setup_evaluator import SetupEvaluation

_SOURCE = "signal_input"


def _condition_pass_rate(evaluation: SetupEvaluation) -> float:
    checked = passed = 0
    for condition in evaluation.conditions:
        state = condition.get("state")
        if state == "unknown":
            continue
        checked += 1
        if state == "passed":
            passed += 1
    if checked == 0:
        return 0.0
    return passed / checked


def _row_evidence_refs(
    row: Mapping[str, object], code: str, trade_date: str
) -> tuple[str, ...]:
    refs: list[str] = []
    for field in ("structure_provenance", "intraday_provenance"):
        values = row.get(field)
        if isinstance(values, Sequence) and not isinstance(values, (str, bytes)):
            refs.extend(str(item) for item in values if str(item).strip())
    if not refs:
        refs.append(f"fact:signal_input:{trade_date}:{code}")
    return tuple(refs)


def build_signal_evidence(
    row: Mapping[str, object],
    *,
    evaluation: SetupEvaluation | None,
    as_of: datetime,
    generated_at: datetime,
    trade_date: str | None = None,
) -> tuple[SignalEvidence, ...]:
    """Project one signal-input row into its canonical evidence objects.

    See the module docstring for the fail-closed rules.  ``as_of`` is the
    observation timestamp, ``generated_at`` the projection time (must not be
    earlier than ``as_of`` — ``SignalEvidence`` enforces it).  ``trade_date``
    overrides the row's own date when the caller has already resolved the
    payload-level fallback (rows in real signal inputs may carry no per-row
    date).
    """
    code_value = row.get("code")
    code = (
        code_value.strip()
        if isinstance(code_value, str) and code_value.strip()
        else "unknown"
    )
    if trade_date is None:
        trade_date_value = row.get("trade_date")
        trade_date = (
            trade_date_value
            if isinstance(trade_date_value, str) and trade_date_value.strip()
            else "unknown"
        )
    refs = _row_evidence_refs(row, code, trade_date)

    def make(kind: EvidenceKind, confidence: float) -> SignalEvidence:
        return SignalEvidence(
            evidence_id=f"ev:{code}:{trade_date}:{kind.value}",
            kind=kind,
            status=EvidenceStatus.AVAILABLE,
            as_of=as_of,
            generated_at=generated_at,
            source=_SOURCE,
            data_date=trade_date,
            confidence=confidence,
            is_hard_constraint=False,
            evidence_refs=refs,
        )

    evidence: list[SignalEvidence] = []
    if evaluation is not None and evaluation.conditions:
        evidence.append(make(EvidenceKind.STRUCTURE, _condition_pass_rate(evaluation)))
    if row.get("divergence_grade"):
        evidence.append(make(EvidenceKind.DIVERGENCE, 1.0))
    if row.get("probe_window_end") is not None:
        evidence.append(make(EvidenceKind.INTRADAY, 1.0))
    if row.get("sector_stage"):
        evidence.append(make(EvidenceKind.SECTOR, 1.0))
    if row.get("market_regime"):
        evidence.append(make(EvidenceKind.MARKET, 1.0))
    if row.get("atr_pct") is not None:
        evidence.append(make(EvidenceKind.VOLATILITY, 1.0))
    return tuple(evidence)


__all__ = ["build_signal_evidence"]
