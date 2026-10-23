"""Rotation family Task 7: index-level rotation replayer semantics."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from panfeng.strategies.rotation import (
    IndustryRotationReplayer,
    RotationReplayConfig,
)

DAYS = [date(2026, 1, 2) + timedelta(days=index) for index in range(60)]


def _closes(*, drift_a: float, drift_b: float) -> dict[str, dict[date, float]]:
    return {
        "881001.TI": {day: 1000.0 + drift_a * index for index, day in enumerate(DAYS)},
        "881002.TI": {day: 1000.0 + drift_b * index for index, day in enumerate(DAYS)},
    }


def _schedule(day: date, codes: list[str]) -> dict[date, list[str]]:
    return {day: codes}


def test_top_n_rebalance_moves_into_leader():
    closes = _closes(drift_a=1.0, drift_b=-1.0)
    schedule = {DAYS[0]: ["881001.TI"], DAYS[20]: ["881002.TI"]}
    result = IndustryRotationReplayer(RotationReplayConfig(rebalance_every=20)).replay(
        trade_days=DAYS, closes=closes, ranking_schedule=schedule
    )
    buys = [t for t in result.trades if t["side"] == "buy"]
    sells = [t for t in result.trades if t["side"] == "sell"]
    assert buys[0]["thscode"] == "881001.TI"
    assert sells[0]["thscode"] == "881001.TI"
    assert buys[1]["thscode"] == "881002.TI"
    assert result.turnover > 0
    assert result.max_drawdown >= 0.0


def test_missing_close_skips_without_crash():
    closes = _closes(drift_a=1.0, drift_b=1.0)
    del closes["881001.TI"][DAYS[5]]  # 持仓期间某日收盘价缺失
    result = IndustryRotationReplayer(RotationReplayConfig(rebalance_every=20)).replay(
        trade_days=DAYS,
        closes=closes,
        ranking_schedule=_schedule(DAYS[0], ["881001.TI"]),
    )
    assert any(item["reason"] == "no_closes" for item in result.skipped)
    # 无收盘价可标记的日子不计入权益曲线，不插值
    assert all(day != DAYS[5] for day, _ in result.equity_curve)


def test_buy_skipped_when_rebalance_day_close_missing():
    closes = _closes(drift_a=1.0, drift_b=1.0)
    del closes["881001.TI"][DAYS[0]]
    result = IndustryRotationReplayer(RotationReplayConfig(rebalance_every=20)).replay(
        trade_days=DAYS,
        closes=closes,
        ranking_schedule=_schedule(DAYS[0], ["881001.TI"]),
    )
    # fail-closed：缺收盘价则整个再平衡被拦下，绝不部分成交
    assert any(
        item["reason"] == "rebalance_blocked_missing_close" for item in result.skipped
    )
    assert result.trades == ()


def test_survivor_is_reweighted_not_augmented():
    # 上期领涨的存续标的在下次再平衡时必须被减仓回等权，
    # 而不是保留旧仓位还叠加买入。
    closes = _closes(drift_a=1.0, drift_b=1.0)
    schedule = {DAYS[0]: ["881001.TI"], DAYS[20]: ["881001.TI", "881002.TI"]}
    result = IndustryRotationReplayer(RotationReplayConfig(rebalance_every=20)).replay(
        trade_days=DAYS,
        closes=closes,
        ranking_schedule=schedule,
    )
    sells_on_day20 = [
        t
        for t in result.trades
        if t["side"] == "sell"
        and t["thscode"] == "881001.TI"
        and t["trade_date"] == DAYS[20].isoformat()
    ]
    assert sells_on_day20, "overweight survivor must be trimmed back to equal weight"
    day20_buys = {
        t["thscode"]
        for t in result.trades
        if t["side"] == "buy" and t["trade_date"] == DAYS[20].isoformat()
    }
    assert day20_buys == {"881002.TI"}


def test_config_validation():
    with pytest.raises(ValueError):
        IndustryRotationReplayer(RotationReplayConfig(top_n=0))
    with pytest.raises(ValueError):
        IndustryRotationReplayer(RotationReplayConfig(rebalance_every=0))
    with pytest.raises(ValueError):
        IndustryRotationReplayer(RotationReplayConfig(initial_cash=0))


def test_scope_note_declares_non_tradable_anchor():
    closes = _closes(drift_a=1.0, drift_b=1.0)
    result = IndustryRotationReplayer(RotationReplayConfig()).replay(
        trade_days=DAYS,
        closes=closes,
        ranking_schedule=_schedule(DAYS[0], ["881001.TI"]),
    )
    assert "not tradable" in result.to_dict()["scope_note"]
