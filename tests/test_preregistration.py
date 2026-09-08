from __future__ import annotations

from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path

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


def test_load_returns_canonical_binding_from_original_bytes(tmp_path: Path) -> None:
    path = tmp_path / "docs" / "preregistration.json"
    raw = _write(path, _payload())

    binding = load_preregistration_binding(path, project_root=tmp_path)

    assert binding.reference() == {
        "path": "docs/preregistration.json",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "strategy_id": "ma5_pullback_right_side",
        "strategy_version": "1.0.0",
        "registration_date": "2026-09-08",
        "freeze_date": "2026-09-08",
        "forward_start_after": "2026-09-08",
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
        ).reference()
        == binding.reference()
    )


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
