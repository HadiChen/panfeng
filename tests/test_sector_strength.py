"""Batch 38 / P3-1b sector strength guards (TODO:732-733)."""

import json
from datetime import date, datetime, timezone

import pytest

from panfeng.screening.sector_strength import (
    SectorStrengthBlockedError,
    build_sector_strength,
    load_sector_strength_artifact,
    render_sector_strength_artifact,
    sector_strength_artifact_name,
)

AS_OF = date(2026, 10, 16)


def _closes(base: float, daily_pct: float, n: int = 40) -> list[float]:
    return [base * ((1.0 + daily_pct) ** i) for i in range(n)]


def _inputs():
    return {
        "000001.SH": _closes(3000.0, 0.0005),
        "881101.TI": _closes(1000.0, 0.005),  # 强于基准
        "881102.TI": _closes(1000.0, -0.004),  # 弱于基准
        "881103.TI": _closes(1000.0, 0.010),  # 加速（climax 风险）
    }


def _build(**overrides):
    kwargs = dict(
        index_closes=_inputs(),
        as_of=AS_OF,
        run_id="run-1",
        limit_up_pool=[
            {"thscode": "a.SZ", "continue_day_cnt": 3},
            {"thscode": "b.SZ", "continue_day_cnt": 1},
            {"thscode": "c.SZ", "continue_day_cnt": 1},
        ],
        sector_by_symbol={"a.SZ": ("881101.TI",), "b.SZ": ("881102.TI",)},
        etf_closes={"510300.SH": _closes(4.0, 0.001)},
        generated_at=datetime(2026, 10, 16, 12, 0, tzinfo=timezone.utc),
    )
    kwargs.update(overrides)
    return build_sector_strength(**kwargs)


def test_sector_strength_ranks_by_relative_strength():
    strength = _build()
    assert strength.status == "complete"
    ranked = [row for row in strength.rows if row["status"] == "available"]
    assert [row["thscode"] for row in ranked][:2] == ["881103.TI", "881101.TI"]
    assert ranked[0]["rank"] == 1
    assert ranked[0]["chase_risk"] is True  # 加速 → 高潮追逐标记
    weak = next(row for row in ranked if row["thscode"] == "881102.TI")
    assert weak["sector_stage"] in ("retreat",)
    assert weak["relative_strength"] < 0


def test_insufficient_history_row_is_unavailable_not_dropped():
    closes = dict(_inputs())
    closes["881199.TI"] = [1000.0] * 5
    strength = _build(index_closes=closes)
    row = next(row for row in strength.rows if row["thscode"] == "881199.TI")
    assert row["status"] == "unavailable"
    assert "insufficient_history" in row["reason_codes"]


def test_benchmark_confirmation_risk_off_on_retreat():
    closes = dict(_inputs())
    closes["000001.SH"] = _closes(3000.0, -0.004)  # 基准下跌 → risk_off
    strength = _build(index_closes=closes)
    confirmation = strength.benchmark_confirmation
    assert confirmation["sector_stage"] == "retreat"
    assert confirmation["risk_off"] is True


def test_correlation_matrix_is_symmetric_with_unit_diagonal():
    strength = _build()
    matrix = strength.correlation_matrix
    assert matrix["status"] == "available"
    payload = matrix["matrix"]
    for left, row in payload.items():
        assert row[left] == 1.0
        for right, value in row.items():
            if left != right:
                assert row[right] == payload[right][left]
                assert -1.0 <= value <= 1.0


def test_leader_concentration_with_and_without_attribution():
    strength = _build()
    concentration = strength.leader_concentration
    assert concentration["limit_up_count"] == 3
    assert concentration["ladder_ge2_count"] == 1
    assert concentration["sector_top1_share"] == pytest.approx(0.5)
    assert concentration["sector_attribution"] == "available"

    without = _build(sector_by_symbol=None)
    bare = without.leader_concentration
    assert bare["sector_top1_share"] is None
    assert bare["sector_attribution"] == "unavailable"


def test_etf_notes_carry_data_gap():
    strength = _build()
    notes = strength.etf_notes
    assert notes["status"] == "available"
    assert "data_gap" in notes
    etf = notes["etfs"][0]
    assert etf["thscode"] == "510300.SH"
    assert etf["relative_strength"] is not None


def test_missing_benchmark_fails_closed():
    closes = dict(_inputs())
    closes.pop("000001.SH")
    with pytest.raises(SectorStrengthBlockedError, match="benchmark"):
        _build(index_closes=closes)


def test_all_unavailable_rows_block_the_artifact():
    closes = {code: [1000.0] * 3 for code in ("881101.TI", "881102.TI")}
    closes["000001.SH"] = _closes(3000.0, 0.0005)
    strength = _build(index_closes=closes)
    assert strength.status == "blocked"
    assert "no index" in (strength.blocked_reason or "")


def test_sector_strength_artifact_is_frozen_and_observation_only(tmp_path):
    strength = _build()
    raw = render_sector_strength_artifact(strength)
    payload = json.loads(raw.decode("utf-8"))
    assert payload["research_only"] is True
    assert payload["offline"] is True
    assert payload["coverage"]["ranked"] == 3
    assert "320" in payload["coverage"]["note"]  # 覆盖缺口显式披露
    again = render_sector_strength_artifact(_build())
    assert again == raw  # 逐字节幂等

    path = tmp_path / sector_strength_artifact_name(AS_OF)
    path.write_bytes(raw)
    loaded = load_sector_strength_artifact(path)
    assert loaded["run_id"] == "run-1"

    tampered = dict(payload, research_only=False)
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(SectorStrengthBlockedError, match="research-only"):
        load_sector_strength_artifact(bad)

    injected = dict(payload, sell={"price": 1.0})
    (tmp_path / "injected.json").write_text(json.dumps(injected), encoding="utf-8")
    with pytest.raises(SectorStrengthBlockedError, match="action-like"):
        load_sector_strength_artifact(tmp_path / "injected.json")


def test_forbidden_vocab_never_appears_in_sector_strength():
    import pathlib

    source = pathlib.Path("panfeng/screening/sector_strength.py").read_text(
        encoding="utf-8"
    )
    for forbidden in ("turnover_rate", "volume_ratio", "market_cap", "流通股本"):
        assert forbidden not in source, forbidden
