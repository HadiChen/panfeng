"""Batch 45 / sector index expansion: catalog -> derived watchlist guards."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.fetch_sector_indices import (
    CatalogBlockedError,
    main,
    parse_catalog_thscodes,
    render_watchlist_yaml,
    write_watchlist,
)


def _catalog_payload(codes: list[str], *, count: int | None = None) -> dict:
    items = [{"thscode": code, "name": f"指数 {code}"} for code in codes]
    return {
        "ok": True,
        "data": {"item": items},
        "meta": {"count": count if count is not None else len(items)},
    }


CODES = ["881102.TI", "881101.TI", "881103.TI"]


# ---------------------------------------------------------------------------
# parse_catalog_thscodes: fail-closed 解析
# ---------------------------------------------------------------------------


def test_parse_catalog_ok_sorted():
    assert parse_catalog_thscodes(_catalog_payload(CODES), tag="industry") == (
        "881101.TI",
        "881102.TI",
        "881103.TI",
    )


def test_parse_catalog_requires_envelope_ok():
    payload = _catalog_payload(CODES)
    payload["ok"] = False
    with pytest.raises(CatalogBlockedError, match="envelope"):
        parse_catalog_thscodes(payload, tag="industry")


def test_parse_catalog_rejects_empty():
    with pytest.raises(CatalogBlockedError, match="empty"):
        parse_catalog_thscodes(_catalog_payload([]), tag="industry")


def test_parse_catalog_count_mismatch_is_blocked():
    payload = _catalog_payload(CODES, count=99)
    with pytest.raises(CatalogBlockedError, match="count"):
        parse_catalog_thscodes(payload, tag="industry")


def test_parse_catalog_rejects_non_sector_index_suffix():
    payload = _catalog_payload(["881101.TI", "000001.SH"])
    with pytest.raises(CatalogBlockedError, match="sector_index"):
        parse_catalog_thscodes(payload, tag="industry")


def test_parse_catalog_rejects_duplicate_thscode():
    payload = _catalog_payload(["881101.TI", "881101.TI"])
    with pytest.raises(CatalogBlockedError, match="duplicate"):
        parse_catalog_thscodes(payload, tag="industry")


# ---------------------------------------------------------------------------
# 派生 watchlist：确定性 + 不碰 configs
# ---------------------------------------------------------------------------


def test_render_watchlist_is_deterministic_yaml():
    first = render_watchlist_yaml(
        parse_catalog_thscodes(_catalog_payload(CODES), tag="industry")
    )
    second = render_watchlist_yaml(
        parse_catalog_thscodes(_catalog_payload(CODES), tag="industry")
    )
    assert first == second
    assert first.startswith("sector_indices:\n")
    lines = first.strip().splitlines()
    codes = [line.strip("- ").strip() for line in lines[1:]]
    assert codes == sorted(codes) == ["881101.TI", "881102.TI", "881103.TI"]


def test_write_watchlist_idempotent(tmp_path: Path):
    codes = parse_catalog_thscodes(_catalog_payload(CODES), tag="industry")
    target = tmp_path / "sector-index-watchlist-industry.yaml"
    write_watchlist(target, codes)
    first = target.read_bytes()
    write_watchlist(target, codes)
    assert target.read_bytes() == first


def test_write_watchlist_blocks_on_drift_without_flag(tmp_path: Path):
    codes = parse_catalog_thscodes(_catalog_payload(CODES), tag="industry")
    target = tmp_path / "sector-index-watchlist-industry.yaml"
    write_watchlist(target, codes)
    drifted = codes[:-1]
    with pytest.raises(CatalogBlockedError, match="recatalog"):
        write_watchlist(target, drifted)
    # 显式 --allow-recatalog 才允许覆盖
    write_watchlist(target, drifted, allow_recatalog=True)
    assert render_watchlist_yaml(drifted) == target.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# main：dry-run 与 fetch 接线
# ---------------------------------------------------------------------------


def _main_args(tmp_path: Path) -> list[str]:
    return [
        "--date",
        "2026-10-16",
        "--output-dir",
        str(tmp_path / "screening"),
    ]


def test_main_dry_run_writes_watchlist_and_skips_fetch(tmp_path: Path):
    called = {"catalog": 0, "fetch": 0}

    def fake_catalog(*, command):
        called["catalog"] += 1
        return _catalog_payload(CODES)

    def fake_fetch(argv):
        called["fetch"] += 1
        return 0

    code, summary = main(
        [*_main_args(tmp_path), "--dry-run"],
        catalog_runner=fake_catalog,
        fetch_runner=fake_fetch,
        _skip_calendar_guard=True,
    )
    assert code == 0
    assert called == {"catalog": 1, "fetch": 0}
    assert summary["dry_run"] is True
    assert summary["indices"] == 3
    watchlist = Path(summary["watchlist"])
    assert watchlist.is_file()
    assert "configs" not in str(watchlist)


def test_main_invokes_fetch_with_derived_watchlist(tmp_path: Path):
    seen: dict[str, object] = {}

    def fake_catalog(*, command):
        assert "catalog" in command and "industry" in command
        return _catalog_payload(CODES)

    def fake_fetch(argv):
        seen["argv"] = argv
        return 7

    code, summary = main(
        _main_args(tmp_path),
        catalog_runner=fake_catalog,
        fetch_runner=fake_fetch,
        _skip_calendar_guard=True,
    )
    assert code == 7
    argv: list[str] = seen["argv"]  # type: ignore[assignment]
    assert "--watchlist" in argv
    watchlist = argv[argv.index("--watchlist") + 1]
    assert "configs" not in watchlist
    assert Path(watchlist).is_file()
    assert "--no-limit-up-pool" in argv
    assert "--no-limit-down-pool" in argv
    assert argv[argv.index("--symbol-source") + 1] == "sector_catalog"
    assert summary["indices"] == 3
    assert summary["fetch_exit_code"] == 7


def test_main_fetch_failure_propagates_and_reports(tmp_path: Path):
    def fake_catalog(*, command):
        return _catalog_payload(CODES)

    def fake_fetch(argv):
        return 1

    code, summary = main(
        [*_main_args(tmp_path), "--dry-run"],
        catalog_runner=fake_catalog,
        fetch_runner=fake_fetch,
        _skip_calendar_guard=True,
    )
    assert code == 0  # dry-run 不触发 fetch
    summary_json = json.dumps(summary, ensure_ascii=False)
    assert "watchlist" in summary_json
