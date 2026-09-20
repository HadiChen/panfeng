"""候选的身份字段：它属于哪个板块、出自哪个策略、是什么资金角色。

预算层靠这三样判断"这笔动作该算在谁头上"。缺了它们，板块上限没有比较对象、
策略归属无从谈起，预算请求只会卡在缺失字段上。

``sector_id`` 只能从组合绑定注入 —— 候选自己不知道板块归属。没有映射时宁可
不设，让预算层走它自己的 unknown，也不猜一个板块代码。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest

from panfeng.automation.v2_pipeline import build_v2_candidates_from_signal_input
from panfeng.data.time_context import MARKET_TZ
from panfeng.portfolio.ledger import Lot, PortfolioSnapshot, Position
from panfeng.portfolio.resolution import _exposures


def row(**overrides: object) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "code": "000426.SZ",
        "name": "兴业矿业",
        "trade_date": "2026-09-15",
        "close": 10.0,
        "ma5_slope_pct_5d": 1.0,
        "ma_convergence_score": 0.5,
    }
    payload.update(overrides)
    return payload


def payload(*rows: dict[str, Any]) -> dict[str, Any]:
    return {"rows": list(rows)}


def candidates(*rows: dict[str, Any], **kwargs: Any) -> tuple[dict[str, Any], ...]:
    return build_v2_candidates_from_signal_input(payload(*rows), **kwargs)


def test_a_candidate_carries_the_sector_from_the_binding():
    built = candidates(row(), sector_by_symbol={"000426.SZ": "885530.TI"})

    assert built[0]["sector_id"] == "885530.TI"


def test_a_symbol_without_a_sector_mapping_is_left_unset():
    """没有映射就不设字段 —— 让预算层走 unknown，而不是猜一个板块代码。"""
    built = candidates(row(), sector_by_symbol={"600000.SH": "885756.TI"})

    assert "sector_id" not in built[0]


def test_without_any_binding_no_sector_is_invented():
    built = candidates(row())

    assert "sector_id" not in built[0]


def test_a_candidate_carries_the_price_and_the_role_it_acts_under():
    built = candidates(row(close=12.5))

    assert built[0]["current_price"] == 12.5
    assert built[0]["role"] == "trading"


def test_a_candidate_names_the_setup_it_came_from():
    """strategy_id 是信号出自哪个策略，由 setup 派生。"""
    built = candidates(row())

    strategy = built[0]["strategy_id"]
    assert isinstance(strategy, str) and strategy


def test_rows_without_structure_features_are_still_skipped():
    """老工件没有结构字段 → 照旧跳过，不产候选。"""
    built = candidates({"code": "000426.SZ", "trade_date": "2026-09-15"})

    assert built == ()


def test_a_non_mapping_row_is_rejected():
    with pytest.raises(ValueError, match="signal input row"):
        build_v2_candidates_from_signal_input({"rows": ["not-a-row"]})


def test_the_candidate_sector_matches_the_exposure_bucket_key():
    """候选的 sector_id 必须能查到既有持仓的板块敞口。

    这是板块上限有没有约束力的全部关键：预算层用
    ``sector_exposure.get(request.sector_id)`` 减掉既有敞口，而这个 bucket 的
    key 来自 ``PortfolioBinding.sector_by_symbol``。只要两边不是同一个映射，
    既有持仓就永远查不到，板块上限形同虚设 —— 而且不报错，只是悄悄不生效。

    所以这里钉的是"同一个 binding 喂给两边，key 必须一致"，而不是"字段存在"。
    """

    sectors = {"000426.SZ": "有色金属"}
    built = candidates(row(), sector_by_symbol=sectors)

    assert built[0]["sector_id"] == "有色金属"

    snapshot = _snapshot_with_one_lot("000426.SZ")
    buckets = _exposures(snapshot, sector_by_symbol=sectors)

    # 候选报的板块，正好是既有敞口所在的那个 key。
    assert buckets["sector_exposure"].get(built[0]["sector_id"]) is not None
    # 对照：口径若不一致，这里会拿到 unknown 桶而不是持仓成本。
    assert buckets["sector_exposure"] == {"有色金属": Decimal("1000")}


def _snapshot_with_one_lot(symbol: str) -> PortfolioSnapshot:
    """一个持仓：100 股 @ 10 元，成本 1000。"""
    return PortfolioSnapshot(
        cash_balance=Decimal("0"),
        transactions=(),
        positions=(
            Position(
                symbol=symbol,
                snapshot_at=datetime(2026, 9, 15, 15, tzinfo=MARKET_TZ),
                lots=(
                    Lot(
                        quantity=100,
                        price=Decimal("10"),
                        executed_at=datetime(2026, 9, 1, 10, tzinfo=MARKET_TZ),
                        available_on=date(2026, 9, 2),
                        role="trading",
                        strategy_id="unassigned",
                        reconciliation_source="imported",
                    ),
                ),
            ),
        ),
    )
