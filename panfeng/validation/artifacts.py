"""Canonical hashes for immutable validation artifacts."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping


def artifact_digest(payload: Mapping[str, object]) -> str:
    """Hash the complete artifact body excluding its self-referential digest."""

    body = dict(payload)
    body.pop("artifact_digest", None)
    encoded = json.dumps(
        body,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


def finalize_artifact(payload: Mapping[str, object]) -> dict[str, object]:
    result = dict(payload)
    result["artifact_digest"] = artifact_digest(result)
    return result


def artifact_digest_matches(payload: Mapping[str, object]) -> bool:
    value = payload.get("artifact_digest")
    return isinstance(value, str) and value == artifact_digest(payload)


def json_payload(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError("artifact must be a JSON object")
    result: dict[str, object] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise ValueError("artifact keys must be strings")
        result[key] = item
    try:
        json.dumps(result, ensure_ascii=False, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("artifact must contain JSON-safe values") from exc
    return result


def artifact_reference(payload: Mapping[str, object]) -> dict[str, str]:
    reference = {
        "mode": _text(payload.get("mode"), "mode"),
        "report_id": _text(payload.get("report_id"), "report_id"),
        "input_manifest_hash": _text(
            payload.get("input_manifest_hash"), "input_manifest_hash"
        ),
        "artifact_digest": _text(payload.get("artifact_digest"), "artifact_digest"),
    }
    for field in ("source_content_digest", "source_mode", "source_path"):
        value = payload.get(field)
        if isinstance(value, str) and value.strip():
            reference[field] = value.strip()
    return reference


def _text(value: Any, field: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise ValueError(f"{field} must be a non-empty string")


__all__ = [
    "artifact_digest",
    "artifact_digest_matches",
    "artifact_reference",
    "finalize_artifact",
    "json_payload",
]
