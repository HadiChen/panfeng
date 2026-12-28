"""P2-1 参数管道第一批：结构阈值/ATR 窗口配置化 + 口径随行留痕。

设计：配置经 `AutomationConfig.structure_parameters` 加载（稀疏覆盖、逐键
fail-fast），signal_input 按标的交易板块解析出本行实际口径后**随行冻结**
（`row["structure_thresholds"]`）——冻结工件自描述，v2 重投影从行读回同一套
阈值，持久化快照与报告的阶段永不漂移；无留痕的旧行走注册表默认口径。
strategy registry 级参数绑定属 P2-1 生命周期批次另行设计。
"""

from pathlib import Path

import pandas as pd
import pytest
import yaml

from panfeng.automation.signal_input import (
    _extended_indicator_fields,
    _validate_structure_parameters,
    load_automation_config,
)
from panfeng.automation.v2_pipeline import build_v2_candidates_from_signal_input
from panfeng.config import load_watchlist
from panfeng.regime.structure_thresholds import STRUCTURE_THRESHOLDS

REPO_ROOT = Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------------- #
# 校验：加载期 fail-fast
# --------------------------------------------------------------------------- #


def test_validation_rejects_unknown_section_keys_threshold_keys_and_boards():
    with pytest.raises(ValueError, match="unsupported keys"):
        _validate_structure_parameters({"atr_windows": 14})
    with pytest.raises(ValueError, match="unsupported threshold keys"):
        _validate_structure_parameters(
            {"threshold_overrides": {"base_building_band": 0.02}}
        )
    with pytest.raises(ValueError, match="unsupported.*board keys"):
        _validate_structure_parameters(
            {"threshold_overrides_by_board": {"chinext": {}}}
        )
    with pytest.raises(ValueError, match="positive"):
        _validate_structure_parameters({"atr_window": 0})
    with pytest.raises(ValueError, match="finite"):
        _validate_structure_parameters(
            {"threshold_overrides": {"base_building_ma20_band_pct": float("nan")}}
        )


def test_validation_defaults_when_section_absent():
    params = _validate_structure_parameters({})
    assert params.atr_window == 14
    assert dict(params.threshold_overrides) == {}
    assert dict(params.threshold_overrides_by_board) == {}


# --------------------------------------------------------------------------- #
# 解析：注册表默认 ← 全局覆盖 ← 板块覆盖
# --------------------------------------------------------------------------- #


def test_resolution_merges_global_then_board_overrides():
    params = _validate_structure_parameters(
        {
            "threshold_overrides": {"base_building_ma20_band_pct": 0.02},
            "threshold_overrides_by_board": {
                "gem": {"base_building_ma20_band_pct": 0.025}
            },
        }
    )
    # 创业板（300 前缀）吃板块覆盖。
    assert params.thresholds_for("300499.SZ")["base_building_ma20_band_pct"] == 0.025
    # 主板吃全局覆盖。
    assert params.thresholds_for("600000.SH")["base_building_ma20_band_pct"] == 0.02
    # 其余键保持注册表默认；键集合与注册表完全一致（不引入漂移口径）。
    assert set(params.thresholds_for("600000.SH")) == set(STRUCTURE_THRESHOLDS)
    assert params.thresholds_for("600000.SH")["compression_convergence_max"] == 3.0


def test_shipped_config_runs_on_defaults_and_local_override_applies(tmp_path):
    watchlist = load_watchlist(root=REPO_ROOT)

    shipped = load_automation_config(
        REPO_ROOT / "configs" / "automation.yaml", watchlist=watchlist
    )
    assert shipped.structure_parameters.atr_window == 14
    assert dict(shipped.structure_parameters.threshold_overrides) == {}

    local = tmp_path / "automation.local.yaml"
    local.write_text(
        yaml.dump(
            {
                "structure_parameters": {
                    "atr_window": 20,
                    "threshold_overrides_by_board": {
                        "gem": {"base_building_ma20_band_pct": 0.025}
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    overridden = load_automation_config(
        REPO_ROOT / "configs" / "automation.yaml",
        watchlist=watchlist,
        local_path=local,
    )
    assert overridden.structure_parameters.atr_window == 20
    assert (
        overridden.structure_parameters.thresholds_for("300499.SZ")[
            "base_building_ma20_band_pct"
        ]
        == 0.025
    )
    assert (
        overridden.structure_parameters.thresholds_for("600000.SH")[
            "base_building_ma20_band_pct"
        ]
        == 0.015
    )


# --------------------------------------------------------------------------- #
# 口径随行留痕：重投影与快照不漂移
# --------------------------------------------------------------------------- #


def _row(**overrides):
    row = {
        "code": "000426.SZ",
        "trade_date": "2026-09-04",
        "close": 93.0,
        "low": 91.0,
        "ma5": 94.5,
        "ma20": 95.0,
        "ma60": 101.0,
        "ma5_slope_pct_5d": -0.05,
        "ma20_slope_pct_5d": 0.00,
        "ma60_slope_pct_5d": -0.18,
        "ma_convergence_score": 6.0,
        "distance_ma5_pct": -1.6,
        "low_20": 90.0,
        "invalidation_price": 90.0,
        "structure_trigger_price": 95.0,
        "sector_stage": "retreat",
        "market_regime": "retreat",
    }
    row.update(overrides)
    return row


def test_row_carried_thresholds_drive_reprojection():
    # close 距 MA20 -2.1%：默认 1.5% 带拒收，留痕 5% 带接受。
    stamped = dict(
        _row(),
        structure_thresholds={"base_building_ma20_band_pct": 0.05},
    )
    (candidate,) = build_v2_candidates_from_signal_input({"rows": [stamped]})
    assert candidate["structure_stage"] == "base_building"

    # 同一行无留痕：走注册表默认口径，不判 base。
    unstamped = _row()
    (candidate,) = build_v2_candidates_from_signal_input({"rows": [unstamped]})
    assert candidate["structure_stage"] != "base_building"


def test_atr_window_parameter_reaches_the_producer():
    rows = []
    price = 10.0
    for index in range(40):
        price = price + (0.2 if index % 3 else -0.15)
        rows.append(
            {
                "trade_date": pd.Timestamp("2026-08-01") + pd.Timedelta(days=index),
                "high": price + 0.2,
                "low": price - 0.1,
                "close": price,
                "volume": 1_000_000 + index,
            }
        )
    frame = pd.DataFrame(rows)

    def _fields(window):
        return _extended_indicator_fields(
            frame,
            code="600000.SH",
            data_date="2026-09-23",
            adjust="forward",
            source="hithink",
            atr_window=window,
        )

    fields_14 = _fields(14)
    fields_30 = _fields(30)
    assert fields_14["atr"] != fields_30["atr"]
    # 窗口随 provenance 留痕（口径审计不靠猜）。
    assert fields_14["extended_indicators"]["atr"]["window"] == 14
    assert fields_30["extended_indicators"]["atr"]["window"] == 30
