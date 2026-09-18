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
