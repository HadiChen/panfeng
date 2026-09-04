from datetime import date

import pytest

from panfeng.validation.evaluation import (
    build_rolling_windows,
    build_train_test_windows,
    evaluate_returns,
)


def test_validation_windows_cover_train_test_and_rolling_segments():
    train, test = build_train_test_windows(
        start=date(2026, 1, 1),
        end=date(2026, 1, 10),
        train_days=4,
        test_days=2,
    )
    rolling = build_rolling_windows(
        start=date(2026, 1, 1),
        end=date(2026, 1, 10),
        train_days=4,
        test_days=2,
        step_days=2,
    )

    assert train.kind == "train"
    assert train.start == date(2026, 1, 1)
    assert train.end == date(2026, 1, 4)
    assert test.kind == "test"
    assert test.start == date(2026, 1, 5)
    assert test.end == date(2026, 1, 6)
    assert [item.label for item in rolling] == ["roll_1", "roll_2", "roll_3"]
    assert rolling[-1].test_end == date(2026, 1, 10)


def test_evaluation_reports_costs_benchmark_limit_rejects_and_trade_quality():
    result = evaluate_returns(
        (0.10, -0.05, 0.02),
        benchmark_returns=(0.03, -0.01, 0.01),
        turnover=1.5,
        commission=12.0,
        stamp_tax=2.0,
        slippage=1.0,
        limit_rejects=2,
        missing_bars=1,
        trade_outcomes=(
            {"net_return": 0.10, "mfe": 0.14, "mae": -0.03},
            {"net_return": -0.05, "mfe": 0.04, "mae": -0.08},
            {"net_return": 0.02, "mfe": 0.03, "mae": -0.01},
        ),
    )

    assert result.trades == 3
    assert result.total_return > 0
    assert result.benchmark_return > 0
    assert result.max_drawdown < 0
    assert result.turnover == 1.5
    assert result.commission == 12.0
    assert result.stamp_tax == 2.0
    assert result.slippage == 1.0
    assert result.limit_rejects == 2
    assert result.mfe == pytest.approx(0.14)
    assert result.mae == pytest.approx(-0.08)
    assert result.consecutive_losses == 1
    assert result.missing_bars == 1
    assert (
        result.confidence_interval[0]
        <= result.win_rate
        <= result.confidence_interval[1]
    )


def test_evaluation_rejects_non_finite_returns():
    with pytest.raises(ValueError):
        evaluate_returns((float("nan"),))
