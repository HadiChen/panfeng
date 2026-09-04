from panfeng.validation.lifecycle import score_lifecycle


def test_lifecycle_requires_oos_evidence_before_active():
    assert (
        score_lifecycle(trades=100, oos_trades=0, max_drawdown=-0.05).status
        == "candidate"
    )
    assert (
        score_lifecycle(trades=100, oos_trades=50, max_drawdown=-0.05).status
        == "active"
    )
    assert (
        score_lifecycle(trades=100, oos_trades=50, max_drawdown=-0.35).status
        == "paused"
    )
