"""P0-1 production main chain: indicator/state layer + preopen gate.

Closes two of the remaining P0-1 gaps documented in
``docs/v2/implementation-plan/end-to-end/evidence/p0-1-p0-2-closure/README.md``:

* gap 1 -- ``market_state`` / ``sector_state`` must enter the bundle instead of
  staying hard-coded ``unknown``;
* gap 6 -- the main chain must carry a *time-validity* classification distinct
  from the account-action ``classification``, and the preopen / offline / review
  modes must not emit a ``today_actionable`` (executable) action.
"""

from datetime import datetime, timezone

import pytest

from panfeng.automation.v2_decision import (
    _aggregate_market_state,
    _aggregate_sector_state,
)
from panfeng.automation.v2_pipeline import (
    _market_context_direction,
    build_v2_candidates_from_signal_input,
    run_minimal_v2_pipeline,
)
from panfeng.contracts import (
    CandidateClassification,
    EvidenceStatus,
    SourceGate,
)
from panfeng.risk.action_plan import build_action_plan


def _row(**overrides):
    row = {
        "code": "000603.SZ",
        "name": "sample",
        "trade_date": "2026-09-10",
        "close": 100.0,
        "ma5": 99.0,
        "ma20": 98.0,
        "ma60": 105.0,
        "ma5_slope_pct_5d": 0.2,
        "ma20_slope_pct_5d": 0.0,
        "ma60_slope_pct_5d": -0.1,
        "ma_convergence_score": 2.0,
        "prior_high_20": 103.0,
        "volume_ratio_5": 1.1,
        "structure_trigger_price": 99.0,
        "invalidation_price": 95.0,
        "market_regime": "range",
        "sector_stage": "pre_launch",
        "sector_code": "882001.WI",
        "last_above_intraday_vwap": True,
        "new_low_15m": False,
        "new_low_30m": False,
        "structure_provenance": ["fact:000603.SZ:2026-09-10"],
    }
    row.update(overrides)
    return row


def _gate():
    return SourceGate(
        gate_id="gate",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("source:sample",),
        data_date="2026-09-10",
    )


def test_candidate_carries_indicator_state_and_time_validity_fields():
    candidates = build_v2_candidates_from_signal_input(
        {"mode": "intraday", "rows": [_row()]}
    )
    candidate = candidates[0]
    assert candidate["market_regime"] == "range"
    assert candidate["sector_stage"] == "pre_launch"
    # A same-day mode turns an actionable setup into today_actionable.
    assert (
        candidate["candidate_classification"]
        == CandidateClassification.TODAY_ACTIONABLE.value
    )


def test_preopen_mode_downgrades_time_validity_to_tomorrow_confirm():
    candidates = build_v2_candidates_from_signal_input(
        {"mode": "preopen", "rows": [_row()]}
    )
    candidate = candidates[0]
    assert (
        candidate["candidate_classification"]
        == CandidateClassification.TOMORROW_CONFIRM.value
    )
    assert candidate["candidate_classification"] != (
        CandidateClassification.TODAY_ACTIONABLE.value
    )


def test_offline_mode_downgrades_time_validity_to_tomorrow_confirm():
    candidates = build_v2_candidates_from_signal_input(
        {"mode": "offline", "rows": [_row()]}
    )
    assert (
        candidates[0]["candidate_classification"]
        == CandidateClassification.TOMORROW_CONFIRM.value
    )


def test_missing_mode_fails_closed_to_tomorrow_confirm():
    # No mode at all must not silently become today_actionable.
    candidates = build_v2_candidates_from_signal_input({"rows": [_row()]})
    assert (
        candidates[0]["candidate_classification"]
        == CandidateClassification.TOMORROW_CONFIRM.value
    )


def test_hard_invalidation_is_reject_time_validity():
    candidates = build_v2_candidates_from_signal_input(
        {
            "mode": "intraday",
            "rows": [_row(hard_invalidation=True)],
        }
    )
    assert (
        candidates[0]["candidate_classification"]
        == CandidateClassification.REJECT.value
    )


def test_pipeline_surfaces_provided_market_and_sector_state(tmp_path):
    market_state = {"status": "trend", "trade_date": "2026-09-10"}
    sector_state = {
        "status": "available",
        "trade_date": "2026-09-10",
        "sectors": {"882001.WI": "pre_launch"},
    }
    result = run_minimal_v2_pipeline(
        run_id="run-state",
        trade_date="2026-09-10",
        generated_at=datetime(2026, 9, 10, 10, tzinfo=timezone.utc),
        input_manifest_hash="sha256:" + "a" * 64,
        source_gate=_gate(),
        output_dir=tmp_path,
        candidate_provider=lambda: build_v2_candidates_from_signal_input(
            {"mode": "intraday", "rows": [_row()]}
        ),
        market_state=market_state,
        sector_state=sector_state,
    )
    payload = result.bundle.to_dict()["payload"]
    assert payload["market_state"] == market_state
    assert payload["sector_state"] == sector_state


def test_pipeline_defaults_market_and_sector_state_to_unknown(tmp_path):
    result = run_minimal_v2_pipeline(
        run_id="run-unknown-state",
        trade_date="2026-09-10",
        generated_at=datetime(2026, 9, 10, 10, tzinfo=timezone.utc),
        input_manifest_hash="sha256:" + "b" * 64,
        source_gate=_gate(),
        output_dir=tmp_path,
        candidate_provider=lambda: build_v2_candidates_from_signal_input(
            {"mode": "intraday", "rows": [_row()]}
        ),
    )
    payload = result.bundle.to_dict()["payload"]
    assert payload["market_state"] == {
        "status": "unknown",
        "trade_date": "2026-09-10",
    }
    assert payload["sector_state"] == {
        "status": "unknown",
        "trade_date": "2026-09-10",
    }


def test_aggregate_market_state_from_signal_input_rows():
    rows = [_row(), _row(code="000604.SZ")]
    state = _aggregate_market_state(rows, "2026-09-10")
    assert state == {"status": "range", "trade_date": "2026-09-10"}


def test_aggregate_market_state_fails_closed_without_regime():
    assert _aggregate_market_state([{"code": "x"}], "2026-09-10") == {
        "status": "unknown",
        "trade_date": "2026-09-10",
    }


@pytest.mark.parametrize(
    ("regime", "expected"),
    [
        ("trend", "tailwind"),
        ("range", "neutral"),
        ("weak", "headwind"),
        # 缺证据维持 fail-closed：unknown 不能被当成中性放行。
        ("unknown", "headwind"),
        ("unavailable", "headwind"),
        (None, "headwind"),
    ],
)
def test_market_context_direction_keeps_range_distinguishable(
    regime: object, expected: str
):
    assert _market_context_direction(regime) == expected


def test_aggregate_market_state_reports_per_benchmark_across_markets():
    rows = [
        {"market_regime": "weak", "market_benchmark": "000001.SH"},
        {"market_regime": "range", "market_benchmark": "399006.SZ"},
    ]

    state = _aggregate_market_state(rows, "2026-11-27")

    # 沪指 weak 而创业板 range 是市场状态，不是数据故障：报 mixed 并给出
    # 每个基准的实际档位，读者才看得出到底哪个市场弱。
    assert state["status"] == "mixed"
    assert state["regimes"] == ["range", "weak"]
    assert state["by_benchmark"] == {
        "000001.SH": "weak",
        "399006.SZ": "range",
    }


def test_aggregate_sector_state_carries_per_sector_map():
    state = _aggregate_sector_state([_row()], "2026-09-10")
    assert state["status"] == "available"
    assert state["sectors"] == {"882001.WI": "pre_launch"}


def test_aggregate_sector_state_fails_closed_without_sectors():
    state = _aggregate_sector_state([{"code": "x"}], "2026-09-10")
    assert state["status"] == "unknown"
    assert state["sectors"] == {}


def test_aggregate_sector_state_separates_evidence_gap_from_real_verdict():
    """``not_synchronized`` 是判据结论，``unknown`` 是证据没拿到，两者不能混。

    2026-11-26 实盘样本：7 只 sector=retreat 得到 ``not_synchronized``
    （reason=sector_retreat，真实判据），兴业银行 sector=right_side_confirmed
    却因为所在板块没抓到 probe 得到 ``unknown``。如果把后者也读成"板块不同步"，
    就会把取证链缺口误判成市场结论。
    """

    rows = [
        {
            "code": "600887.SH",
            "sector_code": "881133.TI",
            "sector_stage": "retreat",
            "sector_day_change_pct": 3.2,
            "sector_volume_ratio_5": 1.4,
            "sector_above_ma5": False,
            "sector_distance_ma5_pct": -1.1,
            "sector_sync_status": "not_synchronized",
            "sector_sync_reason_codes": ["sector_retreat"],
        },
        {
            "code": "601166.SH",
            "sector_code": "881155.TI",
            "sector_stage": "right_side_confirmed",
            "sector_day_change_pct": -0.9,
            "sector_volume_ratio_5": 0.8,
            "sector_above_ma5": True,
            "sector_distance_ma5_pct": 0.3,
            "sector_sync_status": "unknown",
            "sector_sync_reason_codes": ["sector_intraday_probe_missing"],
        },
    ]

    state = _aggregate_sector_state(rows, "2026-11-26")

    assert state["sectors"] == {
        "881133.TI": "retreat",
        "881155.TI": "right_side_confirmed",
    }
    strength = state["strength"]
    assert isinstance(strength, dict)
    sync = state["sync"]
    assert isinstance(sync, dict)
    evidence = state["sync_evidence"]
    assert isinstance(evidence, dict)
    # 板块档位是均线口径、天生滞后，当日强度必须单独留痕才能解释"为什么不认"。
    assert strength["881133.TI"] == {
        "day_change_pct": 3.2,
        "volume_ratio_5": 1.4,
        "above_ma5": False,
        "distance_ma5_pct": -1.1,
    }
    assert sync["881133.TI"]["status"] == "not_synchronized"
    assert sync["881133.TI"]["reason_codes"] == ["sector_retreat"]
    assert sync["881155.TI"]["status"] == "unknown"
    # 一个板块有真实结论、一个缺证据 → partial，而不是 available 或 unavailable
    assert evidence["status"] == "partial"
    assert evidence["resolved_sectors"] == 1
    assert evidence["total_sectors"] == 2
    assert evidence["missing_probe"] == ["881155.TI"]
    assert "invalid_probe" not in evidence


def test_aggregate_sector_state_marks_all_missing_probes_as_unavailable():
    rows = [
        {
            "sector_code": "881162.TI",
            "sector_stage": "right_side_confirmed",
            "sector_sync_status": "unknown",
            "sector_sync_reason_codes": ["core_intraday_probe_missing"],
        },
        {
            "sector_code": "881273.TI",
            "sector_stage": "right_side_confirmed",
            "sector_sync_status": "unknown",
            "sector_sync_reason_codes": ["probe_window_mismatch"],
        },
    ]

    state = _aggregate_sector_state(rows, "2026-11-26")

    evidence = state["sync_evidence"]
    assert isinstance(evidence, dict)
    assert evidence["status"] == "unavailable"
    assert evidence["resolved_sectors"] == 0
    # probe 抓到了但不可消费，与"根本没抓到"要分开：前者是数据质量问题。
    assert evidence["missing_probe"] == ["881162.TI"]
    assert evidence["invalid_probe"] == ["881273.TI"]
    # 没有强度字段时不写空壳，避免报告把"未取证"渲染成 0。
    assert "strength" not in state


def test_aggregate_sector_state_marks_resolved_sync_as_available():
    rows = [
        {
            "sector_code": "881133.TI",
            "sector_stage": "retreat",
            "sector_sync_status": "not_synchronized",
            "sector_sync_reason_codes": ["sector_or_core_intraday_weakness"],
        }
    ]

    state = _aggregate_sector_state(rows, "2026-11-26")

    evidence = state["sync_evidence"]
    assert isinstance(evidence, dict)
    assert evidence["status"] == "available"
    assert evidence["resolved_sectors"] == 1
    assert "missing_probe" not in evidence
    assert "invalid_probe" not in evidence


def _action_plan_kwargs(**overrides):
    kwargs = {
        "action": "open",
        "classification": "starter_only",
        "entry_band": (98.0, 102.0),
        "no_chase": False,
        "pressure": 103.0,
        "invalidation": 95.0,
        "position_precondition": "flat_or_budget_confirmed",
        "evidence_refs": ("evidence:sample",),
        "generated_at": datetime(2026, 9, 10, 10, tzinfo=timezone.utc),
        "as_of": datetime(2026, 9, 10, 10, tzinfo=timezone.utc),
        "source": "test",
        "data_date": "2026-09-10",
        "confidence": 1.0,
    }
    kwargs.update(overrides)
    return kwargs


def test_action_plan_today_actionable_is_executable():
    plan = build_action_plan(
        **_action_plan_kwargs(
            candidate_classification=CandidateClassification.TODAY_ACTIONABLE.value
        )
    )
    assert plan.executable is True
    assert "candidate_not_today_actionable" not in plan.reason_codes


def test_action_plan_non_today_classification_blocks_execution():
    plan = build_action_plan(
        **_action_plan_kwargs(
            candidate_classification=CandidateClassification.TOMORROW_CONFIRM.value
        )
    )
    assert plan.executable is False
    assert "candidate_not_today_actionable" in plan.reason_codes


def test_action_plan_no_time_classification_leaves_executable_untouched():
    # Legacy callers that never pass the dimension keep prior behavior.
    plan = build_action_plan(**_action_plan_kwargs())
    assert plan.executable is True


def test_aggregate_sector_state_lands_strength_observation():
    """R-4：板块强度观测必须聚合落盘；全缺失时不写占位值。

    这是 ``sector_state.strength`` 的真实落盘链路：signal_input 行带 4 个
    ``sector_*`` 观测字段 → ``_aggregate_sector_state`` 聚合成按板块索引的
    ``strength``。dashboard 投影层优先读这一段（而非从候选行反推）。
    """

    rows = [
        _row(
            sector_code="881133.TI",
            sector_stage="retreat",
            sector_day_change_pct=8.37,
            sector_volume_ratio_5=1.62,
            sector_above_ma5=True,
            sector_distance_ma5_pct=4.21,
        )
    ]
    state = _aggregate_sector_state(rows, "2026-09-10")
    strength = state["strength"]
    assert isinstance(strength, dict)
    landed = strength["881133.TI"]
    assert isinstance(landed, dict)
    assert landed == {
        "day_change_pct": 8.37,
        "volume_ratio_5": 1.62,
        "above_ma5": True,
        "distance_ma5_pct": 4.21,
    }
    # 观测全缺 = 未取证，严禁写 0 / False 占位。
    blank = _aggregate_sector_state(
        [_row(sector_code="881155.TI", sector_stage="retreat")], "2026-09-10"
    )
    assert "strength" not in blank
