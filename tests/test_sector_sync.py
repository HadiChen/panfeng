from panfeng.regime.sector_sync import evaluate_sector_sync


def _probe(code: str, *, above: bool = True, low: bool = False) -> dict[str, object]:
    return {
        "thscode": code,
        "trade_date": "20260914",
        "validation": "available",
        "probe_ref": f"probe:{code}",
        "last_above_vwap": above,
        "windows": {
            "15m": {"available": True, "made_new_low": low, "end_time": "110000"},
            "30m": {"available": True, "made_new_low": low, "end_time": "110000"},
        },
    }


def test_sector_retreat_is_explicitly_not_synchronized():
    result = evaluate_sector_sync(
        sector_code="885756.TI",
        sector_stage="retreat",
        sector_probe=None,
        core_probes=(),
        expected_date="20260914",
    )
    assert result.status == "not_synchronized"
    assert result.reason_codes == ("sector_retreat",)


def test_sector_retreat_preserves_valid_probe_evidence_refs():
    result = evaluate_sector_sync(
        sector_code="885756.TI",
        sector_stage="retreat",
        sector_probe=_probe("159516.SZ"),
        core_probes=(_probe("002185.SZ"),),
        expected_date="20260914",
    )

    assert result.status == "not_synchronized"
    assert result.reason_codes == ("sector_retreat",)
    assert result.evidence_refs == ("probe:159516.SZ", "probe:002185.SZ")


def test_non_retreat_without_sector_or_core_probe_is_unknown():
    result = evaluate_sector_sync(
        sector_code="885756.TI",
        sector_stage="right_side_confirmed",
        sector_probe=None,
        core_probes=(),
        expected_date="20260914",
    )
    assert result.status == "unknown"
    assert "sector_intraday_probe_missing" in result.reason_codes


def test_sector_and_core_same_window_paths_can_be_synchronized():
    result = evaluate_sector_sync(
        sector_code="885756.TI",
        sector_stage="right_side_confirmed",
        sector_probe=_probe("885756.TI"),
        core_probes=(_probe("002185.SZ"),),
        expected_date="20260914",
    )
    assert result.status == "synchronized"
    assert result.evidence_refs == ("probe:885756.TI", "probe:002185.SZ")


def test_any_core_new_low_prevents_synchronization():
    result = evaluate_sector_sync(
        sector_code="885756.TI",
        sector_stage="right_side_confirmed",
        sector_probe=_probe("885756.TI"),
        core_probes=(_probe("002185.SZ", low=True),),
        expected_date="20260914",
    )
    assert result.status == "not_synchronized"


# ---- 无 ETF 代理时的 core-only 取证（11-05 配置注释的既定意图） -------------
# sector_proxy_by_index 在 11-05 被清退后，BREAKOUT_FOLLOW 的 required
# sector_sync 因 sector_probe=None 恒为 unknown，该形态在数学上不可达。
# core-only 判定只把「有真实同板块成分股双源证据」从 unknown 变为可判定，
# 不放宽任何字段/窗口/路径阈值，并以独立 reason code 留下审计痕迹。


def test_core_only_probes_can_confirm_without_sector_proxy():
    result = evaluate_sector_sync(
        sector_code="881273.TI",
        sector_stage="right_side_confirmed",
        sector_probe=None,
        core_probes=(_probe("000568.SZ"), _probe("000858.SZ")),
        expected_date="20260914",
    )
    assert result.status == "synchronized"
    assert result.reason_codes == ("sector_core_only_vwap_path_confirmed",)
    assert result.evidence_refs == ("probe:000568.SZ", "probe:000858.SZ")


def test_core_only_probe_with_new_low_still_blocks():
    result = evaluate_sector_sync(
        sector_code="881273.TI",
        sector_stage="right_side_confirmed",
        sector_probe=None,
        core_probes=(_probe("000568.SZ", low=True),),
        expected_date="20260914",
    )
    assert result.status == "not_synchronized"
    assert result.reason_codes == ("sector_or_core_intraday_weakness",)


def test_core_only_probe_date_mismatch_is_still_unknown():
    probe = _probe("000568.SZ")
    probe["trade_date"] = "20260913"
    result = evaluate_sector_sync(
        sector_code="881273.TI",
        sector_stage="right_side_confirmed",
        sector_probe=None,
        core_probes=(probe,),
        expected_date="20260914",
    )
    assert result.status == "unknown"
    assert result.reason_codes == ("probe_date_mismatch",)


def test_core_only_probe_window_mismatch_is_still_unknown():
    first = _probe("000568.SZ")
    second = _probe("000858.SZ")
    windows = second["windows"]
    assert isinstance(windows, dict)
    window_15m = windows["15m"]
    assert isinstance(window_15m, dict)
    window_15m["end_time"] = "110500"
    result = evaluate_sector_sync(
        sector_code="881273.TI",
        sector_stage="right_side_confirmed",
        sector_probe=None,
        core_probes=(first, second),
        expected_date="20260914",
    )
    assert result.status == "unknown"
    assert result.reason_codes == ("probe_window_mismatch",)
