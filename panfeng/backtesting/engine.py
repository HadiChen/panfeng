"""Phase-5 backtest runner, segmentation helpers, and CLI-facing validation."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path
import json
import hashlib
import inspect
import math
from types import SimpleNamespace
from typing import Any, Iterable, Sequence

from panfeng.contracts import MarketRegime

import backtrader as bt
import pandas as pd

from panfeng.backtesting.analyzers import (
    BACKTEST_REPORT_SCHEMA_VERSION,
    BacktestAnalyzer,
    build_backtest_report,
)
from panfeng.backtesting.brokers import (
    AShareBroker,
    DEFAULT_COMMISSION_RATE,
    DEFAULT_LIMIT_PCT,
    DEFAULT_MINIMUM_COMMISSION,
    DEFAULT_STAMP_TAX_RATE,
)
from panfeng.backtesting.feeds import (
    BENCHMARK_ADJUST,
    BENCHMARK_SYMBOL,
    DEFAULT_WARMUP_BARS,
    load_benchmark_frame,
    load_stock_frame,
)
from panfeng.backtesting.reports import render_backtest_markdown
from panfeng.backtesting.strategies import (
    MA5PullbackRightSideStrategy,
    MeanReversionRepairStrategy,
    SectorPrelaunchStarterStrategy,
    TrendBreakoutPullbackStrategy,
)
from panfeng.config import load_watchlist
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.strategies.definitions import default_registry
from panfeng.symbols import classify_watchlist_group, normalize_thscode


class BacktestError(ValueError):
    """Expected fail-closed input/data problem for the research runner."""


class Phase5PandasFeed(bt.feeds.PandasData):
    """Backtrader feed carrying precomputed trailing indicators."""

    lines = ("ma5", "ma20", "ma60", "rsi14")
    params = (("ma5", -1), ("ma20", -1), ("ma60", -1), ("rsi14", -1))


@dataclass(frozen=True)
class ResolvedSymbols:
    symbols: tuple[str, ...]
    groups_by_symbol: dict[str, str]


@dataclass(frozen=True)
class BacktestSegment:
    label: str
    data_start: date
    data_end: date
    trading_start: date
    train_start: date | None = None
    train_end: date | None = None
    test_start: date | None = None
    test_end: date | None = None


@dataclass(frozen=True)
class WalkForwardSegment:
    label: str
    data_start: date
    data_end: date
    trading_start: date
    train_start: date
    train_end: date
    test_start: date
    test_end: date


@dataclass(frozen=True)
class SensitivityVariant:
    label: str
    strategy_params: dict[str, Any]


BACKTEST_STRATEGIES = {
    "ma5_pullback_right_side": MA5PullbackRightSideStrategy,
    "mean_reversion_repair": MeanReversionRepairStrategy,
    "trend_breakout_pullback": TrendBreakoutPullbackStrategy,
    "sector_prelaunch_starter": SectorPrelaunchStarterStrategy,
}

_KNOWN_MARKET_REGIMES = frozenset(MarketRegime)  # P0-2: was a literal copy


@dataclass(frozen=True)
class BacktestConfig:
    strategy: str
    start: date
    end: date
    cash: float
    source: str = "hithink"
    adjust: str = "forward"
    symbols: tuple[str, ...] = ()
    watchlist_groups: tuple[str, ...] = ()
    watchlist_path: Path | None = None
    allowed_market_regimes: tuple[str, ...] = ("trend", "range")
    commission_rate: float = DEFAULT_COMMISSION_RATE
    minimum_commission: float = DEFAULT_MINIMUM_COMMISSION
    stamp_tax_rate: float = DEFAULT_STAMP_TAX_RATE
    slippage_perc: float = 0.0
    limit_pct: float = DEFAULT_LIMIT_PCT
    symbol_limit_pcts: dict[str, float] = field(default_factory=dict)
    position_cash_pct: float = 0.2
    max_positions: int = 3
    warmup_bars: int = DEFAULT_WARMUP_BARS
    split_date: date | None = None
    walk_forward_train_days: int | None = None
    walk_forward_test_days: int | None = None
    sensitivity: bool = False

    def __post_init__(self) -> None:
        if self.strategy not in BACKTEST_STRATEGIES:
            raise BacktestError(
                f"strategy must be one of {', '.join(sorted(BACKTEST_STRATEGIES))}, got {self.strategy!r}"
            )
        if not isinstance(self.start, date) or not isinstance(self.end, date):
            raise BacktestError("start and end must be dates")
        if self.start > self.end:
            raise BacktestError("start must be on or before end")
        if not math.isfinite(self.cash) or self.cash <= 0:
            raise BacktestError("cash must be a positive finite number")
        _validate_nonnegative_rate("commission_rate", self.commission_rate)
        _validate_nonnegative_rate("minimum_commission", self.minimum_commission)
        _validate_nonnegative_rate("stamp_tax_rate", self.stamp_tax_rate)
        _validate_fraction(
            "slippage_perc", self.slippage_perc, lower_bound=0.0, inclusive_lower=True
        )
        _validate_fraction("limit_pct", self.limit_pct)
        if (
            not isinstance(self.max_positions, int)
            or isinstance(self.max_positions, bool)
            or self.max_positions < 1
        ):
            raise BacktestError("max_positions must be a positive integer")
        _validate_fraction("position_cash_pct", self.position_cash_pct, allow_one=True)
        if (self.position_cash_pct * self.max_positions) - 1.0 > 1e-12:
            raise BacktestError("position_cash_pct * max_positions must be <= 1")
        if (
            not isinstance(self.warmup_bars, int)
            or isinstance(self.warmup_bars, bool)
            or self.warmup_bars < DEFAULT_WARMUP_BARS
        ):
            raise BacktestError(
                f"warmup_bars must be an integer >= {DEFAULT_WARMUP_BARS}"
            )
        if self.source != "hithink":
            raise BacktestError("source must be 'hithink' for Phase 5 stock backtests")
        if self.adjust != "forward":
            raise BacktestError("adjust must be 'forward' for Phase 5 stock backtests")
        normalized_symbols = tuple(
            sorted({_normalize_stock_symbol(symbol) for symbol in self.symbols})
        )
        normalized_groups = tuple(_normalize_groups(self.watchlist_groups))
        normalized_market_regimes = _normalize_market_regimes(
            self.allowed_market_regimes
        )
        object.__setattr__(self, "symbols", normalized_symbols)
        object.__setattr__(self, "watchlist_groups", normalized_groups)
        object.__setattr__(self, "allowed_market_regimes", normalized_market_regimes)
        object.__setattr__(
            self,
            "symbol_limit_pcts",
            _normalize_symbol_limit_pcts(self.symbol_limit_pcts),
        )

        has_split = self.split_date is not None
        has_walk = (
            self.walk_forward_train_days is not None
            or self.walk_forward_test_days is not None
        )
        if self.sensitivity and (has_split or has_walk):
            raise BacktestError(
                "sensitivity cannot be combined with split_date or walk-forward modes"
            )
        if has_split and has_walk:
            raise BacktestError("split_date cannot be combined with walk-forward mode")
        if self.split_date is not None:
            if self.split_date < self.start or self.split_date >= self.end:
                raise BacktestError(
                    "split_date must stay within the selected date range"
                )
            if (self.split_date - self.start).days + 1 < self.warmup_bars:
                raise BacktestError(
                    "split_date must leave at least the warmup window in-sample"
                )
        if self.walk_forward_test_days is not None:
            if (
                not isinstance(self.walk_forward_test_days, int)
                or self.walk_forward_test_days < 1
            ):
                raise BacktestError("walk_forward_test_days must be a positive integer")
        if (
            self.walk_forward_train_days is None
            and self.walk_forward_test_days is not None
        ):
            raise BacktestError(
                "walk_forward_train_days is required when walk_forward_test_days is set"
            )
        if self.walk_forward_train_days is not None:
            if (
                not isinstance(self.walk_forward_train_days, int)
                or self.walk_forward_train_days < self.warmup_bars
            ):
                raise BacktestError(
                    "walk_forward_train_days must be an integer >= warmup_bars"
                )
        if (
            self.walk_forward_train_days is not None
            and self.walk_forward_test_days is None
        ):
            raise BacktestError(
                "walk_forward_test_days is required when walk_forward_train_days is set"
            )


# Predeclared rule sensitivity sets; never selected from results.
_SENSITIVITY_PRESETS: tuple[SensitivityVariant, ...] = (
    SensitivityVariant(
        label="conservative",
        strategy_params={
            "ma5_touch_multiplier": 1.01,
            "ma5_close_max_multiplier": 1.02,
            "ma20_close_max_multiplier": 1.02,
            "distance_ma20_pct_max": 6.0,
            "rsi14_max": 75.0,
            "volume_ratio_min": 1.05,
            "volume_ratio_max": 1.5,
            "sector_close_max_multiplier": 1.03,
            "sector_rsi14_min": 55.0,
            "sector_rsi14_max": 70.0,
            "breakout_window_bars": 8,
        },
    ),
    SensitivityVariant(label="baseline", strategy_params={}),
    SensitivityVariant(
        label="lenient",
        strategy_params={
            "ma5_touch_multiplier": 1.02,
            "ma5_close_max_multiplier": 1.04,
            "ma20_close_max_multiplier": 1.04,
            "distance_ma20_pct_max": 10.0,
            "rsi14_max": 82.0,
            "volume_ratio_min": 0.95,
            "volume_ratio_max": 2.0,
            "sector_close_max_multiplier": 1.06,
            "sector_rsi14_min": 48.0,
            "sector_rsi14_max": 78.0,
            "breakout_window_bars": 12,
        },
    ),
)


def sensitivity_variants() -> tuple[SensitivityVariant, ...]:
    return _SENSITIVITY_PRESETS


def split_in_sample_out_of_sample(
    *,
    start: date,
    end: date,
    split_date: date,
    warmup_bars: int,
    trading_dates: Sequence[date] | None = None,
) -> tuple[BacktestSegment, BacktestSegment]:
    if start > end:
        raise BacktestError("start must be on or before end")
    if split_date < start or split_date >= end:
        raise BacktestError(
            "split_date must leave both in-sample and out-of-sample ranges"
        )
    if trading_dates is not None:
        actual_dates = _normalize_trading_dates(
            trading_dates=trading_dates,
            start=start,
            end=end,
            label="split trading_dates",
        )
        out_index = bisect_right(actual_dates, split_date)
        if out_index <= 0 or out_index >= len(actual_dates):
            raise BacktestError(
                "split_date must leave both in-sample and out-of-sample trading windows"
            )
        if out_index < warmup_bars:
            raise BacktestError(
                "split_date must leave at least the warmup window in-sample"
            )
        in_sample_end = actual_dates[out_index - 1]
        out_trading_start = actual_dates[out_index]
        out_data_start = actual_dates[out_index - warmup_bars]
    else:
        if (split_date - start).days + 1 < warmup_bars:
            raise BacktestError(
                "split_date must leave at least the warmup window in-sample"
            )
        in_sample_end = split_date
        out_trading_start = split_date + timedelta(days=1)
        out_data_start = max(start, out_trading_start - timedelta(days=warmup_bars - 1))
    return (
        BacktestSegment(
            label="in_sample",
            data_start=start,
            data_end=in_sample_end,
            trading_start=start,
        ),
        BacktestSegment(
            label="out_of_sample",
            data_start=out_data_start,
            data_end=end,
            trading_start=out_trading_start,
        ),
    )


def walk_forward_segments(
    *,
    start: date,
    end: date,
    train_days: int,
    test_days: int,
    warmup_bars: int,
    trading_dates: Sequence[date] | None = None,
) -> tuple[WalkForwardSegment, ...]:
    if start > end:
        raise BacktestError("start must be on or before end")
    if train_days < warmup_bars:
        raise BacktestError("train_days must be >= warmup_bars")
    if test_days < 1:
        raise BacktestError("test_days must be positive")

    segments: list[WalkForwardSegment] = []
    if trading_dates is not None:
        actual_dates = _normalize_trading_dates(
            trading_dates=trading_dates,
            start=start,
            end=end,
            label="walk-forward trading_dates",
        )
        cursor_index = 0
        segment_index = 1
        while cursor_index + train_days + test_days <= len(actual_dates):
            train_start = actual_dates[cursor_index]
            train_end = actual_dates[cursor_index + train_days - 1]
            test_start = actual_dates[cursor_index + train_days]
            test_end = actual_dates[cursor_index + train_days + test_days - 1]
            segments.append(
                WalkForwardSegment(
                    label=f"walk_forward_{segment_index}",
                    data_start=train_start,
                    data_end=test_end,
                    trading_start=test_start,
                    train_start=train_start,
                    train_end=train_end,
                    test_start=test_start,
                    test_end=test_end,
                )
            )
            cursor_index += test_days
            segment_index += 1
    else:
        cursor_date = start
        segment_index = 1
        while True:
            train_start = cursor_date
            train_end = train_start + timedelta(days=train_days - 1)
            test_start = train_end + timedelta(days=1)
            if test_start > end:
                break
            test_end = min(test_start + timedelta(days=test_days - 1), end)
            segments.append(
                WalkForwardSegment(
                    label=f"walk_forward_{segment_index}",
                    data_start=train_start,
                    data_end=test_end,
                    trading_start=test_start,
                    train_start=train_start,
                    train_end=train_end,
                    test_start=test_start,
                    test_end=test_end,
                )
            )
            cursor_date = test_end + timedelta(days=1)
            segment_index += 1
    if not segments:
        raise BacktestError("walk-forward settings do not leave any test window")
    return tuple(segments)


def parse_symbol_limit_pcts(raw: str | None) -> dict[str, float]:
    if raw is None:
        return {}
    text = raw.strip()
    if not text:
        return {}
    mapping: dict[str, float] = {}
    for item in text.split(","):
        token = item.strip()
        if not token:
            continue
        if "=" not in token:
            raise BacktestError("symbol limit overrides must use SYMBOL=pct entries")
        raw_symbol, raw_value = token.split("=", 1)
        try:
            symbol = _normalize_stock_symbol(raw_symbol)
        except ValueError as exc:
            raise BacktestError(
                f"symbol limit override uses an invalid stock symbol: {raw_symbol}"
            ) from exc
        try:
            value = float(raw_value)
        except ValueError as exc:
            raise BacktestError(
                f"symbol limit override for {symbol} must be a finite percentage"
            ) from exc
        _validate_fraction(f"symbol_limit_pcts[{symbol}]", value)
        mapping[symbol] = value
    return mapping


def resolve_backtest_symbols(
    *,
    symbols: Sequence[str],
    watchlist_groups: Sequence[str] | None,
    watchlist_path: str | Path | None,
) -> ResolvedSymbols:
    explicit = tuple(sorted({_normalize_stock_symbol(symbol) for symbol in symbols}))
    normalized_groups = tuple(_normalize_groups(watchlist_groups or ()))
    if not explicit and not normalized_groups:
        raise BacktestError(
            "provide symbols or watchlist_groups for a stock-only backtest"
        )

    groups_by_symbol: dict[str, str] = {}
    group_symbols: set[str] = set()
    if normalized_groups:
        watchlist = load_watchlist(watchlist_path)
        missing = [group for group in normalized_groups if group not in watchlist]
        if missing:
            raise BacktestError(f"watchlist group is missing: {', '.join(missing)}")
        for group in normalized_groups:
            for raw_symbol in watchlist[group]:
                resolved = classify_watchlist_group(group, raw_symbol)
                if resolved.asset_type != "stock":
                    raise BacktestError(
                        f"watchlist group {group!r} contains non-stock {resolved.thscode}; Phase 5 is stock-only"
                    )
                previous_group = groups_by_symbol.get(resolved.thscode)
                if previous_group is not None and previous_group != group:
                    raise BacktestError(
                        f"symbol {resolved.thscode} appears in multiple selected watchlist groups: {previous_group}, {group}"
                    )
                groups_by_symbol[resolved.thscode] = group
                group_symbols.add(resolved.thscode)

    combined = tuple(sorted(set(explicit) | group_symbols))
    if not combined:
        raise BacktestError("resolved no stock symbols from the requested scope")
    return ResolvedSymbols(symbols=combined, groups_by_symbol=groups_by_symbol)


def run_backtest(config: BacktestConfig, *, db_path: str | Path) -> dict[str, Any]:
    resolved = resolve_backtest_symbols(
        symbols=config.symbols,
        watchlist_groups=config.watchlist_groups,
        watchlist_path=config.watchlist_path,
    )
    base_metadata = {
        "strategy": config.strategy,
        "strategy_version": _strategy_version(config.strategy),
        # 顶层报告（split/walk_forward）同样携带代码身份：分段报告各自有
        # 自己的 strategy_code，顶层这个描述"运行整份报告的引擎代码"。
        "strategy_code": strategy_code_identity(config.strategy),
        "benchmark_symbol": BENCHMARK_SYMBOL,
        "tradable_symbols": list(resolved.symbols),
        "groups_by_symbol": dict(sorted(resolved.groups_by_symbol.items())),
        "selection": {
            "symbols": list(config.symbols),
            "watchlist_groups": list(config.watchlist_groups),
        },
    }
    with DuckDBStore(db_path) as store:
        trading_dates = _load_benchmark_trading_dates(
            store,
            start=config.start,
            end=config.end,
            source=config.source,
        )

        if config.sensitivity:
            variants = [
                _run_variant(
                    config=config,
                    store=store,
                    resolved=resolved,
                    variant=variant,
                )
                for variant in sensitivity_variants()
            ]
            return _with_run_invariants(
                {
                    **base_metadata,
                    "mode": "sensitivity",
                    "variants": variants,
                    "comparison": [_comparison_row(item) for item in variants],
                },
                config=config,
                resolved=resolved,
            )

        if config.split_date is not None:
            split_segments = split_in_sample_out_of_sample(
                start=config.start,
                end=config.end,
                split_date=config.split_date,
                warmup_bars=config.warmup_bars,
                trading_dates=trading_dates,
            )
            reports = [
                _run_segment(
                    config=config, store=store, resolved=resolved, segment=segment
                )
                for segment in split_segments
            ]
            return _with_run_invariants(
                {
                    **base_metadata,
                    "mode": "split",
                    "segments": reports,
                    "aggregate": _aggregate_rows(reports),
                },
                config=config,
                resolved=resolved,
            )

        if (
            config.walk_forward_train_days is not None
            and config.walk_forward_test_days is not None
        ):
            walk_segments = walk_forward_segments(
                start=config.start,
                end=config.end,
                train_days=config.walk_forward_train_days,
                test_days=config.walk_forward_test_days,
                warmup_bars=config.warmup_bars,
                trading_dates=trading_dates,
            )
            reports = [
                _run_segment(
                    config=config, store=store, resolved=resolved, segment=segment
                )
                for segment in walk_segments
            ]
            return _with_run_invariants(
                {
                    **base_metadata,
                    "mode": "walk_forward",
                    "segments": reports,
                    "aggregate": _aggregate_rows(reports),
                },
                config=config,
                resolved=resolved,
            )

        single = _run_segment(
            config=config,
            store=store,
            resolved=resolved,
            segment=BacktestSegment(
                label="single",
                data_start=config.start,
                data_end=config.end,
                trading_start=config.start,
            ),
        )
        single["mode"] = "single"
        return _with_run_invariants(single, config=config, resolved=resolved)


def render_run_markdown(report: dict[str, Any]) -> str:
    mode = report.get("mode", "single")
    if mode == "single":
        return render_backtest_markdown(report)

    if mode in {"split", "walk_forward"}:
        lines = [
            "# Backtest Research Report",
            "",
            f"- Mode: {mode}",
            f"- Strategy: {report.get('strategy')}",
            "",
        ]
        lines.extend(
            _render_summary_table(report.get("aggregate", []), label_key="label")
        )
        for segment in report.get("segments", []):
            lines.extend(["", f"## Segment: {segment['label']}", ""])
            lines.extend(_render_segment_metadata(segment))
            lines.extend(["", render_backtest_markdown(segment)])
        return "\n".join(lines).rstrip() + "\n"

    if mode == "sensitivity":
        lines = [
            "# Backtest Research Report",
            "",
            "- Mode: sensitivity",
            f"- Strategy: {report.get('strategy')}",
            "",
        ]
        lines.extend(
            _render_summary_table(report.get("comparison", []), label_key="label")
        )
        for variant in report.get("variants", []):
            lines.extend(["", f"## Variant: {variant['label']}", ""])
            lines.extend(_render_segment_metadata(variant))
            lines.extend(["", render_backtest_markdown(variant)])
        return "\n".join(lines).rstrip() + "\n"

    raise BacktestError(f"unsupported report mode: {mode}")


def _run_variant(
    *,
    config: BacktestConfig,
    store: DuckDBStore,
    resolved: ResolvedSymbols,
    variant: SensitivityVariant,
) -> dict[str, Any]:
    strategy_class = _strategy_class(config.strategy, variant.strategy_params)
    report = _run_single_backtest(
        config=config,
        store=store,
        resolved=resolved,
        segment=BacktestSegment(
            label=variant.label,
            data_start=config.start,
            data_end=config.end,
            trading_start=config.start,
        ),
        strategy_class=strategy_class,
        strategy_params={"sensitivity_label": variant.label, **variant.strategy_params},
    )
    report["label"] = variant.label
    report["variant"] = {
        "label": variant.label,
        "strategy_params": dict(variant.strategy_params),
    }
    return report


def _run_segment(
    *,
    config: BacktestConfig,
    store: DuckDBStore,
    resolved: ResolvedSymbols,
    segment: BacktestSegment | WalkForwardSegment,
) -> dict[str, Any]:
    report = _run_single_backtest(
        config=config,
        store=store,
        resolved=resolved,
        segment=segment,
        strategy_class=BACKTEST_STRATEGIES[config.strategy],
        strategy_params={},
    )
    report["label"] = segment.label
    return report


def _run_single_backtest(
    *,
    config: BacktestConfig,
    store: DuckDBStore,
    resolved: ResolvedSymbols,
    segment: BacktestSegment | WalkForwardSegment,
    strategy_class: type[bt.Strategy],
    strategy_params: dict[str, Any],
) -> dict[str, Any]:
    cerebro = bt.Cerebro(stdstats=False)
    broker = AShareBroker(  # type: ignore[call-arg]
        limit_pct=config.limit_pct,
        symbol_limit_pcts=config.symbol_limit_pcts,
        commission_rate=config.commission_rate,
        minimum_commission=config.minimum_commission,
        stamp_tax_rate=config.stamp_tax_rate,
    )
    broker.set_slippage_perc(
        config.slippage_perc,
        slip_open=True,
        slip_limit=True,
        slip_match=True,
        slip_out=False,
    )
    broker.setcash(config.cash)
    cerebro.setbroker(broker)
    load_start = _resolve_segment_load_start(
        store=store,
        config=config,
        resolved=resolved,
        segment=segment,
    )
    try:
        benchmark_frame = _with_features(
            load_benchmark_frame(
                store,
                start=load_start,
                end=segment.data_end,
                source=config.source,
                warmup_bars=config.warmup_bars,
            )
        )
        benchmark_feed = _to_feature_feed(
            benchmark_frame, BENCHMARK_SYMBOL, tradable=False
        )
        cerebro.adddata(benchmark_feed, name=BENCHMARK_SYMBOL)

        for symbol in resolved.symbols:
            frame = _with_features(
                load_stock_frame(
                    store,
                    symbol,
                    start=load_start,
                    end=segment.data_end,
                    source=config.source,
                    adjust=config.adjust,
                    warmup_bars=config.warmup_bars,
                )
            )
            feed = _to_feature_feed(frame, symbol, tradable=True)
            group = resolved.groups_by_symbol.get(symbol)
            if group is not None:
                feed.panfeng_group = group
            cerebro.adddata(feed, name=symbol)
    except ValueError as exc:
        raise BacktestError(str(exc)) from exc

    allowed_groups = tuple(sorted(set(resolved.groups_by_symbol.values()))) or None
    cerebro.addstrategy(
        strategy_class,
        position_cash_pct=config.position_cash_pct,
        max_positions=config.max_positions,
        warmup_bars=config.warmup_bars,
        trading_start_date=segment.trading_start,
        allowed_market_regimes=config.allowed_market_regimes,
        allowed_groups=allowed_groups
        if config.strategy == "sector_prelaunch_starter"
        else None,
    )
    cerebro.addanalyzer(BacktestAnalyzer, _name="phase5")
    results = cerebro.run()
    strategy = results[0]
    analysis = strategy.analyzers.phase5.get_analysis()

    report = build_backtest_report(
        metadata={
            "strategy": config.strategy,
            "strategy_params": {
                "position_cash_pct": config.position_cash_pct,
                "max_positions": config.max_positions,
                "warmup_bars": config.warmup_bars,
                "trading_start": segment.trading_start.isoformat(),
                "allowed_market_regimes": list(config.allowed_market_regimes),
                "limit_pct": config.limit_pct,
                "symbol_limit_pcts": dict(sorted(config.symbol_limit_pcts.items())),
                "commission_rate": config.commission_rate,
                "minimum_commission": config.minimum_commission,
                "stamp_tax_rate": config.stamp_tax_rate,
                "slippage_perc": config.slippage_perc,
                **strategy_params,
            },
            "data_start": load_start,
            "data_end": segment.data_end,
            "source": config.source,
            "adjust": config.adjust,
            "start_cash": analysis["start_cash"],
            "end_cash": analysis["end_cash"],
            "end_value": analysis["end_value"],
            "open_position_count": analysis["open_position_count"],
            "traded_value": analysis.get("traded_value"),
            "assumptions": {
                "default_limit_pct": config.limit_pct,
                "symbol_limit_pcts": dict(sorted(config.symbol_limit_pcts.items())),
                "slippage_perc": config.slippage_perc,
                "benchmark_symbol": BENCHMARK_SYMBOL,
                "tradable_symbols": list(resolved.symbols),
                "trading_start": segment.trading_start.isoformat(),
                "allowed_market_regimes": list(config.allowed_market_regimes),
            },
            "data_limitations": [
                "Only stock symbols loaded from daily_bars with source=hithink and adjust=forward are tradable.",
                "The Shanghai Composite benchmark (000001.SH) is read-only market context from index_daily_bars.",
                "Warmup and training bars are included for indicators, but orders before trading_start are blocked.",
            ],
        },
        closed_trades=analysis["closed_trades"],
        equity_curve=analysis["equity_curve"],
        rejected_orders=analysis["rejected_orders"],
    )
    report["strategy_version"] = _strategy_version(config.strategy)
    _ensure_complete_breakdowns(report, resolved=resolved)
    report["benchmark_symbol"] = BENCHMARK_SYMBOL
    report["tradable_symbols"] = list(resolved.symbols)
    report["groups_by_symbol"] = dict(sorted(resolved.groups_by_symbol.items()))
    report["segment"] = _segment_dict(segment, load_start=load_start)
    report["strategy_code"] = strategy_code_identity_for_class(strategy_class)
    return report


def _with_run_invariants(
    report: dict[str, Any], *, config: BacktestConfig, resolved: ResolvedSymbols
) -> dict[str, Any]:
    report["schema_version"] = BACKTEST_REPORT_SCHEMA_VERSION
    report["research_only"] = True
    report["strategy"] = config.strategy
    report["strategy_version"] = _strategy_version(config.strategy)
    report["selection"] = {
        "symbols": list(config.symbols),
        "watchlist_groups": list(config.watchlist_groups),
    }
    report["benchmark_symbol"] = BENCHMARK_SYMBOL
    report["tradable_symbols"] = list(resolved.symbols)
    report["groups_by_symbol"] = dict(sorted(resolved.groups_by_symbol.items()))
    return report


def _strategy_version(strategy_id: str) -> str:
    matches = [
        item for item in default_registry().all() if item.strategy_id == strategy_id
    ]
    if len(matches) != 1:
        raise BacktestError("strategy must have one registered version")
    return matches[0].strategy_version


def strategy_code_identity_for_class(strategy_class: type) -> dict[str, str]:
    """按**实际执行的类**取代码身份（P2-6）。

    sensitivity 变体是 engine.py 内动态定义的子类 —— 身份必须指向真正定义
    其行为的文件，否则对 engine.py 的篡改会躲过漂移检测。
    """

    source_file = inspect.getsourcefile(strategy_class)
    if source_file is None:
        raise BacktestError("strategy class has no source file")
    path = Path(source_file).resolve()
    root = Path(__file__).resolve().parents[2]
    try:
        module = path.relative_to(root).as_posix()
    except ValueError as exc:
        raise BacktestError("strategy source file escapes the project root") from exc
    return {
        "module": module,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def strategy_code_identity(strategy_id: str) -> dict[str, str]:
    """策略代码身份摘要（P2-6）：定义该策略类的源文件 + 其 SHA-256。

    报告必须能回答"这份回测是哪份代码跑出来的"——代码变更后旧证据与新代码
    从此可区分（scoped_promotion 会拿这个摘要与当前仓库字节比对，漂移即拒）。
    """

    if strategy_id not in BACKTEST_STRATEGIES:
        raise BacktestError(f"unknown strategy {strategy_id!r}")
    return strategy_code_identity_for_class(BACKTEST_STRATEGIES[strategy_id])


def _segment_dict(
    segment: BacktestSegment | WalkForwardSegment, *, load_start: date | None = None
) -> dict[str, Any]:
    payload = asdict(segment)
    if load_start is not None:
        payload["data_start"] = load_start
    return {
        key: value.isoformat() if isinstance(value, date) else value
        for key, value in payload.items()
    }


def _normalize_trading_dates(
    *,
    trading_dates: Sequence[date],
    start: date,
    end: date,
    label: str,
) -> tuple[date, ...]:
    normalized: list[date] = []
    previous: date | None = None
    for value in trading_dates:
        if not isinstance(value, date):
            raise BacktestError(f"{label} must contain only dates")
        if value < start or value > end:
            raise BacktestError(f"{label} must stay within the selected range")
        if previous is not None and value <= previous:
            raise BacktestError(f"{label} must be strictly increasing and unique")
        normalized.append(value)
        previous = value
    if not normalized:
        raise BacktestError(f"{label} must not be empty")
    return tuple(normalized)


def _load_benchmark_trading_dates(
    store: DuckDBStore,
    *,
    start: date,
    end: date,
    source: str,
) -> tuple[date, ...]:
    rows = store.connection.execute(
        """
        SELECT trade_date
        FROM index_daily_bars
        WHERE thscode = ?
          AND trade_date >= ?
          AND trade_date <= ?
          AND source = ?
          AND adjust = ?
        ORDER BY trade_date ASC
        """,
        [BENCHMARK_SYMBOL, start, end, source, BENCHMARK_ADJUST],
    ).fetchall()
    return _normalize_trading_dates(
        trading_dates=[_coerce_sql_date(row[0]) for row in rows],
        start=start,
        end=end,
        label="trading_dates",
    )


def _resolve_segment_load_start(
    *,
    store: DuckDBStore,
    config: BacktestConfig,
    resolved: ResolvedSymbols,
    segment: BacktestSegment | WalkForwardSegment,
) -> date:
    if segment.trading_start <= config.start:
        return segment.data_start

    required_starts = [
        _required_history_start(
            store=store,
            table="index_daily_bars",
            symbol=BENCHMARK_SYMBOL,
            source=config.source,
            adjust=BENCHMARK_ADJUST,
            start=config.start,
            trading_start=segment.trading_start,
            warmup_bars=config.warmup_bars,
        )
    ]
    required_starts.extend(
        _required_history_start(
            store=store,
            table="daily_bars",
            symbol=symbol,
            source=config.source,
            adjust=config.adjust,
            start=config.start,
            trading_start=segment.trading_start,
            warmup_bars=config.warmup_bars,
        )
        for symbol in resolved.symbols
    )
    return min(required_starts)


def _required_history_start(
    *,
    store: DuckDBStore,
    table: str,
    symbol: str,
    source: str,
    adjust: str | None,
    start: date,
    trading_start: date,
    warmup_bars: int,
) -> date:
    rows = store.connection.execute(
        f"""
        SELECT trade_date
        FROM (
          SELECT trade_date
          FROM {table}
          WHERE thscode = ?
            AND trade_date >= ?
            AND trade_date < ?
            AND source = ?
            AND adjust IS NOT DISTINCT FROM ?
          ORDER BY trade_date DESC
          LIMIT ?
        ) history
        ORDER BY trade_date ASC
        """,
        [symbol, start, trading_start, source, adjust, warmup_bars],
    ).fetchall()
    if len(rows) < warmup_bars:
        raise BacktestError(
            f"warmup requires at least {warmup_bars} real rows before trading_start {trading_start.isoformat()} for {symbol}"
        )
    return _coerce_sql_date(rows[0][0])


def _coerce_sql_date(value: Any) -> date:
    if isinstance(value, date):
        return value
    raise BacktestError(f"expected SQL date, got {value!r}")


def _comparison_row(report: dict[str, Any]) -> dict[str, Any]:
    return {
        "label": report["label"],
        "trade_count": report["performance"]["trade_count"],
        "win_rate_pct": report["performance"]["win_rate_pct"],
        "total_return_pct": report["summary"]["total_return_pct"],
        "max_drawdown_pct": report["performance"]["max_drawdown_pct"],
    }


def _aggregate_rows(reports: Sequence[dict[str, Any]]) -> dict[str, Any]:
    return {
        "trade_count": sum(report["performance"]["trade_count"] for report in reports),
        "rejected_count": sum(report["orders"]["rejected_count"] for report in reports),
        "segments": [_comparison_row(report) for report in reports],
    }


def _render_summary_table(
    summary: dict[str, Any] | list[dict[str, Any]], *, label_key: str
) -> list[str]:
    rows = summary.get("segments") if isinstance(summary, dict) else summary
    rows = rows or []
    lines = [
        "| Label | Trades | Win rate % | Return % | Max drawdown % |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {label} | {trade_count} | {win_rate_pct:.6f} | {total_return_pct:.6f} | {max_drawdown_pct:.6f} |".format(
                label=row[label_key],
                trade_count=row["trade_count"],
                win_rate_pct=row["win_rate_pct"],
                total_return_pct=row["total_return_pct"],
                max_drawdown_pct=row["max_drawdown_pct"],
            )
        )
    return lines


def _render_segment_metadata(report: dict[str, Any]) -> list[str]:
    segment = report.get("segment", {})
    if not segment:
        return []
    return [
        f"- Trading start: {segment.get('trading_start')}",
        f"- Data span: {segment.get('data_start')} to {segment.get('data_end')}",
    ]


def _ensure_complete_breakdowns(
    report: dict[str, Any], *, resolved: ResolvedSymbols
) -> None:
    report["by_symbol"] = _merge_zero_metric_keys(
        report.get("by_symbol", {}), resolved.symbols
    )
    report["by_group"] = _merge_zero_metric_keys(
        report.get("by_group", {}), sorted(set(resolved.groups_by_symbol.values()))
    )
    report["by_regime"] = _merge_zero_metric_keys(
        report.get("by_regime", {}), ("trend", "range", "weak")
    )


def _merge_zero_metric_keys(
    existing: dict[str, Any], keys: Iterable[str]
) -> dict[str, Any]:
    merged = dict(existing)
    for key in keys:
        if key not in merged:
            merged[key] = {
                "trade_count": 0,
                "win_rate_pct": 0.0,
                "net_pnl": 0.0,
                "average_net_pnl": 0.0,
            }
    return dict(sorted(merged.items()))


def _with_features(frame: pd.DataFrame) -> pd.DataFrame:
    enriched = frame.copy()
    close = enriched["close"].astype(float)
    enriched["ma5"] = close.rolling(window=5, min_periods=5).mean()
    enriched["ma20"] = close.rolling(window=20, min_periods=20).mean()
    enriched["ma60"] = close.rolling(window=60, min_periods=60).mean()

    delta = close.diff()
    gains = delta.clip(lower=0.0)
    losses = -delta.clip(upper=0.0)
    average_gain = gains.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    average_loss = losses.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    rs = average_gain / average_loss.where(average_loss != 0.0)
    rsi14 = 100.0 - (100.0 / (1.0 + rs))
    rsi14 = rsi14.where(~((average_loss == 0.0) & (average_gain > 0.0)), 100.0)
    rsi14 = rsi14.where(~((average_loss == 0.0) & (average_gain == 0.0)), 50.0)
    enriched["rsi14"] = rsi14
    return enriched


def _to_feature_feed(
    frame: pd.DataFrame, symbol: str, *, tradable: bool
) -> Phase5PandasFeed:
    feed_frame = frame.loc[
        :, ["open", "high", "low", "close", "volume", "ma5", "ma20", "ma60", "rsi14"]
    ].copy()
    feed = Phase5PandasFeed(dataname=feed_frame)
    feed._name = symbol
    feed.panfeng_symbol = symbol
    feed.panfeng_tradable = tradable
    feed.panfeng_source = _single_value(frame["source"])
    feed.panfeng_adjust = _single_value(frame["adjust"])
    return feed


def _single_value(series: pd.Series) -> str | None:
    if series.isna().all():
        return None
    unique_values = series.drop_duplicates().tolist()
    if len(unique_values) != 1:
        raise BacktestError("feed metadata must have a single unique value")
    return unique_values[0]


def _normalize_stock_symbol(raw: str) -> str:
    inferred = normalize_thscode(raw)
    if inferred.asset_type != "stock" and not (
        inferred.asset_type == "index"
        and inferred.market == "SZ"
        and inferred.ticker.startswith("000")
    ):
        raise BacktestError(
            f"Phase 5 backtests are stock-only; got {inferred.thscode} ({inferred.asset_type})"
        )
    symbol = normalize_thscode(raw, asset_type="stock")
    if symbol.asset_type != "stock":
        raise BacktestError(
            f"Phase 5 backtests are stock-only; got {symbol.thscode} ({symbol.asset_type})"
        )
    return symbol.thscode


def _normalize_groups(groups: Iterable[str]) -> tuple[str, ...]:
    normalized: list[str] = []
    seen: set[str] = set()
    for group in groups:
        if not isinstance(group, str):
            raise BacktestError("watchlist_groups must contain only strings")
        cleaned = group.strip()
        if not cleaned:
            raise BacktestError("watchlist_groups must contain non-empty strings")
        if cleaned in seen:
            continue
        seen.add(cleaned)
        normalized.append(cleaned)
    return tuple(normalized)


def _normalize_market_regimes(regimes: Iterable[str]) -> tuple[str, ...]:
    if isinstance(regimes, str) or not isinstance(regimes, Iterable):
        raise BacktestError("allowed_market_regimes must be a non-string iterable")

    normalized: list[str] = []
    seen: set[str] = set()
    for regime in regimes:
        if not isinstance(regime, str):
            raise BacktestError("allowed_market_regimes must contain only strings")
        cleaned = regime.strip()
        if cleaned not in _KNOWN_MARKET_REGIMES:
            expected = ", ".join(sorted(_KNOWN_MARKET_REGIMES))
            raise BacktestError(f"allowed_market_regimes must contain only {expected}")
        if cleaned not in seen:
            seen.add(cleaned)
            normalized.append(cleaned)
    if not normalized:
        raise BacktestError("allowed_market_regimes must not be empty")
    return tuple(normalized)


def _normalize_symbol_limit_pcts(overrides: dict[str, float]) -> dict[str, float]:
    normalized: dict[str, float] = {}
    for raw_symbol, value in overrides.items():
        symbol = _normalize_stock_symbol(raw_symbol)
        _validate_fraction(f"symbol_limit_pcts[{symbol}]", value)
        normalized[symbol] = value
    return normalized


def _validate_nonnegative_rate(name: str, value: float) -> None:
    if not math.isfinite(value) or value < 0:
        raise BacktestError(f"{name} must be a finite nonnegative number")


def _validate_fraction(
    name: str,
    value: float,
    *,
    lower_bound: float = 0.0,
    inclusive_lower: bool = False,
    allow_one: bool = False,
) -> None:
    if not math.isfinite(value):
        raise BacktestError(f"{name} must be finite")
    if inclusive_lower:
        lower_valid = value >= lower_bound
    else:
        lower_valid = value > lower_bound
    upper_valid = value <= 1.0 if allow_one else value < 1.0
    if not lower_valid or not upper_valid:
        if allow_one:
            raise BacktestError(f"{name} must be within (0, 1]")
        if inclusive_lower:
            raise BacktestError(f"{name} must be within [0, 1)")
        raise BacktestError(f"{name} must be within (0, 1)")


def _strategy_class(name: str, strategy_params: dict[str, Any]) -> type[bt.Strategy]:
    if not strategy_params:
        return BACKTEST_STRATEGIES[name]

    if name == "ma5_pullback_right_side":

        class MA5SensitivityStrategy(MA5PullbackRightSideStrategy):
            def _should_enter(self, data) -> bool:
                close_price = self._line_value(data.close)
                low_price = self._line_value(data.low)
                ma5 = self._line_value(data.ma5)
                ma20 = self._line_value(data.ma20)
                rsi14 = self._line_value(data.rsi14)
                distance_ma20_pct = self._distance_ma20_pct(data)
                if (
                    close_price is None
                    or low_price is None
                    or ma5 is None
                    or ma20 is None
                    or rsi14 is None
                    or distance_ma20_pct is None
                ):
                    return False
                if ma20 <= 0 or ma5 <= 0 or ma5 < ma20:
                    return False
                if low_price > ma5 * strategy_params["ma5_touch_multiplier"]:
                    return False
                if (
                    close_price < ma5
                    or close_price > ma5 * strategy_params["ma5_close_max_multiplier"]
                ):
                    return False
                if distance_ma20_pct >= strategy_params["distance_ma20_pct_max"]:
                    return False
                if rsi14 >= strategy_params["rsi14_max"]:
                    return False
                return True

        return MA5SensitivityStrategy

    if name == "trend_breakout_pullback":

        class TrendSensitivityStrategy(TrendBreakoutPullbackStrategy):
            def _should_enter(self, data) -> bool:
                symbol = self._symbol(data)
                close_price = self._line_value(data.close)
                low_price = self._line_value(data.low)
                ma20 = self._line_value(data.ma20)
                rsi14 = self._line_value(data.rsi14)
                distance_ma20_pct = self._distance_ma20_pct(data)
                prior_high_20 = self._prior_high_20(data)
                if (
                    close_price is None
                    or low_price is None
                    or ma20 is None
                    or rsi14 is None
                    or distance_ma20_pct is None
                    or prior_high_20 is None
                ):
                    return False
                if ma20 <= 0:
                    return False
                if (
                    close_price > prior_high_20
                    and distance_ma20_pct < strategy_params["distance_ma20_pct_max"]
                    and rsi14 < strategy_params["rsi14_max"]
                ):
                    self._breakout_states[symbol] = SimpleNamespace(  # type: ignore[assignment]
                        trigger_length=len(data)
                    )
                    return True
                state = self._breakout_states.get(symbol)
                if state is None:
                    return False
                age = len(data) - state.trigger_length
                if age > strategy_params["breakout_window_bars"]:
                    del self._breakout_states[symbol]
                    return False
                if (
                    age < 1
                    or distance_ma20_pct >= strategy_params["distance_ma20_pct_max"]
                    or rsi14 >= strategy_params["rsi14_max"]
                ):
                    return False
                if low_price > ma20 * 1.01:
                    return False
                if (
                    close_price < ma20
                    or close_price > ma20 * strategy_params["ma20_close_max_multiplier"]
                ):
                    return False
                return True

        return TrendSensitivityStrategy

    if name == "sector_prelaunch_starter":

        class SectorSensitivityStrategy(SectorPrelaunchStarterStrategy):
            def _should_enter(self, data) -> bool:
                close_price = self._line_value(data.close)
                ma5 = self._line_value(data.ma5)
                ma20 = self._line_value(data.ma20)
                rsi14 = self._line_value(data.rsi14)
                distance_ma20_pct = self._distance_ma20_pct(data)
                volume_ratio = self._volume_ratio(data)
                if (
                    close_price is None
                    or ma5 is None
                    or ma20 is None
                    or rsi14 is None
                    or distance_ma20_pct is None
                    or volume_ratio is None
                ):
                    return False
                if ma20 <= 0 or ma5 <= 0 or not self._ma5_crossed_up_today(data):
                    return False
                if (
                    close_price < ma20
                    or close_price
                    > ma20 * strategy_params["sector_close_max_multiplier"]
                ):
                    return False
                if (
                    volume_ratio < strategy_params["volume_ratio_min"]
                    or volume_ratio > strategy_params["volume_ratio_max"]
                ):
                    return False
                if (
                    rsi14 < strategy_params["sector_rsi14_min"]
                    or rsi14 >= strategy_params["sector_rsi14_max"]
                ):
                    return False
                if distance_ma20_pct >= strategy_params["distance_ma20_pct_max"]:
                    return False
                return True

        return SectorSensitivityStrategy

    raise BacktestError(f"unsupported strategy: {name}")


def dump_report_json(report: dict[str, Any]) -> str:
    return json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False)


__all__ = [
    "BACKTEST_STRATEGIES",
    "BacktestConfig",
    "BacktestError",
    "BacktestSegment",
    "ResolvedSymbols",
    "SensitivityVariant",
    "WalkForwardSegment",
    "dump_report_json",
    "parse_symbol_limit_pcts",
    "render_run_markdown",
    "resolve_backtest_symbols",
    "run_backtest",
    "sensitivity_variants",
    "split_in_sample_out_of_sample",
    "walk_forward_segments",
]
