import pytest

from panfeng.symbols import flatten_watchlist, normalize_thscode


def test_vendor_code_conversions_are_explicit():
    symbol = normalize_thscode("sz002185")
    assert symbol.thscode == "002185.SZ"
    assert symbol.tencent_code == "sz002185"
    assert symbol.eastmoney_secid == "0.002185"


def test_watchlist_group_controls_asset_type():
    symbols = flatten_watchlist({"etfs": ["159652.SZ"], "sector_indices": ["885530.TI"], "metals": ["601899.SH"]})
    assert [(item.thscode, item.asset_type) for item in symbols] == [
        ("159652.SZ", "etf"),
        ("885530.TI", "sector_index"),
        ("601899.SH", "stock"),
    ]


def test_vendor_codes_are_not_synthesized_for_sector_indices():
    symbol = normalize_thscode("885530.TI")
    with pytest.raises(ValueError, match="vendor code"):
        _ = symbol.tencent_code
    with pytest.raises(ValueError, match="vendor code"):
        _ = symbol.eastmoney_secid


def test_duplicate_watchlist_code_with_conflicting_groups_is_rejected():
    with pytest.raises(ValueError, match="conflicting asset types"):
        flatten_watchlist({"etfs": ["159652.SZ"], "metals": ["159652.SZ"]})
