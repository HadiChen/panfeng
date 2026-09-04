from panfeng.contracts import SetupType
from panfeng.strategies.setup_evaluator import SETUP_SPECS, evaluate_setup


def _features():
    return {
        "close": 100.0,
        "ma5": 99.0,
        "ma20": 98.0,
        "ma60": 95.0,
        "structure_stage": "prelaunch_turn",
        "intraday_vwap": 99.0,
        "market_context_direction": "tailwind",
        "trigger_price": 100.0,
        "invalidation_price": 95.0,
    }


def test_all_required_setups_declare_required_supporting_and_veto_fields():
    assert set(SETUP_SPECS) == set(SetupType) - {SetupType.UNKNOWN}
    assert all(
        spec.required or spec.setup is SetupType.WATCH_OR_REJECT
        for spec in SETUP_SPECS.values()
    )
    assert all(
        spec.required + spec.supporting + spec.veto for spec in SETUP_SPECS.values()
    )


def test_setup_evaluator_returns_signal_with_levels_and_t1_context():
    result = evaluate_setup(
        SetupType.REVERSAL_STARTER, _features(), t1_context={"sellable_quantity": 500}
    )
    assert result.has_signal
    assert result.trigger_price == 100.0
    assert result.invalidation_price == 95.0
    assert result.no_chase is False


def test_missing_core_or_t1_and_chase_fail_closed():
    result = evaluate_setup(
        SetupType.MA_PULLBACK_CONFIRM,
        {"close": 110.0, "ma5": 99.0, "ma20": 98.0, "trigger_price": 100.0},
        t1_context=None,
    )
    assert result.status == "reject"
    assert "t1_context_missing" in result.reason_codes
    assert result.no_chase is True


def test_veto_field_downgrades_setup():
    features = _features() | {"risk_veto": True}
    result = evaluate_setup(
        SetupType.REVERSAL_STARTER, features, t1_context={"sellable_quantity": 0}
    )
    assert result.status == "reject"
    assert "veto:risk_veto" in result.reason_codes
