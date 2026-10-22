"""Unified immutable-artifact public header (P3-2 / TODO:761).

Every v2 artifact carries one header with: ``schema_version``, ``run_id``,
upstream paths + digests, ``algorithm_version``, ``created_at``, ``status``
and ``errors``.  Heartbeat artifacts already had this shape; this module makes
it a single source so report/OOS artifacts embed the same structure and any
consumer can fail-closed validate it.

The header is additive for new artifacts.  Existing frozen artifacts are never
rewritten to gain a header (immutability wins over uniformity).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

ALGORITHM_VERSION = "v2"
"""算法/策略代际标识。P3-4 终审时随最终验收固定；改动即新代际，须记录。"""

REQUIRED_FIELDS = (
    "schema_version",
    "run_id",
    "upstream",
    "algorithm_version",
    "created_at",
    "status",
    "errors",
)


def build_artifact_header(
    *,
    schema_version: int | str,
    run_id: str,
    upstream: Sequence[Mapping[str, str]],
    created_at: datetime,
    status: str,
    errors: Sequence[str] = (),
    algorithm_version: str = ALGORITHM_VERSION,
) -> dict[str, Any]:
    """Build one public artifact header; raises on any missing/invalid part."""
    header = {
        "schema_version": _require_schema_version(schema_version),
        "run_id": _require_identifier(run_id, field="run_id"),
        "upstream": [
            {
                "path": _require_identifier(
                    item.get("path", ""), field="upstream.path"
                ),
                "sha256": _require_sha256(
                    item.get("sha256", ""), field="upstream.sha256"
                ),
            }
            for item in _require_sequence(upstream, field="upstream")
        ],
        "algorithm_version": _require_identifier(
            algorithm_version, field="algorithm_version"
        ),
        "created_at": _require_aware_datetime(created_at, field="created_at")
        .astimezone(timezone.utc)
        .isoformat(),
        "status": _require_identifier(status, field="status"),
        "errors": [
            _require_non_empty(str(item), field="errors[]")
            for item in _require_sequence(errors, field="errors")
        ],
    }
    return validate_artifact_header(header)


def validate_artifact_header(payload: object) -> dict[str, Any]:
    """Fail-closed validation of one embedded artifact header."""
    if not isinstance(payload, Mapping):
        raise ValueError("artifact_header must be an object")
    missing = [field for field in REQUIRED_FIELDS if field not in payload]
    if missing:
        raise ValueError(f"artifact_header missing fields: {sorted(missing)}")
    unknown = sorted(set(payload) - set(REQUIRED_FIELDS))
    if unknown:
        raise ValueError(f"artifact_header has unknown fields: {unknown}")
    header = dict(payload)
    header["schema_version"] = _require_schema_version(header["schema_version"])
    header["run_id"] = _require_identifier(header["run_id"], field="run_id")
    header["algorithm_version"] = _require_identifier(
        header["algorithm_version"], field="algorithm_version"
    )
    header["status"] = _require_identifier(header["status"], field="status")
    upstream = _require_sequence(header["upstream"], field="upstream")
    header["upstream"] = [
        {
            "path": _require_identifier(item.get("path", ""), field="upstream.path"),
            "sha256": _require_sha256(item.get("sha256", ""), field="upstream.sha256"),
        }
        for item in upstream
        if isinstance(item, Mapping)
    ]
    if len(header["upstream"]) != len(upstream):
        raise ValueError("upstream entries must be objects")
    errors = _require_sequence(header["errors"], field="errors")
    header["errors"] = [
        _require_non_empty(str(item), field="errors[]") for item in errors
    ]
    parsed = _parse_timestamp(header["created_at"], field="created_at")
    header["created_at"] = parsed.astimezone(timezone.utc).isoformat()
    return header


def _require_schema_version(value: object) -> int | str:
    if isinstance(value, bool):
        raise ValueError("schema_version must be an integer or non-empty string")
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, str) and value.strip() and value == value.strip():
        return value
    raise ValueError("schema_version must be an integer or non-empty string")


def _require_identifier(value: object, *, field: str) -> str:
    text = _require_non_empty(value, field=field)
    if any(ch.isspace() for ch in text):
        raise ValueError(f"{field} must not contain whitespace")
    return text


def _require_non_empty(value: object, *, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    if not value.strip():
        raise ValueError(f"{field} must be non-empty")
    return value


def _require_sha256(value: object, *, field: str) -> str:
    text = _require_non_empty(value, field=field)
    if not text.startswith("sha256:") or len(text) != len("sha256:") + 64:
        raise ValueError(f"{field} must be a sha256:<64-hex> digest")
    hex_part = text[len("sha256:") :]
    if any(ch not in "0123456789abcdef" for ch in hex_part):
        raise ValueError(f"{field} must be a sha256:<64-hex> digest")
    return text


def _require_sequence(value: object, *, field: str) -> tuple[Any, ...]:
    if isinstance(value, (list, tuple)):
        return tuple(value)
    raise ValueError(f"{field} must be a sequence")


def _require_aware_datetime(value: datetime, *, field: str) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError(f"{field} must be a timezone-aware datetime")
    return value


def _parse_timestamp(value: object, *, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO-8601 timestamp string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO-8601 timestamp") from exc
    return _require_aware_datetime(parsed, field=field)


def utc_now() -> datetime:
    """Current UTC time (injected seam kept minimal for tests)."""
    return datetime.now(timezone.utc)
