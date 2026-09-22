import pytest

from panfeng.portfolio.statement import _normalise_symbol
from panfeng.symbols import flatten_watchlist, infer_market, normalize_thscode


def test_vendor_code_conversions_are_explicit():
    symbol = normalize_thscode("sz002185")
    assert symbol.thscode == "002185.SZ"
    assert symbol.tencent_code == "sz002185"
    assert symbol.eastmoney_secid == "0.002185"


@pytest.mark.parametrize(
    ("ticker", "expected"),
    [
        # 沪市基金 / ETF：首字符是 5，只按首字符判断会被误判成深市
        ("513330", "SH"),
        ("588060", "SH"),
        ("510050", "SH"),
        # 可转债
        ("113050", "SH"),
        ("123156", "SZ"),
        # 北交所：92 段首字符是 9，只按首字符判断会被误判成沪市
        ("830799", "BJ"),
        ("430047", "BJ"),
        ("920002", "BJ"),
        # 原有行为保持不变
        ("600183", "SH"),
        ("000426", "SZ"),
        ("300750", "SZ"),
    ],
)
def test_infer_market_uses_two_digit_prefixes(ticker: str, expected: str) -> None:
    assert infer_market(ticker) == expected


def test_beijing_exchange_is_rejected_not_guessed():
    """北交所不在支持范围（vendor code 拿不到 BJ），必须显式拒绝。

    过去这里会静默猜成 `830799.SZ` / `920002.SH` —— 看似合法、实则指向错误
    市场。宁可让调用方显式跳过，也不要产出错误的 thscode。
    """

    for ticker in ("830799", "430047", "920002", "873726"):
        with pytest.raises(ValueError, match="beijing exchange is not supported"):
            _ = normalize_thscode(ticker)


def test_statement_and_watchlist_agree_on_exchange():
    """两条解析链路必须给出同一个交易所，否则同一标的会被当成两个 symbol。"""

    for ticker in ("600183", "513330", "588060", "159516", "000426", "300750"):
        assert _normalise_symbol(ticker) == f"{ticker}.{infer_market(ticker)}"


def test_watchlist_group_controls_asset_type():
    symbols = flatten_watchlist(
        {
            "etfs": ["159652.SZ"],
            "sector_indices": ["885530.TI"],
            "metals": ["601899.SH"],
        }
    )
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
