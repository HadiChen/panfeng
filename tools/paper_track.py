#!/usr/bin/env python3
"""Offline paper-order recorder; never calls a broker."""

from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from datetime import datetime
from panfeng.validation.paper import record_paper_order


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    args = parser.parse_args()
    try:
        payload = json.loads(args.input.read_text())
        order = record_paper_order(
            signal_at=datetime.fromisoformat(payload["signal_at"]),
            symbol=str(payload["symbol"]),
            side=str(payload["side"]),
            quantity=int(payload["quantity"]),
            fill=payload.get("fill"),
            next_day_path=payload.get("next_day_path"),
        )
        print(json.dumps(order.__dict__, sort_keys=True, default=str))
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"paper tracking blocked: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
