#!/usr/bin/env python3
"""Run the unified v2 decision from a frozen signal-input artifact.

Thin CLI over ``panfeng.automation.v2_decision.run_v2_decision``.  It reuses the
single decision service the heartbeat uses and never re-implements any decision
logic.  The v1 scan is not consulted here.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.automation.v2_decision import run_v2_decision

SESSIONS = ("preopen", "intraday", "close", "offline", "review")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--trade-date", required=True)
    parser.add_argument("--session", choices=SESSIONS, required=True)
    parser.add_argument("--root", default=None)
    parser.add_argument("--format", choices=("json", "text"), default="json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = (
        Path(args.root).expanduser().resolve()
        if args.root
        else Path(__file__).resolve().parents[1]
    )
    run_dir = Path(args.run_dir).expanduser().resolve()
    final_input_path = run_dir / "signal-input-final.json"
    if not final_input_path.exists():
        print(f"error: missing signal-input-final.json in {run_dir}", file=sys.stderr)
        return 2
    generated_at = datetime.now(timezone.utc)
    result = run_v2_decision(
        final_input_path=final_input_path,
        root=root,
        trade_date=args.trade_date,
        session=args.session,
        run_dir=run_dir,
        generated_at=generated_at,
    )
    payload = {
        "available": result.available,
        "decision_status": result.decision_status,
        "data_integrity": result.data_integrity,
        "v2_decision_path": result.v2_decision_path,
        "final_actions": result.report_actions,
    }
    if args.format == "json":
        print(json.dumps(payload, ensure_ascii=False, allow_nan=False, default=str))
    else:
        print(f"available={result.available} decision_status={result.decision_status}")
        for action in result.report_actions:
            print(f"  action: {action.get('candidate_id')} {action.get('action_type')}")
    return 0 if result.available else 1


if __name__ == "__main__":
    raise SystemExit(main())
