from __future__ import annotations

from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path
import os
import subprocess

import pytest

from panfeng.validation.preregistration import (
    binding_from_payload,
    forward_boundary,
    load_preregistration_binding,
)


def _payload() -> dict[str, object]:
    return {
        "schema_version": 1,
        "purpose": "task7_lifecycle_scope_preregistration",
        "research_only": True,
        "offline": True,
        "strategy_id": "ma5_pullback_right_side",
        "strategy_version": "1.0.0",
        "scope": {
            "kind": "strategy_lifecycle_scope",
            "promotion_eligible": True,
            "market_regime": "trend_or_range",
            "sector_stage": "not_applicable",
            "setup": "ma5_pullback_right_side",
            "position": "starter_only",
        },
        "registration_date": "2026-09-08",
        "evidence_boundary": {
            "freeze_date": "2026-09-08",
            "forward_start_after": "2026-09-08",
        },
    }


def _write(path: Path, payload: object) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode()
    path.write_bytes(raw)
    return raw


def _commit(
    path: Path,
    *,
    committed_at: str = "2026-09-08T15:09:11+08:00",
    repository_root: Path | None = None,
) -> str:
    root = repository_root or path.parents[1]
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(
        ["git", "config", "user.email", "tests@example.com"], cwd=root, check=True
    )
    subprocess.run(["git", "config", "user.name", "Tests"], cwd=root, check=True)
    subprocess.run(["git", "add", path.relative_to(root)], cwd=root, check=True)
    env = {
        **os.environ,
        "GIT_AUTHOR_DATE": committed_at,
        "GIT_COMMITTER_DATE": committed_at,
    }
    subprocess.run(
        ["git", "commit", "-qm", "anchor preregistration"],
        cwd=root,
        env=env,
        check=True,
    )
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        text=True,
        capture_output=True,
        check=True,
    ).stdout.strip()


def test_load_returns_canonical_binding_from_original_bytes(tmp_path: Path) -> None:
    path = tmp_path / "docs" / "preregistration.json"
    raw = _write(path, _payload())
    commit_sha = _commit(path)

    binding = load_preregistration_binding(path, project_root=tmp_path)

    assert binding.reference() == {
        "path": "docs/preregistration.json",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "strategy_id": "ma5_pullback_right_side",
        "strategy_version": "1.0.0",
        "registration_date": "2026-09-08",
        "freeze_date": "2026-09-08",
        "forward_start_after": "2026-09-08",
        "git_commit_sha": commit_sha,
        "git_commit_time": "2026-09-08T15:09:11+08:00",
        "lifecycle_scope": {
            "market_regime": "trend_or_range",
            "sector_stage": "not_applicable",
            "setup": "ma5_pullback_right_side",
            "position": "starter_only",
        },
    }
    assert forward_boundary(binding) == date(2026, 9, 8)
    assert (
        binding_from_payload(
            _payload(),
            path="docs/preregistration.json",
            sha256=hashlib.sha256(raw).hexdigest(),
            git_commit_sha=commit_sha,
            git_commit_time="2026-09-08T15:09:11+08:00",
        ).reference()
        == binding.reference()
    )


def test_binding_rejects_a_retired_strategy(monkeypatch) -> None:
    """P0-4: retirement is terminal, including for out-of-sample windows.

    A retired strategy must not gain new attribution: a fresh forward window
    filed under its name would read as evidence *for* a strategy that has been
    taken out of the lifecycle.  Paused/downgraded stay open because forward
    validation is how a strategy earns its way back.
    """

    from panfeng.strategies.definitions import default_registry
    from panfeng.strategies.registry import StrategyRegistry
    from panfeng.validation import preregistration

    registry = default_registry()
    target = registry.latest("ma5_pullback_right_side")
    retired_definition = target.transition_to("active").transition_to("retired")
    patched = StrategyRegistry(
        tuple(item for item in registry.all() if item.strategy_id != target.strategy_id)
        + (retired_definition,)
    )
    monkeypatch.setattr(preregistration, "default_registry", lambda: patched)

    with pytest.raises(ValueError, match="retired"):
        binding_from_payload(
            deepcopy(_payload()), path="artifact.json", sha256="a" * 64
        )


def test_binding_still_allows_forward_validation_for_a_candidate(monkeypatch) -> None:
    """The route back to active must not be blocked by the retirement gate."""

    from panfeng.strategies.definitions import default_registry
    from panfeng.validation import preregistration

    monkeypatch.setattr(preregistration, "default_registry", default_registry)
    binding = binding_from_payload(
        deepcopy(_payload()), path="artifact.json", sha256="a" * 64
    )
    assert binding.strategy_id == "ma5_pullback_right_side"


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda value: value.update(schema_version=2), "schema"),
        (lambda value: value.update(extra=True), "fields"),
        (lambda value: value.update(purpose="other"), "purpose"),
        (lambda value: value.update(research_only=False), "research_only"),
        (lambda value: value.update(offline=False), "offline"),
        (lambda value: value.update(strategy_id="unknown"), "strategy"),
        (lambda value: value.update(strategy_version="2.0.0"), "version"),
        (lambda value: value["scope"].update(kind="aggregate"), "scope"),
        (lambda value: value["scope"].update(promotion_eligible=False), "scope"),
        (lambda value: value["scope"].update(extra="later"), "scope"),
        (lambda value: value["scope"].pop("position"), "scope"),
        (lambda value: value.update(registration_date="2026-09-09"), "registration"),
        (
            lambda value: value["evidence_boundary"].update(
                forward_start_after="2026-09-09"
            ),
            "forward_start_after",
        ),
    ],
)
def test_binding_rejects_invalid_contract(mutation, message: str) -> None:
    payload = deepcopy(_payload())
    mutation(payload)

    with pytest.raises(ValueError, match=message):
        binding_from_payload(payload, path="artifact.json", sha256="a" * 64)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("market_regime", "trend"),
        ("sector_stage", "right_side_confirmed"),
        ("setup", "trend_pullback"),
        ("position", "flat"),
    ],
)
def test_binding_rejects_scope_outside_closed_ma5_contract(
    field: str, value: str
) -> None:
    payload = deepcopy(_payload())
    scope = payload["scope"]
    assert isinstance(scope, dict)
    scope[field] = value

    with pytest.raises(ValueError, match="scope does not match registered contract"):
        binding_from_payload(payload, path="artifact.json", sha256="a" * 64)


def test_load_requires_exact_committed_blob_and_predates_freeze_deadline(
    tmp_path: Path,
) -> None:
    path = tmp_path / "docs" / "preregistration.json"
    _write(path, _payload())

    with pytest.raises(ValueError, match="must be committed"):
        load_preregistration_binding(path, project_root=tmp_path)

    _commit(path, committed_at="2026-09-08T15:31:00+08:00")
    with pytest.raises(ValueError, match="before freeze deadline"):
        load_preregistration_binding(path, project_root=tmp_path)

    subprocess.run(
        ["git", "commit", "--amend", "--no-edit", "-q"],
        cwd=tmp_path,
        env={
            **os.environ,
            "GIT_AUTHOR_DATE": "2026-09-08T15:09:11+08:00",
            "GIT_COMMITTER_DATE": "2026-09-08T15:09:11+08:00",
        },
        check=True,
    )
    payload = _payload()
    payload["registration_date"] = "2026-09-07"
    _write(path, payload)
    with pytest.raises(ValueError, match="committed blob does not match"):
        load_preregistration_binding(path, project_root=tmp_path)


def test_load_retains_valid_historical_anchor_after_later_file_commit(
    tmp_path: Path,
) -> None:
    path = tmp_path / "docs" / "preregistration.json"
    original = _write(path, _payload())
    original_sha = _commit(path)
    path.write_bytes(original + b"\n")
    subprocess.run(["git", "add", path.relative_to(tmp_path)], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "commit", "-qm", "later touch"],
        cwd=tmp_path,
        env={
            **os.environ,
            "GIT_AUTHOR_DATE": "2026-09-08T15:31:00+08:00",
            "GIT_COMMITTER_DATE": "2026-09-08T15:31:00+08:00",
        },
        check=True,
    )
    path.write_bytes(original)

    binding = load_preregistration_binding(path, project_root=tmp_path)

    assert binding.git_commit_sha == original_sha
    assert binding.git_commit_time == "2026-09-08T15:09:11+08:00"


def test_load_ignores_git_repository_selection_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_root = tmp_path / "target"
    target_path = target_root / "docs" / "preregistration.json"
    _write(target_path, _payload())
    attacker_path = tmp_path / "attacker" / "docs" / "preregistration.json"
    _write(attacker_path, _payload())
    _commit(attacker_path)
    monkeypatch.setenv("GIT_DIR", str(attacker_path.parents[1] / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(target_root))
    monkeypatch.setenv("GIT_COMMON_DIR", str(attacker_path.parents[1] / ".git"))

    with pytest.raises(ValueError, match="local Git audit"):
        load_preregistration_binding(target_path, project_root=target_root)


def test_load_requires_project_root_to_match_git_worktree_root(tmp_path: Path) -> None:
    repository_root = tmp_path / "repository"
    project_root = repository_root / "nested-project"
    path = project_root / "docs" / "preregistration.json"
    _write(path, _payload())
    _commit(path, repository_root=repository_root)

    with pytest.raises(ValueError, match="local Git audit repository root"):
        load_preregistration_binding(path, project_root=project_root)


def test_load_records_operator_controlled_backdated_local_git_audit_time(
    tmp_path: Path,
) -> None:
    path = tmp_path / "docs" / "preregistration.json"
    _write(path, _payload())
    commit_sha = _commit(path, committed_at="2000-01-01T00:00:00+08:00")

    binding = load_preregistration_binding(path, project_root=tmp_path)

    assert binding.git_commit_sha == commit_sha
    assert binding.git_commit_time == "2000-01-01T00:00:00+08:00"


def test_load_rejects_missing_path_traversal_and_symlink_escape(tmp_path: Path) -> None:
    outside = tmp_path.parent / f"{tmp_path.name}-outside.json"
    _write(outside, _payload())
    symlink = tmp_path / "escape.json"
    symlink.symlink_to(outside)
    try:
        with pytest.raises(ValueError, match="project root"):
            load_preregistration_binding("../outside.json", project_root=tmp_path)
        with pytest.raises(ValueError, match="project root"):
            load_preregistration_binding(symlink, project_root=tmp_path)
        with pytest.raises(ValueError, match="missing"):
            load_preregistration_binding("missing.json", project_root=tmp_path)
    finally:
        outside.unlink(missing_ok=True)


def test_load_rejects_expected_hash_drift(tmp_path: Path) -> None:
    path = tmp_path / "artifact.json"
    _write(path, _payload())

    with pytest.raises(ValueError, match="hash mismatch"):
        load_preregistration_binding(
            path,
            project_root=tmp_path,
            expected_sha256="0" * 64,
        )
