#!/usr/bin/env python3
"""List what strategies are actually loaded, and which may act today.

P0-4 acceptance requires that a CLI can show every loaded strategy with its
version, applicable scope, lifecycle state and validation state.  It also has
to be honest about the ones that are registered but not eligible: a strategy
you cannot see the state of is one you will assume is running.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.strategies.definitions import default_registry
from panfeng.strategies.registry import StrategyDefinition


def _rows(registry, *, eligible_only: bool) -> list[StrategyDefinition]:
    items = registry.eligible() if eligible_only else registry.all()
    return sorted(items, key=lambda item: (item.strategy_id, item.strategy_version))


def _table(items: list[StrategyDefinition]) -> str:
    headers = ("strategy_id@version", "family", "lifecycle", "validation", "scope")
    rows: list[tuple[str, ...]] = []
    for item in items:
        structures = ",".join(item.applicable_structures) or "-"
        sectors = ",".join(item.applicable_sectors) or "any"
        rows.append(
            (
                f"{item.strategy_id}@{item.strategy_version}",
                item.family,
                item.lifecycle_status,
                item.validation_status,
                f"{structures}|{sectors}",
            )
        )
    widths = [
        max(len(headers[i]), *(len(row[i]) for row in rows))
        if rows
        else len(headers[i])
        for i in range(len(headers))
    ]
    lines = ["  ".join(head.ljust(widths[i]) for i, head in enumerate(headers))]
    lines.append("  ".join("-" * width for width in widths))
    lines.extend(
        "  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)) for row in rows
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--format",
        choices=("table", "json"),
        default="table",
        help="output layout (default: table)",
    )
    parser.add_argument(
        "--eligible-only",
        action="store_true",
        help="only strategies allowed to enter the decision chain",
    )
    parser.add_argument(
        "--strategy-id",
        help="show a single strategy in full, including its input contract",
    )
    args = parser.parse_args(argv)

    registry = default_registry()

    if args.strategy_id:
        try:
            item = registry.latest(args.strategy_id)
        except KeyError:
            print(f"unknown strategy: {args.strategy_id}", file=sys.stderr)
            return 1
        if args.format == "json":
            print(json.dumps(item.to_dict(), indent=2, sort_keys=True))
        else:
            for key, value in item.to_dict().items():
                rendered = (
                    value
                    if not isinstance(value, list)
                    else ", ".join(str(part) for part in value)
                )
                print(f"{key:26s} {rendered if rendered != '' else '-'}")
        return 0

    items = _rows(registry, eligible_only=args.eligible_only)
    if args.format == "json":
        print(
            json.dumps(
                {
                    "count": len(items),
                    "eligible_only": args.eligible_only,
                    "strategies": [item.to_dict() for item in items],
                },
                indent=2,
                sort_keys=True,
            )
        )
    else:
        loaded = len(registry.all())
        eligible = len(registry.eligible())
        print(_table(items))
        print()
        print(f"{len(items)} shown / {eligible} eligible / {loaded} registered")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
