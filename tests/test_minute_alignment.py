"""Batch 44 (data-debt: minute dual-source alignment) tests — red first.

侦察实证（2026-10-19，真实库）：两源时间戳语义同向（off=0 最优），
mismatch 全部为 tick 级快照取值噪声（最大 0.26%）。本模块把"对齐/错位"
从猜测变成可测判定：offset 诊断 + 分时段密度 + 噪声带宽分层。
"""

from __future__ import annotations

import pandas as pd
import pytest

from panfeng.screening.minute_alignment import (
    NOISE_CEILING_BPS,
    band_classification,
    offset_diagnosis,
    session_bucket_density,
)


def _stamps(day: str = "2026-10-15") -> pd.DatetimeIndex:
    morning = pd.date_range(f"{day} 09:31", periods=120, freq="1min")
    afternoon = pd.date_range(f"{day} 13:01", periods=120, freq="1min")
    return morning.append(afternoon)


def _dual_frame(*, akshare_shift_minutes: int = 0) -> pd.DataFrame:
    """同向双源夹具：两源 close 同为一条缓慢趋势线（同戳完全一致）。

    ``akshare_shift_minutes`` 把 akshare 整体平移 N 分钟，模拟真实的时间
    语义错位源。
    """

    stamps = _stamps()
    # 相邻分钟 19bps 的趋势（0.02 绝对差 / ~10 元 ≈ 19bps > 10bps 容差）：
    # 平移 1 分钟必然分叉，避免"两种算法碰巧相等"的假绿夹具。
    close = 10.0 + 0.02 * pd.Series(range(len(stamps)), dtype="float64")
    akshare_stamps = stamps + pd.Timedelta(minutes=akshare_shift_minutes)
    frames = []
    for source, index in (("akshare", akshare_stamps), ("tencent", stamps)):
        frames.append(
            pd.DataFrame(
                {
                    "thscode": "000001.SZ",
                    "timestamp": index,
                    "open": close,
                    "high": close,
                    "low": close,
                    "close": close.values,
                    "volume": 1000,
                    "turnover": 10_000.0,
                    "source": source,
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def test_offset_diagnosis_aligned_when_off_zero_is_best():
    report = offset_diagnosis(_dual_frame())
    assert report["alignment_status"] == "aligned"
    assert report["best_offset_minutes"] == 0
    assert report["offset_stats"]["0"]["agree_ratio"] == pytest.approx(1.0)
    # 邻近 offset 的匹配率必须显著更差（否则 aligned 判定不可信）。
    assert report["offset_stats"]["1"]["agree_ratio"] < 0.5
    assert report["offset_stats"]["-1"]["agree_ratio"] < 0.5


def test_offset_diagnosis_detects_shifted_source():
    # 夹具把 akshare（主源）整体晚 1 分钟；best_offset 的符号 =
    # 次要源（tencent）相对主源的时间提前量，故检出 -1。
    report = offset_diagnosis(_dual_frame(akshare_shift_minutes=1))
    assert report["alignment_status"] == "shifted"
    assert report["best_offset_minutes"] == -1


def test_session_bucket_density_flags_opening_session():
    frame = _dual_frame()
    # 只在开盘 30 分钟段（09:31-10:00）注入 20bps 差值。
    opening = frame["timestamp"].dt.time.between(
        pd.Timestamp("09:31").time(), pd.Timestamp("10:00").time()
    )
    mask = opening & (frame["source"] == "tencent")
    frame.loc[mask, "close"] = frame.loc[mask, "close"] * 1.002
    report = session_bucket_density(frame, tolerance_bps=10.0)
    assert set(report["buckets"]) == {"open_30", "mid", "tail_30"}
    opening_density = report["buckets"]["open_30"]["mismatch_density_bps"]
    mid_density = report["buckets"]["mid"]["mismatch_density_bps"]
    assert opening_density > mid_density * 10
    assert report["buckets"]["open_30"]["compared"] > 0
    assert report["compared_total"] == 240


def test_band_classification_layers_by_noise_ceiling():
    frame = _dual_frame()
    # tencent 段从全局 index 240 起：取其前 3 行注入 5/20/100bps 差。
    tencent_mask = frame["source"] == "tencent"
    tencent_index = frame.index[tencent_mask][:3]
    for row_index, rel in zip(tencent_index, (0.0005, 0.002, 0.01)):
        frame.loc[row_index, "close"] *= 1 + rel
    report = band_classification(frame, tolerance_bps=10.0)
    assert report["tolerance_bps"] == 10.0
    assert report["noise_ceiling_bps"] == NOISE_CEILING_BPS
    assert report["bands"]["tick_consistent"] > 0
    # 5bps → tick 一致；20bps → 快照噪声；100bps → 真异常。三层各 1 条。
    assert report["bands"]["snapshot_noise"] == 1
    # 100bps 差超过 30bps 噪声上限：唯一真异常，逐条列样。
    assert report["bands"]["true_anomaly"] == 1
    assert len(report["true_anomaly_rows"]) == 1
    assert report["true_anomaly_rows"][0]["diff_bps"] > NOISE_CEILING_BPS


def test_band_classification_requires_comparable_close():
    empty = pd.DataFrame(columns=["thscode", "timestamp", "close", "source"])
    with pytest.raises(ValueError):
        band_classification(empty)
