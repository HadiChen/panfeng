"""R-3: read-only verdict / blockers projection over frozen decision payloads."""

from __future__ import annotations

from panfeng.dashboard.decision_summary import derive_decision_summary


def _payload(candidates: list[dict[str, object]]) -> dict[str, object]:
    return {"strategy_candidates": candidates}


def test_all_watch_only_derives_headline_explained_by_primary_blocker() -> None:
    projection = derive_decision_summary(
        _payload(
            [
                {
                    "classification": "watch_only",
                    "reason_codes": ["veto:sector_retreat"],
                },
                {
                    "classification": "watch_only",
                    "reason_codes": [
                        "veto:sector_retreat",
                        "condition_failed:sector_sync",
                    ],
                },
                {
                    "classification": "watch_only",
                    "reason_codes": ["condition_failed:market_tailwind"],
                },
            ]
        )
    )
    assert projection is not None
    assert projection.verdict is not None
    assert projection.verdict.counts.model_dump() == {
        "confirmed_entry": 0,
        "watch_only": 3,
        "rejected": 0,
    }
    # 主因必须出现在 blockers 里，且 affected 是实测候选数。
    assert projection.verdict.primary_blocker == projection.blockers[0].rule
    assert projection.verdict.headline.startswith("0 只可开仓；3 只候选全部观察")
    assert projection.verdict.primary_blocker in projection.verdict.headline
    by_rule = {item.rule: item for item in projection.blockers}
    assert by_rule["veto:sector_retreat"].affected == 2
    assert by_rule["veto:sector_retreat"].layer == "sector"
    assert by_rule["condition_failed:market_tailwind"].layer == "market"


def test_comma_joined_reason_codes_are_split_and_counted_once() -> None:
    projection = derive_decision_summary(
        _payload(
            [
                {
                    "classification": "watch_only",
                    "reason_codes": [
                        "missing_required:intraday_vwap,sector_sync",
                        "missing_required:intraday_vwap",
                    ],
                }
            ]
        )
    )
    assert projection is not None
    by_rule = {item.rule: item for item in projection.blockers}
    assert by_rule["missing_required:intraday_vwap"].affected == 1
    assert by_rule["missing_required:sector_sync"].affected == 1


def test_confirmed_entry_headline_reports_count_without_blocker() -> None:
    projection = derive_decision_summary(
        _payload(
            [
                {
                    "classification": "confirmed_entry",
                    "reason_codes": [],
                },
                {"classification": "watch_only", "reason_codes": []},
            ]
        )
    )
    assert projection is not None
    assert projection.verdict is not None
    assert projection.verdict.headline.startswith("1 只可开仓")
    assert projection.blockers == []


def test_unknown_classification_never_reported_as_all_watch_only() -> None:
    projection = derive_decision_summary(
        _payload(
            [
                {
                    "classification": "today_actionable",
                    "reason_codes": ["veto:sector_retreat"],
                }
            ]
        )
    )
    assert projection is not None
    assert projection.verdict is not None
    assert "未识别分类" in projection.verdict.headline
    assert "全部观察" not in projection.verdict.headline


def test_fail_closed_on_unusable_sections() -> None:
    assert derive_decision_summary({}) is None
    assert derive_decision_summary({"strategy_candidates": "nope"}) is None
    assert derive_decision_summary(_payload([{"reason_codes": "nope"}])) is None
    assert derive_decision_summary(_payload([{"reason_codes": [42]}])) is None


def test_state_details_mark_market_unrecheckable_without_inventing_index_numbers() -> (
    None
):
    from panfeng.dashboard.decision_summary import derive_state_details

    payload = {
        "market_state": {"status": "weak", "trade_date": "2026-11-26"},
        "sector_state": {
            "status": "available",
            "sectors": {"881155.TI": "right_side_confirmed", "881133.TI": "retreat"},
        },
        "strategy_candidates": [
            {
                "sector_id": "881155.TI",
                "sector_day_change_pct": 2.83,
                "sector_volume_ratio_5": 1.4,
                "sector_above_ma5": True,
            },
            {"sector_id": "881133.TI"},
        ],
    }
    derived = derive_state_details(payload)
    assert derived is not None
    market, sector = derived
    # 个股 close/ma20/ma60 绝不冒充基准指数数字。
    assert market["recheckable"] is False
    assert "close" not in market and "ma20" not in market
    assert "基准指数" in market["note"]

    details = sector["details"]
    assert details["881155.TI"]["strength_available"] is True
    assert details["881155.TI"]["day_change_pct"] == 2.83
    assert details["881155.TI"]["above_ma5"] is True
    # 未抓到观测值的板块：四个字段都是 None，不是 0 / False。
    missing = details["881133.TI"]
    assert missing["strength_available"] is False
    assert missing["day_change_pct"] is None
    assert missing["above_ma5"] is None


def test_state_details_fail_closed_on_bad_sections() -> None:
    from panfeng.dashboard.decision_summary import derive_state_details

    assert derive_state_details({}) is None
    assert (
        derive_state_details(
            {
                "market_state": {},
                "sector_state": {"sectors": ["not", "a", "map"]},
                "strategy_candidates": [],
            }
        )
        is None
    )


def test_state_details_reads_landed_sector_strength_first() -> None:
    """R-4：投影层优先读 v2_decision 聚合落盘的 sector_state.strength。

    存量包没有这段，回退读候选行；两者共存时落盘段优先，且落盘段缺的
    单项允许由候选行补齐（不借用其它板块的值）。
    """
    from panfeng.dashboard.decision_summary import derive_state_details

    payload = {
        "market_state": {"status": "weak"},
        "sector_state": {
            "status": "available",
            "sectors": {"881133.TI": "retreat", "881155.TI": "pre_launch"},
            "strength": {
                "881133.TI": {
                    "day_change_pct": 8.37,
                    "volume_ratio_5": 1.62,
                    "above_ma5": True,
                    "distance_ma5_pct": 4.21,
                }
            },
        },
        "strategy_candidates": [
            {
                "sector_id": "881133.TI",
                "sector_day_change_pct": -99.0,  # 不应覆盖落盘值
            },
            {
                "sector_id": "881155.TI",
                "sector_volume_ratio_5": 1.1,  # 落盘段缺该板块，回退生效
            },
        ],
    }
    derived = derive_state_details(payload)
    assert derived is not None
    details = derived[1]["details"]
    primary = details["881133.TI"]
    assert primary["strength_available"] is True
    assert primary["day_change_pct"] == 8.37
    assert primary["volume_ratio_5"] == 1.62
    assert primary["above_ma5"] is True
    assert primary["distance_ma5_pct"] == 4.21
    fallback = details["881155.TI"]
    assert fallback["strength_available"] is True
    assert fallback["day_change_pct"] is None
    assert fallback["volume_ratio_5"] == 1.1
