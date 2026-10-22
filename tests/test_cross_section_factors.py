"""Batch 37 / P3-1a cross-section factor guards (TODO:730-731)."""

import json
from datetime import date, datetime, timezone

import pytest

from panfeng.screening.factor_rank import (
    FactorRankBlockedError,
    build_factor_ranking,
    factor_rank_artifact_name,
    load_factor_rank_artifact,
    render_factor_rank_artifact,
    validate_factor_oos,
)
from panfeng.screening.factors import (
    DATA_GATED_FACTORS,
    FACTOR_NAMES,
    compute_factors,
)
from panfeng.screening.sector_map import SectorIndex, SectorMap
from panfeng.screening.universe import UniverseSymbol


def _bar(day: date, close: float, turnover: float = 200_000_000.0):
    return {
        "trade_date": day.isoformat(),
        "close": close,
        "volume": 1_000_000,
        "turnover": turnover,
    }


def _history(start: date, closes: list[float]):
    return [
        _bar(date.fromordinal(start.toordinal() + i), close)
        for i, close in enumerate(closes)
    ]


AS_OF = date(2026, 10, 16)
START = date(2026, 1, 5)


# ---------------- factor computation ----------------


def test_compute_factors_known_values():
    closes = [100.0] * 10 + [100.0 + 2.0 * i for i in range(11)]
    history = _history(START, closes)
    values = compute_factors(history)
    # 独立参考实现复算期望值
    assert values["momentum_20d"] == pytest.approx((120.0 / 100.0 - 1) * 100)
    returns = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes))]
    mean = sum(returns) / len(returns)
    var = sum((r - mean) ** 2 for r in returns) / len(returns)
    assert values["volatility_20d"] == pytest.approx(var**0.5 * 100)
    assert values["liquidity_20d"] == pytest.approx(200_000_000.0)
    assert values["relative_strength_20d"] is None  # 无基准 = unknown，不猜


def test_compute_factors_relative_strength_against_benchmark():
    closes = [100.0 + i for i in range(21)]
    history = _history(START, closes)
    benchmark = {
        date.fromordinal(START.toordinal() + i): 3000.0 + 0.5 * i for i in range(21)
    }
    values = compute_factors(history, benchmark_by_date=benchmark)
    stock_ret = closes[-1] / closes[0] - 1
    bench_ret = (
        benchmark[START + __import__("datetime").timedelta(days=20)] / benchmark[START]
        - 1
    )
    assert values["relative_strength_20d"] == pytest.approx(
        (stock_ret - bench_ret) * 100
    )


def test_compute_factors_insufficient_history_is_unknown_not_zero():
    values = compute_factors(_history(START, [10.0] * 5))
    assert all(values[name] is None for name in FACTOR_NAMES)


def test_data_gated_factors_declared():
    assert set(DATA_GATED_FACTORS) == {"quality", "growth", "value"}


# ---------------- ranking orchestration ----------------


def _symbol(code: str):
    return UniverseSymbol(
        thscode=code,
        name="正常股",
        asset_type="stock",
        list_date=None,
        is_st=False,
        is_recent_listing=False,
    )


def _ranking_input(codes: list[str], drift: float = 1.0):
    histories = {}
    for code in codes:
        closes = [100.0 + drift * i for i in range(30)]
        histories[code] = _history(START, closes)
    benchmark = {
        date.fromordinal(START.toordinal() + i): 3000.0 + 0.2 * i for i in range(30)
    }
    return histories, benchmark


def test_build_factor_ranking_ranks_tiers_and_rejections():
    codes = ["a.SZ", "b.SZ", "c.SZ", "d.SZ", "e.SZ"]
    histories, benchmark = _ranking_input(codes, drift=1.0)
    histories["e.SZ"] = _history(START, [10.0] * 5)  # 历史不足 → 显式拒绝

    ranking = build_factor_ranking(
        symbols=codes,
        history_provider=lambda code: histories[code],
        benchmark_by_date=benchmark,
        as_of=AS_OF,
        run_id="run-1",
        generated_at=datetime(2026, 10, 16, 12, 0, tzinfo=timezone.utc),
    )
    assert ranking.status == "complete"
    assert ranking.rejected_counts.get("insufficient_history") == 1
    assert len(ranking.rows) == 4
    tiers = {row["thscode"]: row["tier"] for row in ranking.rows}
    assert set(tiers.values()) <= {"lead", "mid", "lag"}
    # 同漂移同因子值 → 排名并列，tier 全在同一档
    assert len(set(tiers.values())) == 1
    for row in ranking.rows:
        assert row["median_rank"] is not None
        assert row["reason_codes"] == [f"tier:{row['tier']}"]


def test_build_factor_ranking_thin_section_is_blocked():
    ranking = build_factor_ranking(
        symbols=["a.SZ", "b.SZ"],
        history_provider=lambda code: _history(START, [100.0 + i for i in range(30)]),
        benchmark_by_date={},
        as_of=AS_OF,
        run_id="run-1",
        generated_at=datetime(2026, 10, 16, 12, 0, tzinfo=timezone.utc),
    )
    assert ranking.status == "blocked"
    assert ranking.rows == ()
    assert "cross-section too thin" in (ranking.blocked_reason or "")


def test_crowding_context_and_sector_exposure():
    codes = ["a.SZ", "b.SZ", "c.SZ", "d.SZ", "e.SZ", "f.SZ"]
    histories = {}
    for index, code in enumerate(codes):
        closes = [100.0 + (index + 1) * 0.5 * i for i in range(30)]
        histories[code] = _history(START, closes)
    benchmark = {date.fromordinal(START.toordinal() + i): 3000.0 for i in range(30)}
    sector_map = SectorMap(
        as_of=AS_OF,
        indices=(
            SectorIndex(
                index_code="IF.IND",
                index_name="有色",
                tag="industry",
                constituents=("a.SZ", "b.SZ"),
            ),
        ),
        digest="sha256:map",
    )
    ranking = build_factor_ranking(
        symbols=codes,
        history_provider=lambda code: histories[code],
        benchmark_by_date=benchmark,
        as_of=AS_OF,
        run_id="run-1",
        sector_map=sector_map,
        prior_tiers={code: "lead" for code in codes},
        generated_at=datetime(2026, 10, 16, 12, 0, tzinfo=timezone.utc),
    )
    assert ranking.status == "complete"
    for name in FACTOR_NAMES:
        stats = ranking.crowding_context[name]
        assert stats["n"] == 6
        assert stats["p10"] <= stats["p50"] <= stats["p90"]
    exposure = ranking.tier_sector_exposure
    assert exposure["status"] == "available"
    assert sum(exposure["tiers"]["lead"].values()) >= 2
    migration = ranking.tier_migration
    assert migration is not None and migration["compared"] == 6


def test_sector_exposure_without_map_is_unavailable():
    codes = ["a.SZ", "b.SZ", "c.SZ"]
    histories, benchmark = _ranking_input(codes)
    ranking = build_factor_ranking(
        symbols=codes,
        history_provider=lambda code: histories[code],
        benchmark_by_date=benchmark,
        as_of=AS_OF,
        run_id="run-1",
        generated_at=datetime(2026, 10, 16, 12, 0, tzinfo=timezone.utc),
    )
    assert ranking.tier_sector_exposure == {"status": "unavailable"}


# ---------------- OOS IC validation ----------------


def test_validate_factor_oos_detects_persistent_momentum():
    # 动量持续：强者恒强 → momentum IC 应为正
    codes = [f"s{i}.SZ" for i in range(6)]
    histories = {}
    for index, code in enumerate(codes):
        drift = 0.1 * (index + 1)  # 不同漂移，强者恒强
        closes = [100.0 * (1.0 + drift) ** i for i in range(40)]
        histories[code] = _history(START, closes)
    benchmark = {date.fromordinal(START.toordinal() + i): 3000.0 for i in range(40)}
    report = validate_factor_oos(histories, benchmark)
    momentum = report["factors"]["momentum_20d"]
    assert momentum["ic_in_sample"] is not None
    assert momentum["ic_in_sample"] > 0.5
    assert momentum["ic_out_of_sample"] is not None
    assert momentum["decayed"] is False


def test_validate_factor_oos_needs_enough_dates():
    histories = {"a.SZ": _history(START, [10.0 + i * 0.1 for i in range(25)])}
    with pytest.raises(FactorRankBlockedError, match="dated cross-sections"):
        validate_factor_oos(histories, {})


# ---------------- artifact contract ----------------


def _complete_ranking():
    codes = ["a.SZ", "b.SZ", "c.SZ", "d.SZ"]
    histories, benchmark = _ranking_input(codes)
    return build_factor_ranking(
        symbols=codes,
        history_provider=lambda code: histories[code],
        benchmark_by_date=benchmark,
        as_of=AS_OF,
        run_id="run-1",
        generated_at=datetime(2026, 10, 16, 12, 0, tzinfo=timezone.utc),
    )


def test_factor_rank_artifact_is_frozen_and_observation_only(tmp_path):
    ranking = _complete_ranking()
    raw = render_factor_rank_artifact(ranking)
    payload = json.loads(raw.decode("utf-8"))
    assert payload["research_only"] is True
    assert payload["offline"] is True
    assert payload["status"] == "complete"
    assert payload["data_gated_factors"] == dict(DATA_GATED_FACTORS)
    again = render_factor_rank_artifact(_complete_ranking())
    assert again == raw  # 逐字节幂等

    path = tmp_path / factor_rank_artifact_name(AS_OF)
    path.write_bytes(raw)
    loaded = load_factor_rank_artifact(path)
    assert loaded["run_id"] == "run-1"

    tampered = dict(payload, research_only=False)
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(FactorRankBlockedError, match="research-only"):
        load_factor_rank_artifact(bad)

    injected = dict(payload, final_actions=[{"action_type": "open"}])
    (tmp_path / "injected.json").write_text(json.dumps(injected), encoding="utf-8")
    with pytest.raises(FactorRankBlockedError, match="action-like"):
        load_factor_rank_artifact(tmp_path / "injected.json")


def test_forbidden_vocab_never_appears_in_factor_modules():
    import pathlib

    for module in (
        pathlib.Path("panfeng/screening/factors.py"),
        pathlib.Path("panfeng/screening/factor_rank.py"),
    ):
        source = module.read_text(encoding="utf-8")
        for forbidden in ("turnover_rate", "volume_ratio", "market_cap", "流通股本"):
            assert forbidden not in source, f"{module}:{forbidden}"


# ---------------- registry gate ----------------


def test_research_definitions_registered_as_candidates():
    from panfeng.strategies.definitions import default_registry

    registry = default_registry()
    for strategy_id in ("cross_section_factor_rank", "sector_rotation_rank"):
        definition = registry.latest(strategy_id)
        assert definition.lifecycle_status == "candidate"
        assert definition.is_eligible is False
        assert definition.output_contract.research_only is True
        fields = definition.output_contract.fields
        for action_word in ("setup", "trigger_price", "position_size"):
            assert action_word not in fields
