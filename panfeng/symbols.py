"""Canonical symbol and vendor-code conversions."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from panfeng.config import WATCHLIST_RESERVED_KEYS


# 六位裸代码的市场推断规则。**两位前缀优先**，命中即用；未命中才落到首字符兜底。
#
# 只按首字符判断会静默出错，而且历史上出过两次：
#   - 沪市基金/ETF（50/51/52/56/58 开头）首字符是 5；
#   - 北交所 2024 起启用的 92 段首字符是 9。
# 这里作为单一事实来源，供本模块与 portfolio 层共用，避免两套规则漂移。
_MARKET_BY_PREFIX2: dict[str, str] = {
    # 沪市基金 / ETF / LOF
    "50": "SH",
    "51": "SH",
    "52": "SH",
    "56": "SH",
    "58": "SH",
    # 沪市可转债
    "11": "SH",
    # 科创板
    "68": "SH",
    # 深市基金 / ETF / LOF
    "15": "SZ",
    "16": "SZ",
    # 深市可转债
    "12": "SZ",
    # 创业板
    "30": "SZ",
    # 北交所（含 92 段）
    "43": "BJ",
    "83": "BJ",
    "87": "BJ",
    "88": "BJ",
    "92": "BJ",
}
_MARKET_BY_HEAD: dict[str, str] = {
    "6": "SH",  # 沪市主板 / 科创板
    "9": "SH",  # 沪 B
    "4": "BJ",  # 北交所
    "8": "BJ",  # 北交所
}


def infer_market(ticker: str) -> str:
    """Infer the exchange of a bare six-digit A-share ticker.

    Two-digit prefixes win over the single-character fallback so that Shanghai
    funds (50/51/52/56/58) and the Beijing `92` segment are not misrouted.
    """

    market = _MARKET_BY_PREFIX2.get(ticker[:2])
    if market is None:
        market = _MARKET_BY_HEAD.get(ticker[:1], "SZ")
    return market


@dataclass(frozen=True)
class Symbol:
    thscode: str
    ticker: str
    market: str
    asset_type: str

    @property
    def tencent_code(self) -> str:
        if self.market not in {"SH", "SZ"}:
            raise ValueError(f"vendor code is unavailable for {self.thscode}")
        return f"{self.market.lower()}{self.ticker}"

    @property
    def eastmoney_secid(self) -> str:
        if self.market not in {"SH", "SZ"}:
            raise ValueError(f"vendor code is unavailable for {self.thscode}")
        exchange = "1" if self.market == "SH" else "0"
        return f"{exchange}.{self.ticker}"


def _canonical_thscode(raw: str) -> str:
    token = raw.strip().upper()
    if "." in token:
        ticker, suffix = token.split(".", 1)
        if suffix not in {"SH", "SZ", "TI"}:
            raise ValueError(f"unsupported thscode suffix: {raw}")
    elif token.startswith(("SH", "SZ")):
        ticker, suffix = token[2:], token[:2]
    else:
        raise ValueError(
            "symbol resolution requires an explicit catalog or group context"
        )
    if not (ticker.isdigit() and len(ticker) == 6):
        raise ValueError(f"invalid thscode: {raw}")
    return f"{ticker}.{suffix}"


def canonical_thscode(raw: str) -> str:
    """Normalize an explicit exchange-qualified code without inferring asset type."""

    return _canonical_thscode(raw)


def normalize_thscode(raw: str, asset_type: str | None = None) -> Symbol:
    token = raw.strip().upper()
    if "." in token:
        ticker, suffix = token.split(".", 1)
        if suffix not in {"SH", "SZ", "TI"}:
            raise ValueError(f"unsupported thscode suffix: {raw}")
    elif token.startswith(("SH", "SZ")):
        ticker, suffix = token[2:], token[:2]
    else:
        ticker = token
        suffix = infer_market(ticker)
    if not (ticker.isdigit() and len(ticker) == 6):
        raise ValueError(f"invalid thscode: {raw}")
    if suffix == "BJ":
        # 北交所不在本系统的支持范围：vendor code（腾讯/东财）都拿不到 BJ 的
        # 报价标识。过去这里会静默猜成 .SZ（8xxxxx）或 .SH（92xxxx），
        # 产出一个看似合法、实则指向错误市场的 thscode。显式拒绝，交给调用方
        # 决定是跳过还是报错。
        raise ValueError(f"beijing exchange is not supported: {raw}")
    if suffix == "TI":
        inferred = "sector_index"
    elif asset_type:
        inferred = asset_type
    elif suffix == "SH" and ticker.startswith("000"):
        # 沪市 000 段是指数（000001.SH 上证综指、000300.SH 沪深300）；
        # 深市 000 段是主板股票（000001.SZ 平安银行）——按代码段判断类型
        # 会把深市股票误判成指数，必须后缀与代码段联合判定。
        inferred = "index"
    elif suffix == "SZ" and ticker.startswith("399"):
        # 深市 399 段是指数（399001.SZ 深证成指、399006.SZ 创业板指）
        inferred = "index"
    elif ticker.startswith(("5", "15", "16")):
        # 沪市基金/ETF/LOF（50/51/52/56/58 段）与深市基金/ETF/LOF（15/16 段）；
        # 与股票代码段（沪 60/68、深 00/30）不重叠。
        inferred = "etf"
    else:
        inferred = "stock"
    return Symbol(
        thscode=f"{ticker}.{suffix}", ticker=ticker, market=suffix, asset_type=inferred
    )


def classify_watchlist_group(group: str, raw: str) -> Symbol:
    if group == "etfs":
        kind = "etf"
    elif group in {"indices", "sector_indices"}:
        kind = "index" if group == "indices" else "sector_index"
    else:
        kind = "stock"
    return normalize_thscode(raw, kind)


def flatten_watchlist(watchlist: dict[str, list[str]]) -> list[Symbol]:
    seen: dict[str, Symbol] = {}
    result: list[Symbol] = []
    for group, values in watchlist.items():
        if group in WATCHLIST_RESERVED_KEYS:
            # 顶层 version / change_log 不是分组；直接传 raw yaml dict 的调用方
            # （含测试）不应因此把整数当可迭代对象。
            continue
        for raw in values:
            symbol = classify_watchlist_group(group, raw)
            previous = seen.get(symbol.thscode)
            if previous is not None:
                if previous.asset_type != symbol.asset_type:
                    raise ValueError(
                        f"conflicting asset types for {symbol.thscode}: "
                        f"{previous.asset_type} vs {symbol.asset_type}"
                    )
                continue
            result.append(symbol)
            seen[symbol.thscode] = symbol
    return result


@dataclass(frozen=True)
class SymbolCatalogEntry:
    symbol: Symbol
    groups: tuple[str, ...]


@dataclass(frozen=True)
class SymbolCatalog:
    entries: Mapping[str, SymbolCatalogEntry]

    @classmethod
    def from_watchlist(cls, watchlist: Mapping[str, Sequence[str]]) -> "SymbolCatalog":
        entries: dict[str, SymbolCatalogEntry] = {}
        for group, values in watchlist.items():
            for raw in values:
                symbol = classify_watchlist_group(group, raw)
                previous = entries.get(symbol.thscode)
                if previous is None:
                    entries[symbol.thscode] = SymbolCatalogEntry(
                        symbol=symbol, groups=(group,)
                    )
                    continue
                if previous.symbol.asset_type != symbol.asset_type:
                    raise ValueError(
                        f"conflicting asset types for {symbol.thscode}: "
                        f"{previous.symbol.asset_type} vs {symbol.asset_type}"
                    )
                if group not in previous.groups:
                    entries[symbol.thscode] = SymbolCatalogEntry(
                        symbol=previous.symbol,
                        groups=previous.groups + (group,),
                    )
        return cls(entries=entries)

    def resolve(self, raw: str) -> Symbol:
        canonical = _canonical_thscode(raw)
        entry = self.entries.get(canonical)
        if entry is None:
            raise ValueError(
                "symbol resolution requires an explicit catalog or group context"
            )
        return entry.symbol


def resolve_symbol_context(
    raw: str,
    *,
    group: str | None = None,
    catalog: SymbolCatalog | None = None,
) -> Symbol:
    if catalog is not None:
        try:
            return catalog.resolve(raw)
        except ValueError:
            if group is None:
                raise
    if group is not None:
        return classify_watchlist_group(group, raw)
    raise ValueError("symbol resolution requires an explicit catalog or group context")
