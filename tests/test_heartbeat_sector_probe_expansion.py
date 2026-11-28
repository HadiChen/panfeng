"""板块 core probe 必须覆盖每一个被评估的板块，而不只是"有候选的板块"。

背景（2026-11-28）：``sector_sync`` 是 **每一行** 都要评估的条件，而
``_expand_sector_probe_codes`` 此前只给进了 pre-scan 候选的标的扩展自己板块的
core probe。pre-scan 候选被 ``scan_records`` 硬性截到 5 个，于是 8 个板块里永远
有 3 个抓不到 probe，它们的 ``sector_sync`` 只能永远 ``unknown``。

后果不是"少了个佐证"：``sector_sync`` 在 ``BREAKOUT_FOLLOW`` 里是 required，
``unknown`` 让该形态不可能通过，而报告上看不出这是取证链缺口还是判据不满足。
2026-11-26 的实盘样本就是证据：兴业银行 sector=right_side_confirmed，却因为
所在板块 881155 没抓到 probe 而得到 ``unknown``。
"""

from pathlib import Path

import yaml

from panfeng.automation.heartbeat import _expand_sector_probe_codes


def _write_configs(tmp_path: Path) -> tuple[Path, Path]:
    watchlist = {
        "sector_indices": ["881133.TI", "881155.TI"],
        "consumer_staples": ["600887.SH"],
        "financials": ["601166.SH"],
    }
    watchlist_path = tmp_path / "watchlist.yaml"
    watchlist_path.write_text(
        yaml.safe_dump(watchlist, allow_unicode=True), encoding="utf-8"
    )

    automation = {
        "history_lookback_calendar_days": 400,
        "max_probe_candidates": 5,
        "output_directory": "data/reports/automation",
        "sector_by_symbol": {
            "600887.SH": "881133.TI",
            "601166.SH": "881155.TI",
        },
        "core_symbols_by_sector": {
            "881133.TI": [
                {"symbol": "600887.SH", "asset_type": "stock"},
                {"symbol": "605499.SH", "asset_type": "stock"},
            ],
            "881155.TI": [
                {"symbol": "601166.SH", "asset_type": "stock"},
                {"symbol": "600036.SH", "asset_type": "stock"},
            ],
        },
    }
    automation_path = tmp_path / "automation.yaml"
    automation_path.write_text(
        yaml.safe_dump(automation, allow_unicode=True), encoding="utf-8"
    )
    return watchlist_path, automation_path


def test_expansion_covers_sectors_without_candidates(tmp_path: Path):
    watchlist_path, automation_path = _write_configs(tmp_path)
    signal_input = {
        "rows": [
            {"code": "600887.SH", "sector_code": "881133.TI"},
            {"code": "601166.SH", "sector_code": "881155.TI"},
        ]
    }

    # 只有 600887 进了候选；881155 一行候选都没有，但它的 sector_sync 仍要评估。
    codes = _expand_sector_probe_codes(
        ["600887.SH"],
        signal_input=signal_input,
        watchlist_path=watchlist_path,
        automation_config_path=automation_path,
        root=tmp_path,
    )

    assert codes == ["600887.SH", "605499.SH", "601166.SH", "600036.SH"]


def test_expansion_is_deduplicated_and_order_stable(tmp_path: Path):
    watchlist_path, automation_path = _write_configs(tmp_path)
    signal_input = {
        "rows": [
            {"code": "600887.SH", "sector_code": "881133.TI"},
            {"code": "600887.SH", "sector_code": "881133.TI"},
        ]
    }

    codes = _expand_sector_probe_codes(
        ["600887.SH"],
        signal_input=signal_input,
        watchlist_path=watchlist_path,
        automation_config_path=automation_path,
        root=tmp_path,
    )

    assert codes == ["600887.SH", "605499.SH"]
    assert len(codes) == len(set(codes))


def test_expansion_returns_input_unchanged_without_rows(tmp_path: Path):
    watchlist_path, automation_path = _write_configs(tmp_path)

    codes = _expand_sector_probe_codes(
        ["600887.SH"],
        signal_input={},
        watchlist_path=watchlist_path,
        automation_config_path=automation_path,
        root=tmp_path,
    )

    assert codes == ["600887.SH"]


def test_expansion_ignores_rows_without_a_sector(tmp_path: Path):
    watchlist_path, automation_path = _write_configs(tmp_path)
    signal_input = {"rows": [{"code": "600887.SH"}, {"code": "601166.SH"}]}

    codes = _expand_sector_probe_codes(
        ["600887.SH"],
        signal_input=signal_input,
        watchlist_path=watchlist_path,
        automation_config_path=automation_path,
        root=tmp_path,
    )

    # 没有 sector_code 的行不参与扩展，也不会把 None 当成板块塞进 probe 名单。
    assert codes == ["600887.SH"]


def test_expansion_degrades_to_input_when_config_is_unreadable(tmp_path: Path):
    watchlist_path, automation_path = _write_configs(tmp_path)
    automation_path.write_text(
        "history_lookback_calendar_days: 400\n", encoding="utf-8"
    )

    codes = _expand_sector_probe_codes(
        ["600887.SH"],
        signal_input={"rows": [{"code": "600887.SH", "sector_code": "881133.TI"}]},
        watchlist_path=watchlist_path,
        automation_config_path=automation_path,
        root=tmp_path,
    )

    # 配置坏了不能连原本的候选 probe 也一起丢掉：取证可以少，决策不能断。
    assert codes == ["600887.SH"]
