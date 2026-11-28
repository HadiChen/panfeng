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
