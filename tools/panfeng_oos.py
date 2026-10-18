#!/usr/bin/env python3
"""``panfeng-oos``: automated forward-validation task for one A-share trade day.

Runs the eligibility gate and, for a fully-closed trading day, produces the
``forward-append-<date>`` batch with fixed preregistered bindings.  Any
unqualified day only records a skip reason.  No git operations, no broker.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.ops.oos_runner import (
    OOSRunnerError,
    load_runner_binding,
    run_panfeng_oos,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--date",
        dest="trade_date",
        type=_iso_date,
        default=None,
        help="ISO trade date (default: today, Asia/Shanghai semantics handled by caller)",
    )
    parser.add_argument("--root", default=None, help="project root")
    parser.add_argument("--binding", default=None, help="runner binding YAML path")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = (
        Path(args.root).resolve() if args.root else Path(__file__).resolve().parents[1]
    )
    trade_date = args.trade_date or date.today()
    try:
        binding = load_runner_binding(args.binding or root / "configs/oos_runner.yaml")
        outcome = run_panfeng_oos(
            trade_date=trade_date,
            project_root=root,
            binding_path=args.binding,
        )
    except (OSError, ValueError, OOSRunnerError) as exc:
        print(f"panfeng-oos blocked: {exc}", file=sys.stderr)
        return 1
    summary = {
        "trade_date": outcome.trade_date,
        "decision": outcome.decision,
        "reason_code": outcome.reason_code,
        "batch_dir": outcome.batch_dir,
        "skip_record_path": outcome.skip_record_path,
        "report_digests": outcome.report_digests,
        "binding_strategies": [item.strategy_id for item in binding.strategies],
    }
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid ISO date: {value}") from exc


if __name__ == "__main__":
    raise SystemExit(main())
