from datetime import datetime, timezone

from panfeng.contracts import EvidenceStatus, SourceGate
from panfeng.regime.market_context import build_market_context


UTC = timezone.utc


def _gate(status: EvidenceStatus) -> SourceGate:
    return SourceGate(
        gate_id="market-context-gate",
        status=status,
        reason="fixture",
        evidence_refs=("signal:source-1",),
    )


def test_market_context_emits_direction_only_tailwind_without_buy_point():
    context = build_market_context(
        trade_date="2026-09-03",
        source_gate=_gate(EvidenceStatus.AVAILABLE),
        market_regime="trend",
        sector_stage="trend_extension",
        relative_strength=2.4,
        breadth_state="expanding",
        core_symbol_sync=True,
        as_of=datetime(2026, 9, 3, 14, 30, tzinfo=UTC),
    )

    assert context.direction == "tailwind"
    assert context.direction_only is True
    assert context.creates_buy_point is False
    assert context.core_symbol_sync == "synchronized"


def test_market_context_missing_sector_stays_unknown_instead_of_inventing_bias():
    context = build_market_context(
        trade_date="2026-09-03",
        source_gate=_gate(EvidenceStatus.AVAILABLE),
        market_regime="trend",
        sector_stage="unknown",
        relative_strength=2.4,
        breadth_state="expanding",
        core_symbol_sync=True,
        as_of=datetime(2026, 9, 3, 14, 30, tzinfo=UTC),
    )

    assert context.direction == "unknown"
    assert context.creates_buy_point is False
    assert context.reasons == ("missing_sector_context",)


def test_market_context_fails_closed_when_source_gate_is_not_available():
    context = build_market_context(
        trade_date="2026-09-03",
        source_gate=_gate(EvidenceStatus.CONFLICT),
        market_regime="trend",
        sector_stage="trend_extension",
        relative_strength=2.4,
        breadth_state="expanding",
        core_symbol_sync=True,
        as_of=datetime(2026, 9, 3, 14, 30, tzinfo=UTC),
    )

    assert context.direction == "unknown"
    assert context.reasons == ("source_gate_conflict",)


def test_market_context_marks_negative_sector_alignment_as_headwind():
    context = build_market_context(
        trade_date="2026-09-03",
        source_gate=_gate(EvidenceStatus.AVAILABLE),
        market_regime="range",
        sector_stage="breakdown",
        relative_strength=-1.5,
        breadth_state="contracting",
        core_symbol_sync=False,
        as_of=datetime(2026, 9, 3, 14, 30, tzinfo=UTC),
    )

    assert context.direction == "headwind"
    assert context.core_symbol_sync == "not_synchronized"
    assert "sector_breakdown" in context.reasons


def test_market_context_missing_market_or_sector_proof_stays_unknown():
    missing_market = build_market_context(
        trade_date="2026-09-03",
        source_gate=_gate(EvidenceStatus.AVAILABLE),
        market_regime="unknown",
        sector_stage="trend_extension",
        relative_strength=2.4,
        breadth_state="expanding",
        core_symbol_sync=True,
        as_of=datetime(2026, 9, 3, 14, 30, tzinfo=UTC),
    )
    missing_breadth = build_market_context(
        trade_date="2026-09-03",
        source_gate=_gate(EvidenceStatus.AVAILABLE),
        market_regime="trend",
        sector_stage="trend_extension",
        relative_strength=2.4,
        breadth_state=None,
        core_symbol_sync=None,
        as_of=datetime(2026, 9, 3, 14, 30, tzinfo=UTC),
    )

    assert missing_market.direction == "unknown"
    assert missing_market.reasons == ("missing_market_context",)
    assert missing_breadth.direction == "unknown"
    assert missing_breadth.reasons == ("missing_sector_confirmation",)


def test_market_context_rejects_non_finite_relative_strength():
    try:
        build_market_context(
            trade_date="2026-09-03",
            source_gate=_gate(EvidenceStatus.AVAILABLE),
            market_regime="trend",
            sector_stage="trend_extension",
            relative_strength=float("nan"),
            breadth_state="expanding",
            core_symbol_sync=True,
            as_of=datetime(2026, 9, 3, 14, 30, tzinfo=UTC),
        )
    except ValueError as exc:
        assert "relative_strength must be finite" in str(exc)
    else:
        raise AssertionError("non-finite relative strength must be rejected")
