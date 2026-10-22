"""Minute dual-source alignment diagnosis (batch 44, data-debt closeout).

侦察实证（2026-10-19，真实库 10-12~10-16）：两源时间戳语义同向
（off=0 匹配率显著最优），close 差异全部为 tick 级快照取值噪声
（最大 0.26%，sina bar close = 分钟内末笔成交 vs tencent 分时点 =
分钟末快照），开盘波动放大暴露。批次 40 证据里"时间戳语义错位"
属错误归因；本模块把对齐/错位变成可测判定，而不是修一个不存在的错位。

research_only：诊断结论只进观测工件，决策链零消费方。
（批次 46 的新低翻转合并复用本模块的 NOISE_CEILING_BPS 口径，实现
位于 tools/a_share_intraday_probe.py —— 探针工具刻意 stdlib-only，
常量由 tests 钉住两边一致。）
"""

from __future__ import annotations

from typing import Any

import pandas as pd

#: 同 intraday_validation.SOURCE_TOLERANCE 的口径（0.1%）。
DEFAULT_TOLERANCE_BPS = 10.0
#: tick 级快照噪声上限：超过它就不是"两边取值口径不同"能解释的。
NOISE_CEILING_BPS = 30.0
#: 系统性位移的搜索窗（真实源语义差只可能是分钟粒度的±1~2）。
MAX_OFFSET_MINUTES = 2

_SESSION_BUCKETS: tuple[tuple[str, tuple[int, int], tuple[int, int]], ...] = (
    # (bucket 名, 起时刻, 止时刻) —— 闭区间，分钟粒度。
    ("open_30", (9, 31), (10, 0)),
    ("tail_30", (14, 30), (15, 0)),
)
_MID = "mid"


def _paired_closes(frame: pd.DataFrame) -> pd.DataFrame:
    """同 (symbol, timestamp) 双源 close 配对（只比 close：tencent 无 OHLC）。"""

    sources = sorted(frame["source"].unique())
    if len(sources) < 2:
        raise ValueError(f"dual-source alignment needs two sources, got {sources}")
    primary, secondary = sources[0], sources[1]
    left = frame[frame["source"] == primary][["thscode", "timestamp", "close"]]
    right = frame[frame["source"] == secondary][["thscode", "timestamp", "close"]]
    merged = left.merge(
        right, on=["thscode", "timestamp"], suffixes=("_a", "_b"), how="inner"
    )
    merged["close_a"] = merged["close_a"].astype(float)
    merged["close_b"] = merged["close_b"].astype(float)
    merged = merged[(merged["close_a"] > 0) & (merged["close_b"] > 0)]
    merged["diff_bps"] = (
        (merged["close_b"] - merged["close_a"]).abs() / merged["close_b"] * 10_000.0
    )
    return merged


def offset_diagnosis(
    frame: pd.DataFrame, *, max_offset_minutes: int = MAX_OFFSET_MINUTES
) -> dict[str, Any]:
    """系统性时间位移诊断：tencent 点 t 对 akshare bar t+off 的匹配质量。

    对每个交易日独立测：把次要源整体平移 off 分钟后再与主源同戳配对，
    统计容差内一致率。真实数据预期 off=0 最优（两源都标窗口结束时刻）；
    若某非零 off 显著最优，才存在真正的语义错位（``shifted``）。
    """

    merged = _paired_closes(frame)
    if merged.empty:
        raise ValueError("no paired close bars between the two sources")
    tolerance = DEFAULT_TOLERANCE_BPS
    primary = sorted(frame["source"].unique())[0]
    secondary = sorted(frame["source"].unique())[1]
    offsets = range(-max_offset_minutes, max_offset_minutes + 1)
    per_offset: dict[int, dict[str, int]] = {}
    for offset in offsets:
        base = frame[frame["source"] == primary][["thscode", "timestamp", "close"]]
        other = frame[frame["source"] == secondary][
            ["thscode", "timestamp", "close"]
        ].copy()
        # off=1 表示：次要源 t-1 分钟的 bar 对到主源 t 的点。
        other["timestamp"] = other["timestamp"] - pd.Timedelta(minutes=offset)
        paired = base.merge(
            other, on=["thscode", "timestamp"], suffixes=("_a", "_b"), how="inner"
        )
        diff = (
            (paired["close_b"].astype(float) - paired["close_a"].astype(float)).abs()
            / paired["close_b"].astype(float)
            * 10_000.0
        )
        per_offset[offset] = {
            "matched": int(len(paired)),
            "agree": int((diff <= tolerance).sum()),
        }

    def agree_ratio(offset: int) -> float:
        stats = per_offset[offset]
        return stats["agree"] / stats["matched"] if stats["matched"] else 0.0

    ratios = {offset: agree_ratio(offset) for offset in offsets}
    best = max(ratios, key=lambda offset: (ratios[offset], -abs(offset)))
    if best == 0 and ratios[0] >= 0.9:
        status = "aligned"
    elif best != 0 and ratios[best] >= 0.9 and ratios[best] - max(ratios[0], 0.0) > 0.2:
        status = "shifted"
    else:
        status = "inconclusive"
    return {
        "status": "available",
        "tolerance_bps": tolerance,
        "max_offset_minutes": max_offset_minutes,
        "alignment_status": status,
        "best_offset_minutes": best,
        "offset_stats": {
            str(offset): {
                "matched": per_offset[offset]["matched"],
                "agree": per_offset[offset]["agree"],
                "agree_ratio": round(ratios[offset], 4),
            }
            for offset in offsets
        },
    }


def session_bucket_density(
    frame: pd.DataFrame, *, tolerance_bps: float = DEFAULT_TOLERANCE_BPS
) -> dict[str, Any]:
    """mismatch 密度的时段分桶：开盘 30 分 / 盘中 / 尾盘 30 分。"""

    merged = _paired_closes(frame)
    if merged.empty:
        raise ValueError("no paired close bars between the two sources")
    merged["minute"] = merged["timestamp"].dt.hour * 60 + merged["timestamp"].dt.minute

    def bucket_of(minute: int) -> str:
        for name, (h0, m0), (h1, m1) in _SESSION_BUCKETS:
            if h0 * 60 + m0 <= minute <= h1 * 60 + m1:
                return name
        return _MID

    merged["bucket"] = merged["minute"].map(bucket_of)
    buckets: dict[str, dict[str, Any]] = {}
    for name in ("open_30", "mid", "tail_30"):
        group = merged[merged["bucket"] == name]
        mismatched = int((group["diff_bps"] > tolerance_bps).sum())
        compared = int(len(group))
        buckets[name] = {
            "compared": compared,
            "mismatched": mismatched,
            # 密度用"每万对 bar 的 mismatch 数"表达跨时段可比性。
            "mismatch_density_bps": round(
                mismatched / compared * 10_000.0 if compared else 0.0, 2
            ),
        }
    return {
        "status": "available",
        "tolerance_bps": tolerance_bps,
        "buckets": buckets,
        "compared_total": int(len(merged)),
        "mismatch_total": int((merged["diff_bps"] > tolerance_bps).sum()),
    }


def band_classification(
    frame: pd.DataFrame,
    *,
    tolerance_bps: float = DEFAULT_TOLERANCE_BPS,
    noise_ceiling_bps: float = NOISE_CEILING_BPS,
    max_anomaly_rows: int = 20,
) -> dict[str, Any]:
    """三层噪声带宽分层：tick 一致 / 快照取值噪声 / 真异常。"""

    merged = _paired_closes(frame)
    if merged.empty:
        raise ValueError("no paired close bars between the two sources")
    tick = int((merged["diff_bps"] <= tolerance_bps).sum())
    noise = int(
        (
            (merged["diff_bps"] > tolerance_bps)
            & (merged["diff_bps"] <= noise_ceiling_bps)
        ).sum()
    )
    anomaly = merged[merged["diff_bps"] > noise_ceiling_bps]
    rows = [
        {
            "thscode": row["thscode"],
            "timestamp": row["timestamp"].isoformat(),
            "close_akshare_or_primary": float(row["close_a"]),
            "close_tencent_or_secondary": float(row["close_b"]),
            "diff_bps": round(float(row["diff_bps"]), 2),
        }
        for _, row in anomaly.head(max_anomaly_rows).iterrows()
    ]
    return {
        "status": "available",
        "tolerance_bps": tolerance_bps,
        "noise_ceiling_bps": noise_ceiling_bps,
        "compared_total": int(len(merged)),
        "bands": {
            "tick_consistent": tick,
            "snapshot_noise": noise,
            "true_anomaly": int(len(anomaly)),
        },
        "true_anomaly_rows": rows,
    }
