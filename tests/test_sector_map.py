"""Batch 36 / L2 sector map guards (v2.1 Step 2, design doc §四)."""

import json
from datetime import date

import pytest

from panfeng.screening.sector_map import (
    SectorIndex,
    SectorMap,
    SectorMapBlockedError,
    build_sector_map,
    load_sector_map_artifact,
    sector_map_to_dict,
)

AS_OF = date(2026, 10, 16)


def test_sector_map_reverse_lookup():
    catalog_pages = {
        "industry": {
            "items": [
                {"index_code": "IF.IND", "index_name": "有色"},
                {"index_code": "TF.IND", "index_name": "电子"},
            ]
        }
    }

    def catalog_runner(*, tag):
        return catalog_pages[tag]

    def constituents_runner(*, thscode):
        members = {"IF.IND": ["a.SZ", "b.SZ"], "TF.IND": ["b.SZ"]}
        return {"items": members[thscode]}

    sector_map = build_sector_map(catalog_runner, constituents_runner, as_of=AS_OF)
    assert sector_map.sectors_for("b.SZ") == ("IF.IND", "TF.IND")
    assert sector_map.sectors_for("a.SZ") == ("IF.IND",)
    assert sector_map.sectors_for("c.SZ") == ()


def test_sector_map_blocked_on_bad_catalog():
    with pytest.raises(SectorMapBlockedError, match="items"):
        build_sector_map(lambda *, tag: {"nope": 1}, lambda *, thscode: {}, as_of=AS_OF)


def test_sector_map_blocked_on_zero_indices():
    with pytest.raises(SectorMapBlockedError, match="zero indices"):
        build_sector_map(
            lambda *, tag: {"items": []}, lambda *, thscode: {"items": []}, as_of=AS_OF
        )


def test_sector_map_artifact_flags():
    sector_map = SectorMap(
        as_of=AS_OF,
        indices=(
            SectorIndex(
                index_code="IF.IND",
                index_name="有色",
                tag="industry",
                constituents=("a.SZ",),
            ),
        ),
        digest="sha256:x",
    )
    payload = sector_map_to_dict(sector_map, run_id="run-1")
    assert payload["research_only"] is True
    assert payload["offline"] is True
    assert payload["indices"][0]["constituents"] == ["a.SZ"]


def test_sector_map_artifact_load_roundtrip(tmp_path):
    sector_map = SectorMap(
        as_of=AS_OF,
        indices=(
            SectorIndex(
                index_code="IF.IND",
                index_name="有色",
                tag="industry",
                constituents=("a.SZ", "b.SZ"),
            ),
        ),
        digest="sha256:x",
    )
    payload = sector_map_to_dict(sector_map, run_id="run-1")
    path = tmp_path / "sector-map.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    loaded = load_sector_map_artifact(path)
    assert loaded.as_of == AS_OF
    assert loaded.indices[0].index_code == "IF.IND"
    assert loaded.indices[0].constituents == ("a.SZ", "b.SZ")


def test_sector_map_artifact_rejects_tamper(tmp_path):
    sector_map = SectorMap(
        as_of=AS_OF,
        indices=(
            SectorIndex(
                index_code="IF.IND",
                index_name="有色",
                tag="industry",
                constituents=("a.SZ",),
            ),
        ),
        digest="sha256:x",
    )
    payload = sector_map_to_dict(sector_map, run_id="run-1")
    path = tmp_path / "sector-map.json"
    path.write_text(json.dumps(dict(payload, research_only=False)), encoding="utf-8")
    with pytest.raises(SectorMapBlockedError, match="research-only"):
        load_sector_map_artifact(path)
    path.write_text(json.dumps(dict(payload, indices=[])), encoding="utf-8")
    with pytest.raises(SectorMapBlockedError, match="non-empty"):
        load_sector_map_artifact(path)
