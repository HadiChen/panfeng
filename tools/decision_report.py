#!/usr/bin/env python3
"""Build an immutable decision bundle from frozen local inputs."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.reports.artifacts import atomic_write_immutable
from panfeng.reports.decision_bundle import (
    build_decision_bundle,
    render_decision_markdown,
)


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
        bundle = build_decision_bundle(
            report_id=str(manifest["report_id"]),
            input_manifest_hash=manifest_hash,
            status=str(manifest.get("status", "blocked")),
            payload=dict(manifest["payload"]),
        )
        rendered = render_decision_markdown(bundle)
        report_path = args.output / "report.json"
        markdown_path = args.output / "report.md"
        _write_bundle(args.output, report_path, markdown_path, bundle, rendered)
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"decision report blocked: {exc}", file=sys.stderr)
        return 1
    return 0


def _write_bundle(
    output_dir: Path,
    report_path: Path,
    markdown_path: Path,
    bundle,
    rendered: str,
) -> None:
    if output_dir.exists() and not output_dir.is_dir():
        raise ValueError("output path must be a directory")
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = bundle.to_dict()
    report_bytes = _dump_json(payload)
    markdown_bytes = rendered.encode("utf-8")
    if report_path.exists() or markdown_path.exists():
        _verify_existing_bundle(report_path, markdown_path, payload, rendered)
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
    payload: dict[str, object],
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
