"""P3-3: auxiliary indicator evidence surfaces in the decision bundle.

The P2-2/P2-3/P2-4 indicators (ATR, VCP, anchored VWAP, chip dense zone,
bollinger band facts, volume-price state) are computed and persisted but were
invisible to the product.  They now ride on each candidate as
``auxiliary_evidence`` -- display-only, never risk inputs, so surfacing them
cannot change a hard action (pinned here by comparing final actions with and
without the fields).
"""

from __future__ import annotations

import json

from test_v2_production_chain import (
    _RUN_ID,
    _run_chain,
    _with_action_row,
)

_AUX_FIELDS = {
    "atr": 0.15,
    "atr_pct": 1.5,
    "vcp_clues_met": 4,
    "vcp_ma_convergence": True,
    "vcp_bollinger_squeeze": True,
    "vcp_range_contraction": True,
    "vcp_volume_contraction": False,
    "vcp_breakout_moderate_volume": True,
    "anchored_vwap": 9.8,
    "anchored_vwap_kind": "breakout",
    "anchored_vwap_date": "2026-08-30",
    "anchored_vwap_distance_pct": 2.0,
    "chip_status": "ok",
    "chip_dense_zone_low": 9.5,
    "chip_dense_zone_high": 10.2,
    "chip_dense_zone_share": 0.3,
    "chip_price_vs_dense_zone": "inside",
    "bollinger_bandwidth_state": "neutral",
    "bollinger_ride_upper_days": 0,
    "bollinger_outside_band": False,
    "volume_price_state": "pullback_volume_ok",
}


def _report_payload(tmp_path):
    path = tmp_path / "data" / "reports" / "v2" / _RUN_ID / "report.json"
    return json.loads(path.read_text(encoding="utf-8"))["payload"]


def test_auxiliary_evidence_surfaces_on_candidates(tmp_path):
    row = {**_with_action_row(), **_AUX_FIELDS}
    result, _ = _run_chain(tmp_path, signal_input_rows=[row])
    assert result["decision_status"] == "ready"

    payload = _report_payload(tmp_path)
    candidates = [
        item
        for item in payload["strategy_candidates"]
        if (item.get("symbol") or "").startswith("000426")
    ]
    assert candidates, "the with-action candidate must reach the bundle"
    auxiliary = candidates[0]["auxiliary_evidence"]
    for field, value in _AUX_FIELDS.items():
        assert auxiliary[field] == value, field
    # 只展示已计算的值：没有的键不补默认值
    assert set(auxiliary) == set(_AUX_FIELDS)


def test_auxiliary_evidence_absent_without_fields(tmp_path):
    result, _ = _run_chain(tmp_path, signal_input_rows=[_with_action_row()])
    payload = _report_payload(tmp_path)
    for item in payload["strategy_candidates"]:
        assert item.get("auxiliary_evidence") == {}


def test_auxiliary_evidence_never_changes_final_actions(tmp_path):
    # auxiliary_evidence 只是展示件：同样的价格/风险输入加上全部辅助字段，
    # final_actions 必须逐字不变（两个完全隔离的 run 目录）。
    baseline, _ = _run_chain(
        tmp_path / "baseline", with_binding=True, signal_input_rows=[_with_action_row()]
    )
    with_aux, _ = _run_chain(
        tmp_path / "with_aux",
        with_binding=True,
        signal_input_rows=[{**_with_action_row(), **_AUX_FIELDS}],
    )

    def _semantic(actions: list[dict]) -> list[dict]:
        # source_gate.evidence_refs 里有 raw 输入清单哈希：输入行不同 ->
        # 摘要必然不同，但这是输入身份，不是动作语义。剔除后逐字段比较。
        return [
            {key: value for key, value in action.items() if key != "source_gate"}
            for action in actions
        ]

    assert _semantic(baseline["final_actions"]) == _semantic(with_aux["final_actions"])
    assert baseline["decision_status"] == with_aux["decision_status"]
    # 决策动作非空时该断言才有区分度 —— with-action 场景保证这一点。
    assert with_aux["final_actions"]
