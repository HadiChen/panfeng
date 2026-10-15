"""P2-6 / TODO 626, 666: independent, preregistration-referenceable strategy
assumption artifact.

Pins the artifact contract: exact field-set validation, identity + applicability
cross-check against the strategy registry, single-read hashing, and fail-closed
rejection on hash drift, path/symlink escape, and applicability drift.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from panfeng.strategies.assumptions import (
    assumptions_from_payload,
    load_strategy_assumptions,
    verify_assumption_reference,
)

ROOT = Path(__file__).resolve().parents[1]


def _payload() -> dict:
    return {
        "schema_version": 1,
        "purpose": "strategy_assumptions",
        "research_only": True,
        "offline": True,
        "strategy_id": "ma5_pullback_right_side",
        "strategy_version": "1.0.0",
        "hypothesis": "回踩 MA5 右侧企稳则短线延续概率偏高。",
        "applicable_market_regimes": ["trend", "range"],
        "applicable_sectors": [],
        "applicable_structures": [],
        "train_test_split": {
            "method": "walk_forward",
            "train_days": 120,
            "test_days": 20,
        },
        "execution": {
            "commission_rate": 0.0003,
            "minimum_commission": 5.0,
            "stamp_tax_rate": 0.001,
            "slippage_perc": 0.0,
            "limit_pct": 0.1,
            "round_lot_shares": 100,
            "t_plus_one": True,
            "fill_model": "next_bar_open",
            "zero_volume_rejection": True,
            "sealed_limit_rejection": True,
        },
    }


def _write(tmp_path: Path, payload: dict, name: str = "assumptions.json") -> Path:
    path = tmp_path / name
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def test_load_returns_assumptions_and_reference(tmp_path: Path):
    path = _write(tmp_path, _payload())

    loaded = load_strategy_assumptions(path, project_root=tmp_path)

    assert loaded.strategy_id == "ma5_pullback_right_side"
    assert loaded.strategy_version == "1.0.0"
    assert loaded.applicable_market_regimes == ("trend", "range")
    assert loaded.execution["round_lot_shares"] == 100
    assert loaded.train_test_split["method"] == "walk_forward"
    reference = loaded.reference()
    assert reference["path"] == "assumptions.json"
    assert reference["strategy_id"] == "ma5_pullback_right_side"
    assert set(reference) == {"path", "sha256", "strategy_id", "strategy_version"}


def test_shipped_ma5_assumptions_load_and_cross_check():
    loaded = load_strategy_assumptions(
        ROOT
        / "docs/v2/implementation-plan/scoped-promotion/ma5-strategy-assumptions.json",
        project_root=ROOT,
    )
    assert loaded.strategy_id == "ma5_pullback_right_side"
    # trend/range is a subset of the registry's (trend, range, weak).
    assert set(loaded.applicable_market_regimes) <= {"trend", "range", "weak"}


def test_load_rejects_hash_drift(tmp_path: Path):
    path = _write(tmp_path, _payload())
    with pytest.raises(ValueError, match="hash mismatch"):
        load_strategy_assumptions(path, project_root=tmp_path, expected_sha256="0" * 64)


def test_load_rejects_tampered_bytes_against_expected_hash(tmp_path: Path):
    path = _write(tmp_path, _payload())
    good = load_strategy_assumptions(path, project_root=tmp_path).sha256
    # Tamper the file after the digest is known, then re-verify against it.
    payload = _payload()
    payload["hypothesis"] = "tampered"
    path.write_text(json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="hash mismatch"):
        load_strategy_assumptions(path, project_root=tmp_path, expected_sha256=good)


def test_load_rejects_path_traversal_and_symlink_escape(tmp_path: Path):
    root = tmp_path / "root"
    (root / "nested").mkdir(parents=True)
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps(_payload()), encoding="utf-8")

    with pytest.raises(ValueError, match="escapes project root"):
        load_strategy_assumptions("../outside.json", project_root=root)
    with pytest.raises(ValueError, match="escapes project root"):
        load_strategy_assumptions(outside, project_root=root)
    link = root / "nested" / "link.json"
    link.symlink_to(outside)
    with pytest.raises(ValueError, match="escapes project root"):
        load_strategy_assumptions(link, project_root=root)


@pytest.mark.parametrize("mutate", ["extra", "missing"])
def test_binding_rejects_field_set_drift(tmp_path: Path, mutate: str):
    payload = _payload()
    if mutate == "extra":
        payload["surprise"] = 1
    else:
        payload.pop("execution")
    path = _write(tmp_path, payload)
    with pytest.raises(ValueError, match="contract"):
        load_strategy_assumptions(path, project_root=tmp_path)


def test_binding_rejects_unknown_strategy_identity(tmp_path: Path):
    payload = _payload()
    payload["strategy_id"] = "not_a_strategy"
    with pytest.raises(ValueError, match="unknown strategy identity"):
        assumptions_from_payload(payload, path="x.json", sha256="0" * 64)


def test_binding_rejects_applicability_drift(tmp_path: Path):
    payload = _payload()
    # "uptrend" is not one of the registry's regimes for this strategy.
    payload["applicable_market_regimes"] = ["uptrend"]
    path = _write(tmp_path, payload)
    with pytest.raises(ValueError, match="applicable_market_regimes"):
        load_strategy_assumptions(path, project_root=tmp_path)


def test_binding_rejects_non_research_only(tmp_path: Path):
    payload = _payload()
    payload["research_only"] = False
    with pytest.raises(ValueError, match="research_only"):
        assumptions_from_payload(payload, path="x.json", sha256="0" * 64)


def test_binding_rejects_execution_field_drift(tmp_path: Path):
    payload = _payload()
    payload["execution"] = {
        k: v for k, v in payload["execution"].items() if k != "t_plus_one"
    }
    with pytest.raises(ValueError, match="execution"):
        assumptions_from_payload(payload, path="x.json", sha256="0" * 64)


def test_consumer_reverifies_a_carried_reference(tmp_path: Path):
    # A downstream artifact stores reference() and re-verifies it against disk.
    path = _write(tmp_path, _payload())
    reference = load_strategy_assumptions(path, project_root=tmp_path).reference()

    reloaded = verify_assumption_reference(reference, project_root=tmp_path)
    assert reloaded.sha256 == reference["sha256"]
    assert reloaded.strategy_id == reference["strategy_id"]

    # Tamper the on-disk bytes: the carried reference no longer verifies.
    payload = _payload()
    payload["hypothesis"] = "tampered"
    path.write_text(json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="hash mismatch"):
        verify_assumption_reference(reference, project_root=tmp_path)


def test_consumer_rejects_reference_field_drift(tmp_path: Path):
    reference = {
        "path": "assumptions.json",
        "sha256": "0" * 64,
        "strategy_id": "ma5_pullback_right_side",
    }
    with pytest.raises(ValueError, match="contract"):
        verify_assumption_reference(reference, project_root=tmp_path)
