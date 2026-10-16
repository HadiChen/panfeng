"""Freeze the real TODO 492 divergence-scenario samples.

Each sample is one genuine occurrence found by ``tools/scan_divergence_scenarios.py``
in real persisted bars, classified by the three producers themselves:

- only_relative_strength — MACD and RSI both ``none``, relative strength bearish.
- only_macd              — RSI and relative strength both ``none``, MACD bearish.
- combination            — all three bearish on the same day.

Each artifact embeds the input slice, all three producer results, the production
divergence mapping (``signal_input`` semantics, including ``_divergence_grade``
for MACD-bearish days) and the real ``apply_risk_overlay`` outcome in both the
watch-only and the confirmed-entry scenario, so the replay test proves offline
that a single divergence family only downgrades no matter which producer raised
it — and that three concurrent divergences still collapse to one evidence family.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

import duckdb
import pandas as pd

# ``panfeng.automation.signal_input`` reaches ``tools.a_share_intraday_probe``,
# so the repo root (not this script's directory) must be importable.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.automation.signal_input import _divergence_grade
from panfeng.indicators.divergence import (
    RELATIVE_STRENGTH_DIVERGENCE_ALGORITHM_VERSION,
    RSI_DIVERGENCE_ALGORITHM_VERSION,
    relative_strength_divergence,
    rsi_divergence,
)
from panfeng.indicators.features import relative_strength
from panfeng.indicators.momentum import macd_divergence
from panfeng.indicators.relative_strength_producer import (
    RELATIVE_STRENGTH_ALGORITHM_VERSION,
)
from panfeng.indicators.rsi import RSI_ALGORITHM_VERSION, rsi
from panfeng.risk.overlay import apply_risk_overlay

EVIDENCE_DIR = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "v2"
    / "implementation-plan"
    / "end-to-end"
    / "evidence"
    / "p2-2-divergence-real-data"
)
BENCHMARK = "000001.SH"
WINDOW = 120
RS_WINDOW = 20

# (symbol, trade_date, scenario) — each verified as a genuine occurrence.
SCENARIOS = (
    ("000426.SZ", "2026-08-31", "only_relative_strength"),
    ("002156.SZ", "2026-07-28", "only_macd"),
    ("688072.SH", "2026-08-11", "combination"),
)


def _classify(kinds: dict[str, str]) -> str:
    bearish = {name for name, kind in kinds.items() if kind == "bearish"}
    comparable = [kind for kind in kinds.values() if kind != "unknown"]
    assert len(comparable) == 3, f"a scenario must compare all three: {kinds}"
    if len(bearish) >= 2:
        return "combination"
    (only,) = bearish if len(bearish) == 1 else ("",)
    return f"only_{only}"


def _freeze(con: duckdb.DuckDBPyConnection, symbol: str, day: str, scenario: str):
    rows = con.execute(
        """
        SELECT trade_date, close FROM daily_bars
        WHERE thscode = ? AND adjust = 'forward' AND source = 'hithink'
        ORDER BY trade_date
        """,
        [symbol],
    ).fetchall()
    bench_map = {
        row[0]: float(row[1])
        for row in con.execute(
            """
            SELECT trade_date, close FROM index_daily_bars
            WHERE thscode = ? AND adjust = 'none' AND source = 'hithink'
            """,
            [BENCHMARK],
        ).fetchall()
    }
    dates = [row[0] for row in rows]
    closes = [float(row[1]) for row in rows]
    end = dates.index(pd.Timestamp(day).date())
    window_dates = dates[end - WINDOW + 1 : end + 1]
    window_closes = closes[end - WINDOW + 1 : end + 1]
    benchmark = [bench_map[d] for d in window_dates]

    close_series = pd.Series(window_closes)
    bench_series = pd.Series(benchmark, dtype=float)

    rsi_series = rsi(close_series, period=14)
    rs_series = relative_strength(close_series, bench_series, window=RS_WINDOW)
    rsi_result = rsi_divergence(
        close_series, rsi_series, data_date=day, adjustment_mode="forward"
    )
    macd_result = macd_divergence(
        close_series, data_date=day, adjustment_mode="forward"
    )
    rs_result = relative_strength_divergence(
        close_series, rs_series, data_date=day, adjustment_mode="forward"
    )

    kinds = {
        "macd": macd_result.values["divergence"],
        "rsi": rsi_result.values["divergence"],
        "relative_strength": rs_result.values["divergence"],
    }
    assert _classify(kinds) == scenario, f"{symbol} {day}: {kinds} != {scenario}"

    bearish_divergence = any(kind == "bearish" for kind in kinds.values())
    # signal_input.py:2646-2651 — only MACD grades finely, and only via the real
    # production grader; RSI / relative strength alone stay a soft early warning.
    grade = "early_warning"
    if kinds["macd"] == "bearish":
        grade = _divergence_grade(macd_result)

    overlay_cases = {}
    for label, candidate in (
        (
            "watch_only",
            {
                "classification": "watch_only",
                "bearish_divergence": bearish_divergence,
                "divergence_grade": grade,
                "rsi_divergence_kind": kinds["rsi"],
                "macd_divergence_kind": kinds["macd"],
                "relative_strength_divergence_kind": kinds["relative_strength"],
            },
        ),
        (
            "confirmed_entry_no_position",
            {
                "action_type": "open",
                "bearish_divergence": bearish_divergence,
                "divergence_grade": grade,
                "rsi_divergence_kind": kinds["rsi"],
                "macd_divergence_kind": kinds["macd"],
                "relative_strength_divergence_kind": kinds["relative_strength"],
            },
        ),
    ):
        assessment = apply_risk_overlay(candidate)
        overlay_cases[label] = {
            "candidate": candidate,
            "status": str(assessment.status),
            "overlay": str(assessment.overlay),
            "reason_codes": list(assessment.reason_codes),
            "evidence_families": list(assessment.evidence_families),
            "hard_veto": assessment.hard_veto,
            "action_before": str(assessment.action_before),
            "action_after": str(assessment.action_after),
        }

    payload = {
        "sample": "p2_2_divergence_scenario",
        "scenario": scenario,
        "symbol": symbol,
        "benchmark": BENCHMARK,
        "data_date": day,
        "adjust": "forward",
        "source": "hithink",
        "input_slice": [
            {"trade_date": d.isoformat(), "close": c, "benchmark_close": b}
            for d, c, b in zip(window_dates, window_closes, benchmark)
        ],
        "rsi_period": 14,
        "rs_window": RS_WINDOW,
        "rsi_algorithm_version": RSI_ALGORITHM_VERSION,
        "rsi_divergence_algorithm_version": RSI_DIVERGENCE_ALGORITHM_VERSION,
        "relative_strength_algorithm_version": RELATIVE_STRENGTH_ALGORITHM_VERSION,
        "relative_strength_divergence_algorithm_version": RELATIVE_STRENGTH_DIVERGENCE_ALGORITHM_VERSION,
        "rsi14": float(rsi_series.iloc[-1]),
        "relative_strength": float(rs_series.iloc[-1]),
        "rsi_divergence": rsi_result.to_dict(),
        "macd_divergence": macd_result.to_dict(),
        "relative_strength_divergence": rs_result.to_dict(),
        "divergence_kinds": kinds,
        "bearish_divergence": bearish_divergence,
        "divergence_grade": grade,
        "overlay_cases": overlay_cases,
    }
    name = f"p2_2_scenario_{scenario}_{symbol}.json"
    (EVIDENCE_DIR / name).write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    sums_path = EVIDENCE_DIR / "SHA256SUMS"
    lines = [
        f"{hashlib.sha256(a.read_bytes()).hexdigest()}  {a.name}"
        for a in sorted(EVIDENCE_DIR.glob("p2_2_*.json"))
    ]
    sums_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"frozen {name}: kinds={kinds} grade={grade}")
    for label, case in overlay_cases.items():
        print(
            f"   {label}: {case['status']}/{case['overlay']} "
            f"reasons={case['reason_codes']} "
            f"{case['action_before']}->{case['action_after']} "
            f"hard_veto={case['hard_veto']} families={case['evidence_families']}"
        )


def main() -> None:
    con = duckdb.connect("data/panfeng.duckdb", read_only=True)
    for symbol, day, scenario in SCENARIOS:
        _freeze(con, symbol, day, scenario)
    con.close()


if __name__ == "__main__":
    main()
