"""批次：prelaunch 试错语义的量价确认 + trend_reclaim 板块同步钉死（TODO 185 / 186）。

TODO 185：prelaunch_turn 的"可试错"需要 MACD 或成交改善之一确认（判据是
"或"）。两者都缺证据或无法证伪 → unknown → watch（结构完美的行仍留
candidate，不 reject）；两者都可测且都不改善才 failed → reject。
TODO 186："板块或核心股同步修复"在 setup 层是 ``TREND_RECLAIM_VWAP`` 的
required 条件 ``sector_sync``——本文件钉死其缺失/为假的负例；分类器层不
接入板块维度（批次 4 冻结的结构分类边界：板块证据不得参与阶段抢占）。
"""

from panfeng.contracts import SetupType
from panfeng.strategies.setup_evaluator import evaluate_setup


def _prelaunch_features(**overrides):
    features = {
        "close": 100.0,
        "ma5": 99.0,
        "ma20": 98.0,
        "ma60": 105.0,
        "structure_stage": "prelaunch_turn",
        "ma5_slope_pct_5d": 0.30,
        "ma20_slope_pct_5d": 0.02,
        "ma60_slope_pct_5d": -0.20,
        "invalidation_price": 96.0,
        "sector_stage": "pre_launch",
    }
    features.update(overrides)
    return features


def _evaluate(features, t1_context=None):
    return evaluate_setup(
        SetupType.REVERSAL_STARTER,
        features,
        t1_context=t1_context or {"sellable_quantity": 100},
    )


def _condition(result, name):
    return next(item for item in result.conditions if item["name"] == name)


def test_prelaunch_requires_momentum_or_volume_improvement_to_confirm():
    # 无 MACD/量比证据：unknown → watch，结构完美的行仍留 candidate。
    no_evidence = _evaluate(_prelaunch_features())
    assert no_evidence.status == "watch"
    assert (
        _condition(no_evidence, "prelaunch_momentum_or_volume_improving")["state"]
        == "unknown"
    )

    # MACD 柱为正：改善成立 → signal。
    macd_positive = _evaluate(_prelaunch_features(macd_histogram=0.5))
    assert macd_positive.status == "signal"

    # MACD 较前日放大（虽仍为负）：改善成立 → signal。
    macd_expanding = _evaluate(
        _prelaunch_features(macd_histogram=-0.2, macd_histogram_prev=-0.5)
    )
    assert macd_expanding.status == "signal"

    # MACD 不改善但量比 >= 1：成交臂成立 → signal。
    volume_arm = _evaluate(
        _prelaunch_features(
            macd_histogram=-0.5, macd_histogram_prev=-0.3, volume_ratio_5=1.5
        )
    )
    assert volume_arm.status == "signal"

    # 两者都可测且都不改善：failed → reject。
    both_failed = _evaluate(
        _prelaunch_features(
            macd_histogram=-0.5, macd_histogram_prev=-0.3, volume_ratio_5=0.5
        )
    )
    assert both_failed.status == "reject"
    assert (
        _condition(both_failed, "prelaunch_momentum_or_volume_improving")["state"]
        == "failed"
    )

    # MACD 明确不改善、量比无数据：无法证伪"或"条件 → watch（不 reject）。
    unprovable = _evaluate(
        _prelaunch_features(macd_histogram=-0.5, macd_histogram_prev=-0.3)
    )
    assert unprovable.status == "watch"


def test_compression_stage_rows_do_not_require_prelaunch_confirmation():
    """量价确认只约束 prelaunch 的"可试错"语义；compression（184）不加此门。"""

    result = _evaluate(_prelaunch_features(structure_stage="compression_turn"))
    assert result.status == "signal"
    assert not any(
        item["name"] == "prelaunch_momentum_or_volume_improving"
        for item in result.conditions
    )


def test_trend_reclaim_sector_sync_is_required_confirmation():
    """TODO 186：板块同步是 trend_reclaim 的 required 确认条件。"""

    base = {
        "close": 106.0,
        "ma60": 105.0,
        "structure_stage": "trend_reclaim",
        "ma5_slope_pct_5d": 0.2,
        # 批次 33 起 MA10 上拐与"锚定 VWAP 贴近 MA60"是必需确认（TODO 220）。
        "ma10_slope_pct_5d": 0.1,
        "ma20_slope_pct_5d": 0.2,
        "ma60_slope_pct_5d": -0.05,
        "vwap_20": 106.0,
        "intraday_vwap": 100.0,
        "last_above_intraday_vwap": True,
        "new_low_15m": False,
        "new_low_30m": False,
        "market_context_direction": "tailwind",
        "invalidation_price": 96.0,
        "sector_stage": "right_side_confirmed",
        "sector_sync": True,
    }

    confirmed = evaluate_setup(
        SetupType.TREND_RECLAIM_VWAP, base, t1_context={"sellable_quantity": 0}
    )
    assert confirmed.status == "signal"

    missing = evaluate_setup(
        SetupType.TREND_RECLAIM_VWAP,
        {k: v for k, v in base.items() if k != "sector_sync"},
        t1_context={"sellable_quantity": 0},
    )
    assert missing.status == "watch"
    assert _condition(missing, "sector_sync")["state"] == "unknown"

    not_synchronized = evaluate_setup(
        SetupType.TREND_RECLAIM_VWAP,
        base | {"sector_sync": False},
        t1_context={"sellable_quantity": 0},
    )
    assert not_synchronized.status == "reject"
    assert _condition(not_synchronized, "sector_sync")["state"] == "failed"
