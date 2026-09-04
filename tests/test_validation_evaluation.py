import pytest
from panfeng.validation.evaluation import evaluate_returns


def test_evaluation_reports_return_drawdown_turnover_and_interval():
    result = evaluate_returns((0.1, -0.05, 0.02), turnover=1.5, missing_bars=1)
    assert result.trades == 3
    assert result.total_return > 0
    assert result.max_drawdown < 0
    assert result.turnover == 1.5
    assert (
        result.confidence_interval[0]
        <= result.win_rate
        <= result.confidence_interval[1]
    )


def test_evaluation_rejects_non_finite_returns():
    with pytest.raises(ValueError):
        evaluate_returns((float("nan"),))
