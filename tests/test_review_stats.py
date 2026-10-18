"""P2-7 统计聚合层测试（TODO 679-682 行）。

数值期望值由测试内独立参考实现复算，不复述被测实现。
"""

from __future__ import annotations

from typing import Any

import pytest

from panfeng.reports.review_stats import build_review_statistics


def _candidate(
    code: str,
    *,
    trade_date: str,
    setup_type: str = "prelaunch_turn",
    structure_stage: str = "prelaunch_turn",
    current_price: float = 10.0,
    entry_band: dict[str, float] | None = None,
) -> dict[str, Any]:
    row = {
        "object_type": "signal_candidate",
        "code": code,
        "trade_date": trade_date,
        "strategy_id": "trend_v2",
        "setup_type": setup_type,
        "structure_stage": structure_stage,
        "classification": "watch_only",
        "current_price": current_price,
        "reason_codes": [],
        "evidence": [],
    }
    if entry_band is not None:
        row["entry_band"] = entry_band
    return row


def _bar(
    trade_date: str, *, open_: float, high: float, low: float, close: float
) -> dict[str, Any]:
    return {
        "trade_date": trade_date,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "source": "hithink",
        "adjust": "qfq",
    }


CALENDAR = [
    "2026-10-09",
    "2026-10-12",
    "2026-10-13",
    "2026-10-14",
    "2026-10-15",
    "2026-10-16",
    "2026-10-19",
    "2026-10-20",
]

BARS = {
    "000426.SZ": [
        _bar("2026-10-09", open_=10.0, high=10.2, low=9.8, close=10.0),
        _bar("2026-10-12", open_=10.0, high=10.6, low=9.9, close=10.4),
        _bar("2026-10-13", open_=10.5, high=10.8, low=10.1, close=10.3),
        _bar("2026-10-14", open_=10.4, high=11.0, low=10.0, close=10.9),
        _bar("2026-10-15", open_=11.0, high=11.2, low=10.6, close=10.7),
        _bar("2026-10-16", open_=10.8, high=11.1, low=10.5, close=11.0),
        _bar("2026-10-19", open_=11.0, high=11.5, low=10.8, close=11.2),
        _bar("2026-10-20", open_=11.2, high=11.6, low=11.0, close=11.4),
    ]
}


def _report(trade_date: str, candidates: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "report_type": "v2_close_report",
        "trade_date": trade_date,
        "research_only": True,
        "strategy_candidates": candidates,
        "position_actions": [],
        "final_actions": [],
    }


def _stats(**kwargs: Any) -> dict[str, Any]:
    params: dict[str, Any] = {
        "reports": [
            _report("2026-10-12", [_candidate("000426.SZ", trade_date="2026-10-12")]),
            _report("2026-10-13", [_candidate("000426.SZ", trade_date="2026-10-13")]),
        ],
        "realized_bars": BARS,
        "trading_dates": CALENDAR,
    }
    params.update(kwargs)
    return build_review_statistics(**params)


# ---------------------------------------------------------------------------
# 输入校验
# ---------------------------------------------------------------------------


def test_rejects_empty_reports_and_bad_calendar() -> None:
    with pytest.raises(ValueError, match="reports"):
        build_review_statistics([], realized_bars={}, trading_dates=CALENDAR)
    with pytest.raises(ValueError, match="trading_dates"):
        _stats(trading_dates=["2026-10-13", "2026-10-12"])
    with pytest.raises(ValueError, match="gap_low_threshold"):
        _stats(gap_high_threshold=-0.01, gap_low_threshold=0.01)


def test_rejects_bad_bars() -> None:
    with pytest.raises(ValueError, match="positive"):
        _stats(
            realized_bars={
                "000426.SZ": [
                    _bar("2026-10-12", open_=0.0, high=10.0, low=9.0, close=10.0)
                ]
            }
        )
    with pytest.raises(ValueError, match="duplicate"):
        _stats(
            realized_bars={
                "000426.SZ": [
                    _bar("2026-10-12", open_=10.0, high=10.2, low=9.8, close=10.0),
                    _bar("2026-10-12", open_=10.0, high=10.2, low=9.8, close=10.0),
                ]
            }
        )


# ---------------------------------------------------------------------------
# MFE/MAE：期望值由独立参考实现复算
# ---------------------------------------------------------------------------


def test_mfe_mae_reference_math() -> None:
    """单候选、窗口 1/3/5 的 MFE/MAE 手工复算（单份报告，期望值逐字对应）。"""
    result = _stats(
        reports=[
            _report("2026-10-12", [_candidate("000426.SZ", trade_date="2026-10-12")])
        ],
        min_samples=1,
    )
    group = result["signal_groups"]["by_setup"]["prelaunch_turn"]

    bars = BARS["000426.SZ"]
    by_date = {b["trade_date"]: b for b in bars}
    # 信号日 2026-10-12：基准 = 次日（10-13）open = 10.5
    base = by_date["2026-10-13"]["open"]
    window1 = ["2026-10-13"]
    window3 = ["2026-10-13", "2026-10-14", "2026-10-15"]
    window5 = window3 + ["2026-10-16", "2026-10-19"]

    expected = {}
    for name, window in (("1", window1), ("3", window3), ("5", window5)):
        highs = [by_date[d]["high"] for d in window]
        lows = [by_date[d]["low"] for d in window]
        expected[name] = {
            "mfe_mean": (max(highs) - base) / base,
            "mae_mean": (base - min(lows)) / base,
            "mfe_max": (max(highs) - base) / base,
            "mae_max": (base - min(lows)) / base,
            "n_complete": 1,
        }

    for name in ("1", "3", "5"):
        block = group["mfe_mae"][name]
        assert block["status"] == "ok"
        for field, want in expected[name].items():
            got = block[field]
            if isinstance(want, float):
                assert got == pytest.approx(want), f"{name}.{field}"
            else:
                assert got == want, f"{name}.{field}"


def test_missing_window_bars_become_pending_not_extrapolated() -> None:
    truncated = {"000426.SZ": BARS["000426.SZ"][:3]}  # 只到 10-13
    result = _stats(realized_bars=truncated, min_samples=1)
    group = result["signal_groups"]["by_setup"]["prelaunch_turn"]
    # 10-12 信号：窗口 1 完整（10-13 有 bar）；窗口 3/5 缺 bar → pending
    assert group["mfe_mae"]["1"]["status"] == "ok"
    for name in ("3", "5"):
        assert group["mfe_mae"][name]["status"] == "insufficient_sample"
        assert group["mfe_mae"][name]["n_complete"] == 0


# ---------------------------------------------------------------------------
# 次日缺口
# ---------------------------------------------------------------------------


def test_next_day_gap_classification() -> None:
    result = _stats(min_samples=1)
    gaps = result["signal_groups"]["by_setup"]["prelaunch_turn"]["next_day_gap"]
    # 10-12 信号（close 10.0 信号价）→ 10-13 open 10.5：+5% = high_open（默认阈值 0.5%）
    # 10-13 信号（信号价取 candidate current_price=10.0）→ 10-14 open 10.4：+4% = high_open
    assert gaps["n_with_next_bar"] == 2
    assert gaps["high_open"] == 2
    assert gaps["flat_open"] == 0
    assert gaps["low_open"] == 0


def test_gap_thresholds_are_configurable() -> None:
    result = _stats(min_samples=1, gap_high_threshold=0.06, gap_low_threshold=-0.06)
    gaps = result["signal_groups"]["by_setup"]["prelaunch_turn"]["next_day_gap"]
    assert gaps["flat_open"] == 2


# ---------------------------------------------------------------------------
# 结果统计（消费 review 工件）
# ---------------------------------------------------------------------------


def _review_artifact() -> dict[str, Any]:
    return {
        "report_type": "signal_review",
        "signal_trade_date": "2026-10-12",
        "reviewed_signals": [
            {
                "code": "000426.SZ",
                "review_result": "confirmed",
                "pressure": 11.0,
                "invalidation": 9.0,
            }
        ],
    }


def test_outcome_stats_with_insufficient_samples() -> None:
    result = _stats(reviews=[_review_artifact()])
    outcome = result["signal_groups"]["by_setup"]["prelaunch_turn"]["outcome"]
    assert outcome["status"] == "insufficient_sample"
    assert outcome["n_reviewed"] == 1
    assert outcome["confirmed"] == 1
    assert "win_rate" not in outcome


def test_win_rate_and_profit_loss_ratio() -> None:
    # 造 21 个 decided 样本：11 confirmed + 10 false_positive（min_samples=20 → decided=21 ≥ 20）
    candidates, rows = [], []
    for i in range(11):
        code = f"0004{i:02d}.SZ"
        candidates.append(
            _candidate(
                code,
                trade_date="2026-10-12",
                setup_type="prelaunch_turn",
                entry_band={"low": 10.0, "high": 10.2},
            )
        )
        rows.append(
            {
                "code": code,
                "review_result": "confirmed",
                "pressure": 11.22,  # gain = (11.22-10.1)/10.1
                "invalidation": 9.0,
            }
        )
    for i in range(10):
        code = f"0005{i:02d}.SZ"
        candidates.append(
            _candidate(
                code,
                trade_date="2026-10-12",
                setup_type="prelaunch_turn",
                entry_band={"low": 10.0, "high": 10.2},
            )
        )
        rows.append(
            {
                "code": code,
                "review_result": "false_positive",
                "pressure": 11.0,
                "invalidation": 9.09,  # loss = (10.1-9.09)/10.1
            }
        )
    reports = [_report("2026-10-12", candidates)]
    result = _stats(
        reports=reports,
        reviews=[{"signal_trade_date": "2026-10-12", "reviewed_signals": rows}],
    )
    outcome = result["signal_groups"]["by_setup"]["prelaunch_turn"]["outcome"]
    assert outcome["status"] == "ok"
    # 独立参考实现
    mid = (10.0 + 10.2) / 2
    assert outcome["win_rate"] == pytest.approx(11 / 21)
    avg_gain = (11.22 - mid) / mid
    avg_loss = (mid - 9.09) / mid
    assert outcome["profit_loss_ratio"] == pytest.approx(avg_gain / avg_loss)


def test_outcome_without_reviews_is_insufficient_not_zero() -> None:
    result = _stats()
    outcome = result["signal_groups"]["by_setup"]["prelaunch_turn"]["outcome"]
    assert outcome["status"] == "insufficient_sample"
    assert outcome["n_reviewed"] == 0


# ---------------------------------------------------------------------------
# 账户级统计
# ---------------------------------------------------------------------------


def test_t_leg_success_rate_gated_by_samples() -> None:
    events = [
        {
            "trade_date": "2026-10-12",
            "code": "000426.SZ",
            "kind": "positive_t",
            "first_leg_filled": True,
            "second_leg_filled": i % 2 == 0,
        }
        for i in range(21)
    ]
    result = _stats(t_leg_events=events)
    block = result["account"]["t_leg_success"]
    assert block["status"] == "ok"
    assert block["positive_t"]["success_rate"] == pytest.approx(11 / 21)

    empty = _stats(t_leg_events=None)
    assert empty["account"]["t_leg_success"]["status"] == "insufficient_sample"


def test_max_drawdown_reference_math() -> None:
    equity = [
        {"trade_date": f"d{i}", "equity": e}
        for i, e in enumerate([100.0, 110.0, 90.0, 95.0, 85.0])
    ]
    # 独立参考：peak 110，最低 85 → dd = (110-85)/110
    result = _stats(equity_curve=equity, min_samples=5)
    assert result["account"]["max_drawdown"]["max_drawdown"] == pytest.approx(
        25.0 / 110.0
    )
    with pytest.raises(ValueError, match="equity"):
        _stats(equity_curve=[{"trade_date": "d0", "equity": -1.0}] * 5, min_samples=5)


def test_core_vs_tactical_grouping() -> None:
    positions = [
        {
            "code": f"0004{i:02d}.SZ",
            "trade_date": "2026-10-12",
            "role": "core_position",
            "realized_pnl": 100.0,
        }
        for i in range(21)
    ] + [
        {
            "code": f"0005{i:02d}.SZ",
            "trade_date": "2026-10-12",
            "role": "trading_position",
            "realized_pnl": 50.0,
        }
        for i in range(5)
    ]
    result = _stats(positions=positions)
    block = result["account"]["core_vs_tactical"]
    assert block["status"] == "ok"
    assert block["core_position"]["status"] == "ok"
    assert block["core_position"]["realized_pnl_sum"] == pytest.approx(2100.0)
    assert block["trading_position"]["status"] == "insufficient_sample"
    with pytest.raises(ValueError, match="role"):
        _stats(positions=[{"code": "X", "trade_date": "2026-10-12", "role": "unknown"}])


def test_locked_next_day_risk_reference_math() -> None:
    positions = [
        {
            "code": "000426.SZ",
            "trade_date": "2026-10-12",
            "role": "trading_position",
            "locked_quantity": 100.0,
        }
    ]
    result = _stats(positions=positions, min_samples=1)
    block = result["account"]["locked_next_day_risk"]
    by_date = {b["trade_date"]: b for b in BARS["000426.SZ"]}
    want = (by_date["2026-10-13"]["close"] - by_date["2026-10-13"]["open"]) / by_date[
        "2026-10-13"
    ]["open"]
    assert block["status"] == "ok"
    assert block["move_mean"] == pytest.approx(want)


# ---------------------------------------------------------------------------
# 真实形状冒烟：真实 close 报告 + 无 bars/reviews → 不崩溃、全部如实降级
# ---------------------------------------------------------------------------


def test_real_shape_smoke_reports_only() -> None:
    import json

    report = json.load(
        open(
            "data/reports/v2/2026-10-13-close-20261013T093203000000Z/report.json",
            encoding="utf-8",
        )
    )
    result = build_review_statistics(
        [report], realized_bars={}, trading_dates=["2026-10-13"]
    )
    assert result["research_only"] is True
    assert result["reports_scanned"] == 1
    # 无 bars：MFE/MAE 全 pending → insufficient；无 reviews/账户数据：全部 insufficient
    for group in result["signal_groups"]["by_setup"].values():
        assert all(
            block["status"] == "insufficient_sample"
            for block in group["mfe_mae"].values()
        )
    for block in result["account"].values():
        assert block["status"] == "insufficient_sample"


# ---------------------------------------------------------------------------
# 缺 current_price 的候选（真实工件观测）：不崩溃、跳过不计入
# ---------------------------------------------------------------------------


def test_candidate_without_current_price_is_skipped_not_crashed() -> None:
    """真实 close 工件里 watch_only 候选可以没有 current_price。

    缺口分类需要信号价作分母；缺它时该候选整体跳过——既不算高开也不算
    平开，更不计入 ``n_with_next_bar``（否则分母虚高、缺口率被稀释）。
    """
    missing = _candidate("000426.SZ", trade_date="2026-10-12")
    del missing["current_price"]
    result = _stats(
        reports=[
            _report("2026-10-12", [missing]),
            _report("2026-10-13", [_candidate("000426.SZ", trade_date="2026-10-13")]),
        ]
    )
    gaps = result["signal_groups"]["by_setup"]["prelaunch_turn"]["next_day_gap"]
    # 两个候选都有次日 bar，但只有带 current_price 的那个计入分母。
    assert gaps["n_with_next_bar"] == 1
    assert gaps["high_open"] + gaps["flat_open"] + gaps["low_open"] == 1
