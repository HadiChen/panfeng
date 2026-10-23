#!/usr/bin/env python3
"""Rotation family Task 5: drill-down CLI (real constituents, injected evaluator).

Loads the persisted ``sector_memberships`` constituents for the lead industries
of a ranking artifact, then hands each member stock to an injected trend-family
evaluator.  The evaluator is injected so this CLI never re-implements trend
logic: production wiring passes the real ``evaluate_setup`` chain; until that
integration lands, the default evaluator reports "no candidate" and the artifact
says so explicitly.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.strategies.rotation import drill_down

DEFAULT_TOP_INDUSTRIES = 5


def _load_constituents(
    store: DuckDBStore, industry_codes: list[str]
) -> dict[str, list[str]]:
    if not industry_codes:
        return {}
    placeholders = ", ".join("?" for _ in industry_codes)
    rows = store.connection.execute(
        f"""
        SELECT sector_code, thscode
        FROM sector_memberships
        WHERE sector_type = 'industry' AND sector_code IN ({placeholders})
        ORDER BY sector_code, thscode
        """,
        industry_codes,
    ).fetchall()
    members: dict[str, list[str]] = {}
    for sector_code, thscode in rows:
        members.setdefault(str(sector_code), []).append(str(thscode))
    return members


def _load_names(store: DuckDBStore, industry_codes: list[str]) -> dict[str, str]:
    if not industry_codes:
        return {}
    placeholders = ", ".join("?" for _ in industry_codes)
    rows = store.connection.execute(
        f"""
        SELECT thscode, name FROM industry_index_meta
        WHERE thscode IN ({placeholders})
        """,
        industry_codes,
    ).fetchall()
    return {str(code): str(name) for code, name in rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/panfeng.duckdb")
    parser.add_argument("--ranking", required=True, help="industry-ranking.json path")
    parser.add_argument("--date", required=True, help="as-of trade date, YYYY-MM-DD")
    parser.add_argument("--out-root", default="data/reports/rotation")
    parser.add_argument("--top", type=int, default=DEFAULT_TOP_INDUSTRIES)
    args = parser.parse_args(argv)

    as_of = date.fromisoformat(args.date)
    ranking = json.loads(Path(args.ranking).read_text(encoding="utf-8"))
    lead = [
        row["thscode"] for row in ranking.get("rows", []) if row.get("tier") == "lead"
    ]
    with DuckDBStore(Path(args.db), read_only=True) as store:
        members = _load_constituents(store, lead)
        names = _load_names(store, lead)

    def evaluate_symbol(thscode: str) -> dict[str, Any] | None:
        # 默认求值器：趋势族生产链接入前不产出任何候选（不伪造）。
        return None

    report = drill_down(
        as_of=as_of,
        run_id=f"rotation-drilldown-{as_of.isoformat()}",
        lead_industries=lead,
        constituents_by_industry=members,
        evaluate_symbol=evaluate_symbol,
        names=names,
        top_industries=args.top,
    )
    payload = report.to_dict()
    payload["evaluator"] = "none: trend-family production chain not wired yet"
    directory = Path(args.out_root) / as_of.isoformat()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "drilldown.json"
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"drilldown={path}")
    print(
        f"industries={len(payload['industries'])} "
        f"with_constituents={sum(1 for i in payload['industries'] if i['constituent_count'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
