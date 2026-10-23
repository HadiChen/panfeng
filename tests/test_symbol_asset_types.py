"""Task 3 adversarial cases: ETF / index / industry-index code segments.

The rotation family needs ETF codes, broad-based index codes and THS industry
index codes to resolve to distinct asset types without any "six digits =
stock" regex assumption.  Beijing exchange stays rejected (out of scope).
"""

from __future__ import annotations

import pytest

from panfeng.symbols import normalize_thscode


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("512880.SH", "etf"),  # 沪市 ETF（5 段，与股票 6 段不重叠）
        ("159652.SZ", "etf"),  # 深市 ETF
        ("588060.SH", "etf"),  # 科创板 ETF 仍在 5 段
        ("000300.SH", "index"),  # 宽基指数
        ("399006.SZ", "index"),  # 深证指数
        ("881101.TI", "sector_index"),  # THS 一级行业指数
        ("884015.TI", "sector_index"),  # THS 二级行业指数
        ("600000.SH", "stock"),
        ("000001.SZ", "stock"),  # 深市股票（同段不同市，显式后缀优先）
    ],
)
def test_asset_type_dispatch(raw, expected):
    assert normalize_thscode(raw).asset_type == expected


def test_etf_and_stock_segments_do_not_collide():
    etf = normalize_thscode("513330.SH")
    stock = normalize_thscode("688981.SH")
    assert etf.asset_type == "etf"
    assert stock.asset_type == "stock"
    assert etf.thscode != stock.thscode


def test_bare_etf_code_infers_etf_not_stock():
    symbol = normalize_thscode("512880")
    assert symbol.market == "SH"
    assert symbol.asset_type == "etf"


def test_beijing_still_rejected():
    with pytest.raises(ValueError):
        normalize_thscode("920019.BJ")


def test_unknown_suffix_rejected():
    with pytest.raises(ValueError):
        normalize_thscode("600000.XX")
