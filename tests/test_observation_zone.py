"""批次 43（TODO:426 / TODO:448）：观察区物化与状态变化对比清单的红灯测试。"""

from __future__ import annotations

from panfeng.automation.v2_decision import build_position_state_changes
from panfeng.risk.observation_zone import materialise_observation_zones


def _row(**overrides):
    row = {
        "code": "000603.SZ",
        "close": 27.66,
        "low": 27.06,
        "ma5": 28.28,
        "ma20": 31.4995,
        "trade_date": "2026-10-16",
    }
    row.update(overrides)
    return row


def test_touch_materialises_explicit_zone_entries_with_no_auto_buy():
    zones = materialise_observation_zones([_row()], trade_date="2026-10-16")
    # low=27.06 低于 ma5 与 ma20：两根均线都被触及，各出一条显式条目。
    assert [z["zone_basis"] for z in zones] == ["ma5", "ma20"]
    assert all(z["no_auto_buy"] is True for z in zones)
    ma5 = zones[0]
    assert ma5["symbol"] == "000603.SZ"
    assert ma5["ma_value"] == 28.28
    assert ma5["day_low"] == 27.06
    assert ma5["close_above_ma"] is False
    assert ma5["trade_date"] == "2026-10-16"


def test_untouched_ma_produces_no_entry():
    zones = materialise_observation_zones(
        [_row(low=32.0, close=32.5)], trade_date="2026-10-16"
    )
    # low=32.0 高于 ma5 与 ma20：未触及，不出条目。
    assert zones == ()


def test_missing_or_invalid_fields_fail_closed():
    zones = materialise_observation_zones(
        [
            _row(ma5=None, ma20=None),
            _row(low=None),
            _row(code=""),
            _row(ma5="nan-ish", ma20=None),
            _row(low=float("nan")),
        ],
        trade_date="2026-10-16",
    )
    # 缺均线/缺 low/空代码/非数值一律跳过，不编造。
    assert zones == ()


def test_infinite_close_only_nulls_the_close_field():
    zones = materialise_observation_zones(
        [_row(close=float("inf"))], trade_date="2026-10-16"
    )
    # close 非有限只让 close 字段置空，触及判据（low ≤ ma）不受影响。
    assert len(zones) == 2
    assert all(z["close"] is None and z["close_above_ma"] is None for z in zones)


def test_platform_zone_is_never_emitted():
    zones = materialise_observation_zones([_row()], trade_date="2026-10-16")
    assert all(z["zone_basis"] in {"ma5", "ma20"} for z in zones)


def test_non_list_rows_fail_closed():
    assert materialise_observation_zones(None, trade_date="2026-10-16") == ()
    assert materialise_observation_zones("rows", trade_date="2026-10-16") == ()


def test_position_state_changes_lists_changed_entered_exited():
    previous = {"600000.SH": "hold", "000001.SZ": "temporary_exit_watch"}
    recorded = [
        {"symbol": "600000.SH", "state": "reduce", "previous_state": "hold"},
        {"symbol": "300750.SZ", "state": "hold"},
        {"symbol": "000001.SZ", "state": "temporary_exit_watch"},
    ]
    changes = build_position_state_changes(previous, recorded)
    assert changes["changed"] == [
        {"symbol": "600000.SH", "previous_state": "hold", "current_state": "reduce"}
    ]
    assert changes["entered"] == [{"symbol": "300750.SZ", "current_state": "hold"}]
    assert changes["exited"] == []
    assert changes["unchanged_count"] == 1


def test_position_state_changes_detects_exited_symbols():
    changes = build_position_state_changes(
        {"600000.SH": "hold"}, [{"symbol": "000001.SZ", "state": "hold"}]
    )
    assert changes["exited"] == [{"symbol": "600000.SH", "previous_state": "hold"}]


def test_position_state_changes_empty_inputs():
    assert build_position_state_changes(None, []) == {
        "changed": [],
        "entered": [],
        "exited": [],
        "unchanged_count": 0,
    }
