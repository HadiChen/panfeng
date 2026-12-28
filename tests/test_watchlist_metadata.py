"""Batch 61.1: watchlist entry metadata with backward compatibility."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from panfeng.config import (
    load_watchlist,
    load_watchlist_change_log,
    load_watchlist_entries,
    load_watchlist_version,
)
from tools.pool_screener import _load_watchlist_stocks


def _write_watchlist(tmp_path: Path, data: dict[str, Any]) -> Path:
    path = tmp_path / "watchlist.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def test_legacy_bare_list_is_preserved(tmp_path: Path) -> None:
    path = _write_watchlist(
        tmp_path,
        {
            "indices": ["000001.SH"],
            "consumer_staples": ["600887.SH", "000729.SZ"],
        },
    )
    assert load_watchlist(path) == {
        "indices": ["000001.SH"],
        "consumer_staples": ["600887.SH", "000729.SZ"],
    }
    entries = load_watchlist_entries(path)
    assert set(entries) == {"000001.SH", "600887.SH", "000729.SZ"}
    entry = entries["600887.SH"]
    assert entry.group == "consumer_staples"
    assert entry.added_on is None
    assert entry.reason is None
    assert entry.rule_snapshot is None
    assert entry.sector is None


def test_reserved_version_and_change_log_are_ignored_by_symbol_views(
    tmp_path: Path,
) -> None:
    path = _write_watchlist(
        tmp_path,
        {
            "version": 3,
            "change_log": [{"version": 3, "as_of": "2026-12-28"}],
            "consumer_staples": ["600887.SH"],
        },
    )
    assert load_watchlist(path) == {"consumer_staples": ["600887.SH"]}
    assert set(load_watchlist_entries(path)) == {"600887.SH"}
    assert load_watchlist_version(path) == 3
    assert load_watchlist_change_log(path) == [{"version": 3, "as_of": "2026-12-28"}]


def test_invalid_version_fails_closed(tmp_path: Path) -> None:
    path = _write_watchlist(tmp_path, {"version": "three", "consumer_staples": []})
    with pytest.raises(ValueError):
        load_watchlist_version(path)


def test_mapping_entry_carries_metadata(tmp_path: Path) -> None:
    path = _write_watchlist(
        tmp_path,
        {
            "consumer_staples": [
                {
                    "symbol": "600887.SH",
                    "added_on": "2026-12-14",
                    "reason": "规则入选：板块内 R60 超额前 4",
                    "rule_snapshot": "data/reports/factors/2026-12-14/pool-screener.json",
                    "sector": "881133.TI",
                },
                "000729.SZ",
            ],
        },
    )
    assert load_watchlist(path) == {"consumer_staples": ["600887.SH", "000729.SZ"]}
    entries = load_watchlist_entries(path)
    entry = entries["600887.SH"]
    assert entry.added_on == "2026-12-14"
    assert entry.reason == "规则入选：板块内 R60 超额前 4"
    assert entry.rule_snapshot == "data/reports/factors/2026-12-14/pool-screener.json"
    assert entry.sector == "881133.TI"
    assert entries["000729.SZ"].added_on is None


@pytest.mark.parametrize(
    "entry",
    [
        {"added_on": "2026-12-14"},
        {"symbol": "600887.SH", "unknown_key": "x"},
        {"symbol": "600887.SH", "added_on": "2026/12/14"},
        {"symbol": "600887.SH", "sector": "881133.SH"},
        {"symbol": "600887.SH", "reason": 123},
        {"symbol": 600887},
    ],
)
def test_invalid_metadata_fails_closed(tmp_path: Path, entry: dict[str, Any]) -> None:
    path = _write_watchlist(tmp_path, {"consumer_staples": [entry]})
    with pytest.raises(ValueError):
        load_watchlist(path)


def test_pool_screener_reads_mapping_entries(tmp_path: Path) -> None:
    path = _write_watchlist(
        tmp_path,
        {
            "indices": ["000001.SH"],
            "etfs": ["159652.SZ"],
            "sector_indices": ["881133.TI"],
            "consumer_staples": [
                {"symbol": "600887.SH", "added_on": "2026-12-14"},
                "000729.SZ",
            ],
        },
    )
    assert _load_watchlist_stocks(path) == {"600887.SH", "000729.SZ"}
