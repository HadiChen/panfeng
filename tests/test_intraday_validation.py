"""Batch 40 (TODO:737) independent minute-level validation tests — red first."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from panfeng.screening.intraday_validation import (
    IntradayValidationError,
    check_t1_violations,
    intraday_validation_artifact_name,
    load_intraday_validation_artifact,
    render_intraday_validation_artifact,
    validate_intraday_assumptions,
)

GENERATED_AT = datetime(2026, 10, 16, 19, 30, tzinfo=timezone.utc)


def _day_stamps(day: str) -> pd.DatetimeIndex:
    morning = pd.date_range(f"{day} 09:31", periods=120, freq="1min")
    afternoon = pd.date_range(f"{day} 13:01", periods=120, freq="1min")
    return morning.append(afternoon)


def _frame(
    days: int = 2, sources: tuple[str, ...] = ("akshare", "tencent")
) -> pd.DataFrame:
    frames = []
    for index in range(days):
        day = (pd.Timestamp("2026-10-14") + pd.Timedelta(days=index)).date().isoformat()
        stamps = _day_stamps(day)
        for source_index, source in enumerate(sources):
            base = 10.0 + source_index * 0.0005  # 5bp offset: inside tolerance
            frames.append(
                pd.DataFrame(
                    {
                        "thscode": "000001.SZ",
                        "timestamp": stamps,
                        "open": base,
                        "high": base * 1.002,
                        "low": base * 0.998,
                        "close": base,
                        "volume": 1000,
                        "turnover": 10_000.0,
                        "source": source,
                    }
                )
            )
    return pd.concat(frames, ignore_index=True)


def test_completeness_gap_and_lunch_clean():
    frame = _frame(days=2)
    # 在第一个训练日上午挖一个 1 分钟缺口。
    hole = frame[(frame["timestamp"] == pd.Timestamp("2026-10-14 10:05:00"))]
    frame = frame.drop(hole.index)
    payload = validate_intraday_assumptions(
        frame,
        as_of=date(2026, 10, 16),
        run_id="run-x",
        generated_at=GENERATED_AT,
    )
    completeness = payload["completeness"]
    assert completeness["expected_bars_per_day"] == 240
    assert completeness["lunch_break_violations"] == 0
    # 缺口按 (symbol, source, day) 分组计：双源各报一个。
    assert completeness["gap_total"] == 2
    assert completeness["gaps"][0]["missing_minutes"] == 1


def test_cross_source_inconsistency_detected():
    frame = _frame(days=2)
    # 把 tencent 源一根 close 抬 1%（超 0.1% 容差）。
    mask = frame["timestamp"] == pd.Timestamp("2026-10-14 09:35:00")
    frame.loc[mask & (frame["source"] == "tencent"), "close"] *= 1.01
    payload = validate_intraday_assumptions(
        frame,
        as_of=date(2026, 10, 16),
        run_id="run-x",
        generated_at=GENERATED_AT,
    )
    cross = payload["cross_source"]
    assert cross["status"] == "available"
    assert cross["inconsistency_total"] == 1
    assert cross["inconsistencies"][0]["field"] == "close"
    assert cross["inconsistencies"][0]["value_a"] == pytest.approx(10.0)


def test_fill_assumption_known_values():
    # 构造：close 恒 10.0，次根 open 恒 10.02 → 每根价差 20bps。
    frame = _frame(days=2, sources=("only",))
    frame["close"] = 10.0
    frame["open"] = 10.02
    payload = validate_intraday_assumptions(
        frame,
        as_of=date(2026, 10, 16),
        run_id="run-x",
        generated_at=GENERATED_AT,
        holdout_days=1,
    )
    fill = payload["fill_assumption"]
    # 训练日只有 10-14：239 根（240 根去掉最后一根——没有次根）。
    assert fill["n"] == 239
    assert fill["p50_bps"] == pytest.approx(20.0)
    assert fill["max_bps"] == pytest.approx(20.0)
    assert fill["independent_of_daily_validation"] is True


def test_slippage_band_known_values():
    frame = _frame(days=2, sources=("only",))
    frame["close"] = 10.0
    frame["high"] = 10.05
    frame["low"] = 9.95
    payload = validate_intraday_assumptions(
        frame,
        as_of=date(2026, 10, 16),
        run_id="run-x",
        generated_at=GENERATED_AT,
        holdout_days=1,
    )
    band = payload["slippage_band"]
    assert band["n"] == 240  # 训练日 1 天 × 240 根（holdout 已剔除）
    assert band["p50_bps"] == pytest.approx(100.0)


def test_holdout_excluded_from_statistics():
    # holdout 日故意造极端值：若混进训练统计，max 会被污染。
    frame = _frame(days=2, sources=("only",))
    holdout_mask = frame["timestamp"].dt.date == pd.Timestamp("2026-10-15").date()
    frame.loc[holdout_mask, "high"] = frame.loc[holdout_mask, "close"] * 1.5
    payload = validate_intraday_assumptions(
        frame,
        as_of=date(2026, 10, 16),
        run_id="run-x",
        generated_at=GENERATED_AT,
        holdout_days=1,
    )
    assert payload["holdout_days"] == ["2026-10-15"]
    assert payload["train_days"] == ["2026-10-14"]
    # 训练日原始 high/low = ±0.2% → 40bps；holdout 的 1.5 倍极端值若泄漏
    # 进统计 max 会跳到 ~500bps，max 仍是 40 = holdout 确实被剔除。
    assert payload["slippage_band"]["max_bps"] == pytest.approx(40.0)
    assert payload["holdout_coverage"]["2026-10-15"] == 240


def test_t1_same_day_sell_rejected_next_day_allowed():
    fills = [
        {"thscode": "000001.SZ", "side": "buy", "trade_date": "2026-10-15"},
        {"thscode": "000001.SZ", "side": "sell", "trade_date": "2026-10-15"},
        {"thscode": "000001.SZ", "side": "sell", "trade_date": "2026-10-16"},
    ]
    violations = check_t1_violations(fills)
    assert len(violations) == 1
    assert "fill[1]" in violations[0]
    assert check_t1_violations(fills[:1] + fills[2:]) == []


def test_empty_and_missing_columns_blocked():
    with pytest.raises(IntradayValidationError):
        validate_intraday_assumptions(
            pd.DataFrame(),
            as_of=date(2026, 10, 16),
            run_id="run-x",
            generated_at=GENERATED_AT,
        )
    with pytest.raises(IntradayValidationError):
        validate_intraday_assumptions(
            _frame().drop(columns=["close"]),
            as_of=date(2026, 10, 16),
            run_id="run-x",
            generated_at=GENERATED_AT,
        )
    with pytest.raises(IntradayValidationError):
        # 只有一天数据，无法留出 holdout。
        validate_intraday_assumptions(
            _frame(days=1),
            as_of=date(2026, 10, 16),
            run_id="run-x",
            generated_at=GENERATED_AT,
        )


def test_artifact_observation_only_and_load_fail_closed(tmp_path: Path):
    payload = validate_intraday_assumptions(
        _frame(days=2),
        as_of=date(2026, 10, 16),
        run_id="run-x",
        generated_at=GENERATED_AT,
    )
    assert payload["research_only"] is True
    raw = render_intraday_validation_artifact(payload)

    path = tmp_path / intraday_validation_artifact_name(date(2026, 10, 16))
    path.write_bytes(raw)
    loaded = load_intraday_validation_artifact(str(path))
    assert loaded["fill_assumption"]["independent_of_daily_validation"] is True

    tampered = payload.copy()
    tampered["offline"] = False
    bad = tmp_path / "tampered.json"
    bad.write_text(
        render_intraday_validation_artifact(tampered).decode("utf-8"),
        encoding="utf-8",
    )
    with pytest.raises(IntradayValidationError):
        load_intraday_validation_artifact(str(bad))


def test_cross_source_reports_alignment_diagnosis():
    # 批次 44：_cross_source 透传对齐诊断——同向夹具必须判 aligned，
    # 且三层带宽分层的 compared_total 与 inconsistency 口径一致。
    payload = validate_intraday_assumptions(
        _frame(days=2),
        as_of=date(2026, 10, 16),
        run_id="run-x",
        generated_at=GENERATED_AT,
    )
    alignment = payload["cross_source"]["alignment"]
    assert alignment["offset_diagnosis"]["alignment_status"] == "aligned"
    assert alignment["offset_diagnosis"]["best_offset_minutes"] == 0
    assert alignment["band_classification"]["bands"]["true_anomaly"] == 0
    density = alignment["session_density"]
    assert density["compared_total"] == payload["cross_source"]["compared_bars"]
