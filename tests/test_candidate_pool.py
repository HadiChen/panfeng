"""Batch 36 / v2.1 candidate pool guards (design doc §五/§六/§八)."""

import json
from datetime import date

import pytest

from panfeng.regime.structure import StructureStage
from panfeng.screening.cross_section import (
    CrossSectionBlockedError,
    screen_cross_section,
)
from panfeng.screening.pool import (
    CandidatePoolBlockedError,
    build_candidate_pool,
    load_pool_artifact,
    render_pool_artifact,
    validate_pool_is_observation_only,
)
from panfeng.screening.sector_map import SectorIndex, SectorMap
from panfeng.screening.universe import (
    UniverseBlockedError,
    UniverseSnapshot,
    UniverseSymbol,
    fetch_universe,
)

AS_OF = date(2026, 10, 16)


def _symbol(code: str, *, name: str = "正常股", list_date=None):
    return UniverseSymbol(
        thscode=code,
        name=name,
        asset_type="stock",
        list_date=list_date,
        is_st="ST" in name.upper() or "退" in name,
        is_recent_listing=False,
    )


def _row(code: str, *, gain=2.0, turnover=300_000_000.0, last=10.0):
    return {
        "thscode": code,
        "price_change_ratio_pct": gain,
        "turnover": turnover,
        "volume": 1_000_000,
        "open": 9.9,
        "high": 10.2,
        "low": 9.8,
        "last": last,
        "prev_price": 9.9,
    }


def _structure_row(**overrides):
    row = {
        "trade_date": "2026-10-16",
        "close": 10.0,
        "ma5": 9.8,
        "ma20": 9.5,
        "ma60": 9.0,
        "ma5_slope_pct_5d": 1.2,
        "ma20_slope_pct_5d": 0.8,
        "ma60_slope_pct_5d": 0.3,
        "ma_convergence_score": 2.0,
    }
    row.update(overrides)
    return row


def _universe(*codes):
    return UniverseSnapshot(
        as_of=AS_OF,
        symbols=tuple(_symbol(code) for code in codes),
        manifest_digest="sha256:uni",
        source_status="available",
    )


# ---------------- L0 universe pagination integrity ----------------


def test_universe_pagination_stops_when_received_reaches_total():
    pages = [
        {
            "total": 3,
            "items": [
                {"thscode": "a.SZ", "name": "A"},
                {"thscode": "b.SH", "name": "B"},
            ],
        },
        {"total": 3, "items": [{"thscode": "c.SZ", "name": "C"}]},
    ]
    calls = []

    def runner(*, asset_type, limit, offset):
        calls.append((asset_type, limit, offset))
        return pages[len(calls) - 1]

    snapshot = fetch_universe(runner, as_of=AS_OF, page_size=2)
    assert len(snapshot.symbols) == 3
    assert calls == [("a-share", 2, 0), ("a-share", 2, 2)]
    assert snapshot.manifest_digest.startswith("sha256:")


def test_universe_short_page_is_blocked_not_truncated():
    def runner(*, asset_type, limit, offset):
        return {"total": 5, "items": [{"thscode": "a.SZ", "name": "A"}]}

    with pytest.raises(UniverseBlockedError, match="short page"):
        fetch_universe(runner, as_of=AS_OF)


def test_universe_duplicate_code_is_blocked():
    def runner(*, asset_type, limit, offset):
        return {
            "total": 2,
            "items": [
                {"thscode": "a.SZ", "name": "A"},
                {"thscode": "a.SZ", "name": "A2"},
            ],
        }

    with pytest.raises(UniverseBlockedError, match="duplicate"):
        fetch_universe(runner, as_of=AS_OF)


def test_universe_total_drift_is_blocked():
    pages = [
        {
            "total": 3,
            "items": [
                {"thscode": "a.SZ", "name": "A"},
                {"thscode": "b.SH", "name": "B"},
            ],
        },
        {"total": 4, "items": [{"thscode": "c.SZ", "name": "C"}]},
    ]
    calls = []

    def runner(*, asset_type, limit, offset):
        calls.append(offset)
        return pages[len(calls) - 1]

    with pytest.raises(UniverseBlockedError, match="drifted"):
        fetch_universe(runner, as_of=AS_OF, page_size=2)


def test_st_marks_by_name():
    st = _symbol("x.SZ", name="*ST 麻烦")
    assert st.is_st is True
    normal = _symbol("y.SZ")
    assert normal.is_st is False


# ---------------- L1 cross-section rules ----------------


def test_screen_keeps_strong_gain_and_excludes_liquidity_floor():
    universe = _universe("strong.SZ", "weak.SZ", "thin.SZ")
    rows = [
        _row("strong.SZ", gain=6.0, turnover=300_000_000.0),
        _row("weak.SZ", gain=1.0, turnover=300_000_000.0),
        _row("thin.SZ", gain=6.0, turnover=100_000_000.0),
    ]
    result = screen_cross_section(universe.symbols, rows)
    codes = [item.thscode for item in result.retained]
    assert codes == ["strong.SZ"]
    assert result.rejected_counts["turnover_below_floor"] == 1
    assert result.rejected_counts["no_strong_signal"] == 1


def test_screen_excludes_st_suspended_and_limit_up():
    universe = UniverseSnapshot(
        as_of=AS_OF,
        symbols=(
            _symbol("st.SZ", name="*ST 麻烦"),
            _symbol("susp.SZ"),
            _symbol("limit.SZ"),
            _symbol("ok.SZ"),
        ),
        manifest_digest="sha256:uni",
        source_status="available",
    )
    rows = [
        _row("st.SZ"),
        _row("susp.SZ"),
        _row("limit.SZ", gain=10.0),
        _row("ok.SZ", gain=5.5),
    ]
    result = screen_cross_section(
        universe.symbols,
        rows,
        suspended=frozenset({"susp.SZ"}),
    )
    codes = [item.thscode for item in result.retained]
    assert codes == ["ok.SZ"]
    assert result.rejected_counts["st_or_delisted"] == 1
    assert result.rejected_counts["suspended"] == 1
    assert result.rejected_counts["limit_up_untradeable"] == 1


def test_screen_strong_pool_membership_enters_watch_list():
    universe = _universe("pool.SZ")
    rows = [_row("pool.SZ", gain=2.0)]
    result = screen_cross_section(
        universe.symbols,
        rows,
        strong_pools={"dragon_tiger": frozenset({"pool.SZ"})},
    )
    assert [item.thscode for item in result.retained] == ["pool.SZ"]
    assert result.retained[0].screen_reason_codes == ("strong_pool:dragon_tiger",)


def test_screen_zero_turnover_row_counts_as_suspended():
    universe = _universe("dead.SZ")
    result = screen_cross_section(universe.symbols, [_row("dead.SZ", last=0.0)])
    assert result.rejected_counts.get("suspended") == 1
    assert result.retained == ()


def test_screen_rejects_unknown_pool_kind():
    universe = _universe("a.SZ")
    with pytest.raises(CrossSectionBlockedError, match="unknown strong pool"):
        screen_cross_section(
            universe.symbols,
            [_row("a.SZ")],
            strong_pools={"meme_pool": frozenset({"a.SZ"})},
        )


def test_turnover_rate_and_market_cap_never_appear():
    """设计 §八：换手率/量比/市值不得出现在任何筛选规则中（源不可得）。"""

    import pathlib

    source = pathlib.Path("panfeng/screening/cross_section.py").read_text(
        encoding="utf-8"
    )
    for forbidden in ("turnover_rate", "volume_ratio", "market_cap", "流通股本"):
        assert forbidden not in source, forbidden


# ---------------- pool orchestration + frozen artifact ----------------


def test_pool_structure_admission_and_history_gate():
    universe = _universe("good.SZ", "unknown.SZ", "short.SZ")
    rows = [
        _row("good.SZ", gain=6.0),
        _row("unknown.SZ", gain=6.0),
        _row("short.SZ", gain=6.0),
    ]

    def evaluator(code, history):
        if code == "good.SZ":
            return _decision(StructureStage.TREND_EXTENSION)
        return _decision(StructureStage.UNKNOWN)

    pool = build_candidate_pool(
        universe=universe,
        snapshot_rows=rows,
        sector_map=_sector_map_single(),
        history_provider=lambda code: [_structure_row()] if code != "short.SZ" else [],
        run_id="run-1",
        as_of=AS_OF,
        structure_evaluator=evaluator,
        generated_at=_ts(),
    )
    codes = [member.thscode for member in pool.members]
    assert codes == ["good.SZ"]
    assert pool.rejected_counts.get("structure_unknown") == 1
    assert pool.rejected_counts.get("insufficient_history") == 1
    assert pool.status == "complete"
    member = pool.members[0]
    assert member.structure_stage == "trend_extension"
    # sector attribution rides the member
    assert member.sectors == ("IF.IND",)


def test_pool_without_sector_map_is_blocked_not_partial():
    universe = _universe("good.SZ")
    pool = build_candidate_pool(
        universe=universe,
        snapshot_rows=[_row("good.SZ", gain=6.0)],
        sector_map=None,
        history_provider=lambda code: [_structure_row()],
        run_id="run-1",
        as_of=AS_OF,
        structure_evaluator=lambda code, history: _decision(
            StructureStage.TREND_EXTENSION
        ),
        generated_at=_ts(),
    )
    assert pool.status == "blocked"
    assert pool.members == ()
    assert pool.blocked_reason


def _decision(stage):
    from panfeng.regime.structure import StructureDecision

    return StructureDecision(
        stage=stage,
        transition="test",
        winning_rule="test_rule",
        rejected_alternatives=(),
    )


def _sector_map_single():
    return SectorMap(
        as_of=AS_OF,
        indices=(
            SectorIndex(
                index_code="IF.IND",
                index_name="有色",
                tag="industry",
                constituents=("good.SZ",),
            ),
        ),
        digest="sha256:map",
    )


def _ts():
    from datetime import datetime, timezone

    return datetime(2026, 10, 16, 12, 0, tzinfo=timezone.utc)


def test_pool_artifact_is_observation_only_and_frozen(tmp_path):
    universe = _universe("good.SZ")
    pool = build_candidate_pool(
        universe=universe,
        snapshot_rows=[_row("good.SZ", gain=6.0)],
        sector_map=_sector_map_single(),
        history_provider=lambda code: [_structure_row()],
        run_id="run-1",
        as_of=AS_OF,
        structure_evaluator=lambda code, history: _decision(
            StructureStage.TREND_EXTENSION
        ),
        generated_at=_ts(),
    )
    raw = render_pool_artifact(pool)
    payload = json.loads(raw.decode("utf-8"))
    validate_pool_is_observation_only(payload)
    assert payload["research_only"] is True
    assert payload["offline"] is True
    assert payload["status"] == "complete"
    # 相同输入重放逐字节一致
    pool_again = build_candidate_pool(
        universe=universe,
        snapshot_rows=[_row("good.SZ", gain=6.0)],
        sector_map=_sector_map_single(),
        history_provider=lambda code: [_structure_row()],
        run_id="run-1",
        as_of=AS_OF,
        structure_evaluator=lambda code, history: _decision(
            StructureStage.TREND_EXTENSION
        ),
        generated_at=_ts(),
    )
    assert render_pool_artifact(pool_again) == raw

    # 工件 load fail-closed
    artifact = tmp_path / "pool.json"
    artifact.write_bytes(raw)
    loaded = load_pool_artifact(artifact)
    assert loaded["run_id"] == "run-1"

    tampered = dict(payload, research_only=False)
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(CandidatePoolBlockedError, match="research-only"):
        load_pool_artifact(bad)

    # 动作字段注入即拒绝
    with pytest.raises(CandidatePoolBlockedError, match="action-like"):
        validate_pool_is_observation_only(
            dict(payload, final_actions=[{"action_type": "open"}])
        )
    with pytest.raises(CandidatePoolBlockedError, match="action-like"):
        validate_pool_is_observation_only(dict(payload, buy={"price": 1.0}))


def test_history_features_row_carries_close_for_structure_admission(tmp_path):
    """批次 36 池工具 L3 输入行必须带 close（snapshot 不产出它）。

    缺 close 时 ``classify_structure`` 只能返回 unknown（链路残缺标记），
    结构准入将永远拒绝所有人——即使换手/强信号层全部通过。
    """
    import importlib

    from panfeng.regime.structure import classify_structure
    from panfeng.storage.duckdb_store import DuckDBStore

    module = importlib.import_module("tools.build_candidate_pool")
    db_name = "pool.duckdb"
    # 爬升序列：平价序列是退化输入，特征构建器会把 ma60 斜率标为 unknown
    # 哨兵（与链路残缺无关），无法验证本契约。
    closes = [round(10.0 + 0.05 * day, 4) for day in range(70)]
    from datetime import timedelta

    trade_dates = [date(2026, 8, 1) + timedelta(days=i) for i in range(70)]
    with DuckDBStore(tmp_path / db_name) as store:
        for i, close_value in enumerate(closes):
            store.connection.execute(
                """INSERT INTO daily_bars
                (thscode, trade_date, open, high, low, close, volume, turnover,
                 source, adjust, ingested_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, current_timestamp)""",
                [
                    "600000.SH",
                    trade_dates[i].isoformat(),
                    close_value - 0.1,
                    close_value + 0.1,
                    close_value - 0.2,
                    close_value,
                    100,
                    1000.0,
                    "hithink",
                    "none",
                ],
            )
    history = module._history_features(tmp_path, db_name, "600000.SH", AS_OF)
    assert history, "70 根日线必须产出特征行"
    row = history[-1]
    assert row["close"] == pytest.approx(closes[-1])
    decision = classify_structure(row)
    assert not decision.winning_rule.startswith("missing_required:")
    assert not decision.winning_rule.startswith("non_numeric:")
    assert not decision.winning_rule.startswith("invalid_")
