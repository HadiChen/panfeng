from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any

import pytest

from panfeng.contracts import DecisionStatus, EvidenceStatus, SourceGate
from panfeng.research import ResearchThesis, SectorView


UTC = timezone.utc


def test_research_thesis_is_versioned_research_only_and_non_actionable():
    thesis = ResearchThesis(
        thesis_id="thesis-ai-power",
        version=3,
        title="AI power equipment remains in a right-side research window",
        scope="A-share power equipment and grid chain",
        horizon="swing_20d",
        assumptions=(
            "policy impulse remains supportive",
            "order visibility stays above the 20-day base case",
        ),
        invalidation_conditions=(
            "sector breadth rolls over for three consecutive sessions",
            "leader breaks the 20-day trend support",
        ),
        status=DecisionStatus.READY,
        created_at=datetime(2026, 9, 2, 8, 0, tzinfo=UTC),
        evidence_refs=("research:macro-1", "research:industry-2"),
    )

    payload = thesis.to_dict()

    assert payload["object_type"] == "research_thesis"
    assert payload["version"] == 3
    assert payload["research_only"] is True
    assert payload["horizon"] == "swing_20d"
    assert payload["status"] == "ready"
    assert payload["evidence_refs"] == ["research:macro-1", "research:industry-2"]
    assert "action_type" not in payload
    assert "setup_type" not in payload


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("title", " ", "title must be a non-empty string"),
        ("scope", "", "scope must be a non-empty string"),
        ("horizon", "", "horizon must be a non-empty string"),
        ("assumptions", (), "assumptions must contain non-empty strings"),
        (
            "invalidation_conditions",
            (),
            "invalidation_conditions must contain non-empty strings",
        ),
        ("created_at", datetime(2026, 9, 2, 8, 0), "timezone-aware"),
    ],
)
def test_research_thesis_rejects_invalid_contract_values(field, value, message):
    kwargs: dict[str, Any] = {
        "thesis_id": "thesis-ai-power",
        "version": 1,
        "title": "Power chain thesis",
        "scope": "A-share power chain",
        "horizon": "swing_20d",
        "assumptions": ("assumption",),
        "invalidation_conditions": ("invalidation",),
        "status": DecisionStatus.PARTIAL,
        "created_at": datetime(2026, 9, 2, 8, 0, tzinfo=UTC),
        "evidence_refs": ("research:1",),
    }
    kwargs[field] = value

    with pytest.raises(ValueError, match=message):
        ResearchThesis(**kwargs)


def test_sector_view_carries_market_sector_state_and_source_gate():
    gate = SourceGate(
        gate_id="gate-power-2026-09-02",
        status=EvidenceStatus.AVAILABLE,
        reason="market and sector snapshots are current",
        evidence_refs=("signal:sector-1",),
    )
    view = SectorView(
        view_id="sector-view-power-2026-09-02",
        thesis_id="thesis-ai-power",
        sector_id="power_equipment",
        version=2,
        trade_date="2026-09-02",
        market_regime="trend",
        sector_stage="trend_extension",
        relative_strength=1.84,
        breadth_evidence=("limit_up_ladder_expanding", "leader_above_vwap"),
        core_symbols=("300001.SZ", "600001.SH"),
        source_gate=gate,
        evidence_refs=("research:industry-2", "signal:sector-1"),
        status=DecisionStatus.PARTIAL,
        as_of=datetime(2026, 9, 2, 14, 55, tzinfo=UTC),
        generated_at=datetime(2026, 9, 2, 15, 0, tzinfo=UTC),
    )

    payload = view.to_dict()

    assert payload["object_type"] == "sector_view"
    assert payload["version"] == 2
    assert payload["trade_date"] == "2026-09-02"
    assert payload["market_regime"] == "trend"
    assert payload["sector_stage"] == "trend_extension"
    assert payload["source_gate"]["status"] == "available"
    assert payload["research_only"] is True
    assert "action_type" not in payload
    assert "classification" not in payload


def test_sector_view_requires_valid_dates_ids_and_evidence_refs():
    gate = SourceGate(
        gate_id="gate-power-2026-09-02",
        status=EvidenceStatus.AVAILABLE,
        reason="market and sector snapshots are current",
        evidence_refs=("signal:sector-1",),
    )

    with pytest.raises(ValueError, match="trade_date must be an ISO date"):
        SectorView(
            view_id="sector-view-power-2026-09-02",
            thesis_id="thesis-ai-power",
            sector_id="power_equipment",
            version=2,
            trade_date="2026/09/02",
            market_regime="trend",
            sector_stage="trend_extension",
            relative_strength=1.84,
            breadth_evidence=("limit_up_ladder_expanding",),
            core_symbols=("300001.SZ",),
            source_gate=gate,
            evidence_refs=("signal:sector-1",),
            status=DecisionStatus.READY,
            as_of=datetime(2026, 9, 2, 14, 55, tzinfo=UTC),
            generated_at=datetime(2026, 9, 2, 15, 0, tzinfo=UTC),
        )


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_sector_view_rejects_non_finite_relative_strength(value):
    gate = SourceGate(
        gate_id="gate-power-2026-09-02",
        status=EvidenceStatus.AVAILABLE,
        reason="market and sector snapshots are current",
        evidence_refs=("signal:sector-1",),
    )

    with pytest.raises(ValueError, match="relative_strength must be finite"):
        SectorView(
            view_id="sector-view-power-2026-09-02",
            thesis_id="thesis-ai-power",
            sector_id="power_equipment",
            version=2,
            trade_date="2026-09-02",
            market_regime="trend",
            sector_stage="trend_extension",
            relative_strength=value,
            breadth_evidence=("limit_up_ladder_expanding",),
            core_symbols=("300001.SZ",),
            source_gate=gate,
            evidence_refs=("signal:sector-1",),
            status=DecisionStatus.READY,
            as_of=datetime(2026, 9, 2, 14, 55, tzinfo=UTC),
            generated_at=datetime(2026, 9, 2, 15, 0, tzinfo=UTC),
        )

    with pytest.raises(ValueError, match="core_symbols must contain non-empty strings"):
        SectorView(
            view_id="sector-view-power-2026-09-02",
            thesis_id="thesis-ai-power",
            sector_id="power_equipment",
            version=2,
            trade_date="2026-09-02",
            market_regime="trend",
            sector_stage="trend_extension",
            relative_strength=1.84,
            breadth_evidence=("limit_up_ladder_expanding",),
            core_symbols=("",),
            source_gate=gate,
            evidence_refs=("signal:sector-1",),
            status=DecisionStatus.READY,
            as_of=datetime(2026, 9, 2, 14, 55, tzinfo=UTC),
            generated_at=datetime(2026, 9, 2, 15, 0, tzinfo=UTC),
        )
