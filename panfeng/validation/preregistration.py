"""Validated binding for immutable lifecycle-scope preregistration artifacts."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time
import hashlib
import json
import os
from pathlib import Path
import subprocess
from types import MappingProxyType
from zoneinfo import ZoneInfo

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
_SHANGHAI = ZoneInfo("Asia/Shanghai")
_SCOPE_CONTRACTS: Mapping[tuple[str, str], Mapping[str, str]] = MappingProxyType(
    {
        ("ma5_pullback_right_side", "1.0.0"): MappingProxyType(
            {
                "market_regime": "trend_or_range",
                "sector_stage": "not_applicable",
                "setup": "ma5_pullback_right_side",
                "position": "starter_only",
            }
        )
    }
)
_MARKET_REGIME_EXPANSIONS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {"trend_or_range": ("trend", "range")}
)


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
    git_commit_sha: str | None = None
    git_commit_time: str | None = None

    def reference(self) -> dict[str, object]:
        reference: dict[str, object] = {
            "path": self.path,
            "sha256": self.sha256,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "registration_date": self.registration_date.isoformat(),
            "freeze_date": self.freeze_date.isoformat(),
            "forward_start_after": self.forward_start_after.isoformat(),
            "lifecycle_scope": dict(self.lifecycle_scope),
        }
        if self.git_commit_sha is not None and self.git_commit_time is not None:
            reference["git_commit_sha"] = self.git_commit_sha
            reference["git_commit_time"] = self.git_commit_time
        return reference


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
    binding = binding_from_payload(payload, path=relative, sha256=digest)
    commit_sha, commit_time = _local_git_audit_anchor(
        root=root,
        relative_path=relative,
        raw=raw,
        freeze_date=binding.freeze_date,
    )
    return binding_from_payload(
        payload,
        path=relative,
        sha256=digest,
        git_commit_sha=commit_sha,
        git_commit_time=commit_time,
    )


def binding_from_payload(
    payload: object,
    *,
    path: str,
    sha256: str,
    git_commit_sha: str | None = None,
    git_commit_time: str | None = None,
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
    expected_scope = _SCOPE_CONTRACTS.get((strategy_id, strategy_version))
    if expected_scope is None or lifecycle_scope != expected_scope:
        raise ValueError("preregistration scope does not match registered contract")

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
        git_commit_sha=git_commit_sha,
        git_commit_time=git_commit_time,
    )


def binding_from_reference(value: object) -> PreregistrationBinding:
    """Validate serialized binding metadata without re-reading its artifact bytes."""

    if not isinstance(value, Mapping):
        raise ValueError("preregistration binding must be an object")
    required = {
        "path",
        "sha256",
        "strategy_id",
        "strategy_version",
        "registration_date",
        "freeze_date",
        "forward_start_after",
        "lifecycle_scope",
    }
    optional = {"git_commit_sha", "git_commit_time"}
    if set(value) - required - optional or not required.issubset(value):
        raise ValueError("preregistration binding fields are invalid")
    lifecycle_scope = value.get("lifecycle_scope")
    if not isinstance(lifecycle_scope, Mapping):
        raise ValueError("preregistration binding lifecycle scope is invalid")
    strategy_id = _text(value.get("strategy_id"), "strategy_id")
    strategy_version = _text(value.get("strategy_version"), "strategy_version")
    normalized_scope = MappingProxyType(
        {
            field: _text(lifecycle_scope.get(field), f"lifecycle_scope.{field}")
            for field in _LIFECYCLE_FIELDS
        }
    )
    expected_scope = _SCOPE_CONTRACTS.get((strategy_id, strategy_version))
    if expected_scope is None or normalized_scope != expected_scope:
        raise ValueError(
            "preregistration binding scope does not match registered contract"
        )
    registration_date = _iso_date(value.get("registration_date"), "registration_date")
    freeze_date = _iso_date(value.get("freeze_date"), "freeze_date")
    forward_start_after = _iso_date(
        value.get("forward_start_after"), "forward_start_after"
    )
    if registration_date > freeze_date or forward_start_after != freeze_date:
        raise ValueError("preregistration binding boundary is invalid")
    git_sha = value.get("git_commit_sha")
    git_time = value.get("git_commit_time")
    if (git_sha is None) != (git_time is None):
        raise ValueError("preregistration binding Git audit metadata is incomplete")
    return PreregistrationBinding(
        path=_relative_path(_text(value.get("path"), "path")),
        sha256=_sha256(value.get("sha256")),
        strategy_id=strategy_id,
        strategy_version=strategy_version,
        registration_date=registration_date,
        freeze_date=freeze_date,
        forward_start_after=forward_start_after,
        lifecycle_scope=normalized_scope,
        git_commit_sha=_text(git_sha, "git_commit_sha")
        if git_sha is not None
        else None,
        git_commit_time=_text(git_time, "git_commit_time")
        if git_time is not None
        else None,
    )


def forward_boundary(binding: PreregistrationBinding) -> date:
    if not isinstance(binding, PreregistrationBinding):
        raise ValueError("binding must be a PreregistrationBinding")
    return binding.forward_start_after


def allowed_market_regimes(binding: PreregistrationBinding) -> tuple[str, ...]:
    if not isinstance(binding, PreregistrationBinding):
        raise ValueError("binding must be a PreregistrationBinding")
    market_regime = binding.lifecycle_scope.get("market_regime")
    if market_regime is None:
        raise ValueError("preregistration market regime has no executable mapping")
    regimes = _MARKET_REGIME_EXPANSIONS.get(market_regime)
    if regimes is None:
        raise ValueError("preregistration market regime has no executable mapping")
    return regimes


def _local_git_audit_anchor(
    *, root: Path, relative_path: str, raw: bytes, freeze_date: date
) -> tuple[str, str]:
    git_env = _local_git_audit_environment()
    _validate_local_git_repository(root, env=git_env)
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "log", "--format=%H%x00%cI", "--", relative_path],
            check=True,
            capture_output=True,
            env=git_env,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError(
            "preregistration local Git audit anchor must be committed"
        ) from exc
    lines = [line for line in result.stdout.splitlines() if line]
    if not lines:
        raise ValueError("preregistration local Git audit anchor must be committed")
    freeze_deadline = datetime.combine(freeze_date, time(15, 30), _SHANGHAI)
    matching_commit_found = False
    for line in lines:
        if b"\x00" not in line:
            continue
        raw_sha, raw_time = line.split(b"\x00", 1)
        try:
            commit_sha = raw_sha.decode("ascii")
            commit_time = raw_time.decode("ascii")
            committed_blob = subprocess.run(
                ["git", "-C", str(root), "show", f"{commit_sha}:{relative_path}"],
                check=True,
                capture_output=True,
                env=git_env,
            ).stdout
            committed_at = datetime.fromisoformat(commit_time)
        except (OSError, UnicodeDecodeError, ValueError, subprocess.CalledProcessError):
            continue
        if committed_blob != raw:
            continue
        matching_commit_found = True
        if committed_at.tzinfo is None or committed_at.utcoffset() is None:
            continue
        # This is operator-controlled local Git audit metadata, not trusted time
        # attestation. The comparison still enforces the registered policy cutoff.
        if committed_at.astimezone(_SHANGHAI) < freeze_deadline:
            return commit_sha, commit_time
    if matching_commit_found:
        raise ValueError(
            "preregistration local Git audit anchor must be before freeze deadline"
        )
    raise ValueError(
        "preregistration local Git audit anchor committed blob does not match current bytes"
    )


def _local_git_audit_environment() -> dict[str, str]:
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
    environment["GIT_TERMINAL_PROMPT"] = "0"
    return environment


def _validate_local_git_repository(root: Path, *, env: Mapping[str, str]) -> None:
    try:
        top_level = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
            check=True,
            capture_output=True,
            env=env,
            text=True,
        ).stdout.strip()
        git_dir = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--absolute-git-dir"],
            check=True,
            capture_output=True,
            env=env,
            text=True,
        ).stdout.strip()
        common_dir = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--git-common-dir"],
            check=True,
            capture_output=True,
            env=env,
            text=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError(
            "preregistration local Git audit anchor must be committed in project root"
        ) from exc
    if not top_level or Path(top_level).resolve() != root:
        raise ValueError("project root must match local Git audit repository root")

    marker = root / ".git"
    expected_git_dir = _git_dir_from_marker(marker)
    actual_git_dir = Path(git_dir).resolve()
    if actual_git_dir != expected_git_dir:
        raise ValueError(
            "local Git audit repository metadata does not match project root"
        )

    common_path = Path(common_dir)
    actual_common_dir = (
        common_path.resolve()
        if common_path.is_absolute()
        else (root / common_path).resolve()
    )
    commondir_marker = actual_git_dir / "commondir"
    expected_common_dir = actual_git_dir
    if commondir_marker.is_file():
        try:
            commondir_value = commondir_marker.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise ValueError(
                "local Git audit common directory marker is unreadable"
            ) from exc
        if not commondir_value:
            raise ValueError("local Git audit common directory marker is invalid")
        expected_common_dir = (actual_git_dir / commondir_value).resolve()
    if actual_common_dir != expected_common_dir:
        raise ValueError(
            "local Git audit common directory is not associated with project root"
        )


def _git_dir_from_marker(marker: Path) -> Path:
    if marker.is_dir():
        return marker.resolve()
    if not marker.is_file():
        raise ValueError("project root has no local Git audit repository marker")
    try:
        marker_text = marker.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise ValueError("local Git audit repository marker is unreadable") from exc
    prefix = "gitdir: "
    if not marker_text.startswith(prefix):
        raise ValueError("local Git audit repository marker is invalid")
    git_dir = Path(marker_text[len(prefix) :])
    return (git_dir if git_dir.is_absolute() else marker.parent / git_dir).resolve()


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
