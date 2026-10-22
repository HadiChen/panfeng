"""P2-5 acceptance: research-layer boundaries, narratives, behavioral
reminders, and persistence.

Pins the TODO P2-5 discipline:

- the research layer only answers "what to look at and for how long": its
  module never imports strategy/portfolio/execution/risk machinery, and
  narrative/industry-tag data cannot move a hard action.
- funds/news/earnings narratives without source + published_at + impact_path
  are forced ``unverified`` and can never promote a signal stage.
- industry tags only select research questions / falsification templates.
- missing macro material lowers narrative confidence only -- it never blocks a
  core setup (proved by hard-action invariance).
- the four acceptance scenarios: strong industry + weak stock, loud but
  unverifiable news, strong structure + retreating sector, long-cycle thesis +
  short-term overheating.
- behavioral reminders are deterministic, carry the four required display
  pieces, and never change actions.
"""

from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from panfeng.contracts import DecisionStatus, EvidenceStatus, SourceGate
from panfeng.research import (
    INDUSTRY_RESEARCH_TEMPLATES,
    NARRATIVE_UNVERIFIED,
    ResearchNarrative,
    ResearchThesis,
    SectorView,
    behavioral_reminders,
    build_sector_view,
    industry_template,
    narrative_confidence,
    narrative_promotes_stage,
)
from panfeng.regime.sector_stage import classify_sector_stage
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.strategies.setup_evaluator import SetupType, evaluate_setup

_RESEARCH_MODULE = Path(__file__).resolve().parents[1] / "panfeng" / "research.py"
_CREATED = datetime(2026, 10, 14, 3, 0, tzinfo=timezone.utc)


# --------------------------------------------------------------------------
# Layer boundary: research never reaches execution machinery
# --------------------------------------------------------------------------


def test_research_module_imports_no_execution_machinery():
    tree = ast.parse(_RESEARCH_MODULE.read_text(encoding="utf-8"))
    forbidden = ("strategies", "portfolio", "risk", "reports", "dashboard")
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            root = (
                node.module.split(".")[1]
                if node.module.startswith("panfeng.")
                else None
            )
            assert root not in forbidden, f"research.py imports panfeng.{node.module}"
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = (
                    alias.name.split(".")[1]
                    if alias.name.startswith("panfeng.")
                    else None
                )
                assert root not in forbidden, f"research.py imports {alias.name}"


# --------------------------------------------------------------------------
# Narratives: verification is computed, not self-reported
# --------------------------------------------------------------------------


def _narrative(**overrides: Any) -> ResearchNarrative:
    fields: dict[str, Any] = dict(
        narrative_id="narrative:1",
        kind="news",
        direction="bullish",
        subject="000426.SZ",
        summary="大额订单公告",
        source="交易所公告",
        published_at="2026-10-13T09:00:00+00:00",
        impact_path="订单 -> 收入确认 -> 业绩",
        created_at=_CREATED,
        evidence_refs=("research:news-1",),
    )
    fields.update(overrides)
    return ResearchNarrative(**fields)


def test_narrative_with_full_traceability_is_verified():
    narrative = _narrative()
    assert narrative.status == "verified"
    assert narrative_promotes_stage(narrative) is True


@pytest.mark.parametrize("missing", ["source", "published_at", "impact_path"])
def test_narrative_missing_any_traceability_is_forced_unverified(missing):
    narrative = _narrative(**{missing: None})
    # 状态不是自报的：调用方声称 verified 也没用
    assert narrative.status == NARRATIVE_UNVERIFIED
    assert narrative_promotes_stage(narrative) is False


def test_unverified_narrative_cannot_promote_signal_stage():
    narrative = _narrative(source=None)
    base = _reclaim_features()
    # 叙述字段（即使 verified）也不是求值器输入：它进不了任何必需条件。
    # unverified 的叙述更不可能把 watch 变成 signal —— 提升通道在合同层封死。
    with_narrative = {
        **base,
        "narrative_direction": narrative.direction,
        "narrative_status": narrative.status,
    }
    left = evaluate_setup(
        SetupType.MA20_SUPPORT_RECLAIM,
        base,
        t1_context={"sellable_quantity": 100},
    )
    right = evaluate_setup(
        SetupType.MA20_SUPPORT_RECLAIM,
        with_narrative,
        t1_context={"sellable_quantity": 100},
    )
    assert narrative_promotes_stage(narrative) is False
    assert left.status == right.status
    assert left.reason_codes == right.reason_codes


# --------------------------------------------------------------------------
# Industry tags: template selectors only
# --------------------------------------------------------------------------


def test_industry_templates_cover_four_tags_and_reject_unknown():
    for tag in ("technology", "pharma", "consumer", "cyclical"):
        template = industry_template(tag)
        assert template["research_questions"]
        assert template["falsification_templates"]
    assert set(INDUSTRY_RESEARCH_TEMPLATES) == {
        "technology",
        "pharma",
        "consumer",
        "cyclical",
    }
    with pytest.raises(ValueError, match="unknown industry tag"):
        industry_template("crypto")


def test_industry_tag_never_enters_setup_evaluation():
    template = industry_template("technology")
    base = _reclaim_features()
    # 行业标签与其研究模板一起塞进 features：必需条件/否决/硬动作不变
    with_tag = {
        **base,
        "industry_tag": "technology",
        "industry_research_questions": list(template["research_questions"]),
    }
    left = evaluate_setup(
        SetupType.MA20_SUPPORT_RECLAIM,
        base,
        t1_context={"sellable_quantity": 100},
    )
    right = evaluate_setup(
        SetupType.MA20_SUPPORT_RECLAIM,
        with_tag,
        t1_context={"sellable_quantity": 100},
    )
    assert left.status == right.status
    assert left.reason_codes == right.reason_codes
    assert left.trigger_price == right.trigger_price
    assert left.invalidation_price == right.invalidation_price


# --------------------------------------------------------------------------
# Macro missing: narrative confidence only
# --------------------------------------------------------------------------


def test_macro_missing_lowers_confidence_not_direction():
    assert narrative_confidence(0.8, macro_available=True) == 0.8
    assert narrative_confidence(0.8, macro_available=False) == 0.4
    with pytest.raises(ValueError):
        narrative_confidence(1.5, macro_available=True)


def test_macro_narrative_presence_does_not_change_hard_actions():
    base = _reclaim_features()
    with_macro = {
        **base,
        "macro_narrative": "宽松周期",
        "macro_confidence": narrative_confidence(0.8, macro_available=False),
    }
    left = evaluate_setup(
        SetupType.MA20_SUPPORT_RECLAIM,
        base,
        t1_context={"sellable_quantity": 100},
    )
    right = evaluate_setup(
        SetupType.MA20_SUPPORT_RECLAIM,
        with_macro,
        t1_context={"sellable_quantity": 100},
    )
    assert left.status == right.status
    assert left.reason_codes == right.reason_codes
    assert left.trigger_price == right.trigger_price
    assert left.invalidation_price == right.invalidation_price


# --------------------------------------------------------------------------
# Behavioral reminders: deterministic, four-piece display, action-neutral
# --------------------------------------------------------------------------


def test_behavioral_reminders_trigger_deterministically():
    reminders = behavioral_reminders(
        position_actions=[
            {
                "symbol": "000426.SZ",
                "action_type": "open",
                "invalidation_breached": True,
            }
        ],
        candidates=[
            {
                "candidate_id": "cand:1",
                "acceleration_risk": "suspected",
                "reason_codes": ["price_extended_no_chase"],
            }
        ],
        conflict_resolutions=[{"conflict_id": "c:1"}],
    )
    kinds = {item["kind"] for item in reminders}
    assert {"recency_bias", "fomo_risk", "loss_aversion", "confirmation_bias"} <= kinds
    for reminder in reminders:
        # 四件套必须齐全：证据、反证、失效位、次日计划
        for key in (
            "evidence",
            "counter_evidence",
            "invalidation_ref",
            "next_day_plan_ref",
        ):
            assert reminder[key], (reminder["kind"], key)


def test_behavioral_reminders_empty_when_no_triggers():
    assert (
        behavioral_reminders(
            position_actions=[{"symbol": "000426.SZ", "action_type": "open"}],
            candidates=[{"candidate_id": "cand:1"}],
            conflict_resolutions=[],
        )
        == ()
    )


def test_reminder_construction_rejects_missing_display_pieces():
    from panfeng.research import _reminder

    with pytest.raises(ValueError, match="missing display"):
        _reminder("fomo_risk", "trigger", evidence="e", counter_evidence="c")


# --------------------------------------------------------------------------
# Persistence
# --------------------------------------------------------------------------


def _thesis(version: int = 1) -> ResearchThesis:
    return ResearchThesis(
        thesis_id="thesis:tech-2026q4",
        version=version,
        title="科技板块四季度的主升级周期",
        scope="sector:technology",
        horizon="swing",
        assumptions=("主升级周期延续",),
        invalidation_conditions=("连续两季收入低于预期",),
        status=DecisionStatus.READY,
        created_at=_CREATED,
        evidence_refs=("research:macro-1",),
    )


def _sector_view(thesis_id: str = "thesis:tech-2026q4") -> SectorView:
    gate = SourceGate(
        gate_id="gate:sector",
        status=EvidenceStatus.AVAILABLE,
        reason="sector sources available",
        evidence_refs=("source-history:sector",),
    )
    return build_sector_view(
        view_id="view:sector:2026-10-14",
        thesis_id=thesis_id,
        sector_id="sector:technology",
        version=1,
        trade_date="2026-10-14",
        market_regime=None,
        sector_stage="pre_launch",
        relative_strength=1.8,
        breadth_evidence=(),
        core_symbols=("000426.SZ",),
        source_gate=gate,
        evidence_refs=("research:sector-1",),
        status=DecisionStatus.READY,
        as_of=_CREATED,
        generated_at=_CREATED,
    )


def test_research_thesis_persists_and_versions_round_trip(tmp_path):
    with DuckDBStore(tmp_path / "panfeng.duckdb") as store:
        store.record_research_thesis(_thesis(1).to_dict())
        store.record_research_thesis(_thesis(2).to_dict())
        latest = store.read_research_thesis(thesis_id="thesis:tech-2026q4")
        assert latest is not None
        assert latest["version"] == 2
        assert latest["assumptions"] == ["主升级周期延续"]
        assert latest["research_only"] is True
        first = store.read_research_thesis(thesis_id="thesis:tech-2026q4", version=1)
        assert first is not None
        assert first["invalidation_conditions"] == ["连续两季收入低于预期"]
        # 同一版本不同内容 = 冲突重写，必须拒绝
        from panfeng.research import ResearchThesis as _RT

        tampered = _RT(
            thesis_id="thesis:tech-2026q4",
            version=1,
            title="被篡改的标题",
            scope="sector:technology",
            horizon="swing",
            assumptions=("不同的假设",),
            invalidation_conditions=("不同的证伪条件",),
            status=DecisionStatus.READY,
            created_at=_CREATED,
            evidence_refs=("research:macro-1",),
        )
        with pytest.raises(ValueError, match="rewrite conflict"):
            store.record_research_thesis(tampered.to_dict())


def test_sector_view_persists_with_unknown_defaults(tmp_path):
    view = _sector_view()
    payload = view.to_dict()
    # 缺失的市场状态在 builder 里降级为 unknown，不猜测
    assert payload["market_regime"] == "unknown"
    with DuckDBStore(tmp_path / "panfeng.duckdb") as store:
        store.record_research_thesis(_thesis().to_dict())
        store.record_sector_view(payload)
        loaded = store.read_sector_view(view_id="view:sector:2026-10-14")
        assert loaded is not None
        assert loaded["sector_stage"] == "pre_launch"
        assert loaded["relative_strength"] == pytest.approx(1.8)
        assert loaded["source_gate"]["gate_id"] == "gate:sector"
        assert loaded["core_symbols"] == ["000426.SZ"]


# --------------------------------------------------------------------------
# Acceptance scenarios
# --------------------------------------------------------------------------


def _reclaim_features(**overrides) -> dict:
    features = {
        "close": 10.0,
        "ma5": 9.9,
        "ma20": 9.95,
        "ma60": 10.5,
        "ma20_slope_pct_5d": 0.5,
        "intraday_vwap": 9.9,
        "last_above_intraday_vwap": True,
        "above_vwap": True,
        "new_low_15m": False,
        "new_low_30m": False,
        "sector_stage": "pre_launch",
        "volume_price_state": "pullback_volume_ok",
        "invalidation_price": 9.0,
        "trigger_price": 10.0,
    }
    features.update(overrides)
    return features


def test_scenario_strong_industry_weak_stock_still_rejected():
    # 行业逻辑强（verified bullish 叙述在场），但个股价格已跌破失效位：
    # REVERSAL_STARTER 的价格否决照常触发，研究层再强也不能改写。
    narrative = _narrative()  # verified bullish
    assert narrative_promotes_stage(narrative) is True
    evaluation = evaluate_setup(
        SetupType.REVERSAL_STARTER,
        {
            "close": 10.0,
            "ma5": 9.9,
            "ma20": 9.95,
            "ma60": 10.5,
            "ma5_slope_pct_5d": 0.4,
            "ma20_slope_pct_5d": 0.1,
            "ma60_slope_pct_5d": -0.2,
            "structure_stage": "compression_turn",
            "sector_stage": "pre_launch",
            "invalidation_price": 11.0,  # close (10.0) 已在失效位之下
            "trigger_price": 10.0,
            "intraday_vwap": 9.9,
            "last_above_intraday_vwap": True,
            "new_low_15m": False,
            "new_low_30m": False,
        },
        t1_context={"sellable_quantity": 100},
    )
    assert evaluation.status == "reject"
    assert "veto:price_below_invalidation" in evaluation.reason_codes


def test_scenario_loud_news_unverifiable_never_promotes():
    narrative = _narrative(source=None, published_at=None, impact_path=None)
    assert narrative.status == NARRATIVE_UNVERIFIED
    assert narrative_promotes_stage(narrative) is False


def test_scenario_strong_structure_retreating_sector_is_vetoed():
    evaluation = evaluate_setup(
        SetupType.MA20_SUPPORT_RECLAIM,
        _reclaim_features(sector_stage="retreat"),
        t1_context={"sellable_quantity": 100},
    )
    assert evaluation.status == "reject"
    assert any(reason.startswith("veto:") for reason in evaluation.reason_codes)


def test_scenario_long_cycle_thesis_short_term_overheat():
    import pandas as pd

    # 长周期 thesis 成立（研究层保留），但板块短期过热：extension >= 10%
    row = pd.Series(
        {
            "close": 115.0,
            "ma5": 112.0,
            "ma20": 100.0,
            "relative_strength": 5.0,
            "rsi14": 85.0,
        }
    )
    assert classify_sector_stage(row) == "acceleration_climax"
    # 过热阶段不在 REVERSAL_STARTER 的合法 stage 集内：结构再强也不是 signal
    evaluation = evaluate_setup(
        SetupType.REVERSAL_STARTER,
        {
            "close": 115.0,
            "ma5": 112.0,
            "ma20": 100.0,
            "ma60": 105.0,
            "ma5_slope_pct_5d": 2.0,
            "ma20_slope_pct_5d": 1.0,
            "ma60_slope_pct_5d": 0.5,
            "structure_stage": "acceleration_climax",
            "sector_stage": "right_side_confirmed",
            "invalidation_price": 110.0,
            "trigger_price": 115.0,
            "intraday_vwap": 112.0,
            "last_above_intraday_vwap": True,
            "new_low_15m": False,
            "new_low_30m": False,
        },
        t1_context={"sellable_quantity": 100},
    )
    assert evaluation.status != "signal"


def test_unknown_acceleration_risk_does_not_trigger_recency_bias():
    # "unknown" 是"未评估"（证据缺失），不能被读成加速风险信号 ——
    # 缺失证据不产生行为结论。
    reminders = behavioral_reminders(
        position_actions=[],
        candidates=[
            {"candidate_id": "cand:1", "acceleration_risk": "unknown"},
            {"candidate_id": "cand:2", "acceleration_risk": "none"},
        ],
        conflict_resolutions=[],
    )
    assert reminders == ()
    # 明确的风险读数才触发
    confirmed = behavioral_reminders(
        position_actions=[],
        candidates=[{"candidate_id": "cand:1", "acceleration_risk": "confirmed"}],
        conflict_resolutions=[],
    )
    assert [item["kind"] for item in confirmed] == ["recency_bias"]


def test_behavioral_reminders_tolerate_none_reason_codes_and_missing_ids():
    reminders = behavioral_reminders(
        position_actions=[{"symbol": "000426.SZ"}],
        candidates=[{"candidate_id": None, "reason_codes": None}],
        conflict_resolutions=None,
    )
    # None 字段与缺失键都不能崩；无触发即为空
    assert reminders == ()
