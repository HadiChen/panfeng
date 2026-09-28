#!/usr/bin/env python3
"""Build an immutable decision bundle from frozen local inputs."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from collections.abc import Mapping, Sequence
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.reports.artifacts import atomic_write_immutable
from panfeng.reports.decision_bundle import (
    build_decision_bundle,
    render_decision_markdown,
)
from panfeng.validation.preregistration import load_preregistration_binding


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _resolve_json_pointer(payload: Mapping[str, Any], pointer: str) -> bool:
    """Whether a ``#/a/b/0`` style reference resolves inside the payload."""
    if pointer in ("#", ""):
        return True
    node: Any = payload
    for token in pointer.removeprefix("#/").split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        if isinstance(node, Mapping) and token in node:
            node = node[token]
        elif isinstance(node, Sequence) and not isinstance(node, (str, bytes)):
            try:
                node = node[int(token)]
            except (ValueError, IndexError):
                return False
        else:
            return False
    return True


def _verify_evidence_refs(
    payload: Mapping[str, Any],
    *,
    project_root: Path,
) -> None:
    """Re-verify the input's own references before the bundle is frozen.

    Two kinds of reference can be checked here, and each is checked the only
    way that means something:

    - ``#/...`` pointers claim a location *inside* the payload; they are
      resolved, not trusted.  A ref that points nowhere would freeze into the
      bundle as provenance for a fact that does not exist.
    - ``raw:sha256:<digest>`` refs claim an ingested file exists and is
      unchanged.  The storage index resolves the digest to a path and the file
      is re-hashed - resolution alone proves the index, not the bytes.

    Ref kinds with no local verifier (``fact:``, ``source-history:``,
    ``universe-manifest:``) are passed through: the report layer that produced
    them validated them against the fact store, and guessing a verifier here
    would add a second, weaker check pretending to be the same guarantee.
    """
    refs = payload.get("evidence_refs")
    if not isinstance(refs, Sequence) or isinstance(refs, (str, bytes)):
        return
    raw_digests = [
        ref for ref in refs if isinstance(ref, str) and ref.startswith("raw:sha256:")
    ]
    if not raw_digests:
        # Nothing index-backed to verify; pointer refs are still checked below
        # against the payload itself, which needs no database.
        for ref in refs:
            if (
                isinstance(ref, str)
                and ref.startswith("#/")
                and not _resolve_json_pointer(payload, ref)
            ):
                raise ValueError(f"evidence ref does not resolve in payload: {ref}")
        return
    from panfeng.storage.duckdb_store import DuckDBStore

    db_path = Path(project_root) / "data" / "panfeng.duckdb"
    if not db_path.exists():
        raise ValueError(
            f"payload cites {len(raw_digests)} raw digests but no ingestion "
            f"index exists at {db_path}"
        )
    store = DuckDBStore(db_path, read_only=True)
    try:
        for ref in raw_digests:
            digest = ref.removeprefix("raw:sha256:")
            path = store.resolve_raw_path(digest)
            if path is None:
                raise ValueError(f"raw evidence ref not found in index: {ref}")
            raw_file = Path(path)
            if not raw_file.exists():
                raise ValueError(f"raw evidence file is missing: {path}")
            actual = hashlib.sha256(raw_file.read_bytes()).hexdigest()
            if actual != digest:
                raise ValueError(
                    f"raw evidence hash mismatch for {ref}: file re-hashes to "
                    f"sha256:{actual}"
                )
    finally:
        store.close()
    for ref in refs:
        if (
            isinstance(ref, str)
            and ref.startswith("#/")
            and not _resolve_json_pointer(payload, ref)
        ):
            raise ValueError(f"evidence ref does not resolve in payload: {ref}")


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
        # Re-verify the input's own references before anything is frozen: a
        # bundle that cites evidence must not outlive the check that the
        # evidence is where the refs say and hashes to what they claim.
        _verify_evidence_refs(payload, project_root=Path(project_root).resolve())
        strategy_identity, lifecycle_scope, preregistration_artifact = (
            _registered_binding_fields(
                manifest,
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
    project_root: Path,
    preregistration_path: Path | None,
) -> tuple[
    Mapping[str, object] | None,
    Mapping[str, object] | None,
    Mapping[str, object] | None,
]:
    explicit_identity = manifest.get("strategy_identity")
    explicit_artifact = manifest.get("preregistration_artifact")
    explicit_scope = manifest.get("lifecycle_scope")
    values = (explicit_identity, explicit_scope, explicit_artifact)
    if preregistration_path is None and all(value is None for value in values):
        return None, None, None
    if any(value is None for value in values):
        raise ValueError("registered decision binding requires all three fields")
    if preregistration_path is None:
        raise ValueError(
            "registered decision binding requires --preregistration-artifact"
        )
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
    if _mapping_text_pair(explicit_identity, "strategy_identity") != identity:
        raise ValueError("preregistration binding mismatch")
    if _mapping_text(explicit_scope, "lifecycle_scope") != dict(
        binding.lifecycle_scope
    ):
        raise ValueError("preregistration binding mismatch")
    if _mapping_text(explicit_artifact, "preregistration_artifact") != reference:
        raise ValueError("preregistration binding mismatch")
    return (
        identity,
        dict(binding.lifecycle_scope),
        reference,
    )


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


def _mapping_text(value: object, field: str) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be an object")
    return {str(key): item for key, item in value.items()}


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
