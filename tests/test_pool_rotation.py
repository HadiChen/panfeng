"""Batch 61.3 / 61.4: watchlist rotation diff and apply tool."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from panfeng.config import (
    load_watchlist,
    load_watchlist_change_log,
    load_watchlist_entries,
    load_watchlist_version,
)
from tools.pool_rotation import (
    RotationConfirmationError,
    apply_rotation,
    build_diff,
    main,
    render_diff_markdown,
)


def _picked(
    symbol: str,
    sector_code: str,
    *,
    in_current: bool = False,
    r60_excess: float = 0.12,
    avg_turnover_60d: float = 5e8,
) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "name": symbol,
        "sector": sector_code,
        "sector_name": sector_code,
        "in_current_watchlist": in_current,
        "r60_excess": r60_excess,
        "r20": 0.03,
        "avg_turnover_60d": avg_turnover_60d,
        "reason": "三层规则通过",
    }


def _screener_payload() -> dict[str, Any]:
    return {
        "as_of": "2026-12-28",
        "rules": {
            "min_turnover": 2e8,
            "min_bars": 120,
            "max_ext20": 0.25,
            "per_sector": 4,
        },
        "picked": [
            _picked("600887.SH", "881133.TI", in_current=True),
            _picked("600809.SH", "881273.TI", in_current=False),
            _picked("000538.SZ", "881141.TI", in_current=False),
        ],
        "kept_from_watchlist": ["600887.SH"],
        "dropped_from_watchlist": [
            {
                "symbol": "000729.SZ",
                "name": "000729.SZ",
                "reason": "R60 低于板块",
            }
        ],
        "rejected_watchlist_rows": [],
    }


def _setup_project(tmp_path: Path) -> tuple[Path, Path, Path]:
    watchlist = tmp_path / "watchlist.yaml"
    watchlist.write_text(
        yaml.safe_dump(
            {
                "indices": ["000001.SH"],
                "etfs": ["159652.SZ"],
                "sector_indices": ["881133.TI", "881273.TI", "881141.TI"],
                "consumer_staples": ["600887.SH", "000729.SZ"],
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    automation = tmp_path / "automation.yaml"
    automation.write_text(
        yaml.safe_dump(
            {
                "sector_by_symbol": {
                    "600887.SH": "881133.TI",
                    "000729.SZ": "881133.TI",
                },
                "industry_by_symbol": {
                    "600887.SH": "consumer",
                    "000729.SZ": "consumer",
                },
                "core_symbols_by_sector": {"881133.TI": [{"symbol": "600887.SH"}]},
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    screener = tmp_path / "pool-screener.json"
    screener.write_text(
        json.dumps(_screener_payload(), ensure_ascii=False), encoding="utf-8"
    )
    db = tmp_path / "panfeng.duckdb"
    con = duckdb.connect(str(db))
    con.execute(
        "CREATE TABLE position_lots (symbol VARCHAR, remaining_quantity BIGINT, status VARCHAR)"
    )
    con.close()
    return watchlist, automation, screener


def test_build_diff_classifies_entries(tmp_path: Path) -> None:
    watchlist, automation, _ = _setup_project(tmp_path)
    diff = build_diff(_screener_payload(), watchlist, automation)
    assert diff.as_of == "2026-12-28"
    assert [row["symbol"] for row in diff.entries_in] == ["000538.SZ", "600809.SH"]
    assert [row["symbol"] for row in diff.entries_out] == ["000729.SZ"]
    assert [row["symbol"] for row in diff.entries_kept] == ["600887.SH"]
    assert diff.entries_out[0]["reason"] == "R60 低于板块"
    assert diff.entries_in[0]["sector"] == "881141.TI"
    assert diff.new_industry_unlabelled == ["000538.SZ", "600809.SH"]


def test_render_diff_markdown_contains_decision_rows(tmp_path: Path) -> None:
    watchlist, automation, _ = _setup_project(tmp_path)
    diff = build_diff(_screener_payload(), watchlist, automation)
    text = render_diff_markdown(diff)
    assert "建议入池" in text and "600809.SH" in text
    assert "建议淘汰" in text and "R60 低于板块" in text
    assert "881133.TI" in text


def test_dry_run_does_not_touch_configs(tmp_path: Path) -> None:
    watchlist, automation, screener = _setup_project(tmp_path)
    before = (watchlist.read_text(), automation.read_text())
    rc = main(
        [
            "--screener",
            str(screener),
            "--watchlist",
            str(watchlist),
            "--automation",
            str(automation),
            "--out-diff",
            str(tmp_path / "diff.json"),
            "--out-md",
            str(tmp_path / "diff.md"),
            "--db",
            str(tmp_path / "panfeng.duckdb"),
        ]
    )
    assert rc == 0
    assert (watchlist.read_text(), automation.read_text()) == before
    assert (tmp_path / "diff.json").is_file()
    assert json.loads((tmp_path / "diff.json").read_text())["screener"] == str(screener)
    assert (tmp_path / "diff.md").is_file()


def test_apply_requires_explicit_confirm(tmp_path: Path) -> None:
    watchlist, automation, screener = _setup_project(tmp_path)
    before = watchlist.read_text()
    with pytest.raises(RotationConfirmationError):
        main(
            [
                "--screener",
                str(screener),
                "--watchlist",
                str(watchlist),
                "--automation",
                str(automation),
                "--apply",
            ]
        )
    assert watchlist.read_text() == before


def test_apply_writes_backup_metadata_and_sector_mapping(tmp_path: Path) -> None:
    watchlist, automation, screener = _setup_project(tmp_path)
    rc = main(
        [
            "--screener",
            str(screener),
            "--watchlist",
            str(watchlist),
            "--automation",
            str(automation),
            "--apply",
            "--confirm",
            "--backup-dir",
            str(tmp_path / "backups"),
            "--rule-snapshot",
            "data/reports/factors/2026-12-28/pool-screener.json",
            "--db",
            str(tmp_path / "panfeng.duckdb"),
        ]
    )
    assert rc == 0
    # 备份保留原文件
    backups = list((tmp_path / "backups").glob("*/watchlist.yaml"))
    assert len(backups) == 1
    assert "000729.SZ" in backups[0].read_text()
    # 新池按板块分组 + 元数据
    groups = load_watchlist(watchlist)
    assert "consumer_staples" not in groups
    assert groups["881133.TI"] == ["600887.SH"]
    assert groups["881273.TI"] == ["600809.SH"]
    assert groups["881141.TI"] == ["000538.SZ"]
    entries = load_watchlist_entries(watchlist)
    assert entries["600809.SH"].added_on == "2026-12-28"
    assert entries["600809.SH"].sector == "881273.TI"
    assert (
        entries["600809.SH"].rule_snapshot
        == "data/reports/factors/2026-12-28/pool-screener.json"
    )
    # 保留段与三段映射同步：sector_by_symbol 权威生成，另两段不猜默认
    mapping = yaml.safe_load(automation.read_text())
    assert mapping["sector_by_symbol"] == {
        "600887.SH": "881133.TI",
        "600809.SH": "881273.TI",
        "000538.SZ": "881141.TI",
    }
    # 淘汰票的行业标注随换血清理（否则配置加载器会因悬空标注 fail-closed），
    # 保留/新入票的标注不猜默认，core_symbols_by_sector 原样保留。
    assert mapping["industry_by_symbol"] == {"600887.SH": "consumer"}
    assert mapping["core_symbols_by_sector"] == {"881133.TI": [{"symbol": "600887.SH"}]}
    assert load_watchlist_version(watchlist) == 1
    log = load_watchlist_change_log(watchlist)
    assert len(log) == 1
    assert log[0]["version"] == 1
    assert log[0]["as_of"] == "2026-12-28"
    assert log[0]["entries_in"] == ["000538.SZ", "600809.SH"]
    assert log[0]["entries_out"] == ["000729.SZ"]


def test_second_apply_increments_version(tmp_path: Path) -> None:
    watchlist, automation, screener = _setup_project(tmp_path)
    args = [
        "--screener",
        str(screener),
        "--watchlist",
        str(watchlist),
        "--automation",
        str(automation),
        "--apply",
        "--confirm",
        "--backup-dir",
        str(tmp_path / "backups"),
        "--db",
        str(tmp_path / "panfeng.duckdb"),
    ]
    assert main(args) == 0
    assert main(args) == 0
    assert load_watchlist_version(watchlist) == 2
    assert len(load_watchlist_change_log(watchlist)) == 2


def test_held_symbol_is_locked_and_apply_keeps_it(tmp_path: Path) -> None:
    watchlist, automation, _ = _setup_project(tmp_path)
    diff = build_diff(
        _screener_payload(),
        watchlist,
        automation,
        held_symbols=frozenset({"000729.SZ"}),
    )
    assert diff.entries_out == []
    assert [row["symbol"] for row in diff.entries_held_locked] == ["000729.SZ"]
    assert diff.entries_held_locked[0]["sector"] == "881133.TI"
    text = render_diff_markdown(diff)
    assert "持仓锁定保留" in text
    drop_section = text.split("## 建议淘汰")[1].split("## 持仓锁定保留")[0]
    assert "000729.SZ" not in drop_section
    apply_rotation(diff, watchlist, automation, backup_dir=tmp_path / "backups")
    assert "000729.SZ" in load_watchlist(watchlist)["881133.TI"]
    assert yaml.safe_load(automation.read_text())["sector_by_symbol"]["000729.SZ"] == (
        "881133.TI"
    )
    assert load_watchlist_change_log(watchlist)[0]["entries_held_locked"] == [
        "000729.SZ"
    ]


def test_held_locked_does_not_displace_sector_quota(tmp_path: Path) -> None:
    watchlist, automation, _ = _setup_project(tmp_path)
    payload = _screener_payload()
    payload["picked"] = [
        _picked("600887.SH", "881133.TI", in_current=True),
        _picked("600809.SH", "881273.TI"),
        _picked("000538.SZ", "881141.TI"),
        _picked("600000.SH", "881133.TI", r60_excess=0.20),
        _picked("601288.SH", "881133.TI", r60_excess=0.18),
        _picked("601328.SH", "881133.TI", r60_excess=0.15),
    ]
    diff = build_diff(
        payload, watchlist, automation, held_symbols=frozenset({"000729.SZ"})
    )
    assert "000729.SZ" not in {row["symbol"] for row in diff.entries_kept}
    apply_rotation(diff, watchlist, automation, backup_dir=tmp_path / "backups")
    assert len(load_watchlist(watchlist)["881133.TI"]) == 5


def test_cli_reads_held_from_db_and_fails_closed_without_source(tmp_path: Path) -> None:
    watchlist, automation, screener = _setup_project(tmp_path)
    db = tmp_path / "panfeng.duckdb"
    con = duckdb.connect(str(db))
    con.execute(
        "INSERT INTO position_lots VALUES "
        "('000729.SZ', 100, 'open'), ('600887.SH', 0, 'closed')"
    )
    con.close()
    base_args = [
        "--screener",
        str(screener),
        "--watchlist",
        str(watchlist),
        "--automation",
        str(automation),
        "--out-diff",
        str(tmp_path / "diff.json"),
    ]
    assert main([*base_args, "--db", str(db)]) == 0
    diff_json = json.loads((tmp_path / "diff.json").read_text())
    assert diff_json["entries_out"] == []
    assert [row["symbol"] for row in diff_json["entries_held_locked"]] == ["000729.SZ"]
    with pytest.raises(RuntimeError, match="--held"):
        main([*base_args, "--db", str(tmp_path / "missing.duckdb")])


@pytest.mark.parametrize("missing", ["as_of", "picked", "dropped_from_watchlist"])
def test_fail_closed_on_incomplete_screener(tmp_path: Path, missing: str) -> None:
    payload = _screener_payload()
    del payload[missing]
    watchlist, automation, _ = _setup_project(tmp_path)
    with pytest.raises(ValueError):
        build_diff(payload, watchlist, automation)


def test_same_day_second_apply_preserves_first_backup(tmp_path: Path) -> None:
    watchlist, automation, screener = _setup_project(tmp_path)
    original = watchlist.read_text(encoding="utf-8")
    args = [
        "--screener",
        str(screener),
        "--watchlist",
        str(watchlist),
        "--automation",
        str(automation),
        "--apply",
        "--confirm",
        "--backup-dir",
        str(tmp_path / "backups"),
        "--db",
        str(tmp_path / "panfeng.duckdb"),
    ]
    assert main(args) == 0
    first_backup = tmp_path / "backups" / "pool-rotation-2026-12-28" / "watchlist.yaml"
    assert first_backup.read_text(encoding="utf-8") == original

    assert main(args) == 0
    assert first_backup.read_text(encoding="utf-8") == original
    second_backup = (
        tmp_path / "backups" / "pool-rotation-2026-12-28-v2" / "watchlist.yaml"
    )
    assert second_backup.is_file()
    assert load_watchlist_version(second_backup) == 1


def test_held_locked_reason_is_explicit_in_watchlist(tmp_path: Path) -> None:
    watchlist, automation, _ = _setup_project(tmp_path)
    diff = build_diff(
        _screener_payload(),
        watchlist,
        automation,
        held_symbols=frozenset({"000729.SZ"}),
    )
    apply_rotation(diff, watchlist, automation, backup_dir=tmp_path / "backups")
    entry = load_watchlist_entries(watchlist)["000729.SZ"]
    assert entry.reason is not None
    assert entry.reason.startswith("持仓锁定保留")
    assert "R60 低于板块" in entry.reason


def test_apply_prunes_quoted_industry_label_keys(tmp_path: Path) -> None:
    watchlist, automation, _ = _setup_project(tmp_path)
    automation.write_text(
        "sector_by_symbol:\n"
        "  600887.SH: 881133.TI\n"
        "  000729.SZ: 881133.TI\n"
        "industry_by_symbol:\n"
        '  "600887.SH": consumer\n'
        '  "000729.SZ": consumer\n',
        encoding="utf-8",
    )
    diff = build_diff(_screener_payload(), watchlist, automation)
    apply_rotation(diff, watchlist, automation, backup_dir=tmp_path / "backups")
    updated = yaml.safe_load(automation.read_text(encoding="utf-8"))
    assert updated["industry_by_symbol"] == {"600887.SH": "consumer"}


def test_replay_2026_12_14_pool_expansion(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    screener_path = (
        root / "data" / "reports" / "factors" / "2026-12-14" / "pool-screener.json"
    )
    wl_backup = root / "data" / "backups" / "watchlist.yaml.bak-20261214-pool-expansion"
    auto_backup = (
        root / "data" / "backups" / "automation.yaml.bak-20261214-pool-expansion"
    )
    if not (screener_path.is_file() and wl_backup.is_file() and auto_backup.is_file()):
        pytest.skip("2026-12-14 frozen screener or backup configs not present")

    watchlist = tmp_path / "watchlist.yaml"
    automation = tmp_path / "automation.yaml"
    watchlist.write_text(wl_backup.read_text(encoding="utf-8"), encoding="utf-8")
    automation.write_text(auto_backup.read_text(encoding="utf-8"), encoding="utf-8")
    screener = json.loads(screener_path.read_text(encoding="utf-8"))

    diff = build_diff(screener, watchlist, automation, held_symbols=frozenset())
    assert len(diff.entries_in) == 25
    assert len(diff.entries_kept) == 7
    assert [row["symbol"] for row in diff.entries_out] == ["601166.SH"]

    apply_rotation(
        diff,
        watchlist,
        automation,
        backup_dir=tmp_path / "backups",
        rule_snapshot=str(screener_path.relative_to(root)),
    )
    groups = load_watchlist(watchlist)
    sector_groups = {
        k: v
        for k, v in groups.items()
        if k not in {"indices", "etfs", "sector_indices"}
    }
    assert len(sector_groups) == 8
    assert all(len(symbols) == 4 for symbols in sector_groups.values())
    replayed_symbols = sorted(s for symbols in sector_groups.values() for s in symbols)
    expected_symbols = sorted(row["symbol"] for row in screener["picked"])
    assert len(replayed_symbols) == 32
    assert replayed_symbols == expected_symbols

    updated_auto = yaml.safe_load(automation.read_text(encoding="utf-8"))
    assert sorted(updated_auto["sector_by_symbol"]) == expected_symbols
    assert "601166.SH" not in updated_auto.get("industry_by_symbol", {})
