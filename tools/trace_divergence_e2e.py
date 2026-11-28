"""Trace one real decision end to end for TODO 494.

TODO 494 asks for at least one real sample running raw response -> standardized
bars -> RSI / relative strength -> divergence evidence -> risk overlay -> final
decision, with every path, digest, source time and computation time saved.

This tool does not re-run the pipeline (a historical replay is correctly refused
by the point-in-time guard).  It traces a **real** decision that the production
chain actually produced, and for each stage records the artifact path, the
content digest, the source time (``requested_at`` / ``checked_at`` / ``as_of`` /
``ingested_at``) and the computation time (``computed_at`` / ``generated_at``).

Every derived stage (RSI, relative strength, the three divergences, the overlay)
is recomputed from the real frozen bars so the replay test can re-derive the
chain offline and prove the recorded decision is consistent with it.
"""

from __future__ import annotations

import hashlib
import json

from panfeng.reports.decision_bundle import expand_report_sections
from pathlib import Path
import sys
from typing import Any

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.indicators.divergence import (
    relative_strength_divergence,
    rsi_divergence,
)
from panfeng.indicators.features import relative_strength
from panfeng.indicators.momentum import macd_divergence
from panfeng.indicators.rsi import rsi
from panfeng.reports.artifacts import parse_report_id
from panfeng.risk.overlay import apply_risk_overlay

REPO_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_DIR = (
    REPO_ROOT
    / "docs"
    / "v2"
    / "implementation-plan"
    / "end-to-end"
    / "evidence"
    / "p2-2-e2e-chain"
)
BENCHMARK = "000001.SH"
WINDOW = 120
RS_WINDOW = 20

REPORT_ID = "2026-10-16-close-20261016T093240000000Z"
SYMBOL = "000426.SZ"


def _sha256(path: Path) -> str | None:
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    report_dir = REPO_ROOT / "data" / "reports" / "v2" / REPORT_ID
    report_path = report_dir / "report.json"
    payload = expand_report_sections(
        json.loads(report_path.read_text(encoding="utf-8"))
    )
    candidates = payload["strategy_candidates"]
    candidate = next(c for c in candidates if c.get("code") == SYMBOL)
    identity = parse_report_id(REPORT_ID)
    if identity is None:
        raise ValueError(f"invalid report id: {REPORT_ID}")
    trade_date = identity.trade_date.isoformat()

    # --- stage 1: raw response -------------------------------------------
    facts = payload["data_integrity"]["facts"]["items"]
    fact = next(
        item
        for item in facts
        if item.get("fact_key", "").startswith(f"{SYMBOL}:")
        and item.get("data_kind") == "daily_history"
    )
    con = duckdb.connect(str(REPO_ROOT / "data" / "panfeng.duckdb"), read_only=True)
    prov = con.execute(
        """
        SELECT raw_path, raw_content_hash, requested_at, checked_at, as_of,
               source, effective_adjust, close, created_at
        FROM fact_provenance
        WHERE thscode = ? AND data_date = ? AND data_kind = 'daily_history'
        ORDER BY checked_at DESC LIMIT 1
        """,
        [SYMBOL, identity.trade_date],
    ).fetchone()
    raw_path = Path(prov[0]) if prov and prov[0] else None
    raw_hash = _sha256(raw_path) if raw_path else None
    raw_stage = {
        "fact_key": fact["fact_key"],
        "fact_raw_content_hash": fact["raw_content_hash"],
        "fact_requested_at": fact["raw_metadata"]["requested_at"],
        "fact_checked_at": fact["checked_at"],
        "fact_as_of": fact["as_of"],
        "source": fact["raw_metadata"]["source"],
        "endpoint": fact["raw_metadata"]["endpoint"],
        "request_key": fact["raw_metadata"]["request_key"],
        "effective_adjust": fact["effective_adjust"],
        "raw_path": str(raw_path) if raw_path else None,
        "raw_path_exists": bool(raw_path and raw_path.exists()),
        "raw_path_sha256": raw_hash,
        "provenance_raw_content_hash": prov[1] if prov else None,
        "provenance_requested_at": prov[2].isoformat() if prov and prov[2] else None,
        "provenance_checked_at": prov[3].isoformat() if prov and prov[3] else None,
        "provenance_as_of": prov[4].isoformat() if prov and prov[4] else None,
    }

    # --- stage 2: standardized bars --------------------------------------
    rows = con.execute(
        """
        SELECT trade_date, close, source FROM daily_bars
        WHERE thscode = ? AND adjust = 'forward' AND source = 'hithink'
        ORDER BY trade_date
        """,
        [SYMBOL],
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
    snapshot = con.execute(
        """
        SELECT session, rsi14, relative_strength, rsi_divergence_kind,
               macd_divergence_kind, relative_strength_divergence_kind,
               computed_at, algorithm_version
        FROM indicator_snapshots
        WHERE thscode = ? AND trade_date = ? ORDER BY computed_at DESC LIMIT 1
        """,
        [SYMBOL, identity.trade_date],
    ).fetchone()
    con.close()

    dates = [row[0] for row in rows]
    closes = [float(row[1]) for row in rows]
    end = dates.index(identity.trade_date)
    window_dates = dates[end - WINDOW + 1 : end + 1]
    window_closes = closes[end - WINDOW + 1 : end + 1]
    benchmark = [bench_map[d] for d in window_dates]

    close_series = pd.Series(window_closes)
    bench_series = pd.Series(benchmark, dtype=float)

    # --- stage 3: RSI / relative strength --------------------------------
    rsi_series = rsi(close_series, period=14)
    rs_series = relative_strength(close_series, bench_series, window=RS_WINDOW)

    # --- stage 4: divergence evidence ------------------------------------
    rsi_div = rsi_divergence(
        close_series, rsi_series, data_date=trade_date, adjustment_mode="forward"
    )
    macd_div = macd_divergence(
        close_series, data_date=trade_date, adjustment_mode="forward"
    )
    rs_div = relative_strength_divergence(
        close_series, rs_series, data_date=trade_date, adjustment_mode="forward"
    )
    kinds = {
        "macd": macd_div.values["divergence"],
        "rsi": rsi_div.values["divergence"],
        "relative_strength": rs_div.values["divergence"],
    }

    # --- stage 5: risk overlay (recomputed vs recorded) ------------------
    recorded_overlay = candidate["risk_overlay"]
    fresh = apply_risk_overlay(candidate)

    # --- stage 6: final decision -----------------------------------------
    sidecar = report_path.with_name(f"{report_path.name}.sha256")
    report_sha = (
        sidecar.read_text(encoding="utf-8").split()[0] if sidecar.exists() else None
    )

    artifact: dict[str, Any] = {
        "sample": "p2_2_e2e_chain",
        "symbol": SYMBOL,
        "benchmark": BENCHMARK,
        "trade_date": trade_date,
        "session": identity.session,
        "report_id": REPORT_ID,
        "window": WINDOW,
        "rs_window": RS_WINDOW,
        "input_slice": [
            {"trade_date": d.isoformat(), "close": c, "benchmark_close": b}
            for d, c, b in zip(window_dates, window_closes, benchmark)
        ],
        "stages": {
            "raw_response": raw_stage,
            "standardized_bars": {
                "source": "hithink",
                "adjust": "forward",
                "window_size": WINDOW,
                "data_date": trade_date,
                "fact_close": fact["close"],
                "fact_checked_at": fact["checked_at"],
                "fact_as_of": fact["as_of"],
                "rows_available": len(closes),
            },
            "rsi_relative_strength": {
                "rsi14": float(rsi_series.iloc[-1]),
                "relative_strength": float(rs_series.iloc[-1]),
                "snapshot_session": snapshot[0] if snapshot else None,
                "snapshot_rsi14": snapshot[1] if snapshot else None,
                "snapshot_relative_strength": snapshot[2] if snapshot else None,
                "snapshot_computed_at": (
                    snapshot[6].isoformat() if snapshot and snapshot[6] else None
                ),
                "snapshot_algorithm_version": snapshot[7] if snapshot else None,
            },
            "divergence_evidence": {
                "rsi_divergence": rsi_div.to_dict(),
                "macd_divergence": macd_div.to_dict(),
                "relative_strength_divergence": rs_div.to_dict(),
                "divergence_kinds": kinds,
                "snapshot_kinds": {
                    "rsi": snapshot[3] if snapshot else None,
                    "macd": snapshot[4] if snapshot else None,
                    "relative_strength": snapshot[5] if snapshot else None,
                },
                "risk_snapshot_bearish_divergence": candidate.get(
                    "risk_snapshot", {}
                ).get("bearish_divergence"),
            },
            "risk_overlay": {
                "candidate_fields": {
                    key: candidate.get(key)
                    for key in (
                        "bearish_divergence",
                        "bullish_divergence",
                        "divergence_grade",
                        "structure_damage",
                        "ma20_break",
                        "ma20_reclaim_failure",
                        "volume_price_failure",
                        "vwap_lost",
                        "intraday_weakness",
                        "sector_retreat",
                        "high_volume_stalling",
                        "top_structure",
                        "acceleration_risk",
                        "capital_escape_state",
                        "has_position",
                        "classification",
                        "resolved_action_type",
                    )
                },
                "recorded": {
                    "status": recorded_overlay.get("status"),
                    "overlay": recorded_overlay.get("overlay"),
                    "reason_codes": recorded_overlay.get("reason_codes"),
                    "evidence_families": recorded_overlay.get("evidence_families"),
                    "hard_veto": recorded_overlay.get("hard_veto"),
                    "action_before": recorded_overlay.get("action_before"),
                    "action_after": recorded_overlay.get("action_after"),
                    "generated_at": recorded_overlay.get("generated_at"),
                },
                "recomputed": {
                    "status": str(fresh.status),
                    "overlay": str(fresh.overlay),
                    "reason_codes": list(fresh.reason_codes),
                    "evidence_families": list(fresh.evidence_families),
                    "hard_veto": fresh.hard_veto,
                    "action_before": str(fresh.action_before),
                    "action_after": str(fresh.action_after),
                },
            },
            "final_decision": {
                "report_path": str(report_path.relative_to(REPO_ROOT)),
                "report_sha256": report_sha,
                "report_sha256_on_disk": _sha256(report_path),
                "generated_at": identity.generated_at.isoformat(),
                "run_id": payload.get("run_id"),
                "input_manifest_hash": payload.get("input_manifest_hash"),
                "status": payload.get("status"),
                "resolved_classification": candidate.get("resolved_classification"),
                "resolved_action_type": candidate.get("resolved_action_type"),
                "candidate_reason_codes": candidate.get("reason_codes"),
                "execution_plan": payload.get("execution_plan"),
            },
        },
    }

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    name = f"p2_2_e2e_{SYMBOL}_{trade_date}.json"
    (EVIDENCE_DIR / name).write_text(
        json.dumps(artifact, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    sums_path = EVIDENCE_DIR / "SHA256SUMS"
    sums_path.write_text(
        "\n".join(
            f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}"
            for p in sorted(EVIDENCE_DIR.glob("p2_2_*.json"))
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"traced {name}")
    print(
        f"  raw: exists={raw_stage['raw_path_exists']} hash_match="
        f"{raw_stage['raw_path_sha256'] == (raw_stage['provenance_raw_content_hash'] or '').split(':')[-1]}"
    )
    print(
        f"  rsi14={artifact['stages']['rsi_relative_strength']['rsi14']:.4f} "
        f"rs={artifact['stages']['rsi_relative_strength']['relative_strength']:.4f}"
    )
    print(
        f"  kinds={kinds} snapshot_kinds={artifact['stages']['divergence_evidence']['snapshot_kinds']}"
    )
    print(f"  overlay recorded={artifact['stages']['risk_overlay']['recorded']}")
    print(f"  overlay recomputed={artifact['stages']['risk_overlay']['recomputed']}")
    print(
        f"  decision={artifact['stages']['final_decision']['resolved_classification']}"
        f"/{artifact['stages']['final_decision']['resolved_action_type']}"
    )


if __name__ == "__main__":
    main()
