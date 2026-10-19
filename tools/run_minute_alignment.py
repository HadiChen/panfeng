"""Batch 44: run minute dual-source alignment diagnosis on real stored bars.

只读本地 DuckDB（10-12~10-16 五个完整交易日），产出 research-only 定论工件：
offset 诊断（有无系统性位移）+ 时段密度（错位是否集中开盘）+ 噪声带宽分层
（有无真异常）。10-19 盘中半成品不进样本。
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
import sys

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.screening.minute_alignment import (  # noqa: E402
    band_classification,
    offset_diagnosis,
    session_bucket_density,
)

SCHEMA_VERSION = "minute-alignment-1"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = PROJECT_ROOT / "data" / "panfeng.duckdb"
# 只认完整交易日样本：库内 10-19 起为盘中半成品，一律排除。
COMPLETE_DAYS = [date(2026, 10, d) for d in (12, 13, 14, 15, 16)]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_minute_frame(connection: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    rows = connection.execute(
        """
        SELECT thscode, timestamp, close, source
        FROM minute_bars
        WHERE CAST(timestamp AS DATE) IN (?, ?, ?, ?, ?)
        ORDER BY thscode, timestamp, source
        """,
        [day.isoformat() for day in COMPLETE_DAYS],
    ).fetchall()
    names = ["thscode", "timestamp", "close", "source"]
    return pd.DataFrame(rows, columns=names)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument(
        "--out-dir",
        default="docs/v2/implementation-plan/evidence/batch-44-minute-alignment-2026-10-19",
    )
    parser.add_argument(
        "--generated-at",
        default=None,
        help="ISO timestamp override (else now, UTC)",
    )
    args = parser.parse_args()

    generated_at = (
        datetime.fromisoformat(args.generated_at)
        if args.generated_at
        else datetime.now(timezone.utc)
    )
    connection = duckdb.connect(args.db, read_only=True)
    frame = load_minute_frame(connection)
    connection.close()
    if frame.empty:
        raise SystemExit("no complete-day minute bars in DB")

    per_day: dict[str, dict[str, object]] = {}
    for day in COMPLETE_DAYS:
        day_frame = frame[frame["timestamp"].dt.date == day]
        per_day[day.isoformat()] = {
            "offset_diagnosis": offset_diagnosis(day_frame),
            "session_density": session_bucket_density(day_frame),
            "band_classification": band_classification(day_frame),
        }
    whole = {
        "offset_diagnosis": offset_diagnosis(frame),
        "session_density": session_bucket_density(frame),
        "band_classification": band_classification(frame),
    }

    artifact = {
        "schema_version": SCHEMA_VERSION,
        "artifact_type": "minute_alignment_diagnosis",
        "research_only": True,
        "offline": True,
        "generated_at": generated_at.isoformat(),
        "sample_days": [day.isoformat() for day in COMPLETE_DAYS],
        "symbols": int(frame["thscode"].nunique()),
        "per_day": per_day,
        "whole_sample": whole,
        "verdict": {
            "systematic_shift": whole["offset_diagnosis"]["alignment_status"],
            "true_anomaly_total": whole["band_classification"]["bands"]["true_anomaly"],
            "conclusion": (
                "dual-source timestamps are direction-aligned; close diffs are "
                "tick-level snapshot noise concentrated in the opening session"
                if whole["offset_diagnosis"]["alignment_status"] == "aligned"
                and whole["band_classification"]["bands"]["true_anomaly"] == 0
                else "see per-day diagnosis"
            ),
        },
    }

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "minute-alignment-20261012-16.json"
    out_path.write_bytes(
        json.dumps(artifact, ensure_ascii=False, indent=2, allow_nan=False).encode(
            "utf-8"
        )
    )
    print(f"artifact: {out_path}")
    print(f"sha256: {_sha256(out_path)}")
    print(f"verdict: {artifact['verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
