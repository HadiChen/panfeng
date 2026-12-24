#!/usr/bin/env python3
"""Point-in-time fundamentals factor tier backtest (batch 60).

Uses the ``hithink_pit_restated`` source only.  As-of visibility is the
statutory disclosure date stamped at backfill time; no future report is ever
visible.  Values are restated current-caliber figures — this is look-ahead
safe but NOT a true point-in-time snapshot, and every report says so.

Design fixed before results:
  Universe: liquid names (turnover_MA120 >= 2e8), full market.
  Factors:  roe_weighted, net_profit_yoy, revenue_yoy (quality/growth),
            computed from the latest visible report at each rebalance date.
  Rebalance: monthly (first trading day of month).
  Return:   buy T+1 open, sell at next rebalance open; net of buy 0.00026+
            slippage0.001 and sell 0.0005+slippage0.001.
  Split:    train 2022-2024 / test 2025-2026.
  Verdict:  report tier means and monotonicity AS-IS.  Never tune to force
            monotonicity; a negative/noisy result is recorded, not hidden.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.factors.pit_calendar import PIT_SOURCE
from panfeng.storage.duckdb_store import DuckDBStore

_COST = 0.00026 + 0.001 + 0.0005 + 0.001
_FACTORS = ("roe_weighted", "net_profit_yoy", "revenue_yoy")
# train/test 分段与下方 _segment 判定保持一致：2025 年起算 test。
_TEST_FROM_YEAR = 2025


def pit_visible_latest(
    rows: pd.DataFrame,
    on: date,
    *,
    thscode: str | None = None,
    field: str = "roe_weighted",
) -> float | None:
    """Latest report whose as_of_date <= `on`; None if none visible (fail-closed)."""
    if rows.empty:
        return None
    frame = rows
    if thscode is not None:
        frame = frame[frame["thscode"] == thscode]
    visible = frame[frame["as_of_date"] <= on]
    if visible.empty:
        return None
    latest = visible.sort_values(["as_of_date", "report_period"]).iloc[-1]
    value = latest.get(field)
    if value is None or pd.isna(value):
        return None
    return float(value)


def tier_forward_returns(
    panel: pd.DataFrame,
    *,
    n_tiers: int = 3,
    factor_col: str = "factor",
    fwd_col: str = "fwd",
) -> dict[str, Any]:
    """Split by factor rank into n_tiers; report mean fwd per tier as-is."""
    if panel.empty or n_tiers < 2:
        return {
            "monotone_top_gt_bottom": False,
            "top": {"mean": 0.0, "n": 0},
            "bottom": {"mean": 0.0, "n": 0},
            "tiers": [],
        }
    work = panel.dropna(subset=[factor_col, fwd_col]).copy()
    if work.empty:
        return {
            "monotone_top_gt_bottom": False,
            "top": {"mean": 0.0, "n": 0},
            "bottom": {"mean": 0.0, "n": 0},
            "tiers": [],
        }
    work["_rank"] = work[factor_col].rank(pct=True)
    work["_tier"] = (work["_rank"] * n_tiers).clip(upper=n_tiers - 1).astype(int)
    tiers: list[dict[str, Any]] = []
    for t in range(n_tiers):
        group = work[work["_tier"] == t][fwd_col]
        tiers.append(
            {
                "tier": t,
                "n": len(group),
                "mean": float(group.mean()) if len(group) else 0.0,
            }
        )
    bottom = tiers[0]
    top = tiers[-1]
    return {
        "monotone_top_gt_bottom": all(
            tiers[i]["mean"] <= tiers[i + 1]["mean"] for i in range(n_tiers - 1)
        ),
        "top": {"mean": top["mean"], "n": top["n"]},
        "bottom": {"mean": bottom["mean"], "n": bottom["n"]},
        "tiers": tiers,
    }


def pit_sufficiency(
    fund: pd.DataFrame, *, test_from_year: int = _TEST_FROM_YEAR
) -> dict[str, Any]:
    """Volume alone is not sufficiency: the test segment needs its own fresh reports.

    A partial backfill can easily clear 3000 rows/1000 codes while every test-year
    rebalance still sees a multi-year-stale 2023 report.  That is not evidence of
    any factor edge, so fail closed and say why.
    """
    rows = len(fund)
    codes = int(fund["thscode"].nunique()) if not fund.empty else 0
    test_rows = 0
    test_codes: set[str] = set()
    if not fund.empty:
        as_of = pd.to_datetime(fund["as_of_date"])
        in_test = as_of.dt.year >= test_from_year
        test_rows = int(in_test.sum())
        test_codes = set(fund.loc[in_test, "thscode"])
    reasons: list[str] = []
    if rows < 3000:
        reasons.append(f"PIT rows {rows} < 3000")
    if codes < 1000:
        reasons.append(f"PIT codes {codes} < 1000")
    if test_rows < 3000 or len(test_codes) < 1000:
        reasons.append(
            f"test-segment fresh reports {test_rows} rows / {len(test_codes)} codes "
            f"(as_of year >= {test_from_year}) < 3000 / 1000 — "
            "test years are scored on stale reports"
        )
    return {
        "sufficient": not reasons,
        "pit_rows": rows,
        "pit_codes": codes,
        "test_rows": test_rows,
        "test_codes": len(test_codes),
        "reasons": reasons,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument("--start", default="2022-01-01")
    parser.add_argument("--end", default="2026-12-16")
    args = parser.parse_args(argv)

    config = load_config(args.root)
    config.storage.ensure()
    with DuckDBStore(config.storage.database, read_only=True) as store:
        fund = store.connection.execute(
            """
            SELECT thscode, report_period, as_of_date, roe_weighted,
                   net_profit_yoy, revenue_yoy
            FROM fundamentals_snapshots WHERE source = ? AND as_of_date <= ?
            ORDER BY thscode, as_of_date
        """,
            [PIT_SOURCE, date.fromisoformat(args.end)],
        ).df()
        bars = store.connection.execute(
            """
            SELECT thscode, trade_date, open, close, turnover
            FROM daily_bars WHERE adjust='forward' AND close>0 AND open>0
              AND trade_date BETWEEN ? AND ?
            ORDER BY thscode, trade_date
        """,
            [date.fromisoformat(args.start), date.fromisoformat(args.end)],
        ).df()

    fund["as_of_date"] = pd.to_datetime(fund["as_of_date"]).dt.date
    bars["trade_date"] = pd.to_datetime(bars["trade_date"])
    print(
        f"PIT rows={len(fund)} codes={fund.thscode.nunique()} bars={len(bars)}",
        flush=True,
    )

    # monthly rebalance dates from the trading calendar present in bars
    reb = bars["trade_date"].drop_duplicates().sort_values()
    reb = reb[reb.dt.to_period("M") != reb.shift(1).dt.to_period("M")].tolist()

    # Data sufficiency gate: a partial backfill yields meaningless tiers.
    # Never publish it as a conclusion — flag it and still write the artifact
    # so the evidence directory is honest about what has been run.
    suff = pit_sufficiency(fund)
    out: dict[str, Any] = {
        "source": PIT_SOURCE,
        "honesty": "restated current-caliber values at statutory disclosure as-of; "
        "not true point-in-time; look-ahead-safe only",
        "window": [args.start, args.end],
        "pit_rows": suff["pit_rows"],
        "pit_codes": suff["pit_codes"],
        "test_fresh_rows": suff["test_rows"],
        "test_fresh_codes": suff["test_codes"],
        "insufficient_data": not suff["sufficient"],
        "note": ""
        if suff["sufficient"]
        else "PIT backfill not sufficient for edge evidence: "
        + "; ".join(suff["reasons"]),
        "factors": {},
    }
    for factor in _FACTORS:
        panels: list[pd.DataFrame] = []
        for i, rdate in enumerate(reb[:-1]):
            nxt = reb[i + 1]
            as_of = rdate.date()
            snap = bars[bars["trade_date"] == rdate][["thscode", "close"]].copy()
            snap["factor"] = [
                pit_visible_latest(fund, as_of, thscode=c, field=factor)
                for c in snap["thscode"]
            ]
            fwd = bars[bars["trade_date"] == nxt][["thscode", "open"]].rename(
                columns={"open": "next_open"}
            )
            snap = snap.merge(fwd, on="thscode", how="inner")
            snap["fwd"] = snap["next_open"] / snap["close"] - 1 - _COST
            snap["_segment"] = "train" if rdate.year <= 2024 else "test"
            panels.append(snap.dropna(subset=["factor", "fwd"]))
        if not panels:
            continue
        panel = pd.concat(panels, ignore_index=True)
        out["factors"][factor] = {
            "train": tier_forward_returns(panel[panel["_segment"] == "train"]),
            "test": tier_forward_returns(panel[panel["_segment"] == "test"]),
            "observations": len(panel),
        }
        print(
            f"{factor}: obs={len(panel)} "
            f"train top/bot={out['factors'][factor]['train']['top']['mean']:.4f}/"
            f"{out['factors'][factor]['train']['bottom']['mean']:.4f}",
            flush=True,
        )

    cfg = config.storage.reports_directory.parent.parent / (
        "docs/v2/implementation-plan/evidence/data-foundation"
    )
    cfg.mkdir(parents=True, exist_ok=True)
    out_path = cfg / f"factor-pit-backtest-{args.start}_{args.end}.json"
    out_path.write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"wrote {out_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
