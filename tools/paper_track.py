#!/usr/bin/env python3
"""Build an offline paper-tracking report from a frozen manifest."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence, cast

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.validation import build_paper_report_from_manifest


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--refresh", default="none")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.refresh != "none":
        print("error: only --refresh none is supported", file=sys.stderr)
        return 2
    try:
        manifest = json.loads(args.input.read_text(encoding="utf-8"))
        report = build_paper_report(manifest)
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "report.json").write_text(
            json.dumps(report, sort_keys=True, indent=2, default=str) + "\n",
            encoding="utf-8",
        )
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"paper tracking blocked: {exc}", file=sys.stderr)
        return 1
    return 0


def build_paper_report(manifest: dict[str, object]) -> dict[str, object]:
    report = build_paper_report_from_manifest(manifest)
    report["mode"] = "paper"
    report["preregistered_params"] = _mapping(manifest.get("config", {}))
    report["outcome_counts"] = dict(
        sorted(
            Counter(
                item.get("status", "unknown")
                for item in _orders(report.get("orders", ()))
            ).items()
        )
    )
    return report


def _mapping(value: object) -> dict[str, object]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("config must be an object")
    return dict(value)


def _orders(value: object) -> tuple[Mapping[str, Any], ...]:
    if not isinstance(value, (list, tuple)):
        raise ValueError("orders must be a sequence")
    result: list[Mapping[str, Any]] = []
    for item in cast(Sequence[Any], value):
        if not isinstance(item, dict):
            raise ValueError("orders must contain objects")
        result.append(dict(item))
    return tuple(result)


if __name__ == "__main__":
    raise SystemExit(main())
