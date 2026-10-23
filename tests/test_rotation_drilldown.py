"""Rotation family Task 5: drill-down is filter-only, fail-closed."""

from __future__ import annotations

from datetime import date

from panfeng.strategies.rotation import drill_down

LEAD = ["881001.TI", "881002.TI", "881003.TI"]


def _evaluator(verdicts: dict[str, dict | None]):
    def evaluate(thscode: str):
        return verdicts.get(thscode)

    return evaluate


def test_filter_only_never_widens_trend_family():
    verdicts = {
        "000001.SZ": {"thscode": "000001.SZ", "setup": "ma_pullback_confirm"},
        "000002.SZ": None,  # trend family rejected
    }
    report = drill_down(
        as_of=date(2026, 10, 23),
        run_id="rotation-drill",
        lead_industries=LEAD,
        constituents_by_industry={"881001.TI": ["000002.SZ", "000001.SZ"]},
        evaluate_symbol=_evaluator(verdicts),
    )
    industry = report.industries[0]
    assert industry["constituent_count"] == 2
    assert [row["thscode"] for row in industry["candidates"]] == ["000001.SZ"]
    assert industry["rejected_counts"]["no_candidate"] == 1
    # 下钻层不加信号：候选行就是趋势族的原样 verdict
    assert industry["candidates"][0]["setup"] == "ma_pullback_confirm"


def test_missing_constituents_reported_not_guessed():
    report = drill_down(
        as_of=date(2026, 10, 23),
        run_id="rotation-drill",
        lead_industries=LEAD,
        constituents_by_industry={"881001.TI": ["000001.SZ"]},
        evaluate_symbol=_evaluator({"000001.SZ": None}),
    )
    statuses = {item["thscode"]: item["status"] for item in report.industries}
    assert statuses["881002.TI"] == "no_constituents"
    assert statuses["881003.TI"] == "no_constituents"
    assert "881002.TI" in report.coverage["industries_without_constituents"]


def test_empty_pool_yields_no_candidates_not_fabrication():
    report = drill_down(
        as_of=date(2026, 10, 23),
        run_id="rotation-drill",
        lead_industries=LEAD,
        constituents_by_industry={
            "881001.TI": ["000001.SZ"],
            "881002.TI": ["000002.SZ"],
        },
        evaluate_symbol=_evaluator({}),
    )
    for industry in report.industries:
        assert industry["candidates"] == []
    assert all(
        item["status"] in {"no_candidates", "no_constituents"}
        for item in report.industries
    )


def test_top_industries_limit_respected():
    report = drill_down(
        as_of=date(2026, 10, 23),
        run_id="rotation-drill",
        lead_industries=LEAD,
        constituents_by_industry={code: ["000001.SZ"] for code in LEAD},
        evaluate_symbol=_evaluator({"000001.SZ": {"thscode": "000001.SZ"}}),
        top_industries=2,
    )
    assert len(report.industries) == 2
    assert report.coverage["industries_drilled"] == 2
    assert report.coverage["lead_industries_total"] == 3
