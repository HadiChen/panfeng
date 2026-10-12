"""结构判据口径演进重放（2026-10-12）。

对 ``daily_bars``（source=hithink、adjust=forward）全历史逐日重跑**当前**
``classify_structure``，与 1.0.0 口径基线（reversal-starter-replay-2026-09-04
README 第二节：8318/1462/871/454/47/29）对照，量化判据演进的真实世界影响。

与生产 signal_input 同口径的序列输入：
- ``low_20`` = build_features 的 20 日收盘滚动最低（含当日）；
- ``previous_close`` / ``ma60_slope_pct_5d_prev`` = 前一交易日值；
- ``chip_dense_zone_low`` 无历史数据 → breakdown 平台层级不激活（与基线同：
  基线跑批时迁移 009 之前同样无序列输入，走静态回退路径）。
"""

from __future__ import annotations

import importlib.util
import json
from collections import Counter
from pathlib import Path

import pandas as pd

from panfeng.indicators import build_features
from panfeng.indicators.structure_features import moving_average_slopes
from panfeng.regime.structure import classify_structure as classify_current
from panfeng.storage.duckdb_store import DuckDBStore


def _load_baseline_classifier():
    """加载改动前（4475d15）的分类器模块，做同帧对照。"""

    module_path = Path(__file__).parent / "baseline_structure.py"
    spec = importlib.util.spec_from_file_location("baseline_structure", module_path)
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot load baseline classifier from {module_path}")
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.classify_structure


WINDOW_END = "2026-09-23"


def main() -> int:
    root = Path(__file__).resolve().parents[6]
    store = DuckDBStore(root / "data" / "panfeng.duckdb")
    universe = [
        row[0]
        for row in store.connection.execute(
            """
            SELECT DISTINCT thscode FROM daily_bars
            WHERE source = 'hithink' AND adjust = 'forward'
            ORDER BY thscode
            """
        ).fetchall()
    ]
    counts: Counter[str] = Counter()
    baseline_counts: Counter[str] = Counter()
    shifts: Counter[tuple[str, str]] = Counter()
    per_symbol: dict[str, Counter[str]] = {}
    classify_baseline = _load_baseline_classifier()
    scanned = 0
    for thscode in universe:
        frame = pd.DataFrame(
            store.connection.execute(
                """
                SELECT trade_date, open, high, low, close, volume
                FROM daily_bars
                WHERE thscode = ? AND source = 'hithink' AND adjust = 'forward'
                  AND trade_date <= CAST(? AS DATE)
                ORDER BY trade_date
                """,
                [thscode, WINDOW_END],
            ).fetchall()
        )
        if frame.empty:
            continue
        frame.columns = ["trade_date", "open", "high", "low", "close", "volume"]
        features = build_features(frame)
        slopes = moving_average_slopes(
            features, columns=("ma5", "ma20", "ma60"), lookback=5
        )
        features["ma5_slope_pct_5d"] = slopes["ma5_slope_pct_5d"]
        features["ma20_slope_pct_5d"] = slopes["ma20_slope_pct_5d"]
        features["ma60_slope_pct_5d"] = slopes["ma60_slope_pct_5d"]
        # 黏合度公式（TODO:180）：(max - min) / close * 100。
        ma_band = features[["ma5", "ma20", "ma60"]]
        features["ma_convergence_score"] = (
            (ma_band.max(axis=1) - ma_band.min(axis=1)) / features["close"] * 100.0
        )
        closes = features["close"].tolist()
        slope60 = features["ma60_slope_pct_5d"].tolist()
        symbol_counts: Counter[str] = Counter()
        for index in range(len(features)):
            row = features.iloc[index]
            trade_date = str(pd.Timestamp(row["trade_date"]).date())
            if pd.isna(row.get("ma60")) or pd.isna(row.get("ma_convergence_score")):
                continue
            scanned += 1
            previous_close = float(closes[index - 1]) if index > 0 else None
            previous_slope = (
                float(slope60[index - 1])
                if index > 0 and not pd.isna(slope60[index - 1])
                else None
            )
            row_dict = {
                "trade_date": trade_date,
                "close": float(row["close"]),
                "low": float(row["low"]) if not pd.isna(row.get("low")) else None,
                "ma5": float(row["ma5"]),
                "ma20": float(row["ma20"]),
                "ma60": float(row["ma60"]),
                "ma5_slope_pct_5d": float(row["ma5_slope_pct_5d"]),
                "ma20_slope_pct_5d": float(row["ma20_slope_pct_5d"]),
                "ma60_slope_pct_5d": float(row["ma60_slope_pct_5d"]),
                "ma_convergence_score": float(row["ma_convergence_score"]),
                "low_20": float(row["low_20"]),
                "invalidation_price": float(row["low_20"]),
                "volume_5_vs_prev5_ratio": (
                    float(row["volume_5_vs_prev5_ratio"])
                    if not pd.isna(row.get("volume_5_vs_prev5_ratio"))
                    else None
                ),
                "previous_close": previous_close,
                "ma60_slope_pct_5d_prev": previous_slope,
            }
            decision = classify_current(row_dict)
            baseline_decision = classify_baseline(row_dict)
            counts[decision.stage.value] += 1
            baseline_counts[baseline_decision.stage.value] += 1
            if decision.stage.value != baseline_decision.stage.value:
                shifts[(baseline_decision.stage.value, decision.stage.value)] += 1
            symbol_counts[decision.stage.value] += 1
        per_symbol[thscode] = symbol_counts

    report = {
        "window_end": WINDOW_END,
        "universe": len(universe),
        "scanned_rows": scanned,
        "baseline_stage_counts": dict(sorted(baseline_counts.items())),
        "stage_counts": dict(sorted(counts.items())),
        "stage_shifts": {
            f"{old} -> {new}": count
            for (old, new), count in sorted(shifts.items(), key=lambda item: -item[1])
        },
        "per_symbol": {
            symbol: dict(sorted(inner.items()))
            for symbol, inner in sorted(per_symbol.items())
        },
    }
    out = Path(__file__).parent / "replay-result.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {k: report[k] for k in ("universe", "scanned_rows", "stage_counts")},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
