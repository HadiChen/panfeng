"""相关性分组建议（TODO:347 correlation_cap 收口的数据驱动路径）。

从本地 ``daily_bars``（source=hithink、adjust=forward）计算两两日收益相关系数：
- 同板块内的高相关是平凡的（板块上限已经约束）——只报告**跨板块**的高联动对；
- 跨板块联动对用 union-find 归组，输出建议的 ``correlation_groups`` 配置。
阈值 0.75（约 1100 根日线下的强联动），窗口与结构重放一致（≤ 2026-09-23 之后的
全部本地数据，即截至运行日）。
"""

from __future__ import annotations

import json
from datetime import date
from itertools import combinations
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from panfeng.storage.duckdb_store import DuckDBStore

CORRELATION_THRESHOLD = 0.75


def main() -> int:
    root = Path(__file__).resolve().parents[6]
    sector_by_symbol: dict[str, str] = yaml.safe_load(
        (root / "configs" / "automation.yaml").read_text(encoding="utf-8")
    )["sector_by_symbol"]

    store = DuckDBStore(root / "data" / "panfeng.duckdb")
    frame = pd.DataFrame(
        store.connection.execute(
            """
            SELECT thscode, trade_date, close
            FROM daily_bars
            WHERE source = 'hithink' AND adjust = 'forward'
            ORDER BY thscode, trade_date
            """
        ).fetchall()
    )
    frame.columns = ["thscode", "trade_date", "close"]
    store.close()

    close = frame.pivot(index="trade_date", columns="thscode", values="close")
    returns = close.pct_change().dropna(how="all")
    min_bars = int(len(returns) * 0.9)

    matrix = returns.corr(min_periods=min_bars)
    pairs: list[dict[str, Any]] = []
    for left, right in combinations(matrix.columns, 2):
        cell = matrix.loc[left, right]
        if pd.isna(cell):
            continue
        value = float(cell)
        if value < CORRELATION_THRESHOLD:
            continue
        left_sector = sector_by_symbol.get(left, "unknown")
        right_sector = sector_by_symbol.get(right, "unknown")
        pairs.append(
            {
                "pair": [left, right],
                "correlation": round(value, 4),
                "same_sector": left_sector == right_sector,
                "sectors": sorted({left_sector, right_sector}),
            }
        )
    pairs.sort(key=lambda item: -float(item["correlation"]))

    cross_sector = [item for item in pairs if not item["same_sector"]]

    # union-find 归组（只把跨板块高联动对连边）。
    parent: dict[str, str] = {}

    def find(node: str) -> str:
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for item in cross_sector:
        left, right = (str(side) for side in item["pair"])
        parent[find(left)] = find(right)

    groups: dict[str, list[str]] = {}
    for symbol in parent:
        groups.setdefault(find(symbol), []).append(symbol)
    suggested = {
        f"group_{index + 1}": sorted(members)
        for index, (_, members) in enumerate(
            sorted(groups.items(), key=lambda item: sorted(item[1]))
        )
        if len(members) >= 2
    }

    report = {
        "window": {
            "start": str(returns.index.min()),
            "end": str(returns.index.max()),
            "bars": len(returns),
            "symbols": len(matrix.columns),
        },
        "threshold": CORRELATION_THRESHOLD,
        "cross_sector_pairs": cross_sector,
        "same_sector_pair_count": sum(1 for item in pairs if item["same_sector"]),
        "suggested_groups": suggested,
        "generated_for_date": date.today().isoformat(),
    }
    out = Path(__file__).parent / "analysis-result.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
