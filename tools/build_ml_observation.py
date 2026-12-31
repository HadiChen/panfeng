#!/usr/bin/env python3
"""ML 观察模式：对某日 v2 决策候选打分并写入 ``ml_shadow_ledger``（研究探针）。

生产主路径不需要单独调度：close 轮 heartbeat 会在 v2 决策之后自动调用
``panfeng.ml.observation.record_ml_observation``。本 CLI 只用于人工重放/核账：

    python tools/build_ml_observation.py --date 2026-12-30 \\
        --report data/reports/v2/<run_id>/report.json --db data/panfeng.duckdb \\
        --output-json /tmp/ml-observation.json

只写 ``ml_shadow_ledger``（候选元数据 + 冻结模型打分 + 前向收益回填），
不读决策链、不产生任何动作。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.ml.observation import (  # noqa: E402
    LOOKBACK_CALENDAR_DAYS,
    MIN_CROSS_SECTION,
    record_ml_observation,
)


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise ValueError(message)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = _ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True, help="ISO trade date")
    parser.add_argument("--report", required=True, help="v2 report.json path")
    parser.add_argument("--db", default="data/panfeng.duckdb", help="DuckDB path")
    parser.add_argument("--model", default=None, help="shadow model JSON override")
    parser.add_argument("--generated-at", default=None, help="tz-aware ISO timestamp")
    parser.add_argument("--output-json", default=None, help="summary output path")
    parser.add_argument("--lookback-days", type=int, default=LOOKBACK_CALENDAR_DAYS)
    parser.add_argument("--min-cross-section", type=int, default=MIN_CROSS_SECTION)
    return parser.parse_args(argv)


def _bounded_error(exc: Exception) -> str:
    message = str(exc).strip() or exc.__class__.__name__
    message = re.sub(r"(?:[A-Za-z]:)?[/\\][^\s:]+", "<path>", message)
    return message[:240]


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        generated_at = (
            datetime.fromisoformat(args.generated_at.replace("Z", "+00:00"))
            if args.generated_at
            else datetime.now(timezone.utc)
        )
        if generated_at.tzinfo is None or generated_at.utcoffset() is None:
            raise ValueError("generated_at must be timezone-aware")
        summary = record_ml_observation(
            db_path=Path(args.db),
            trade_date=args.date,
            report_path=Path(args.report),
            generated_at=generated_at,
            model_path=Path(args.model) if args.model else None,
            lookback_days=args.lookback_days,
            min_cross_section=args.min_cross_section,
        )
        encoded = json.dumps(
            summary, ensure_ascii=False, sort_keys=True, allow_nan=False
        )
        if args.output_json:
            output_path = Path(args.output_json).expanduser().resolve()
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(encoded + "\n", encoding="utf-8")
        print(encoded)
        return 0
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"error: {_bounded_error(exc)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
