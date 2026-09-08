"""Validated binding for immutable lifecycle-scope preregistration artifacts."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
import hashlib
import json
from pathlib import Path
from types import MappingProxyType

from panfeng.strategies.definitions import default_registry


_TOP_LEVEL_FIELDS = {
    "schema_version",
    "purpose",
    "research_only",
    "offline",
    "strategy_id",
    "strategy_version",
    "scope",
    "registration_date",
    "evidence_boundary",
}
_SCOPE_FIELDS = {
    "kind",
    "promotion_eligible",
    "market_regime",
    "sector_stage",
    "setup",
    "position",
}
_LIFECYCLE_FIELDS = ("market_regime", "sector_stage", "setup", "position")
_BOUNDARY_FIELDS = {"freeze_date", "forward_start_after"}


@dataclass(frozen=True)
class PreregistrationBinding:
    path: str
    sha256: str
    strategy_id: str
    strategy_version: str
    registration_date: date
    freeze_date: date
    forward_start_after: date
    lifecycle_scope: Mapping[str, str]

    def reference(self) -> dict[str, object]:
        return {
            "path": self.path,
            "sha256": self.sha256,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "registration_date": self.registration_date.isoformat(),
            "freeze_date": self.freeze_date.isoformat(),
            "forward_start_after": self.forward_start_after.isoformat(),
            "lifecycle_scope": dict(self.lifecycle_scope),
        }


def load_preregistration_binding(
    path: str | Path,
    *,
    project_root: str | Path,
    expected_sha256: str | None = None,
) -> PreregistrationBinding:
    root = Path(project_root).resolve()
    resolved = _inside_root(path, root)
    if not resolved.is_file():
        raise ValueError("preregistration artifact is missing")
    raw = resolved.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and digest != _sha256(expected_sha256):
        raise ValueError("preregistration artifact hash mismatch")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("preregistration artifact must be valid JSON") from exc
    try:
        relative = resolved.relative_to(root).as_posix()
    except ValueError as exc:  # pragma: no cover - guaranteed by _inside_root
        raise ValueError("preregistration path escapes project root") from exc
    return binding_from_payload(payload, path=relative, sha256=digest)


def binding_from_payload(
    payload: object,
    *,
    path: str,
    sha256: str,
) -> PreregistrationBinding:
    if not isinstance(payload, Mapping) or set(payload) != _TOP_LEVEL_FIELDS:
        raise ValueError("preregistration fields are invalid")
    if payload.get("schema_version") != 1:
        raise ValueError("preregistration schema is invalid")
    if payload.get("purpose") != "task7_lifecycle_scope_preregistration":
        raise ValueError("preregistration purpose is invalid")
    if payload.get("research_only") is not True:
        raise ValueError("preregistration research_only must be true")
    if payload.get("offline") is not True:
        raise ValueError("preregistration offline must be true")

    strategy_id = _text(payload.get("strategy_id"), "strategy_id")
    strategy_version = _text(payload.get("strategy_version"), "strategy_version")
    matches = [
        item for item in default_registry().all() if item.strategy_id == strategy_id
    ]
    if len(matches) != 1:
        raise ValueError("preregistration strategy is not registered uniquely")
    if matches[0].strategy_version != strategy_version:
        raise ValueError("preregistration strategy version mismatch")

    scope = payload.get("scope")
    if not isinstance(scope, Mapping) or set(scope) != _SCOPE_FIELDS:
        raise ValueError("preregistration scope fields are invalid")
    if (
        scope.get("kind") != "strategy_lifecycle_scope"
        or scope.get("promotion_eligible") is not True
    ):
        raise ValueError("preregistration scope is invalid")
    lifecycle_scope = MappingProxyType(
        {
            field: _text(scope.get(field), f"scope.{field}")
            for field in _LIFECYCLE_FIELDS
        }
    )

    registration_date = _iso_date(payload.get("registration_date"), "registration_date")
    boundary = payload.get("evidence_boundary")
    if not isinstance(boundary, Mapping) or set(boundary) != _BOUNDARY_FIELDS:
        raise ValueError("preregistration evidence boundary fields are invalid")
    freeze_date = _iso_date(boundary.get("freeze_date"), "freeze_date")
    forward_start_after = _iso_date(
        boundary.get("forward_start_after"), "forward_start_after"
    )
    if registration_date > freeze_date:
        raise ValueError("preregistration registration date exceeds freeze date")
    if forward_start_after != freeze_date:
        raise ValueError("preregistration forward_start_after must equal freeze_date")

    return PreregistrationBinding(
        path=_relative_path(path),
        sha256=_sha256(sha256),
        strategy_id=strategy_id,
        strategy_version=strategy_version,
        registration_date=registration_date,
        freeze_date=freeze_date,
        forward_start_after=forward_start_after,
        lifecycle_scope=lifecycle_scope,
    )


def forward_boundary(binding: PreregistrationBinding) -> date:
    if not isinstance(binding, PreregistrationBinding):
        raise ValueError("binding must be a PreregistrationBinding")
    return binding.forward_start_after


def _inside_root(path: str | Path, root: Path) -> Path:
    candidate = Path(path)
    if any(part == ".." for part in candidate.parts):
        raise ValueError("preregistration path escapes project root")
    resolved = (
        candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
    )
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("preregistration path escapes project root") from exc
    return resolved


def _relative_path(value: str) -> str:
    if not isinstance(value, str) or not value or value == "." or "\\" in value:
        raise ValueError("preregistration binding path must be project-relative")
    candidate = Path(value)
    if candidate.is_absolute() or any(
        part in {"", ".", ".."} for part in candidate.parts
    ):
        raise ValueError("preregistration binding path must be project-relative")
    return candidate.as_posix()


def _sha256(value: object) -> str:
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(char not in "0123456789abcdef" for char in value)
    ):
        raise ValueError("preregistration sha256 must be lowercase sha256")
    return value


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError(f"preregistration {field} must be a non-empty string")
    return value


def _iso_date(value: object, field: str) -> date:
    if not isinstance(value, str):
        raise ValueError(f"preregistration {field} must be an ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"preregistration {field} must be an ISO date") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"preregistration {field} must be an ISO date")
    return parsed
