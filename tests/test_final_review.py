"""Batch 42 final_review tool regression tests (review pass 2026-10-19).

Covers the dual-root evidence lookup: early-batch evidence lives under
``end-to-end/evidence/`` while later batches live under ``evidence/`` —
``final_verdict`` must see both, not just the latter.
"""

from __future__ import annotations

from pathlib import Path

from tools.final_review import (
    CHAIN_SEGMENTS,
    _evidence_path,
    chain_evidence_inventory,
)


def test_evidence_path_falls_back_to_chain_root(monkeypatch, tmp_path: Path):
    import tools.final_review as module

    monkeypatch.setattr(module, "EVIDENCE_ROOT", tmp_path / "evidence")
    monkeypatch.setattr(module, "CHAIN_EVIDENCE_ROOT", tmp_path / "chain-evidence")
    (tmp_path / "chain-evidence").mkdir()
    target = tmp_path / "chain-evidence" / "batch-1-acceptance.md"
    target.write_text("x", encoding="utf-8")
    assert _evidence_path("batch-1-acceptance.md") == target


def test_evidence_path_prefers_primary_root(monkeypatch, tmp_path: Path):
    import tools.final_review as module

    monkeypatch.setattr(module, "EVIDENCE_ROOT", tmp_path / "evidence")
    monkeypatch.setattr(module, "CHAIN_EVIDENCE_ROOT", tmp_path / "chain-evidence")
    (tmp_path / "evidence").mkdir()
    target = tmp_path / "evidence" / "batch-41-ml-2026-10-18"
    target.mkdir()
    assert _evidence_path("batch-41-ml-2026-10-18") == target


def test_chain_evidence_inventory_sees_every_segment():
    """16 段证据必须全部可见（双根），不允许单根查找造成的假阴性。"""

    inventory = chain_evidence_inventory()
    assert set(inventory) == {name for name, *_ in CHAIN_SEGMENTS}
    missing = sorted(
        name for name, entry in inventory.items() if not entry["evidence_present"]
    )
    assert missing == [], f"segments whose evidence is not found: {missing}"
