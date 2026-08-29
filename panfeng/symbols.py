"""Canonical symbol and vendor-code conversions."""

from __future__ import annotations

from dataclasses import dataclass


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
        suffix = "SH" if ticker.startswith(("5", "6", "9")) else "SZ"
    if not (ticker.isdigit() and len(ticker) == 6):
        raise ValueError(f"invalid thscode: {raw}")
    if suffix == "TI":
        inferred = "sector_index"
    elif asset_type:
        inferred = asset_type
    elif ticker.startswith(("000", "399")):
        inferred = "index"
    elif ticker.startswith(("5", "15")):
        inferred = "etf"
    else:
        inferred = "stock"
    return Symbol(thscode=f"{ticker}.{suffix}", ticker=ticker, market=suffix, asset_type=inferred)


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
