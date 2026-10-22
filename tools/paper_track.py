#!/usr/bin/env python3
"""Build an offline paper-tracking report from a frozen manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence, cast

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.validation import build_paper_report_from_manifest
from panfeng.reports.artifacts import atomic_write_immutable


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--refresh", default="none")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        if args.refresh != "none":
            raise ValueError("only --refresh none is supported")
        raw = args.input.read_bytes()
        manifest_hash = f"sha256:{hashlib.sha256(raw).hexdigest()}"
        manifest = json.loads(raw.decode("utf-8"))
        report = build_paper_report(manifest, input_manifest_hash=manifest_hash)
        rendered = render_paper_markdown(report)
        _write_bundle(
            args.output,
            args.output / "report.json",
            args.output / "report.md",
            report,
            rendered,
        )
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"paper tracking blocked: {exc}", file=sys.stderr)
        return 1
    return 0


def build_paper_report(
    manifest: dict[str, object], *, input_manifest_hash: str
) -> dict[str, object]:
    materialized = dict(manifest)
    materialized["input_manifest_hash"] = input_manifest_hash
    report = build_paper_report_from_manifest(materialized)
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


def render_paper_markdown(report: dict[str, object]) -> str:
    status_counts = _mapping(report.get("status_counts"))
    params = _mapping(report.get("preregistered_params"))
    lines = [
        "# Paper Tracking Report",
        "",
        f"- Report ID: {report.get('report_id')}",
        f"- Mode: {report.get('mode')}",
        f"- Input manifest hash: {report.get('input_manifest_hash')}",
        f"- Orders: {len(_orders(report.get('orders', ())))}",
        "",
        "## Outcome Counts",
        "",
    ]
    lines.extend(f"- {key}: {value}" for key, value in sorted(status_counts.items()))
    lines.extend(["", "## Pre-registered Params", ""])
    lines.extend(f"- {key}: {value}" for key, value in sorted(params.items()))
    lines.append("")
    return "\n".join(lines)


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


def _write_bundle(
    output_dir: Path,
    report_path: Path,
    markdown_path: Path,
    report: dict[str, object],
    rendered: str,
) -> None:
    if output_dir.exists() and not output_dir.is_dir():
        raise ValueError("output path must be a directory")
    output_dir.mkdir(parents=True, exist_ok=True)
    report_bytes = _dump_json(report)
    normalized_payload = json.loads(report_bytes.decode("utf-8"))
    markdown_bytes = rendered.encode("utf-8")
    if report_path.exists() or markdown_path.exists():
        _verify_existing_bundle(
            report_path, markdown_path, normalized_payload, rendered
        )
        return
    written: list[Path] = []
    try:
        atomic_write_immutable(report_path, report_bytes)
        written.append(report_path)
        atomic_write_immutable(markdown_path, markdown_bytes)
        written.append(markdown_path)
    except Exception:
        for path in written:
            path.unlink(missing_ok=True)
        raise


def _verify_existing_bundle(
    report_path: Path,
    markdown_path: Path,
    payload: object,
    rendered: str,
) -> None:
    if not report_path.exists() or not markdown_path.exists():
        raise ValueError("immutable bundle conflict")
    try:
        existing = json.loads(report_path.read_text(encoding="utf-8"))
        existing_markdown = markdown_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("immutable bundle conflict") from exc
    if existing != payload or existing_markdown != rendered:
        raise ValueError("immutable bundle conflict")


def _dump_json(payload: dict[str, object]) -> bytes:
    return (
        json.dumps(
            payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
        )
        + "\n"
    ).encode("utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
