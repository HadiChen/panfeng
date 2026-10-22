from panfeng.validation.lifecycle import LifecyclePolicy, score_lifecycle
import pytest


def test_lifecycle_requires_oos_evidence_before_active():
    assert (
        score_lifecycle(trades=100, oos_trades=0, max_drawdown=-0.05).status
        == "candidate"
    )
    assert (
        score_lifecycle(
            trades=100,
            oos_trades=50,
            paper_trades=0,
            max_drawdown=-0.05,
        ).status
        == "candidate"
    )
    assert (
        score_lifecycle(
            trades=100,
            oos_trades=50,
            paper_trades=20,
            profitable_samples=3,
            max_drawdown=-0.05,
        ).status
        == "active"
    )
    assert (
        score_lifecycle(
            trades=100,
            oos_trades=50,
            paper_trades=20,
            profitable_samples=3,
            max_drawdown=-0.35,
        ).status
        == "paused"
    )


def test_lifecycle_uses_configured_evidence_and_can_retire():
    policy = LifecyclePolicy(
        min_backtest_trades=50,
        min_oos_trades=20,
        min_paper_trades=10,
        min_profitable_samples=2,
        active_drawdown_limit=-0.10,
        downgrade_drawdown_limit=-0.20,
        pause_drawdown_limit=-0.30,
        retire_drawdown_limit=-0.50,
        retire_false_positive_rate=0.60,
    )

    assert (
        score_lifecycle(
            strategy_id="ma5_pullback_right_side",
            strategy_version="1.0.0",
            market_regime="trend",
            sector_stage="right_side_confirmed",
            setup="reversal_starter",
            position="starter",
            trades=100,
            oos_trades=50,
            paper_trades=20,
            profitable_samples=1,
            max_drawdown=-0.05,
            false_positive_rate=0.10,
            policy=policy,
        ).status
        == "candidate"
    )
    assert (
        score_lifecycle(
            strategy_id="ma5_pullback_right_side",
            strategy_version="1.0.0",
            market_regime="trend",
            sector_stage="right_side_confirmed",
            setup="reversal_starter",
            position="starter",
            trades=100,
            oos_trades=50,
            paper_trades=20,
            profitable_samples=3,
            max_drawdown=-0.05,
            false_positive_rate=0.10,
            policy=policy,
        ).status
        == "active"
    )
    assert (
        score_lifecycle(
            strategy_id="ma5_pullback_right_side",
            strategy_version="1.0.0",
            market_regime="trend",
            sector_stage="right_side_confirmed",
            setup="reversal_starter",
            position="starter",
            trades=100,
            oos_trades=50,
            paper_trades=20,
            profitable_samples=3,
            max_drawdown=-0.25,
            false_positive_rate=0.10,
            policy=policy,
        ).status
        == "downgraded"
    )
    assert (
        score_lifecycle(
            strategy_id="ma5_pullback_right_side",
            strategy_version="1.0.0",
            market_regime="trend",
            sector_stage="right_side_confirmed",
            setup="reversal_starter",
            position="starter",
            trades=100,
            oos_trades=50,
            paper_trades=20,
            profitable_samples=3,
            max_drawdown=-0.35,
            false_positive_rate=0.10,
            policy=policy,
        ).status
        == "paused"
    )
    assert (
        score_lifecycle(
            strategy_id="ma5_pullback_right_side",
            strategy_version="1.0.0",
            market_regime="trend",
            sector_stage="right_side_confirmed",
            setup="reversal_starter",
            position="starter",
            trades=100,
            oos_trades=50,
            paper_trades=20,
            profitable_samples=3,
            max_drawdown=-0.55,
            false_positive_rate=0.70,
            policy=policy,
        ).status
        == "retired"
    )


@pytest.mark.parametrize("max_drawdown", [float("nan"), float("inf"), 0.01])
def test_lifecycle_rejects_invalid_drawdown_instead_of_promoting(max_drawdown):
    with pytest.raises(ValueError, match="max_drawdown"):
        score_lifecycle(
            trades=100,
            oos_trades=50,
            paper_trades=20,
            profitable_samples=3,
            max_drawdown=max_drawdown,
        )


def test_lifecycle_rejects_misordered_policy_thresholds():
    with pytest.raises(ValueError, match="ordered"):
        score_lifecycle(
            trades=100,
            oos_trades=50,
            paper_trades=20,
            profitable_samples=3,
            max_drawdown=-0.05,
            policy=LifecyclePolicy(
                active_drawdown_limit=-0.30,
                downgrade_drawdown_limit=-0.20,
            ),
        )
