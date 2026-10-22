#!/usr/bin/env python3
"""Write a short machine-readable and Markdown data coverage summary."""

from __future__ import annotations

from typing import Any

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import cast

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.data.source_status import (
    SourceGateVerdict,
    source_gate_to_dict,
    source_observation_to_dict,
)
from panfeng.storage.duckdb_store import DuckDBStore


def _required_sources(
    data_kind: str,
    *,
    asset_type: str | None = None,
    gate: SourceGateVerdict | None = None,
) -> frozenset[str]:
    if data_kind == "daily_history" and asset_type == "etf" and gate is not None:
        available = {
            item.source.strip().lower()
            for item in gate.observations
            if item.status == "available" and item.source.strip()
        }
        if "hithink" not in available and "akshare" in available:
            return frozenset({"akshare"})
    return {
        "daily_history": frozenset({"hithink"}),
        "daily_snapshot": frozenset({"hithink"}),
        "intraday": frozenset({"tencent", "akshare"}),
    }.get(data_kind, frozenset())


def summarize_signal_gate(
    thscode: str,
    data_kind: str,
    gate: SourceGateVerdict,
    *,
    asset_type: str | None = None,
) -> dict[str, object]:
    required_sources = _required_sources(data_kind, asset_type=asset_type, gate=gate)
    shared = source_gate_to_dict(gate, required_sources=required_sources)
    available_dates = {
        data_date
        for data_date in (
            item["data_date"]
            for item in cast(list[dict[str, object]], shared["observations"])
            if item.get("status") == "available"
        )
        if isinstance(data_date, str) or data_date is None
    }
    verified_date = (
        next(iter(available_dates))
        if len(available_dates) == 1 and None not in available_dates
        else None
    )
    if shared["allowed"]:
        if verified_date is None:
            has_missing_date = not available_dates or available_dates == {None}
            shared = {
                **shared,
                "status": "unavailable" if has_missing_date else "conflict",
                "allowed": False,
                "reason": "source data_date provenance is missing or inconsistent",
            }
        else:
            shared = source_gate_to_dict(
                gate,
                required_sources=required_sources,
                expected_data_date=verified_date,
            )
    return {
        "thscode": thscode,
        "data_kind": data_kind,
        "status": shared["status"],
        "allowed": shared["allowed"],
        "reason": shared["reason"],
        "data_date": verified_date,
    }


def build_holdings_report(store: DuckDBStore, *, min_rows: int) -> dict[str, Any]:
    """Whether every held symbol has bars to price against.

    Shared with the fetch tool so the report and the fetcher can never disagree
    about which holdings are short - one definition, two consumers.
    """
    from tools.fetch_holdings_coverage import build_report

    return build_report(store, min_rows=min_rows)


def build_coverage_report(
    store: DuckDBStore, config, generated_at: datetime
) -> dict[str, object]:
    tables = [
        "symbols",
        "daily_bars",
        "fund_daily_bars",
        "index_daily_bars",
        "sector_snapshots",
        "limit_up_pool",
        "raw_ingestions",
        "source_status",
    ]
    counts = {table: store.count(table) for table in tables}
    sources = {
        table: store.connection.execute(
            f"SELECT source, COUNT(*) FROM {table} GROUP BY source ORDER BY source"
        ).fetchall()
        for table in [
            "daily_bars",
            "fund_daily_bars",
            "index_daily_bars",
            "sector_snapshots",
            "limit_up_pool",
        ]
    }
    gate_keys = store.connection.execute(
        "SELECT DISTINCT thscode, data_kind FROM source_status ORDER BY thscode, data_kind"
    ).fetchall()
    source_gates = []
    for thscode, data_kind in gate_keys:
        gate = store.source_gate(thscode, data_kind)
        symbol_row = store.connection.execute(
            "SELECT asset_type FROM symbols WHERE thscode = ?",
            [thscode],
        ).fetchone()
        source_gates.append(
            summarize_signal_gate(
                thscode,
                data_kind,
                gate,
                asset_type=str(symbol_row[0])
                if symbol_row is not None and symbol_row[0]
                else None,
            )
        )
    failures = store.connection.execute(
        "SELECT source, command, error_message, raw_path FROM raw_ingestions WHERE NOT ok ORDER BY requested_at DESC"
    ).fetchall()
    source_status = [
        {
            "thscode": thscode,
            "data_kind": data_kind,
            **source_observation_to_dict(observation),
        }
        for thscode, data_kind, observation in store.read_all_source_status()
    ]
    return {
        "generated_at": generated_at.isoformat(),
        "database": str(config.storage.database),
        "counts": counts,
        "sources": {
            key: [{"source": row[0], "rows": row[1]} for row in value]
            for key, value in sources.items()
        },
        "failed_ingestions": [
            {"source": row[0], "command": row[1], "error": row[2], "raw_path": row[3]}
            for row in failures
        ],
        "source_status": source_status,
        "source_gates": source_gates,
        # A table-count report cannot see this: it knows how many rows exist,
        # not whether the symbols the account actually holds are among them.
        # Holdings without bars cannot be priced, so the holdings side of a
        # decision has nothing to work from - and nothing in the counts above
        # would say so.
        "holdings_coverage": build_holdings_report(store, min_rows=60),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    args = parser.parse_args()
    config = load_config(args.root)
    config.storage.ensure()
    with DuckDBStore(config.storage.database) as store:
        report = build_coverage_report(store, config, datetime.now(timezone.utc))
    json_path = config.storage.reports_directory / "data-coverage.json"
    markdown_path = config.storage.reports_directory / "data-coverage.md"
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    counts = cast(dict[str, int], report["counts"])
    sources = cast(dict[str, list[dict[str, object]]], report["sources"])
    failed_ingestions = cast(list[dict[str, object]], report["failed_ingestions"])
    source_status = cast(list[dict[str, object]], report["source_status"])
    source_gates = cast(list[dict[str, object]], report["source_gates"])
    lines = [
        "# Panfeng 数据覆盖摘要",
        "",
        f"生成时间：`{report['generated_at']}`",
        f"数据库：`{config.storage.database}`",
        "",
        "## 行数",
        "",
    ]
    lines.extend(f"- `{table}`：{count}" for table, count in counts.items())
    lines.extend(["", "## 数据源", ""])
    for table, rows in sources.items():
        source_text = (
            ", ".join(f"{row['source']}={row['rows']}" for row in rows) or "无"
        )
        lines.append(f"- `{table}`：{source_text}")
    lines.extend(["", "## 失败抓取", "", f"- 失败数：{len(failed_ingestions)}"])
    for item in failed_ingestions:
        lines.append(
            f"- `{item['command']}`：{item['error']}（原始包：`{item['raw_path']}`）"
        )
    lines.extend(["", "## 外部源状态", ""])
    lines.extend(
        f"- `{item['thscode']}` `{item['data_kind']}` `{item['source']}`：{item['status']}"
        + (f"（{item['error']}）" if item["error"] else "")
        for item in source_status
    )
    lines.extend(["", "## 信号闸门", ""])
    lines.extend(
        f"- `{item['thscode']}` `{item['data_kind']}`：{item['status']}"
        f"（允许={item['allowed']}，data_date={item['data_date'] or '未验证'}，{item['reason']}）"
        for item in source_gates
    )
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "json": str(json_path),
                "markdown": str(markdown_path),
                "failed_ingestions": len(failed_ingestions),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
