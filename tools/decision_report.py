#!/usr/bin/env python3
"""Build an immutable decision bundle from frozen local inputs."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from collections.abc import Mapping

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.reports.artifacts import atomic_write_immutable
from panfeng.reports.decision_bundle import (
    build_decision_bundle,
    render_decision_markdown,
)
from panfeng.validation.preregistration import load_preregistration_binding


PROJECT_ROOT = Path(__file__).resolve().parents[1]
_PREREGISTRATION_PATH = (
    "docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json"
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--preregistration-artifact", type=Path)
    parser.add_argument("--refresh", default="none")
    return parser.parse_args(argv)


def main(
    argv: list[str] | None = None,
    *,
    project_root: Path = PROJECT_ROOT,
) -> int:
    try:
        args = parse_args(argv)
        if args.refresh != "none":
            raise ValueError("only --refresh none is supported")
        raw = args.input.read_bytes()
        manifest_hash = f"sha256:{hashlib.sha256(raw).hexdigest()}"
        manifest = json.loads(raw.decode("utf-8"))
        if not isinstance(manifest, Mapping):
            raise ValueError("decision input must be a JSON object")
        payload = dict(manifest["payload"])
        strategy_identity, lifecycle_scope, preregistration_artifact = (
            _registered_binding_fields(
                manifest,
                payload=payload,
                project_root=Path(project_root).resolve(),
                preregistration_path=args.preregistration_artifact,
            )
        )
        bundle = build_decision_bundle(
            report_id=str(manifest["report_id"]),
            input_manifest_hash=manifest_hash,
            status=str(manifest.get("status", "blocked")),
            payload=payload,
            strategy_identity=strategy_identity,
            lifecycle_scope=lifecycle_scope,
            preregistration_artifact=preregistration_artifact,
        )
        rendered = render_decision_markdown(bundle)
        report_path = args.output / "report.json"
        markdown_path = args.output / "report.md"
        _write_bundle(args.output, report_path, markdown_path, bundle, rendered)
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"decision report blocked: {exc}", file=sys.stderr)
        return 1
    return 0


def _registered_binding_fields(
    manifest: Mapping[str, object],
    *,
    payload: Mapping[str, object],
    project_root: Path,
    preregistration_path: Path | None,
) -> tuple[
    Mapping[str, object] | None,
    Mapping[str, object] | None,
    Mapping[str, object] | None,
]:
    candidate_identity = _candidate_strategy_identity(payload)
    explicit_identity = manifest.get("strategy_identity")
    explicit_artifact = manifest.get("preregistration_artifact")
    explicit_scope = manifest.get("lifecycle_scope")
    if (
        preregistration_path is None
        and explicit_identity is None
        and explicit_artifact is None
        and explicit_scope is None
    ):
        return None, None, None
    candidate = project_root / _PREREGISTRATION_PATH
    if preregistration_path is not None:
        candidate = (
            preregistration_path
            if preregistration_path.is_absolute()
            else project_root / preregistration_path
        )
    resolved = candidate.resolve()
    try:
        resolved.relative_to(project_root)
    except ValueError as exc:
        raise ValueError(
            "preregistration artifact must be inside project root"
        ) from exc
    binding = load_preregistration_binding(
        resolved,
        project_root=project_root,
    )
    reference = binding.reference()
    identity = {
        "strategy_id": binding.strategy_id,
        "strategy_version": binding.strategy_version,
    }
    if candidate_identity is not None and candidate_identity != identity:
        raise ValueError("decision strategy is not registered for preregistration")
    if (
        explicit_identity is not None
        and _mapping_text_pair(explicit_identity, "strategy_identity") != identity
    ):
        raise ValueError("preregistration binding mismatch")
    if explicit_scope not in (None, dict(binding.lifecycle_scope)):
        raise ValueError("preregistration binding mismatch")
    if explicit_artifact is not None and explicit_artifact != reference:
        raise ValueError("preregistration binding mismatch")
    return (
        identity,
        dict(binding.lifecycle_scope),
        reference,
    )


def _candidate_strategy_identity(
    payload: Mapping[str, object],
) -> dict[str, str] | None:
    candidates = payload.get("strategy_candidates")
    if not isinstance(candidates, (list, tuple)) or len(candidates) != 1:
        return None
    candidate = candidates[0]
    if not isinstance(candidate, Mapping):
        return None
    strategy_id = candidate.get("strategy_id")
    strategy_version = candidate.get("strategy_version")
    if not isinstance(strategy_id, str) or not strategy_id.strip():
        return None
    if not isinstance(strategy_version, str) or not strategy_version.strip():
        return None
    return {
        "strategy_id": strategy_id.strip(),
        "strategy_version": strategy_version.strip(),
    }


def _mapping_text_pair(value: object, field: str) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be an object")
    strategy_id = value.get("strategy_id")
    strategy_version = value.get("strategy_version")
    if not isinstance(strategy_id, str) or not strategy_id.strip():
        raise ValueError(f"{field}.strategy_id must be a non-empty string")
    if not isinstance(strategy_version, str) or not strategy_version.strip():
        raise ValueError(f"{field}.strategy_version must be a non-empty string")
    return {
        "strategy_id": strategy_id.strip(),
        "strategy_version": strategy_version.strip(),
    }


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
