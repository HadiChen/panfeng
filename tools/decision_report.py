#!/usr/bin/env python3
"""Build a deterministic decision bundle from a frozen local JSON payload."""

from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from panfeng.reports.decision_bundle import build_decision_bundle


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--refresh", default="none")
    args = parser.parse_args()
    if args.refresh != "none":
        parser.error("only --refresh none is supported")
    try:
        payload = json.loads(args.input.read_text())
        bundle = build_decision_bundle(
            report_id=str(payload["report_id"]),
            input_manifest_hash=str(payload["input_manifest_hash"]),
            status=str(payload.get("status", "blocked")),
            payload=dict(payload.get("payload", {})),
        )
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "report.json").write_text(
            json.dumps(bundle.__dict__, sort_keys=True, default=str, indent=2) + "\n"
        )
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"decision report blocked: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
