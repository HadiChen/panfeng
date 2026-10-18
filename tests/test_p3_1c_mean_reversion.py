"""Batch 39 / P3-1c mean-reversion evaluator guards (TODO:734-735)."""

import pytest

from panfeng.strategies.definitions import default_registry
from panfeng.strategies.setup_evaluator import evaluate_setup

T1 = {"sellable_quantity": 100}


def _base_features(**overrides: object) -> dict[str, object]:
    """A compression_turn row that passes every pre-batch-39 required gate."""

    features: dict[str, object] = {
        "close": 10.2,
        "ma5": 10.0,
        "ma20": 9.8,
        "ma60": 9.5,
        "structure_stage": "compression_turn",
        "ma5_slope_pct_5d": 0.5,
        "ma20_slope_pct_5d": 0.2,
        "ma60_slope_pct_5d": -0.1,
        "ma60_slope_pct_5d_prev": -0.3,
        "invalidation_price": 9.0,
        "invalidation_price_prev": 9.0,
        "previous_close": 10.0,
        "sector_stage": "right_side_confirmed",
        "trigger_price": 10.2,
    }
    features.update(overrides)
    return features


def _evaluate(features: dict[str, object]):
    return evaluate_setup("reversal_starter", features, t1_context=T1)


def test_baseline_row_still_signals():
    evaluation = _evaluate(_base_features())
    assert evaluation.status == "signal"
    states = {item["name"]: item["state"] for item in evaluation.conditions}
    assert states["stop_decline_evidence"] == "passed"


def test_stop_decline_requires_close_above_ma5_not_touch():
    # 收盘贴线（close == ma5）不算站回；低点仍下移 → 明确无止跌证据 → reject
    features = _base_features(
        close=10.0, ma5=10.0, invalidation_price=9.0, invalidation_price_prev=9.5
    )
    evaluation = _evaluate(features)
    assert evaluation.status == "reject"
    reasons = list(evaluation.reason_codes)
    assert "condition_failed:stop_decline_evidence" in reasons


def test_stop_decline_floor_holding_saves_the_row():
    # 收盘仍在 MA5 下方，但 20 日收盘低点不再下移且价格在其上 → 证据成立
    features = _base_features(
        close=9.6,
        ma5=10.0,
        invalidation_price=9.0,
        invalidation_price_prev=9.0,
    )
    evaluation = _evaluate(features)
    states = {item["name"]: item["state"] for item in evaluation.conditions}
    assert states["stop_decline_evidence"] == "passed"
    assert evaluation.status == "signal"


def test_stop_decline_missing_evidence_is_unknown_not_reject():
    features = _base_features(close=9.6, ma5=10.0)
    features.pop("invalidation_price_prev")
    evaluation = _evaluate(features)
    states = {item["name"]: item["state"] for item in evaluation.conditions}
    assert states["stop_decline_evidence"] == "unknown"
    assert evaluation.status == "watch"


def test_rsi_bottom_turn_three_states():
    # 触底回升：前值 <35 且当前更高 → supporting passed
    features = _base_features(rsi14=33.0, rsi14_prev=29.0)
    evaluation = _evaluate(features)
    states = {item["name"]: item["state"] for item in evaluation.conditions}
    assert states["rsi_bottom_turn"] == "passed"
    # 缺 RSI = unknown，watch 不 reject
    features = _base_features(rsi14=None)
    evaluation = _evaluate(features)
    states = {item["name"]: item["state"] for item in evaluation.conditions}
    assert states["rsi_bottom_turn"] == "unknown"
    assert evaluation.status == "signal"  # supporting 缺证据不否决


def test_persistent_new_lows_veto_blocks_knife_catching():
    # 低点仍在下移 + 昨收就在下移后的低点之下 → 连续新低，不接刀
    features = _base_features(
        invalidation_price=8.8,
        invalidation_price_prev=9.0,
        previous_close=8.9,
        close=9.2,
        ma5=10.0,
    )
    evaluation = _evaluate(features)
    assert evaluation.status == "reject"
    assert "veto:persistent_new_lows" in evaluation.reason_codes


def test_single_day_new_low_is_not_persistent_veto():
    # 昨收在低点上方（低点下移是历史窗口变化，非昨日新低）→ 不触发本 veto
    features = _base_features(
        invalidation_price=8.8,
        invalidation_price_prev=9.0,
        previous_close=10.0,
    )
    evaluation = _evaluate(features)
    assert "veto:persistent_new_lows" not in evaluation.reason_codes


def test_sector_retreat_veto_remains():
    features = _base_features(sector_stage="retreat")
    evaluation = _evaluate(features)
    assert evaluation.status == "reject"
    assert "veto:sector_retreat" in evaluation.reason_codes


def test_reversal_starter_stays_active_in_registry():
    registry = default_registry()
    definition = registry.latest("reversal_starter")
    assert definition.lifecycle_status == "active"
    required_names = {
        item.name for item in definition.input_requirements if item.role == "required"
    }
    assert "ma5" in required_names
    assert "rsi14_prev" not in required_names  # supporting 输入不进 required


def test_mean_reversion_repair_registered_as_candidate():
    registry = default_registry()
    definition = registry.latest("mean_reversion_repair")
    assert definition.lifecycle_status == "candidate"
    assert definition.is_eligible is False
    assert definition.family == "mean_reversion"


@pytest.mark.parametrize(
    "missing",
    ["ma5", "structure_stage", "invalidation_price"],
)
def test_missing_required_inputs_recorded(missing: str):
    features = _base_features()
    features.pop(missing)
    evaluation = _evaluate(features)
    joined = ",".join(evaluation.reason_codes)
    assert "missing_required" in joined
