"""标的 → 大盘基准的唯一分派真源（只读、无重依赖）。

从 ``automation/signal_input.py`` 抽出，供决策生成端与只读 dashboard 共用：
前者按标的算相对强度，后者按同一规则展开市场数字。规则本身不变，只换
存放位置；signal_input 继续 re-export ``market_benchmark_for``，既有调用
点与测试不需要改导入路径。
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from panfeng.portfolio.execution_constraints import board_of

_BOARD_MARKET_BENCHMARK: Mapping[str, str] = MappingProxyType(
    {
        "gem": "399006.SZ",  # 创业板指
        "star": "000688.SH",  # 科创50
    }
)

#: 深市主板/原中小板的代码段；``.SZ`` 后缀已足以判定，保留前缀只是为了让
#: "为什么 000/002 归深市"这件事在代码里可读。
_SHENZHEN_MAIN_PREFIXES: tuple[str, ...] = ("000", "001", "002", "003")

DEFAULT_MARKET_BENCHMARK = "000001.SH"


def market_benchmark_for(thscode: str) -> str:
    """Return the broad-market benchmark a symbol is measured against.

    Deterministic and prefix-based: no configuration, no heuristics about which
    sector "belongs to" which exchange.  Anything that cannot be attributed to a
    Shenzhen board falls back to the Shanghai composite, which keeps the
    pre-existing behaviour for 6xxxxx.SH and cross-market indices.
    """

    board, _limit = board_of(thscode)
    benchmark = _BOARD_MARKET_BENCHMARK.get(board)
    if benchmark is not None:
        return benchmark
    if thscode.strip().upper().endswith(".SZ"):
        return "399001.SZ"
    return DEFAULT_MARKET_BENCHMARK
