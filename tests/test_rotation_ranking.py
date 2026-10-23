"""Rotation family Task 4: industry ranking — fail-closed + no composite."""

from __future__ import annotations

from datetime import date

from panfeng.strategies.rotation import (
    IndustryRankingBlockedError,
    build_industry_ranking,
)


def _series(base: float, drift: float, n: int = 120) -> list[float]:
    return [base + drift * index for index in range(n)]


def _closes(**overrides: float) -> dict[str, list[float]]:
    data = {
        "881001.TI": _series(1000.0, 1.0),
        "881002.TI": _series(1000.0, 0.2),
        "881003.TI": _series(1000.0, -0.5),
        "881004.TI": _series(1000.0, -1.0),
    }
    data.update(overrides)  # type: ignore[arg-type]
    return data


def test_ranks_strongest_industry_first_without_composite():
    ranking = build_industry_ranking(
        index_closes=_closes(),
        as_of=date(2026, 10, 23),
        run_id="rotation-test",
    )
    assert ranking.status == "complete"
    assert ranking.rows[0]["thscode"] == "881001.TI"
    assert ranking.rows[-1]["thscode"] == "881004.TI"
    payload = ranking.to_dict()
    # 无合成总分：每个维度各自分位，tier 只是分位中位数
    assert payload["composite_score"] is None
    row = ranking.rows[0]
    assert set(row["dimension_percentiles"]) >= {"momentum_60d", "excess"}
    assert row["dimension_values"]["momentum_60d"] is not None
    assert row["tier"] in {"lead", "middle", "lag"}


def test_insufficient_history_is_unknown_not_scored():
    closes = _closes()
    closes["881005.TI"] = [1000.0, 1001.0]  # far too short
    ranking = build_industry_ranking(
        index_closes=closes,
        as_of=date(2026, 10, 23),
        run_id="rotation-test",
    )
    codes = {row["thscode"] for row in ranking.rows}
    assert "881005.TI" not in codes
    assert "881005.TI" in ranking.coverage["indices_insufficient_history"]


def test_thin_cross_section_blocks_instead_of_ranking():
    ranking = build_industry_ranking(
        index_closes={
            "881001.TI": _series(1000.0, 1.0),
            "881002.TI": _series(1000.0, 0.1),
        },
        as_of=date(2026, 10, 23),
        run_id="rotation-test",
        min_symbols=3,
    )
    assert ranking.status == "blocked"
    assert ranking.rows == ()
    assert ranking.blocked_reason is not None


def test_excess_is_relative_to_cross_section_not_benchmark():
    # 全截面同跌时，相对强弱仍能区分行业（不会齐刷刷看起来很强）
    closes = {
        "881001.TI": _series(1000.0, -0.2),
        "881002.TI": _series(1000.0, -1.0),
        "881003.TI": _series(1000.0, -1.5),
    }
    ranking = build_industry_ranking(
        index_closes=closes,
        as_of=date(2026, 10, 23),
        run_id="rotation-test",
    )
    by_code = {row["thscode"]: row for row in ranking.rows}
    assert by_code["881001.TI"]["dimension_values"]["excess"] > 0
    assert by_code["881003.TI"]["dimension_values"]["excess"] < 0


def test_benchmark_excluded_from_cross_section():
    ranking = build_industry_ranking(
        index_closes=_closes(),
        as_of=date(2026, 10, 23),
        run_id="rotation-test",
        benchmark="881001.TI",
    )
    codes = {row["thscode"] for row in ranking.rows}
    assert "881001.TI" not in codes
    assert ranking.coverage["benchmark_in_scope"] is True


def test_benchmark_excluded_from_excess_market_mean():
    # benchmark 暴涨时不得抬高全截面的 excess 基准
    # （881001.TI 是 benchmark：不参与排名，也不参与市场均值）
    closes = _closes()
    closes["881001.TI"] = _series(1000.0, 5.0)
    with_benchmark = build_industry_ranking(
        index_closes=closes,
        as_of=date(2026, 10, 23),
        run_id="rotation-test",
        benchmark="881001.TI",
    )
    without_benchmark = build_industry_ranking(
        index_closes={k: v for k, v in closes.items() if k != "881001.TI"},
        as_of=date(2026, 10, 23),
        run_id="rotation-test",
    )
    by_code_with = {r["thscode"]: r for r in with_benchmark.rows}
    by_code_without = {r["thscode"]: r for r in without_benchmark.rows}
    for code in ("881002.TI", "881003.TI", "881004.TI"):
        assert (
            by_code_with[code]["dimension_values"]["excess"]
            == by_code_without[code]["dimension_values"]["excess"]
        ), "benchmark return must not leak into the cross-section mean"


def test_missing_name_stays_unknown():
    ranking = build_industry_ranking(
        index_closes=_closes(),
        as_of=date(2026, 10, 23),
        run_id="rotation-test",
        names={"881001.TI": "种植业与林业"},
    )
    by_code = {row["thscode"]: row for row in ranking.rows}
    assert by_code["881001.TI"]["name"] == "种植业与林业"
    assert by_code["881002.TI"]["name"] == "unknown"


def test_activity_dimension_absent_when_turnover_unknown():
    ranking = build_industry_ranking(
        index_closes=_closes(),
        as_of=date(2026, 10, 23),
        run_id="rotation-test",
    )
    for row in ranking.rows:
        assert "activity" not in row["dimension_percentiles"]
        assert row["dimension_values"]["activity"] is None
        assert row["evidence_status"] == "partial"


def test_empty_cross_section_blocks():
    ranking = build_industry_ranking(
        index_closes={},
        as_of=date(2026, 10, 23),
        run_id="rotation-test",
        min_symbols=1,
    )
    assert ranking.status == "blocked"
    assert ranking.coverage["indices_rankable"] == 0


def test_blocked_error_type_is_exported():
    assert issubclass(IndustryRankingBlockedError, RuntimeError)
