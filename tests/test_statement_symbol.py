"""Pin the market suffix inference for bare A-share codes.

这条测试钉住 `_normalise_symbol` 的市场后缀推断规则。为什么需要它：

原实现只按**首字符**判断市场（6/9→SH，4/8→BJ，其余一律→SZ），于是
- 沪市 ETF（50/51/52/56/58 开头，如 513330 恒生互联、588060 上证科创）被判成 `.SZ`；
- 北交所新代码段 `92xxxx`（2024 起启用）首字符是 9，被判成 `.SH`。

这两类错误在费用模型上不容易暴露（ETF 免过户费、北交所极少参与），
但会让**标的匹配和行情绑定找错市场**，属于静默错误。

正确规则按**两位前缀**优先，再落到首字符兜底（见 `_MARKET_BY_PREFIX2`）。
"""

from __future__ import annotations

import pytest

from panfeng.portfolio.statement import _normalise_symbol


# (原始代码, 期望 symbol)
CASES: list[tuple[object, str]] = [
    # ---- 沪市股票 / B 股（原有行为，回归保护）----
    ("600183", "600183.SH"),
    ("600360", "600360.SH"),
    ("688981", "688981.SH"),  # 科创板
    ("900901", "900901.SH"),  # 沪 B
    # ---- 深市股票（原有行为，回归保护）----
    ("000426", "000426.SZ"),
    ("002837", "002837.SZ"),
    ("300499", "300499.SZ"),  # 创业板
    ("200011", "200011.SZ"),  # 深 B
    # ---- 沪市基金 / ETF：这是本次修的第一种错误 ----
    ("513330", "513330.SH"),  # 恒生互联 ETF
    ("588060", "588060.SH"),  # 上证科创 ETF
    ("510050", "510050.SH"),  # 上证 50ETF
    ("560080", "560080.SH"),
    ("501018", "501018.SH"),  # 沪市 LOF
    # ---- 深市基金 / ETF：不能被沪市规则误伤 ----
    ("159516", "159516.SZ"),  # 半导设备 ETF
    ("159920", "159920.SZ"),  # 恒生 ETF
    ("161725", "161725.SZ"),  # 深市 LOF
    # ---- 可转债 ----
    ("113050", "113050.SH"),  # 沪市可转债
    ("123156", "123156.SZ"),  # 深市可转债
    # ---- 北交所：这是本次修的第二种错误 ----
    ("430047", "430047.BJ"),
    ("830799", "830799.BJ"),
    ("873726", "873726.BJ"),
    ("920002", "920002.BJ"),  # 首字符是 9，旧逻辑会错判成 .SH
    # ---- 带后缀输入应直通 ----
    ("600183.SH", "600183.SH"),
    ("513330.sh", "513330.SH"),
]


@pytest.mark.parametrize(("raw", "expected"), CASES)
def test_normalise_symbol_infers_exchange(raw: object, expected: str) -> None:
    assert _normalise_symbol(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "   ", "abc", "--", "12345"])
def test_normalise_symbol_rejects_unusable_input(raw: object) -> None:
    assert _normalise_symbol(raw) is None
