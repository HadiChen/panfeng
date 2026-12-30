"""Automation-only signal input configuration loading."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field as dataclass_field
from datetime import date, datetime, time
import hashlib
import json
import math
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pandas as pd
import yaml

from panfeng.contracts import EvidenceStatus, Session
from panfeng.contracts import SourceGate as CanonicalSourceGate
from panfeng.data.source_status import (
    SourceGateVerdict,
    SourceObservation,
    evaluate,
    source_gate_to_dict,
)
from panfeng.data.chip_distribution import build_chip_distribution
from panfeng.data.facts import DailyBarFact, FrozenRunInputManifest
from panfeng.data.time_context import MARKET_TZ, TimeContext, TradingCalendar
from panfeng.indicators import build_features
from panfeng.indicators.chip_context import build_chip_context
from panfeng.indicators.divergence import (
    relative_strength_divergence,
    rsi_divergence,
)
from panfeng.indicators.features import relative_strength as _relative_strength_series
from panfeng.indicators.intraday_vwap import intraday_vwap
from panfeng.indicators.momentum import macd, macd_divergence
from panfeng.indicators.protocol import IndicatorResult, IndicatorStatus
from panfeng.indicators.relative_strength_producer import relative_strength_indicator
from panfeng.indicators.rsi import rsi as _rsi_series, rsi_indicator
from panfeng.indicators.structure_features import (
    build_structure_feature_snapshot,
    slope_state,
)
from panfeng.regime.acceleration import assess_acceleration_risk
from panfeng.regime.intraday_support import assess_intraday_support
from panfeng.regime.structure import classify_structure
from panfeng.indicators.top_structure import (
    VOLUME_EXPANSION_THRESHOLD,
    WEAK_CLOSE_THRESHOLD,
    top_structure,
)
from panfeng.indicators.anchored_vwap import anchored_vwap
from panfeng.indicators.vcp import vcp_context
from panfeng.indicators.volatility import atr, bollinger
from panfeng.indicators.volume import vwap
from panfeng.portfolio.execution_constraints import board_of
from panfeng.portfolio.resolution import PortfolioBinding, parse_portfolio_binding
from panfeng.regime import market_regime, sector_stage
from panfeng.regime.structure_thresholds import STRUCTURE_THRESHOLDS
from panfeng.regime.sector_sync import evaluate_sector_sync
from panfeng.automation.sector_core_probe import select_sector_core_probes
from panfeng.reports.probe_artifact import load_probe_artifact
from panfeng.storage.duckdb_store import DuckDBStore, _naive_utc
from panfeng.symbols import (
    Symbol,
    canonical_thscode,
    classify_watchlist_group,
    flatten_watchlist,
    normalize_thscode,
)
from panfeng.automation.v2_pipeline import (
    freeze_v2_fact_input,
    source_gate_from_fact_observations,
)

DAILY_HISTORY_STATUS_KIND = "daily_history"

#: 市场基准分派（2026-11-27 修正）。
#:
#: 此前全链路只用 ``000001.SH`` 一个宽基：个股的市场档位、相对强度、板块同步
#: 判定全部按沪指口径衡量。这对深市/创业板/科创板标的是系统性失真——上证综指
#: 里科技权重极低，一只创业板的强势股"相对沪指"很强，但它的相对强度并不描述
#: 它所在的市场；反过来沪指走弱也会把创业板标的的档位一起压低。
#:
#: 分派规则只依赖标的自身归属，不需要人工判断，也不引入主观先验：
#: 创业板 → 399006、科创板 → 000688、深市主板 → 399001、其余（沪市）→ 000001。
#: 跨市场指数（如 881xxx.TI 行业指数）与 ETF 走各自后缀兜底，不强行归类。
# 真源已抽到 regime/market_benchmark.py，供只读 dashboard 共用同一分派规则。
# 这里 re-export，既有调用点与测试导入路径不变。
from panfeng.regime.market_benchmark import (  # noqa: E402
    DEFAULT_MARKET_BENCHMARK,
    market_benchmark_for,
)


#: Version of the derived-indicator snapshot computation.  Bump when a formula
#: or threshold changes so stored snapshots stay interpretable alongside the
#: code that produced them.
# 1.1.0 (2026-10-10): 结构分类器新增量化判据（base_building 不再持续新低+1.5% 带、
# compression_turn MA60 斜率放缓+双层黏合、breakdown 平台层级），历史快照按 1.0.0 口径保持可解释。
INDICATOR_SNAPSHOT_ALGORITHM_VERSION = "1.1.0"


def _snapshot_number(value: object) -> float | str | None:
    """Numeric columns must receive numbers or NULL, never the "unknown" text."""

    if value is None or value == "unknown":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


class _AutomationLoader(yaml.SafeLoader):
    """Dedicated loader that rejects duplicate mapping keys."""


def _construct_unique_mapping(
    loader: _AutomationLoader, node: yaml.nodes.MappingNode, deep: bool = False
) -> dict[Any, Any]:
    seen: set[Any] = set()
    for key_node, _ in node.value:
        if key_node.tag == "tag:yaml.org,2002:merge":
            raise ValueError("merge keys are unsupported in automation config")
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in seen
        except TypeError as exc:
            raise ValueError("automation config keys must be hashable scalars") from exc
        if duplicate:
            raise ValueError(f"duplicate key in automation config: {key}")
        seen.add(key)
    return loader.construct_mapping(node, deep=deep)


_AutomationLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


#: 结构阈值可按交易板块覆写（board_of 的交易所层级，不是行业板块）。
_STRUCTURE_BOARD_KEYS = frozenset({"main", "gem", "star", "bse"})


@dataclass(frozen=True)
class StructureParameters:
    """结构判据的配置口径（P2-1 参数管道第一批）。

    默认值是 `STRUCTURE_THRESHOLDS` 注册表里的生产口径；覆盖是**稀疏**的，
    且加载时逐键校验——拼错的阈值键在加载即报错，而不是在生产里静默走默认。
    解析按标的的交易板块（`board_of`）：不同板块波动特征不同（创业板 20% 涨跌停
    vs 主板 10%），同一套带宽/黏合阈值本来就是失真源。strategy registry 级
    参数绑定（StrategyDefinition 参数字段）属 P2-1 生命周期批次另行设计。
    """

    atr_window: int = 14
    threshold_overrides: Mapping[str, float] = dataclass_field(default_factory=dict)
    threshold_overrides_by_board: Mapping[str, Mapping[str, float]] = dataclass_field(
        default_factory=dict
    )

    def thresholds_for(self, symbol: str) -> dict[str, float]:
        """按标的解析最终阈值：注册表默认 ← 全局覆盖 ← 板块覆盖。"""

        board, _ = board_of(symbol)
        overrides = dict(self.threshold_overrides)
        overrides.update(self.threshold_overrides_by_board.get(board, {}))
        return {**STRUCTURE_THRESHOLDS, **overrides}


@dataclass(frozen=True)
class CandidatePoolConfig:
    """候选池附加观察开关（批次 47，v2.1 Step 7）。

    默认关闭。开启时 signal_input 从 ``data/screening/`` 读取前一交易日
    收盘后冻结的候选池工件，作为**附加观察池**出现在 payload 的
    ``candidate_pool_observation`` 字段——只观察，不生成 action、
    不进 watchlist、不参与风险预算（设计 §九-1 老大已拍板）。
    """

    enabled: bool = False
    screening_root: str = "data/screening"


@dataclass(frozen=True)
class AutomationConfig:
    history_lookback_calendar_days: int
    max_probe_candidates: int
    sector_by_symbol: Mapping[str, str]
    output_directory: Path
    # 显式行业标注（TODO 620）：symbol -> 四个粗行业标签之一。只用于选择
    # 研究问题/证伪模板（research.industry_template），绝不进入 setup 评分或
    # 硬动作；未标注的标的只是没有行业研究，不阻断核心价格结构设定。
    industry_by_symbol: Mapping[str, str] = dataclass_field(default_factory=dict)
    sector_proxy_by_index: Mapping[str, str] = dataclass_field(default_factory=dict)
    core_symbols_by_sector: Mapping[str, tuple[str, ...]] = dataclass_field(
        default_factory=dict
    )
    portfolio: PortfolioBinding | None = None
    structure_parameters: StructureParameters = dataclass_field(
        default_factory=StructureParameters
    )
    candidate_pool: CandidatePoolConfig = dataclass_field(
        default_factory=CandidatePoolConfig
    )


def _local_override_path(config_path: Path) -> Path:
    return config_path.with_name(f"{config_path.stem}.local{config_path.suffix}")


def _merge_local_override(
    config_path: Path,
    data: dict[str, Any],
    *,
    local_path: str | Path | None,
) -> dict[str, Any]:
    """Overlay a sibling ``*.local.yaml`` when one exists.

    The published config must stay free of live account bindings (a fresh
    checkout has no account to read), yet development and paper trading need one.
    This is the seam: overrides live in a file that is never committed, and their
    absence must leave the published data byte-for-byte unchanged.
    """

    if local_path is None:
        candidate = _local_override_path(config_path)
    else:
        candidate = Path(local_path)
        if not candidate.is_absolute():
            candidate = config_path.parent / candidate

    if not candidate.is_file():
        return data

    override = _read_automation_yaml(candidate)
    merged = dict(data)
    merged.update(override)
    return merged


def load_automation_config(
    path: str | Path,
    *,
    watchlist: Mapping[str, list[str]],
    project_root: str | Path | None = None,
    local_path: str | Path | None = None,
) -> AutomationConfig:
    root = Path(project_root or Path(__file__).resolve().parents[2]).resolve()
    config_path = Path(path)
    if not config_path.is_absolute():
        config_path = (root / config_path).resolve()
    data = _read_automation_yaml(config_path)
    data = _merge_local_override(config_path, data, local_path=local_path)
    required_keys = {
        "history_lookback_calendar_days",
        "max_probe_candidates",
        "output_directory",
        "sector_by_symbol",
    }
    optional_keys = {
        "sector_proxy_by_index",
        "core_symbols_by_sector",
        "industry_by_symbol",
        "portfolio",
        "structure_parameters",
        "candidate_pool",
    }
    missing = sorted(required_keys - data.keys())
    if missing:
        raise ValueError(
            f"automation config is missing required keys: {', '.join(missing)}"
        )
    unknown = sorted(set(data) - required_keys - optional_keys)
    if unknown:
        raise ValueError(
            f"automation config has unsupported keys: {', '.join(unknown)}"
        )

    watchlist_symbols = {
        symbol.thscode: symbol for symbol in flatten_watchlist(dict(watchlist))
    }
    sector_indices = {
        symbol.thscode
        for symbol in flatten_watchlist(
            {"sector_indices": list(watchlist.get("sector_indices", []))}
        )
    }
    sector_by_symbol = _validate_sector_mapping(
        data["sector_by_symbol"],
        watchlist_symbols=watchlist_symbols,
        sector_indices=sector_indices,
    )
    industry_by_symbol = _validate_industry_mapping(
        data.get("industry_by_symbol", {}),
        watchlist_symbols=watchlist_symbols,
    )
    sector_proxy_by_index = _validate_sector_proxies(
        data.get("sector_proxy_by_index", {}),
        sector_indices=sector_indices,
    )
    core_symbols_by_sector = _validate_core_symbols(
        data.get("core_symbols_by_sector", {}),
        sector_indices=sector_indices,
    )
    return AutomationConfig(
        history_lookback_calendar_days=_positive_int(
            data["history_lookback_calendar_days"],
            field="history_lookback_calendar_days",
        ),
        max_probe_candidates=_non_negative_int(
            data["max_probe_candidates"],
            field="max_probe_candidates",
        ),
        sector_by_symbol=MappingProxyType(dict(sector_by_symbol)),
        output_directory=_resolve_output_directory(
            data["output_directory"], project_root=root
        ),
        industry_by_symbol=MappingProxyType(dict(industry_by_symbol)),
        sector_proxy_by_index=MappingProxyType(dict(sector_proxy_by_index)),
        core_symbols_by_sector=MappingProxyType(dict(core_symbols_by_sector)),
        portfolio=parse_portfolio_binding(
            data.get("portfolio"), sector_by_symbol=sector_by_symbol
        ),
        structure_parameters=_validate_structure_parameters(
            data.get("structure_parameters", {})
        ),
        candidate_pool=_validate_candidate_pool(data.get("candidate_pool", {})),
    )


def _validate_candidate_pool(value: Any) -> CandidatePoolConfig:
    if value is None:
        return CandidatePoolConfig()
    if not isinstance(value, Mapping):
        raise ValueError("candidate_pool must be a mapping")
    unknown = sorted(set(value) - {"enabled", "screening_root"})
    if unknown:
        raise ValueError(f"candidate_pool has unsupported keys: {', '.join(unknown)}")
    enabled = value.get("enabled", False)
    if not isinstance(enabled, bool):
        raise ValueError("candidate_pool.enabled must be a boolean")
    root = value.get("screening_root", "data/screening")
    if not isinstance(root, str) or not root.strip():
        raise ValueError("candidate_pool.screening_root must be a non-empty string")
    return CandidatePoolConfig(enabled=enabled, screening_root=root.strip())


def _validate_threshold_overrides(
    value: Any,
    *,
    field: str,
) -> dict[str, float]:
    """阈值覆盖逐键校验：未知键、非有限数值都是加载期错误。"""

    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be a mapping of threshold overrides")
    unknown = sorted(set(value) - set(STRUCTURE_THRESHOLDS))
    if unknown:
        raise ValueError(
            f"{field} has unsupported threshold keys: {', '.join(unknown)}"
        )
    resolved: dict[str, float] = {}
    for key, raw in value.items():
        number = (
            raw if isinstance(raw, (int, float)) and not isinstance(raw, bool) else None
        )
        if number is None or not math.isfinite(float(number)):
            raise ValueError(f"{field}.{key} must be a finite number")
        resolved[str(key)] = float(number)
    return resolved


def _validate_structure_parameters(value: Any) -> StructureParameters:
    """structure_parameters 段校验：默认口径 + 稀疏覆盖，加载即 fail-fast。"""

    if value is None:
        return StructureParameters()
    if not isinstance(value, Mapping):
        raise ValueError("structure_parameters must be a mapping")
    unknown = sorted(
        set(value)
        - {"atr_window", "threshold_overrides", "threshold_overrides_by_board"}
    )
    if unknown:
        raise ValueError(
            f"structure_parameters has unsupported keys: {', '.join(unknown)}"
        )
    atr_window = _positive_int(
        value.get("atr_window", 14),
        field="structure_parameters.atr_window",
    )
    overrides = _validate_threshold_overrides(
        value.get("threshold_overrides", {}),
        field="structure_parameters.threshold_overrides",
    )
    by_board_raw = value.get("threshold_overrides_by_board", {})
    if not isinstance(by_board_raw, Mapping):
        raise ValueError(
            "structure_parameters.threshold_overrides_by_board must be a mapping"
        )
    unknown_boards = sorted(set(by_board_raw) - _STRUCTURE_BOARD_KEYS)
    if unknown_boards:
        raise ValueError(
            "structure_parameters.threshold_overrides_by_board has unsupported "
            f"board keys: {', '.join(unknown_boards)}"
        )
    by_board = {
        str(board): _validate_threshold_overrides(
            table,
            field=f"structure_parameters.threshold_overrides_by_board.{board}",
        )
        for board, table in by_board_raw.items()
    }
    return StructureParameters(
        atr_window=atr_window,
        threshold_overrides=MappingProxyType(dict(overrides)),
        threshold_overrides_by_board=MappingProxyType(
            {board: MappingProxyType(dict(table)) for board, table in by_board.items()}
        ),
    )


def _validate_sector_proxies(
    value: object,
    *,
    sector_indices: set[str],
) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise ValueError("sector_proxy_by_index must be a mapping")
    result: dict[str, str] = {}
    for raw_sector, raw_declaration in value.items():
        sector = canonical_thscode(str(raw_sector))
        if sector not in sector_indices:
            raise ValueError("sector proxy key must come from sector_indices")
        if sector in result:
            raise ValueError("normalized duplicate sector proxy key")
        proxy = _confirmation_symbol(
            raw_declaration,
            expected_asset_type="etf",
            field="sector proxy",
        )
        result[sector] = proxy
    return result


def _validate_core_symbols(
    value: object,
    *,
    sector_indices: set[str],
) -> dict[str, tuple[str, ...]]:
    if not isinstance(value, Mapping):
        raise ValueError("core_symbols_by_sector must be a mapping")
    result: dict[str, tuple[str, ...]] = {}
    for raw_sector, raw_symbols in value.items():
        sector = canonical_thscode(str(raw_sector))
        if sector not in sector_indices:
            raise ValueError("core symbol key must come from sector_indices")
        if not isinstance(raw_symbols, list) or not raw_symbols:
            raise ValueError("core symbols must be a non-empty list")
        if sector in result:
            raise ValueError("normalized duplicate core symbol key")
        symbols = tuple(
            _confirmation_symbol(
                item,
                expected_asset_type="stock",
                field="core symbol",
            )
            for item in raw_symbols
        )
        result[sector] = tuple(dict.fromkeys(symbols))
    return result


def _confirmation_symbol(
    value: object,
    *,
    expected_asset_type: str,
    field: str,
) -> str:
    if not isinstance(value, Mapping) or set(value) != {"symbol", "asset_type"}:
        raise ValueError(f"{field} must declare symbol and asset_type")
    raw_symbol = value.get("symbol")
    asset_type = value.get("asset_type")
    if not isinstance(raw_symbol, str):
        raise ValueError(f"{field} symbol must be a string")
    symbol = canonical_thscode(raw_symbol)
    if not symbol.endswith((".SH", ".SZ")):
        raise ValueError(f"{field} must use an SH/SZ symbol")
    if asset_type != expected_asset_type:
        label = "ETF" if expected_asset_type == "etf" else "stock"
        raise ValueError(f"{field} asset_type must be {label}")
    return symbol


def _read_automation_yaml(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            value = yaml.load(handle, Loader=_AutomationLoader) or {}
    except yaml.YAMLError as exc:
        raise ValueError("invalid automation configuration: YAML parse error") from exc
    if not isinstance(value, dict):
        raise ValueError("invalid automation configuration: expected a mapping")
    if not all(isinstance(key, str) for key in value):
        raise ValueError("automation config keys must be strings")
    return value


def _validate_sector_mapping(
    value: Any,
    *,
    watchlist_symbols: Mapping[str, Symbol],
    sector_indices: set[str],
) -> dict[str, str]:
    if not isinstance(value, Mapping) or not value:
        raise ValueError("sector_by_symbol must be a non-empty mapping")
    normalized: dict[str, str] = {}
    for raw_symbol, raw_sector in value.items():
        if not isinstance(raw_symbol, str):
            raise ValueError("sector_by_symbol keys must be strings")
        symbol_code = canonical_thscode(raw_symbol)
        if symbol_code in normalized:
            raise ValueError(
                f"normalized duplicate symbol in sector_by_symbol: {symbol_code}"
            )
        watchlist_symbol = watchlist_symbols.get(symbol_code)
        if watchlist_symbol is None:
            raise ValueError(f"mapped symbol must exist in watchlist: {symbol_code}")
        if watchlist_symbol.asset_type not in {"stock", "etf"}:
            raise ValueError("sector_by_symbol keys must be stock or etf symbols")
        if not isinstance(raw_sector, str):
            raise ValueError(
                f"sector_by_symbol value must be a sector index symbol: {raw_symbol}"
            )
        sector_code = canonical_thscode(raw_sector)
        if not sector_code.endswith(".TI"):
            raise ValueError(
                f"sector_by_symbol value must be a sector index symbol: {raw_symbol}"
            )
        if sector_code not in sector_indices:
            raise ValueError(
                f"sector_by_symbol value must come from watchlist sector_indices: {sector_code}"
            )
        normalized[symbol_code] = sector_code
    return normalized


def _validate_industry_mapping(
    value: Any,
    *,
    watchlist_symbols: Mapping[str, Symbol],
) -> dict[str, str]:
    """显式行业标注校验（TODO 620）。

    key 必须是 watchlist 里的 stock/etf；value 必须是 ``research`` 的四个粗
    行业标签之一。空/缺失是合法的（该标的 simply 没有行业研究），与
    ``sector_by_symbol`` 的"非空"要求不同——行业研究是可选增强，不是必需映射。
    """

    from panfeng.research import INDUSTRY_RESEARCH_TEMPLATES

    allowed = set(INDUSTRY_RESEARCH_TEMPLATES)
    if not isinstance(value, Mapping):
        raise ValueError("industry_by_symbol must be a mapping")
    normalized: dict[str, str] = {}
    for raw_symbol, raw_industry in value.items():
        if not isinstance(raw_symbol, str):
            raise ValueError("industry_by_symbol keys must be strings")
        symbol_code = canonical_thscode(raw_symbol)
        if symbol_code in normalized:
            raise ValueError(
                f"normalized duplicate symbol in industry_by_symbol: {symbol_code}"
            )
        watchlist_symbol = watchlist_symbols.get(symbol_code)
        if watchlist_symbol is None:
            raise ValueError(f"mapped symbol must exist in watchlist: {symbol_code}")
        if watchlist_symbol.asset_type not in {"stock", "etf"}:
            raise ValueError("industry_by_symbol keys must be stock or etf symbols")
        if not isinstance(raw_industry, str):
            raise ValueError(
                f"industry_by_symbol value must be an industry tag: {raw_symbol}"
            )
        tag = raw_industry.strip().lower()
        if tag not in allowed:
            raise ValueError(
                "industry_by_symbol value must be one of "
                f"{sorted(allowed)}: {raw_symbol}"
            )
        normalized[symbol_code] = tag
    return normalized


def _positive_int(value: Any, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field} must be a positive integer")
    return value


def _non_negative_int(value: Any, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _resolve_output_directory(value: Any, *, project_root: Path) -> Path:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError("output_directory must be a non-empty string")
    if value.startswith("~"):
        raise ValueError("output_directory must stay inside the project root")
    candidate = Path(value)
    if (
        "\\" in value
        or value == "."
        or value.startswith("./")
        or value.startswith(".\\")
        or any(part in {"..", "."} for part in candidate.parts)
    ):
        raise ValueError("output_directory must stay inside the project root")
    resolved = (
        candidate.resolve()
        if candidate.is_absolute()
        else (project_root / candidate).resolve()
    )
    try:
        resolved.relative_to(project_root)
    except ValueError as exc:
        raise ValueError("output_directory must stay inside the project root") from exc
    return resolved


def _candidate_pool_observation(
    *,
    config: AutomationConfig,
    root: Path,
    requested_date: date,
) -> dict[str, Any] | None:
    """批次 47：读取最近交易日冻结候选池工件，作为附加观察池。

    开关关闭 → ``None``（payload 不携带任何候选池字段，主链零变化）。
    开启时工件缺失 / 拒绝载入 / as_of 过期 → 显式降级状态，绝不阻断主链、
    绝不伪造成员。``as_of`` 必须恰为最近交易日：冻结工件是"前一收盘后"
    生成，早于它的工件已过时，晚于它的是未来函数。
    """

    if not config.candidate_pool.enabled:
        return None
    from panfeng.data.trading_calendar import previous_trading_day
    from panfeng.screening.pool import (
        CandidatePoolBlockedError,
        load_pool_artifact,
        pool_artifact_name,
        validate_pool_is_observation_only,
    )

    expected_as_of = previous_trading_day(requested_date)
    if expected_as_of is None:
        return {"status": "unavailable", "reason": "no_previous_trading_day"}
    screening_root = Path(config.candidate_pool.screening_root)
    if not screening_root.is_absolute():
        screening_root = root / screening_root
    path = screening_root / pool_artifact_name(expected_as_of)
    if not path.is_file():
        return {
            "status": "unavailable",
            "reason": "pool_artifact_missing",
            "expected_as_of": expected_as_of.isoformat(),
        }
    try:
        payload = load_pool_artifact(path)
        validate_pool_is_observation_only(payload)
    except (OSError, ValueError, CandidatePoolBlockedError) as exc:
        return {
            "status": "unavailable",
            "reason": f"pool_artifact_rejected: {exc}",
            "expected_as_of": expected_as_of.isoformat(),
        }
    members: list[Any] = (
        payload["members"] if isinstance(payload.get("members"), list) else []
    )
    if payload.get("status") != "complete":
        return {
            "status": "blocked",
            "reason": str(payload.get("blocked_reason") or "pool_blocked"),
            "as_of": expected_as_of.isoformat(),
        }
    return {
        "status": "attached",
        "as_of": expected_as_of.isoformat(),
        "universe_manifest_digest": payload.get("universe_manifest_digest"),
        "member_count": len(members),
        "members": members,
    }


def build_signal_input(
    db_path: str | Path,
    *,
    run_id: str,
    trade_date: str,
    generated_at: datetime,
    mode: str,
    watchlist: Mapping[str, list[str]],
    config: AutomationConfig,
    probe_paths: Sequence[str | Path] = (),
    project_root: str | Path | None = None,
    allow_universe_create: bool = False,
    watchlist_path: str | Path | None = None,
) -> dict[str, Any]:
    requested_date = _iso_trade_date(trade_date)
    root = Path(project_root or Path(db_path).resolve().parent).resolve()
    watchlist_symbols = {
        symbol.thscode: symbol for symbol in flatten_watchlist(dict(watchlist))
    }
    sector_indices = {
        symbol.thscode
        for symbol in flatten_watchlist(
            {"sector_indices": list(watchlist.get("sector_indices", []))}
        )
    }
    probe_artifacts, probe_error_reason = _load_probe_artifacts(
        probe_paths, trade_date=requested_date
    )
    validated_sector_by_symbol = _validate_sector_mapping(
        config.sector_by_symbol,
        watchlist_symbols=watchlist_symbols,
        sector_indices=sector_indices,
    )
    validated_industry_by_symbol = _validate_industry_mapping(
        config.industry_by_symbol,
        watchlist_symbols=watchlist_symbols,
    )
    technology_holdings = {
        normalize_thscode(raw, "stock").thscode
        for raw in watchlist.get("technology_holdings", [])
    }

    with DuckDBStore(db_path) as store:
        # 板块 core probe 代表股：从真实成分表按截至当日的成交额派生。
        # 11-05 后配置里每板块只有 watchlist 自己那只票，排除自身后为空，
        # sector_sync 因此在 BREAKOUT_FOLLOW（required）里恒 unknown。
        # 这里只提供候选代码，实际证据仍要求同日、同窗口、双源 probe 工件。
        derived_core_by_sector = select_sector_core_probes(
            store,
            sector_codes=tuple(
                dict.fromkeys(
                    [
                        *validated_sector_by_symbol.values(),
                        *config.core_symbols_by_sector,
                    ]
                )
            ),
            excluded_codes=set(watchlist_symbols),
            as_of=requested_date,
        )
        # 数据锚点：preopen 用上一交易日（盘前拿不到当天已完成日线），
        # intraday/close 锚运行日本身，行为不变。
        if mode == "preopen":
            anchor_date = _preopen_anchor_date(
                store, requested_date=requested_date, checked_at=generated_at
            )
        else:
            anchor_date = requested_date
        benchmark_adjust = _preferred_adjust(
            store,
            DEFAULT_MARKET_BENCHMARK,
            DAILY_HISTORY_STATUS_KIND,
            table="index_daily_bars",
            trade_date=anchor_date,
            checked_at=generated_at,
        )
        benchmark_history = _history_frame(
            store,
            table="index_daily_bars",
            thscode=DEFAULT_MARKET_BENCHMARK,
            trade_date=anchor_date,
            adjust=benchmark_adjust,
            checked_at=generated_at,
        )
        _exact_feature_row(benchmark_history, anchor_date, DEFAULT_MARKET_BENCHMARK)
        history_slices = {
            DEFAULT_MARKET_BENCHMARK: _history_slice_summary(benchmark_history),
        }
        time_context = _fact_time_context(
            requested_date=requested_date,
            mode=mode,
            generated_at=generated_at,
            benchmark_history=benchmark_history,
        )
        # 行锚点与事实锚点是两个概念，只有单锚点会话（preopen/close）才要求重合。
        # TimeContext.expected_data_date 描述"事实选取所期望的数据日期"——非 close
        # 会话恒为上一交易日（data/time_context.py）；而 intraday 的行锚点按设计文档
        # 是运行日本身（当日日线是未收盘的半成品种子，晚上的 close 轮会重抓覆盖）。
        # intraday 两者天然不等，2026-10-16 曾因画等号导致所有盘中轮必败。
        if (
            mode in _SINGLE_ANCHOR_SESSIONS
            and time_context.expected_data_date != anchor_date
        ):
            raise ValueError(
                "signal input anchor date does not match expected data date"
            )
        benchmark_features = build_features(benchmark_history.copy())
        _require_finite_fields(
            _exact_feature_row(
                benchmark_features, anchor_date, DEFAULT_MARKET_BENCHMARK
            ),
            symbol=DEFAULT_MARKET_BENCHMARK,
            fields=("close", "ma20", "ma60"),
            context="market regime",
        )
        market_state = market_regime(benchmark_features.tail(1)).iloc[0]
        if market_state == "unavailable":
            raise ValueError(
                f"{DEFAULT_MARKET_BENCHMARK} history is insufficient for market regime"
            )

        # 多基准注册表。默认基准先入表，其余基准按需惰性加载：只含沪市标的的
        # run 只会读到一项，行为与单基准时代逐字一致；出现深市/创业板/科创板
        # 标的时才会多读一项，且只影响该标的自己的 market_regime 与
        # relative_strength，不改动任何 gate 的判定强度。
        benchmark_close_by_code: dict[str, pd.Series] = {
            DEFAULT_MARKET_BENCHMARK: benchmark_history.loc[
                :, ["trade_date", "close"]
            ].rename(columns={"close": "benchmark_close"})
        }
        benchmark_regime_by_code: dict[str, str] = {
            DEFAULT_MARKET_BENCHMARK: market_state
        }
        benchmark_adjust_by_code: dict[str, str] = {
            DEFAULT_MARKET_BENCHMARK: benchmark_adjust
        }

        def _ensure_market_benchmark(code: str) -> None:
            """Load a non-default benchmark once and memoise its regime."""

            if code in benchmark_regime_by_code:
                return
            adjust = _preferred_adjust(
                store,
                code,
                DAILY_HISTORY_STATUS_KIND,
                table="index_daily_bars",
                trade_date=anchor_date,
                checked_at=generated_at,
            )
            history = _history_frame(
                store,
                table="index_daily_bars",
                thscode=code,
                trade_date=anchor_date,
                adjust=adjust,
                checked_at=generated_at,
            )
            _exact_feature_row(history, anchor_date, code)
            history_slices[code] = _history_slice_summary(history)
            features = build_features(history.copy())
            _require_finite_fields(
                _exact_feature_row(features, anchor_date, code),
                symbol=code,
                fields=("close", "ma20", "ma60"),
                context="market regime",
            )
            state = market_regime(features.tail(1)).iloc[0]
            if state == "unavailable":
                raise ValueError(f"{code} history is insufficient for market regime")
            benchmark_close_by_code[code] = history.loc[
                :, ["trade_date", "close"]
            ].rename(columns={"close": "benchmark_close"})
            benchmark_regime_by_code[code] = state
            benchmark_adjust_by_code[code] = adjust

        rows: list[dict[str, Any]] = []
        indicator_snapshot_rows: list[dict[str, Any]] = []
        required_facts: dict[str, tuple[Symbol, str, str]] = {
            DEFAULT_MARKET_BENCHMARK: (
                normalize_thscode(DEFAULT_MARKET_BENCHMARK, "index"),
                "hithink",
                benchmark_adjust,
            )
        }
        for raw_etf in watchlist.get("etfs", []):
            etf = classify_watchlist_group("etfs", raw_etf)
            etf_source = _preferred_history_source(
                store,
                etf.thscode,
                asset_type=etf.asset_type,
                checked_at=generated_at,
            )
            etf_adjust = _preferred_adjust(
                store,
                etf.thscode,
                DAILY_HISTORY_STATUS_KIND,
                table="fund_daily_bars",
                trade_date=anchor_date,
                source=etf_source,
                checked_at=generated_at,
            )
            etf_history = _history_frame(
                store,
                table="fund_daily_bars",
                thscode=etf.thscode,
                trade_date=anchor_date,
                adjust=etf_adjust,
                source=etf_source,
                checked_at=generated_at,
            )
            _exact_feature_row(etf_history, anchor_date, etf.thscode)
            history_slices[etf.thscode] = _history_slice_summary(etf_history)
            required_facts[etf.thscode] = (etf, etf_source, etf_adjust)
        for code, sector_code in validated_sector_by_symbol.items():
            symbol = watchlist_symbols.get(code)
            if symbol is None or symbol.asset_type not in {"stock", "etf"}:
                raise ValueError(
                    f"signal input mapping must reference a watchlist stock or etf: {code}"
                )
            bar_table = (
                "fund_daily_bars" if symbol.asset_type == "etf" else "daily_bars"
            )
            history_source = _preferred_history_source(
                store,
                code,
                asset_type=symbol.asset_type,
                checked_at=generated_at,
            )
            adjust = _preferred_adjust(
                store,
                code,
                DAILY_HISTORY_STATUS_KIND,
                table=bar_table,
                trade_date=anchor_date,
                source=history_source,
                checked_at=generated_at,
            )
            history = _history_frame(
                store,
                table=bar_table,
                thscode=code,
                trade_date=anchor_date,
                adjust=adjust,
                source=history_source,
                checked_at=generated_at,
            )
            history_slices[code] = _history_slice_summary(history)
            # 相对强度与市场档位都按标的自身归属的市场基准衡量：创业板的股票
            # 与沪指的股票"相对强度"必须各自描述它们所在的市场。
            row_benchmark = market_benchmark_for(code)
            _ensure_market_benchmark(row_benchmark)
            aligned_history = history.merge(
                benchmark_close_by_code[row_benchmark], on="trade_date", how="left"
            )
            features = build_features(aligned_history.copy())
            features["prior_high_20"] = (
                pd.to_numeric(features["close"], errors="coerce")
                .shift(1)
                .rolling(20, min_periods=20)
                .max()
            )
            # 批次 39（TODO 734/735）：前日 20 日收盘低点——"低点不再下移"与
            # "持续创新低"两个判据的点时序输入（与 prior_high_20 同款 shift 口径）。
            features["low_20_prev"] = (
                pd.to_numeric(features["close"], errors="coerce")
                .shift(1)
                .rolling(20, min_periods=20)
                .min()
            )
            feature_row = _exact_feature_row(features, anchor_date, code)
            structure_snapshot = build_structure_feature_snapshot(
                history,
                daily_provenance=(f"fact:{code}:{anchor_date.isoformat()}",),
            )
            # 日内 VWAP（TODO 552）真实分钟线：单源读取，缺失时传 None，由
            # _extended_indicator_fields 按约定只留状态不补读数。
            _minute_source, minute_frame = store.read_minute_bars(
                thscode=code, trade_date=anchor_date.isoformat()
            )
            extended_fields = _extended_indicator_fields(
                history,
                code=code,
                data_date=anchor_date.isoformat(),
                adjust=adjust,
                source=history_source,
                atr_window=config.structure_parameters.atr_window,
                benchmark_close=aligned_history["benchmark_close"]
                if "benchmark_close" in aligned_history.columns
                else None,
                minute_bars=minute_frame,
            )
            close_value = _json_number(feature_row.get("close"))
            ma20_value = _json_number(feature_row.get("ma20"))
            ma5_value = _json_number(feature_row.get("ma5"))
            low20_value = _json_number(feature_row.get("low_20"))
            structure_trigger = (
                max(value for value in (ma5_value, ma20_value) if value is not None)
                if ma5_value is not None or ma20_value is not None
                else close_value
            )
            structure_invalidation = low20_value
            # P2-1 参数管道：本行结构判据的实际口径（注册表默认 ← 配置全局覆盖
            # ← 板块覆盖），随行留痕并传给分类器。
            row_thresholds = config.structure_parameters.thresholds_for(code)
            previous_snapshot = store.read_previous_indicator_snapshot(
                thscode=code, before_date=anchor_date.isoformat()
            )
            _require_finite_fields(
                feature_row,
                symbol=code,
                fields=(
                    "close",
                    "low",
                    "ma5",
                    "ma20",
                    "ma60",
                    "rsi6",
                    "rsi14",
                    "volume_ratio_5",
                    "volume_5_vs_prev5_ratio",
                    "distance_ma5_pct",
                    "distance_ma20_pct",
                    "high_20",
                    "low_20",
                    "prior_high_20",
                    "relative_strength",
                ),
                context="signal input",
            )

            sector_adjust = _preferred_adjust(
                store,
                sector_code,
                DAILY_HISTORY_STATUS_KIND,
                table="index_daily_bars",
                trade_date=anchor_date,
                checked_at=generated_at,
            )
            sector_history = _history_frame(
                store,
                table="index_daily_bars",
                thscode=sector_code,
                trade_date=anchor_date,
                adjust=sector_adjust,
                checked_at=generated_at,
            )
            history_slices[sector_code] = _history_slice_summary(sector_history)
            # ⚠️ 板块指数的相对强度仍按默认基准（沪指）衡量，这是**有意保留的
            # 既有口径**，不是疏漏：881xxx 行业指数成分股跨沪深两市，没有单一
            # "归属交易所"，按标的归属分派不适用。改它需要成分股权重数据，
            # 属于新增数据依赖，不在本次修正范围。
            # 影响面：``classify_sector_stage`` 确实读 relative_strength
            # （right_side_confirmed 要 >0、pre_launch 要 >=0），所以这个选择
            # 会影响板块档位。当前等价于单基准时代的行为，未引入回归。
            sector_aligned = sector_history.merge(
                benchmark_close_by_code[DEFAULT_MARKET_BENCHMARK],
                on="trade_date",
                how="left",
            )
            sector_features = build_features(sector_aligned.copy())
            sector_row = _exact_feature_row(sector_features, anchor_date, sector_code)
            _require_finite_fields(
                sector_row,
                symbol=sector_code,
                fields=("close", "ma5", "ma20", "relative_strength"),
                context="sector stage",
            )
            sector_state = sector_stage(sector_features.loc[[sector_row.name]]).iloc[0]
            if sector_state == "unavailable":
                raise ValueError(
                    f"{sector_code} history is insufficient for sector stage"
                )
            # 板块当日强度：与 ``sector_state`` 并列落库，供报告解释"档位为何
            # 还没转"。纯观测字段，不进入任何判定。
            sector_observation = _sector_strength_observation(
                sector_row, sector_features, anchor_date
            )
            core_codes = tuple(
                dict.fromkeys(
                    [
                        *config.core_symbols_by_sector.get(sector_code, ()),
                        *derived_core_by_sector.get(sector_code, ()),
                    ]
                )
            )
            sector_sync = evaluate_sector_sync(
                sector_code=sector_code,
                sector_stage=sector_state,
                sector_probe=_sector_probe_snapshot(
                    config.sector_proxy_by_index.get(sector_code),
                    requested_date,
                    probe_artifacts,
                ),
                core_probes=tuple(
                    snapshot
                    for core_code in core_codes
                    if core_code != code
                    for snapshot in (
                        _sector_probe_snapshot(
                            core_code,
                            requested_date,
                            probe_artifacts,
                        ),
                    )
                    if snapshot is not None
                ),
                expected_date=requested_date.strftime("%Y%m%d"),
            )

            required_facts[code] = (symbol, history_source, adjust)
            required_facts[sector_code] = (
                watchlist_symbols[sector_code],
                "hithink",
                sector_adjust,
            )

            daily_gate = _daily_row_gate(
                store,
                code,
                anchor_date,
                required_source=history_source,
                checked_at=time_context.checked_at,
            )
            intraday_gate = _intraday_row_gate(
                code,
                requested_date,
                probe_artifacts,
                probe_error_reason=probe_error_reason,
            )
            intraday_features = _intraday_features_from_artifacts(
                code,
                requested_date,
                probe_artifacts,
            )
            rows.append(
                {
                    "code": code,
                    "asset_type": symbol.asset_type,
                    "name": _row_name(store, code),
                    # 数据行的交易日 = 锚点日（preopen 下为上一交易日）；
                    # 运行标识走 artifact 根部的 trade_date / run_id。
                    "trade_date": anchor_date.isoformat(),
                    "bar_table": bar_table,
                    "source": history_source,
                    "adjust": adjust,
                    "sector_code": sector_code,
                    "industry_tag": validated_industry_by_symbol.get(code),
                    "technology_holding": code in technology_holdings,
                    "close": _json_number(feature_row.get("close")),
                    "low": _json_number(feature_row.get("low")),
                    "ma5": _json_number(feature_row.get("ma5")),
                    "ma10": _feature_value(structure_snapshot, "ma10"),
                    "ma20": _json_number(feature_row.get("ma20")),
                    "ma60": _json_number(feature_row.get("ma60")),
                    "rsi6": _json_number(feature_row.get("rsi6")),
                    "rsi14": _json_number(feature_row.get("rsi14")),
                    "volume_ratio_5": _json_number(feature_row.get("volume_ratio_5")),
                    # 绝对 5 日均量（股数）：流动性参与率上限的证据输入。
                    "volume_ma5": _json_number(feature_row.get("volume_ma5")),
                    "volume_5_vs_prev5_ratio": _json_number(
                        feature_row.get("volume_5_vs_prev5_ratio")
                    ),
                    "distance_ma5_pct": _json_number(
                        feature_row.get("distance_ma5_pct")
                    ),
                    "distance_ma20_pct": _json_number(
                        feature_row.get("distance_ma20_pct")
                    ),
                    "high_20": _json_number(feature_row.get("high_20")),
                    "low_20": _json_number(feature_row.get("low_20")),
                    "prior_high_20": _json_number(feature_row.get("prior_high_20")),
                    "relative_strength": _json_number(
                        feature_row.get("relative_strength")
                    ),
                    "volume_price_state": _volume_price_state(feature_row),
                    "pressure": _json_number(feature_row.get("prior_high_20")),
                    "sector_sync": (
                        True
                        if sector_sync.status == "synchronized"
                        else False
                        if sector_sync.status == "not_synchronized"
                        else "unknown"
                    ),
                    "sector_sync_status": sector_sync.status,
                    "sector_sync_reason_codes": list(sector_sync.reason_codes),
                    "sector_sync_evidence_refs": list(sector_sync.evidence_refs),
                    **intraday_features,
                    **extended_fields,
                    "ma5_slope_pct_5d": _feature_value(
                        structure_snapshot, "ma5_slope_pct_5d"
                    ),
                    "ma10_slope_pct_5d": _feature_value(
                        structure_snapshot, "ma10_slope_pct_5d"
                    ),
                    "ma20_slope_pct_5d": _feature_value(
                        structure_snapshot, "ma20_slope_pct_5d"
                    ),
                    "ma60_slope_pct_5d": _feature_value(
                        structure_snapshot, "ma60_slope_pct_5d"
                    ),
                    "ma_convergence_score": _feature_value(
                        structure_snapshot, "ma_convergence_score"
                    ),
                    "ma5_ma20_cross": _feature_value(
                        structure_snapshot, "ma5_ma20_cross"
                    ),
                    "ma20_ma60_cross": _feature_value(
                        structure_snapshot, "ma20_ma60_cross"
                    ),
                    "structure_provenance": list(structure_snapshot["ma5"].provenance),
                    "structure_trigger_price": structure_trigger,
                    "invalidation_price": structure_invalidation,
                    # 口径随行留痕：冻结工件自描述，v2 重投影从行读回同一套
                    # 阈值，持久化快照与报告的阶段永不漂移。
                    "structure_thresholds": row_thresholds,
                    # 该行自己的市场档位：按标的归属基准判定，而不是全市场一刀切。
                    "market_regime": benchmark_regime_by_code[row_benchmark],
                    "market_benchmark": row_benchmark,
                    "sector_stage": sector_state,
                    # 板块当日强度观测（不参与判定），让"档位滞后"可被解释。
                    **sector_observation,
                    "previous_structure_stage": (
                        previous_snapshot.get("structure_stage")
                        if previous_snapshot
                        else None
                    ),
                    "previous_structure_transition": (
                        previous_snapshot.get("structure_transition")
                        if previous_snapshot
                        else None
                    ),
                    "previous_structure_trade_date": (
                        str(previous_snapshot.get("trade_date"))
                        if previous_snapshot
                        else None
                    ),
                    # 分类器判据所需的序列级输入（TODO 183/184/188）：
                    # breakdown 平台层级要前日收盘判"无法站回"，
                    # compression_turn 的 MA60 放缓要前日斜率。
                    "previous_close": (
                        _snapshot_number(previous_snapshot.get("close"))
                        if previous_snapshot
                        else None
                    ),
                    "ma60_slope_pct_5d_prev": (
                        _snapshot_number(previous_snapshot.get("ma60_slope_pct_5d"))
                        if previous_snapshot
                        else None
                    ),
                    # 批次 39（TODO 734/735）输入：前日 MA5 / RSI14（快照持久化
                    # 值，point-in-time 安全）与前日 20 日收盘低点。
                    "ma5_prev": (
                        _snapshot_number(previous_snapshot.get("ma5"))
                        if previous_snapshot
                        else None
                    ),
                    "rsi14_prev": (
                        _snapshot_number(previous_snapshot.get("rsi14"))
                        if previous_snapshot
                        else None
                    ),
                    "invalidation_price_prev": _json_number(
                        feature_row.get("low_20_prev")
                    ),
                    "gates": {
                        "daily": daily_gate,
                        "intraday": intraday_gate,
                    },
                }
            )
            latest_row = rows[-1]
            previous_stage = latest_row["previous_structure_stage"]
            structure_decision = classify_structure(
                latest_row,
                previous_stage=None
                if previous_stage in (None, "unknown")
                else previous_stage,
                previous_transition=latest_row["previous_structure_transition"],
                previous_trade_date=latest_row["previous_structure_trade_date"],
                thresholds=row_thresholds,
            )
            # TODO 189 序列级证据（2026-10-12）：连续加速、高位分歧与尾盘抢筹
            # 进入评级，证据缺失（None）时不参与——既有评级分布不变。
            latest_row["acceleration_risk"] = assess_acceleration_risk(
                distance_ma5_pct=feature_row.get("distance_ma5_pct"),
                rsi14=feature_row.get("rsi14"),
                bollinger_percent_b=extended_fields.get("bollinger_percent_b"),
                consecutive_expansion_days=_consecutive_distance_expansion_days(
                    features
                ),
                bearish_divergence=extended_fields.get("bearish_divergence"),
                divergence_grade=extended_fields.get("divergence_grade"),
                tail_volume_share=intraday_features.get("tail_volume_share"),
                last_vs_day_high_pct=intraday_features.get("last_vs_day_high_pct"),
            )
            # TODO 191 日内支撑分层（2026-10-14）：五层（VWAP/窗口 VWAP/
            # MA5-MA20/平台前高/成交密集区）各自三态，confirmed 必须由
            # "停止失速 + VWAP/成交量佐证"两族证据确认。随行冻结，v2 重投影
            # 从行读回同一评估；缺参考位的层缺席，缺证据不升 confirmed。
            latest_row["intraday_support"] = assess_intraday_support(
                price=close_value,
                vwap=intraday_features.get("intraday_vwap"),
                window_vwap=intraday_features.get("window_vwap"),
                ma5=ma5_value,
                ma20=ma20_value,
                platform_prior_high=_json_number(feature_row.get("prior_high_20")),
                dense_zone_low=latest_row.get("chip_dense_zone_low"),
                new_low_15m=intraday_features.get("new_low_15m"),
                new_low_30m=intraday_features.get("new_low_30m"),
                last_above_vwap=intraday_features.get("last_above_intraday_vwap"),
                volume_ratio_5=_json_number(feature_row.get("volume_ratio_5")),
            ).to_dict()
            # Persisted under the same classifier and the same previous state
            # the v2 pipeline will see, so the stored stage cannot drift from
            # the one reports publish.
            latest_row["indicator_structure_stage"] = structure_decision.stage.value
            latest_row["indicator_structure_transition"] = structure_decision.transition
            latest_row["indicator_structure_rule"] = structure_decision.winning_rule
            indicator_snapshot_rows.append(
                {
                    "thscode": code,
                    # 快照归属锚点日：与 close 轮同日快照同键（first-write-wins，
                    # preopen 先到也只是补位 close 漏跑；绝不能占运行日的槽位）。
                    "trade_date": anchor_date.isoformat(),
                    "algorithm_version": INDICATOR_SNAPSHOT_ALGORITHM_VERSION,
                    "session": mode,
                    "close": _snapshot_number(latest_row.get("close")),
                    "ma5": _snapshot_number(latest_row.get("ma5")),
                    "ma10": _snapshot_number(latest_row.get("ma10")),
                    "ma20": _snapshot_number(latest_row.get("ma20")),
                    "ma60": _snapshot_number(latest_row.get("ma60")),
                    "ma5_slope_pct_5d": _snapshot_number(
                        latest_row.get("ma5_slope_pct_5d")
                    ),
                    "ma10_slope_pct_5d": _snapshot_number(
                        latest_row.get("ma10_slope_pct_5d")
                    ),
                    "ma20_slope_pct_5d": _snapshot_number(
                        latest_row.get("ma20_slope_pct_5d")
                    ),
                    "ma60_slope_pct_5d": _snapshot_number(
                        latest_row.get("ma60_slope_pct_5d")
                    ),
                    "ma5_slope_state": slope_state(
                        latest_row.get("ma5_slope_pct_5d", "unknown"), window="ma5"
                    ),
                    "ma20_slope_state": slope_state(
                        latest_row.get("ma20_slope_pct_5d", "unknown"), window="ma20"
                    ),
                    "ma60_slope_state": slope_state(
                        latest_row.get("ma60_slope_pct_5d", "unknown"), window="ma60"
                    ),
                    "ma5_ma20_cross": latest_row.get("ma5_ma20_cross"),
                    "ma20_ma60_cross": latest_row.get("ma20_ma60_cross"),
                    "ma_convergence_score": _snapshot_number(
                        latest_row.get("ma_convergence_score")
                    ),
                    "distance_ma5_pct": _snapshot_number(
                        latest_row.get("distance_ma5_pct")
                    ),
                    "distance_ma20_pct": _snapshot_number(
                        latest_row.get("distance_ma20_pct")
                    ),
                    "distance_ma60_pct": _snapshot_number(
                        latest_row.get("distance_ma60_pct")
                    ),
                    "structure_stage": structure_decision.stage.value,
                    "structure_transition": structure_decision.transition,
                    "structure_rule": structure_decision.winning_rule,
                    "acceleration_risk": latest_row["acceleration_risk"],
                    # --- P2-2 扩展指标（与 009 的 MA/结构同表同纪律持久化）---
                    "macd_dif": _snapshot_number(latest_row.get("macd_dif")),
                    "macd_dea": _snapshot_number(latest_row.get("macd_dea")),
                    "macd_histogram": _snapshot_number(
                        latest_row.get("macd_histogram")
                    ),
                    "macd_cross": latest_row.get("macd_cross"),
                    "macd_above_zero_axis": latest_row.get("macd_above_zero_axis"),
                    "macd_histogram_state": latest_row.get("macd_histogram_state"),
                    "rsi6": _snapshot_number(latest_row.get("rsi6")),
                    "rsi14": _snapshot_number(latest_row.get("rsi14")),
                    "rsi_state": latest_row.get("rsi_state"),
                    "relative_strength": _snapshot_number(
                        latest_row.get("relative_strength")
                    ),
                    "macd_divergence_kind": latest_row.get("macd_divergence_kind"),
                    "rsi_divergence_kind": latest_row.get("rsi_divergence_kind"),
                    "relative_strength_divergence_kind": latest_row.get(
                        "relative_strength_divergence_kind"
                    ),
                    "extended_indicators_json": (
                        json.dumps(latest_row["extended_indicators"])
                        if latest_row.get("extended_indicators") is not None
                        else None
                    ),
                    # --- P2-3 筹码分布（与 009/010 同表同纪律持久化）---
                    "chip_status": latest_row.get("chip_status"),
                    "chip_source": latest_row.get("chip_source"),
                    "chip_adjustment_mode": latest_row.get("chip_adjustment_mode"),
                    "chip_algorithm_version": latest_row.get("chip_algorithm_version"),
                    "chip_input_digest": latest_row.get("chip_input_digest"),
                    "chip_price_low": _snapshot_number(
                        latest_row.get("chip_price_low")
                    ),
                    "chip_price_high": _snapshot_number(
                        latest_row.get("chip_price_high")
                    ),
                    "chip_dense_zone_low": _snapshot_number(
                        latest_row.get("chip_dense_zone_low")
                    ),
                    "chip_dense_zone_high": _snapshot_number(
                        latest_row.get("chip_dense_zone_high")
                    ),
                    "chip_dense_zone_share": _snapshot_number(
                        latest_row.get("chip_dense_zone_share")
                    ),
                    "chip_dense_zone_shift": latest_row.get("chip_dense_zone_shift"),
                    "chip_price_vs_dense_zone": latest_row.get(
                        "chip_price_vs_dense_zone"
                    ),
                    "chip_context_json": (
                        latest_row.get("chip_context_json")
                        if latest_row.get("chip_context_json") is not None
                        else None
                    ),
                    # --- P2-4 布林/VWAP/顶部结构/ATR/量价/VCP/锚定 VWAP ---
                    "bollinger_upper": _snapshot_number(
                        latest_row.get("bollinger_upper")
                    ),
                    "bollinger_lower": _snapshot_number(
                        latest_row.get("bollinger_lower")
                    ),
                    "bollinger_percent_b": _snapshot_number(
                        latest_row.get("bollinger_percent_b")
                    ),
                    "bollinger_middle": _snapshot_number(
                        latest_row.get("bollinger_middle")
                    ),
                    "bollinger_bandwidth": _snapshot_number(
                        latest_row.get("bollinger_bandwidth")
                    ),
                    "bollinger_bandwidth_state": latest_row.get(
                        "bollinger_bandwidth_state"
                    ),
                    "bollinger_ride_upper_days": latest_row.get(
                        "bollinger_ride_upper_days"
                    ),
                    "bollinger_outside_band": latest_row.get("bollinger_outside_band"),
                    "vwap_20": _snapshot_number(latest_row.get("vwap_20")),
                    "vwap_distance_pct": _snapshot_number(
                        latest_row.get("vwap_distance_pct")
                    ),
                    "top_structure": latest_row.get("top_structure"),
                    "top_structure_position": latest_row.get("top_structure_position"),
                    "top_structure_volume_ratio": _snapshot_number(
                        latest_row.get("top_structure_volume_ratio")
                    ),
                    "high_volume_stalling": latest_row.get("high_volume_stalling"),
                    "atr": _snapshot_number(latest_row.get("atr")),
                    "atr_pct": _snapshot_number(latest_row.get("atr_pct")),
                    "volume_price_state": latest_row.get("volume_price_state"),
                    "vcp_clues_met": latest_row.get("vcp_clues_met"),
                    "vcp_ma_convergence": latest_row.get("vcp_ma_convergence"),
                    "vcp_bollinger_squeeze": latest_row.get("vcp_bollinger_squeeze"),
                    "vcp_range_contraction": latest_row.get("vcp_range_contraction"),
                    "vcp_volume_contraction": latest_row.get("vcp_volume_contraction"),
                    "vcp_breakout_moderate_volume": latest_row.get(
                        "vcp_breakout_moderate_volume"
                    ),
                    "anchored_vwap": _snapshot_number(latest_row.get("anchored_vwap")),
                    "anchored_vwap_kind": latest_row.get("anchored_vwap_kind"),
                    "anchored_vwap_date": latest_row.get("anchored_vwap_date"),
                    "anchored_vwap_distance_pct": _snapshot_number(
                        latest_row.get("anchored_vwap_distance_pct")
                    ),
                }
            )

        # Persist the derived indicator snapshots so the next trading day can
        # read the previous stage (stage_confirmed) and the previous MA60
        # slope (deceleration).  First write per (symbol, date, version) wins.
        store.record_indicator_snapshots(
            indicator_snapshot_rows, computed_at=generated_at
        )

        # 多基准同样需要 point-in-time fact：少写一个，source gate 就会把该
        # 基准当作"未取证"而静默跳过，档位判定就退回单基准的旧口径。
        for benchmark_code, benchmark_adjust_value in sorted(
            benchmark_adjust_by_code.items()
        ):
            if benchmark_code in required_facts:
                continue
            required_facts[benchmark_code] = (
                normalize_thscode(benchmark_code, "index"),
                "hithink",
                benchmark_adjust_value,
            )

        facts = store.read_fact_provenance_as_of(
            thscodes=tuple(required_facts),
            data_date=time_context.expected_data_date,
            checked_at=time_context.checked_at,
        )
        selected_facts = []
        for thscode, (symbol, source, adjust) in sorted(required_facts.items()):
            matches = [
                fact
                for fact in facts
                if fact.thscode == thscode
                and fact.data_kind == DAILY_HISTORY_STATUS_KIND
                and fact.source == source
                and fact.effective_adjust == adjust
            ]
            if len(matches) != 1:
                raise ValueError(
                    f"{thscode} point-in-time fact provenance is missing or ambiguous"
                )
            fact = matches[0]
            if fact.asset_type != symbol.asset_type:
                raise ValueError(f"{thscode} point-in-time fact asset type mismatch")
            selected_facts.append(fact)

        universe_manifest = _point_in_time_universe_manifest(
            run_id=run_id,
            requested_date=requested_date,
            watchlist=watchlist,
            required_facts=required_facts,
            watchlist_path=watchlist_path,
            project_root=root,
        )
        persisted_universe = store.read_universe_snapshot(requested_date)
        if persisted_universe is None:
            if not allow_universe_create:
                raise ValueError(
                    "historical point-in-time universe snapshot is missing"
                )
            store.write_universe_snapshot(universe_manifest)
            persisted_universe = store.read_universe_snapshot(requested_date)
            if persisted_universe is None:
                raise ValueError("point-in-time universe snapshot was not persisted")
        else:
            store.write_universe_snapshot(universe_manifest)
        source_observations = tuple(
            _source_observation_payload(
                fact=fact,
                observation=_observation_for_frozen_fact(
                    store,
                    fact=fact,
                    checked_at=time_context.checked_at,
                ),
            )
            for fact in selected_facts
        )
        source_gate = source_gate_from_fact_observations(
            facts=tuple(selected_facts),
            observations=source_observations,
            trade_date=requested_date.isoformat(),
            mode=mode,
            checked_at=time_context.checked_at,
        )
        frozen_fact_input = freeze_v2_fact_input(
            run_id=run_id,
            trade_date=requested_date.isoformat(),
            time_context=time_context,
            universe_manifest=persisted_universe,
            facts=tuple(selected_facts),
            history_slices=history_slices,
            source_gate=source_gate,
            source_observations=source_observations,
            project_root=root,
            mode=mode,
        )

    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "signal_input",
        "trade_date": requested_date.isoformat(),
        "gates": _fallback_root_gates(),
        "rows": rows,
        "fact_input": frozen_fact_input.to_payload(),
    }
    pool_observation = _candidate_pool_observation(
        config=config, root=root, requested_date=requested_date
    )
    if pool_observation is not None:
        payload["candidate_pool_observation"] = pool_observation
    return payload


def _preopen_anchor_date(
    store: DuckDBStore, *, requested_date: date, checked_at: datetime
) -> date:
    """preopen 的日线锚点 = 最近一个已完成日线的交易日（严格早于运行日）。

    盘前窗口（09:15–09:30）内抓数，指数/ETF 的 history 端点不返回当天 bar，
    股票行也只是集合竞价单点；preopen 的"最后一根日线"必须锚在上一交易日，
    与 ``TimeContext.expected_data_date`` 的口径一致。没有更早的完成日线时
    fail-closed，绝不拿当天半成品行凑数。
    """
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("checked_at must be timezone-aware")
    # 与 read_fact_history_as_of 相同的时点截断口径（naive UTC）。
    cutoff = _naive_utc(checked_at)
    row = store.connection.execute(
        """
        SELECT max(data_date) FROM fact_provenance
        WHERE thscode = '000001.SH'
          AND data_kind = 'daily_history'
          AND data_date < ?
          AND checked_at <= ?
          AND requested_at <= ?
          AND as_of <= ?
        """,
        [requested_date.isoformat(), cutoff, cutoff, cutoff],
    ).fetchone()
    anchor_raw = row[0] if row else None
    if anchor_raw is None:
        raise ValueError(
            "000001.SH has no completed daily history before the preopen date"
        )
    anchor = (
        anchor_raw
        if isinstance(anchor_raw, date)
        else date.fromisoformat(str(anchor_raw))
    )
    if anchor >= requested_date:
        raise ValueError("preopen anchor date must be earlier than the run date")
    return anchor


_SINGLE_ANCHOR_SESSIONS = frozenset({Session.PREOPEN, Session.CLOSE})  # P0-2


def _fact_time_context(
    *,
    requested_date: date,
    mode: str,
    generated_at: datetime,
    benchmark_history: pd.DataFrame,
) -> TimeContext:
    if generated_at.tzinfo is None or generated_at.utcoffset() is None:
        raise ValueError("generated_at must be timezone-aware")
    local_generated = generated_at.astimezone(MARKET_TZ)
    if local_generated.date() != requested_date:
        raise ValueError("generated_at must fall on trade_date in Asia/Shanghai")
    if mode == "close":
        market_as_of = datetime.combine(
            requested_date,
            time(15, 5),
            tzinfo=MARKET_TZ,
        )
    elif mode == "intraday":
        market_as_of = (
            datetime.combine(requested_date, time(11, 30), tzinfo=MARKET_TZ)
            if time(11, 30) <= local_generated.time() < time(13, 0)
            else local_generated
        )
    elif mode == "preopen":
        market_as_of = local_generated
    else:
        raise ValueError("mode must be preopen, intraday, or close")
    sessions: dict[str, tuple[str, ...]] = {
        row_date.isoformat(): ("preopen", "intraday", "close")
        for row_date in pd.to_datetime(benchmark_history["trade_date"]).dt.date
        if row_date <= requested_date
    }
    if mode == "preopen" and requested_date.isoformat() not in sessions:
        # 盘前基准历史只到上一交易日（锚点），但运行日的 preopen session
        # 依然存在——补登记，否则合法窗口会被 require_session 拒绝。
        sessions[requested_date.isoformat()] = ("preopen",)
    return TimeContext(
        trade_date=requested_date,
        session=mode,
        as_of=market_as_of,
        checked_at=local_generated,
        calendar=TradingCalendar(sessions),
    )


def _observation_for_frozen_fact(
    store: DuckDBStore,
    *,
    fact: DailyBarFact,
    checked_at: datetime,
) -> SourceObservation:
    observations = store.read_source_status_as_of(
        fact.thscode,
        fact.data_kind,
        checked_at=checked_at,
    )
    matching = next(
        (
            item
            for item in observations
            if item.source == fact.source
            and item.data_date == fact.data_date
            and item.effective_adjust == fact.effective_adjust
        ),
        None,
    )
    if matching is not None:
        return matching
    if fact.checked_at is None:
        raise ValueError("frozen fact checked_at is missing")
    return SourceObservation(
        source=fact.source,
        status="available",
        checked_at=fact.checked_at,
        last_success_at=fact.checked_at,
        provider=("hithink-finance" if fact.source == "hithink" else fact.source),
        requested_adjust=fact.requested_adjust,
        effective_adjust=fact.effective_adjust,
        error_message=None,
        data_date=fact.data_date,
        content_hash=fact.raw_content_hash,
    )


_DEFAULT_WATCHLIST_MANIFEST_PATH = "configs/watchlist.yaml"


def _watchlist_manifest_path(
    watchlist_path: str | Path | None,
    *,
    project_root: str | Path | None,
) -> str:
    """The pool file to record in the frozen universe manifest.

    The manifest used to hard-code ``configs/watchlist.yaml``.  That is true for
    the release baseline but becomes a false provenance the moment the run
    trades a different pool, which is exactly what paper trading needs to do.
    It is also the opposite of the lifecycle-evidence rule that an independent
    manifest must never point at the default pool.

    Recorded as a **root-relative** path on purpose: frozen artifacts have to
    reproduce on another machine, and an absolute path would bake this machine's
    directory layout into them.  A pool outside the project root cannot be
    recorded honestly, so it is refused instead of being rewritten into
    something plausible.
    """

    if watchlist_path is None:
        return _DEFAULT_WATCHLIST_MANIFEST_PATH
    if project_root is None:
        raise ValueError("watchlist_path requires project_root")
    resolved = Path(watchlist_path).expanduser().resolve()
    root = Path(project_root).expanduser().resolve()
    try:
        return resolved.relative_to(root).as_posix()
    except ValueError as exc:
        raise ValueError("watchlist must live inside the project root") from exc


def _point_in_time_universe_manifest(
    *,
    run_id: str,
    requested_date: date,
    watchlist: Mapping[str, list[str]],
    required_facts: Mapping[str, tuple[Symbol, str, str]],
    watchlist_path: str | Path | None = None,
    project_root: str | Path | None = None,
) -> FrozenRunInputManifest:
    groups_by_symbol: dict[str, list[str]] = {}
    for group, values in watchlist.items():
        for raw in values:
            symbol = classify_watchlist_group(group, raw)
            groups_by_symbol.setdefault(symbol.thscode, []).append(group)
    canonical_watchlist = json.dumps(
        {group: list(values) for group, values in sorted(watchlist.items())},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    members = [
        {
            "thscode": thscode,
            "asset_type": symbol.asset_type,
            "valid_from": requested_date.isoformat(),
            "valid_to": None,
            "listed": True,
            "groups": sorted(groups_by_symbol.get(thscode, ["market_context"])),
        }
        for thscode, (symbol, _source, _adjust) in sorted(required_facts.items())
    ]
    selected_symbols = set(required_facts)
    excluded = [
        {
            "thscode": symbol.thscode,
            "asset_type": symbol.asset_type,
            "valid_from": requested_date.isoformat(),
            "valid_to": None,
            "listed": True,
            "groups": sorted(groups_by_symbol[symbol.thscode]),
            "reason": "not_required_by_automation_mapping",
        }
        for symbol in sorted(
            flatten_watchlist(dict(watchlist)),
            key=lambda item: (item.asset_type, item.thscode),
        )
        if symbol.thscode not in selected_symbols
    ]
    watchlist_version = "sha256:" + hashlib.sha256(canonical_watchlist).hexdigest()
    return FrozenRunInputManifest.freeze(
        run_id=f"universe:{requested_date.isoformat()}:{watchlist_version[7:19]}",
        payload={
            "schema_version": 1,
            "artifact_type": "point_in_time_universe",
            "as_of": requested_date.isoformat(),
            "watchlist": {
                "version": watchlist_version,
                "kind": "inline_snapshot",
                "path": _watchlist_manifest_path(
                    watchlist_path, project_root=project_root
                ),
            },
            "members": members,
            "excluded": excluded,
        },
    )


def _point_in_time_source_gate(
    *,
    store: DuckDBStore,
    facts: tuple[DailyBarFact, ...],
    time_context: TimeContext,
    trade_date: date,
    mode: str,
) -> CanonicalSourceGate:
    priority = {
        EvidenceStatus.AVAILABLE: 0,
        EvidenceStatus.SINGLE_SOURCE: 1,
        EvidenceStatus.UNKNOWN: 2,
        EvidenceStatus.STALE: 3,
        EvidenceStatus.UNAVAILABLE: 4,
        EvidenceStatus.DIVERGED: 5,
        EvidenceStatus.CONFLICT: 6,
    }
    statuses: list[EvidenceStatus] = []
    identities: set[str] = set()
    evidence_refs: list[str] = []
    error_refs: list[str] = []
    success_times: list[datetime] = []
    adjustment_modes: set[str] = set()
    reason_codes: list[str] = []
    for fact in facts:
        observations = store.read_source_status_as_of(
            fact.thscode,
            fact.data_kind,
            checked_at=time_context.checked_at,
        )
        observation = next(
            (item for item in observations if item.source == fact.source),
            None,
        )
        if observation is None:
            status = EvidenceStatus.UNAVAILABLE
            provider = "unknown"
            success_at = None
            reason_codes.append("source_history_missing")
        else:
            status = EvidenceStatus(observation.status)
            provider = observation.provider or "unknown"
            success_at = observation.last_success_at
            if status is EvidenceStatus.AVAILABLE and (
                not observation.provider
                or observation.data_date != fact.data_date
                or observation.effective_adjust != fact.effective_adjust
            ):
                status = EvidenceStatus.CONFLICT
                reason_codes.append("source_fact_identity_conflict")
            if observation.error_message:
                error_refs.append(
                    f"source-error:{fact.thscode}:{fact.source}:{observation.checked_at.isoformat()}"
                )
        statuses.append(status)
        identities.add(f"{fact.source}:{provider}:{fact.effective_adjust or 'unknown'}")
        if success_at is not None:
            success_times.append(success_at)
        if fact.effective_adjust is not None:
            adjustment_modes.add(fact.effective_adjust)
        evidence_refs.append(f"source-history:{fact.thscode}:{fact.source}")
    resolved = max(statuses, key=priority.__getitem__)
    if resolved is not EvidenceStatus.AVAILABLE:
        reason_codes.append(f"source_gate_{resolved.value}")
    return CanonicalSourceGate(
        gate_id=f"v2-point-in-time-source:{trade_date.isoformat()}:{mode}",
        status=resolved,
        reason=(
            "point-in-time source observations and facts are available"
            if resolved is EvidenceStatus.AVAILABLE
            else f"point-in-time source status is {resolved.value}"
        ),
        evidence_refs=tuple(evidence_refs),
        reason_codes=tuple(dict.fromkeys(reason_codes)),
        source_identity=tuple(sorted(identities)),
        last_success_at=max(success_times) if success_times else None,
        data_date=trade_date.isoformat(),
        adjustment_mode=(
            next(iter(adjustment_modes)) if len(adjustment_modes) == 1 else None
        ),
        error_refs=tuple(error_refs),
    )


def _source_observation_payload(
    *,
    fact: DailyBarFact,
    observation: SourceObservation,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "thscode": fact.thscode,
        "data_kind": fact.data_kind,
        "source": observation.source,
        "status": observation.status,
        "checked_at": observation.checked_at.isoformat(),
        "last_success_at": (
            observation.last_success_at.isoformat()
            if observation.last_success_at is not None
            else None
        ),
        "provider": observation.provider,
        "requested_adjust": observation.requested_adjust,
        "effective_adjust": observation.effective_adjust,
        "error": observation.error_message,
        "data_date": observation.data_date,
        "content_hash": observation.content_hash,
    }
    return payload


def _history_slice_summary(frame: pd.DataFrame) -> dict[str, object]:
    if frame.empty:
        raise ValueError("history slice cannot be empty")
    rows = [
        {
            "thscode": str(row.thscode),
            "trade_date": row.trade_date.isoformat(),
            "open": _json_number(row.open),
            "high": _json_number(row.high),
            "low": _json_number(row.low),
            "close": _json_number(row.close),
            "volume": int(row.volume) if row.volume is not None else None,
            "turnover": _json_number(row.turnover),
            "source": str(row.source),
            "adjust": str(row.adjust),
            "timestamp": int(row.timestamp) if row.timestamp is not None else None,
        }
        for row in frame.itertuples(index=False)
    ]
    canonical = json.dumps(
        rows,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return {
        "row_count": len(rows),
        "start": rows[0]["trade_date"],
        "end": rows[-1]["trade_date"],
        "source": rows[0]["source"],
        "adjust": rows[0]["adjust"],
        "sha256": "sha256:" + hashlib.sha256(canonical).hexdigest(),
    }


def _iso_trade_date(value: str) -> date:
    if not isinstance(value, str):
        raise ValueError("trade_date must be an ISO date string")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("trade_date must be an ISO date string") from exc
    if parsed.isoformat() != value:
        raise ValueError("trade_date must be an ISO date string")
    return parsed


def _preferred_adjust(
    store: DuckDBStore,
    thscode: str,
    data_kind: str,
    *,
    table: str,
    trade_date: date,
    source: str = "hithink",
    checked_at: datetime,
) -> str:
    observations = store.read_source_status_as_of(
        thscode,
        data_kind,
        checked_at=checked_at,
    )
    available_adjusts: set[str] = set()
    for observation in observations:
        if observation.source != source.lower():
            continue
        if observation.status == "conflict":
            raise ValueError(f"{thscode} history adjust source status is conflicting")
        if observation.status != "available":
            continue
        candidate = _normalize_adjust_token(
            observation.effective_adjust
        ) or _normalize_adjust_token(observation.requested_adjust)
        if candidate is None:
            raise ValueError(f"{thscode} history adjust is missing from source status")
        available_adjusts.add(candidate)
    if len(available_adjusts) > 1:
        raise ValueError(f"{thscode} history adjust is ambiguous")
    if table not in {"daily_bars", "fund_daily_bars", "index_daily_bars"}:
        raise ValueError(f"unsupported history table: {table}")
    bar_adjusts = {
        fact.effective_adjust
        for fact in store.read_fact_provenance_as_of(
            thscodes=(thscode,),
            data_date=trade_date,
            checked_at=checked_at,
        )
        if fact.data_kind == DAILY_HISTORY_STATUS_KIND
        and fact.source == source
        and fact.effective_adjust is not None
    }
    if len(bar_adjusts) > 1:
        raise ValueError(f"{thscode} history adjust is ambiguous")
    if available_adjusts:
        chosen = next(iter(available_adjusts))
        return chosen
    if len(bar_adjusts) == 1:
        return next(iter(bar_adjusts))
    return "forward"


def _history_frame(
    store: DuckDBStore,
    *,
    table: str,
    thscode: str,
    trade_date: date,
    adjust: str,
    source: str = "hithink",
    checked_at: datetime,
) -> pd.DataFrame:
    if table not in {"daily_bars", "fund_daily_bars", "index_daily_bars"}:
        raise ValueError(f"unsupported history table: {table}")
    facts = store.read_fact_history_as_of(
        thscode=thscode,
        end_date=trade_date,
        checked_at=checked_at,
        source=source,
        adjust=adjust,
    )
    if not facts:
        raise ValueError(f"{thscode} point-in-time fact provenance is missing")
    if not any(fact.data_date == trade_date.isoformat() for fact in facts):
        raise ValueError(f"{thscode} point-in-time fact provenance is missing")
    if len(facts) < 60:
        raise ValueError(f"{thscode} history is insufficient for point-in-time replay")

    frame = pd.DataFrame(
        [
            {
                "thscode": fact.thscode,
                "trade_date": date.fromisoformat(str(fact.data_date)),
                "open": fact.open,
                "high": fact.high,
                "low": fact.low,
                "close": fact.close,
                "volume": fact.volume,
                "turnover": fact.turnover,
                "source": fact.source,
                "adjust": fact.effective_adjust,
                "timestamp": fact.timestamp_ms,
                "ingested_at": fact.checked_at,
            }
            for fact in facts
        ]
    )
    _validate_history_frame(frame, thscode=thscode)
    return frame


def _exact_feature_row(frame: pd.DataFrame, trade_date: date, symbol: str) -> pd.Series:
    if frame.empty or "trade_date" not in frame:
        raise ValueError(f"{symbol} missing exact trade_date row")
    normalized_dates = pd.to_datetime(frame["trade_date"], errors="coerce").dt.date
    matches = frame.loc[normalized_dates == trade_date]
    if matches.empty:
        raise ValueError(f"{symbol} missing exact trade_date row")
    if len(matches) != 1:
        raise ValueError(f"{symbol} duplicate trade_date rows")
    return matches.iloc[0]


def _row_name(store: DuckDBStore, thscode: str) -> str:
    """代码 → 名称，三级来源与 dashboard 的名称目录同源（R-5 / 7.5）。

    原实现只查 ``symbols.name``；查不到就回填代码本身，导致决策包里 8/8
    候选 ``name == code``，前端名称目录永远走不到、屏幕上代码出现两遍。
    优先级：stock_universe(arg_max) → symbols → sector_memberships，先到先得，
    不拼接、不猜测（与 market_api.symbol_directory 完全同口径）。

    任一表不存在或查询失败都退回下一来源；全部无命中时仍返回代码本身 —— 这是
    决策包里可接受的最后兜底（前端已把 name===code 视为缺失并查目录）。
    """
    sources = (
        (
            "stock_universe",
            "SELECT arg_max(name, as_of_date) FROM stock_universe "
            "WHERE thscode = ? AND name IS NOT NULL AND name <> ''",
        ),
        (
            "symbols",
            "SELECT name FROM symbols WHERE thscode = ? "
            "AND name IS NOT NULL AND name <> ''",
        ),
        (
            "sector_memberships",
            "SELECT arg_max(sector_name, as_of_date) FROM sector_memberships "
            "WHERE sector_code = ? AND sector_name IS NOT NULL AND sector_name <> ''",
        ),
    )
    for table, sql in sources:
        exists = store.connection.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = ?",
            [table],
        ).fetchone()
        if exists is None or not exists[0]:
            # 表不存在是空态，不是错误；其余查询异常照常抛出，不掩盖。
            continue
        row = store.connection.execute(sql, [thscode]).fetchone()
        if row is not None and row[0]:
            return str(row[0])
    return thscode


def _normalize_adjust_token(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    token = value.strip().lower()
    return token or None


def _history_adjusts(
    store: DuckDBStore,
    *,
    table: str,
    thscode: str,
    trade_date: date,
    source: str = "hithink",
) -> set[str]:
    if table not in {"daily_bars", "fund_daily_bars", "index_daily_bars"}:
        raise ValueError(f"unsupported history table: {table}")
    rows = store.connection.execute(
        f"""
        SELECT DISTINCT adjust
        FROM {table}
        WHERE thscode = ? AND source = ? AND trade_date = ?
        """,
        [thscode, source, trade_date],
    ).fetchall()
    return {
        token
        for (adjust,) in rows
        for token in (_normalize_adjust_token(adjust),)
        if token is not None
    }


def _validate_history_frame(frame: pd.DataFrame, *, thscode: str) -> None:
    if frame.empty:
        return
    if "trade_date" not in frame:
        raise ValueError(f"{thscode} history is missing trade_date")
    normalized_dates = pd.to_datetime(frame["trade_date"], errors="coerce").dt.date
    if normalized_dates.isna().any():
        raise ValueError(f"{thscode} history has invalid trade_date values")
    if normalized_dates.duplicated().any():
        raise ValueError(f"{thscode} duplicate trade_date rows")
    for field in ("open", "high", "low", "close", "volume", "turnover"):
        numbers = pd.to_numeric(frame[field], errors="coerce")
        if numbers.isna().any() or not numbers.map(math.isfinite).all():
            raise ValueError(f"{thscode} history contains non-finite {field}")


def _require_finite_fields(
    row: pd.Series,
    *,
    symbol: str,
    fields: tuple[str, ...],
    context: str,
) -> None:
    missing = [field for field in fields if _json_number(row.get(field)) is None]
    if missing:
        raise ValueError(
            f"{symbol} history is insufficient for {context}: {', '.join(missing)}"
        )


def _json_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _feature_value(snapshot: Mapping[str, object], key: str) -> object:
    fact = snapshot.get(key)
    value = getattr(fact, "value", "unknown")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return value


def _consecutive_distance_expansion_days(features: pd.DataFrame) -> int | None:
    """连续加速的序列计数：截至当日，``distance_ma5_pct`` 连续逐日扩大的天数。

    point-in-time：特征帧只含截至请求日的历史（含当日），不读未来行。
    有效值不足两日返回 None——无法计数即不构成证据，不伪造连续性。
    """

    if "distance_ma5_pct" not in features.columns:
        return None
    series = pd.to_numeric(features["distance_ma5_pct"], errors="coerce")
    values = [float(value) for value in series.tolist() if pd.notna(value)]
    if len(values) < 2:
        return None
    days = 0
    for index in range(len(values) - 1, 0, -1):
        if values[index] > values[index - 1]:
            days += 1
        else:
            break
    return days


def _volume_price_state(row: Mapping[str, object]) -> str:
    close = _json_number(row.get("close"))
    ma5 = _json_number(row.get("ma5"))
    ma20 = _json_number(row.get("ma20"))
    prior_high_20 = _json_number(row.get("prior_high_20"))
    recent_vs_previous = _json_number(row.get("volume_5_vs_prev5_ratio"))
    volume_ratio = _json_number(row.get("volume_ratio_5"))
    if (
        close is None
        or ma5 is None
        or recent_vs_previous is None
        or volume_ratio is None
    ):
        return "unknown"
    # P2-4 放量突破：收在前 20 日高点之上且显著放量，是突破而不是普通反抽 ——
    # 单独成态，避免回踩类设定把突破行读成 reclaim_volume_ok。
    if prior_high_20 is not None and close >= prior_high_20 and volume_ratio >= 1.5:
        return "breakout_volume"
    if close < ma5 and recent_vs_previous <= 1.2:
        # P2-4 缩量破 MA5 后 MA20 承接：缩量回落破 MA5 但 MA20 仍承接 ——
        # 建设性回踩形态，单独成态便于区分"MA20 已失守"的普通缩量回踩。
        if ma20 is not None and close >= ma20:
            return "ma20_reclaim_shrink"
        return "pullback_volume_ok"
    if close < ma5 and recent_vs_previous >= 1.5:
        return "distribution"
    if close >= ma5 and volume_ratio >= 1.0:
        return "reclaim_volume_ok"
    # 12-14 数据校准（五年回测 371 只）：收复 MA5 的平量（0.5~1.0）是健康
    # 回踩形态——0.9~1.2 平量桶 T+20 均值 +0.79%、0.5~0.7 缩量桶 +0.61%，
    # 原>=1.0 门槛把该带落成 unknown、被 volume_price_support（required）
    # 拒绝；<0.5 量能枯竭桶 -0.60% 仍不认。
    if close >= ma5 and 0.5 <= volume_ratio < 1.0:
        return "reclaim_volume_normal"
    return "unknown"


def _fallback_root_gates() -> dict[str, dict[str, Any]]:
    return {
        "daily": _blocked_gate("conservative fallback only"),
        "intraday": _blocked_gate("conservative fallback only"),
    }


def _blocked_gate(reason: str) -> dict[str, Any]:
    return {
        "status": "unavailable",
        "allowed": False,
        "reason": reason,
        "observations": [],
    }


def _load_probe_artifacts(
    probe_paths: Sequence[str | Path], *, trade_date: date
) -> tuple[list[Any], str | None]:
    artifacts: list[Any] = []
    failure_reason: str | None = None
    for raw_path in probe_paths:
        try:
            artifact = load_probe_artifact(Path(raw_path), trade_date=trade_date)
        except Exception as exc:
            if failure_reason is None:
                failure_reason = f"probe_load_failed:{type(exc).__name__}"
            continue
        artifacts.append(artifact)
    return artifacts, failure_reason


def _daily_row_gate(
    store: DuckDBStore,
    thscode: str,
    trade_date: date,
    *,
    required_source: str = "hithink",
    checked_at: datetime,
) -> dict[str, Any]:
    gate = evaluate(
        store.read_source_status_as_of(
            thscode,
            DAILY_HISTORY_STATUS_KIND,
            checked_at=checked_at,
        )
    )
    return source_gate_to_dict(
        gate,
        required_sources=frozenset({required_source}),
        expected_data_date=trade_date.isoformat(),
    )


def _preferred_history_source(
    store: DuckDBStore,
    thscode: str,
    *,
    asset_type: str,
    checked_at: datetime,
) -> str:
    if asset_type == "etf":
        # Hithink remains the canonical ETF path; AKShare is selected only
        # when the upstream fund endpoint is unavailable for this symbol.
        if _has_available_source(
            store,
            thscode,
            DAILY_HISTORY_STATUS_KIND,
            "hithink",
            checked_at=checked_at,
        ):
            return "hithink"
        if _has_available_source(
            store,
            thscode,
            DAILY_HISTORY_STATUS_KIND,
            "akshare",
            checked_at=checked_at,
        ):
            return "akshare"
    return "hithink"


def _has_available_source(
    store: DuckDBStore,
    thscode: str,
    data_kind: str,
    source: str,
    *,
    checked_at: datetime,
) -> bool:
    return any(
        observation.source == source.lower() and observation.status == "available"
        for observation in store.read_source_status_as_of(
            thscode,
            data_kind,
            checked_at=checked_at,
        )
    )


_INTRADAY_CONSUMED_FIELDS = (
    "vwap",
    "last_above_vwap",
    "new_low_15m",
    "new_low_30m",
)


def _intraday_confirmation_allowed(validation: Mapping[str, Any]) -> bool:
    """行级门禁：下游真正消费的 intraday 字段是否两源一致。

    整条 artifact 的 status 是「每个字段都要过」的合取，而这里只关心被消费的
    四个字段。日内极值（high/low）天然带供应商口径差异，拿它去否决 vwap/new_low
    属于粒度错误 —— 09-23 的 conflict 标的两源收盘价完全一致、vwap 完全相同，
    却因为 high/low 差 0.16% 整条作废。

    field_status 缺失（老工件，或单源/窗口不对齐等不具备字段级可比性的形态）时
    回退到整体 status：老证据不按新语义追溯解释，缺输入一律 fail-closed。
    另注：field_status 全 available 已蕴含整体 status == available，故此处不再
    重复要求 allowed_for_signal —— 那是等价，不是放松。
    """
    field_status = validation.get("field_status")
    if isinstance(field_status, Mapping):
        return all(
            field_status.get(field) == "available"
            for field in _INTRADAY_CONSUMED_FIELDS
        )
    return validation.get("status") == "available"


def _intraday_row_gate(
    thscode: str,
    trade_date: date,
    probe_artifacts: Sequence[Any],
    *,
    probe_error_reason: str | None = None,
) -> dict[str, Any]:
    trade_date_text = trade_date.strftime("%Y%m%d")
    for artifact in probe_artifacts:
        gate = _intraday_gate_from_artifact(
            artifact,
            thscode=thscode,
            trade_date=trade_date,
            trade_date_text=trade_date_text,
        )
        if gate is not None:
            return gate
    if probe_error_reason is not None:
        return _blocked_gate(
            f"persisted intraday confirmation is unavailable: {probe_error_reason}"
        )
    return _blocked_gate("persisted intraday confirmation is unavailable")


def _intraday_gate_from_artifact(
    artifact: Any,
    *,
    thscode: str,
    trade_date: date,
    trade_date_text: str,
) -> dict[str, Any] | None:
    if (
        getattr(artifact, "schema_version", None) not in {1, 2}
        or getattr(artifact, "audit_capability", None) != "complete"
    ):
        return None
    content = getattr(artifact, "content", None)
    if not isinstance(content, Mapping):
        return None
    if (
        content.get("thscode") != thscode
        or content.get("trade_date") != trade_date_text
    ):
        return None
    validation = content.get("validation")
    if not isinstance(validation, Mapping):
        return None
    if not _intraday_confirmation_allowed(validation):
        return None
    generated_at = _aware_datetime(content.get("generated_at"))
    if generated_at is None:
        return None
    sources = content.get("sources")
    if not isinstance(sources, list):
        return None
    usable_sources = [
        item for item in sources if isinstance(item, Mapping) and "error" not in item
    ]
    if len(usable_sources) != 2 or not _same_probe_window_identity(usable_sources):
        return _blocked_gate(
            "persisted intraday confirmation is unavailable: probe window mismatch"
        )
    raw_provenance = content.get("raw_provenance")
    observations: list[SourceObservation] = []
    for source in usable_sources:
        source_name = source.get("source") if isinstance(source, Mapping) else None
        raw_identity = (
            raw_provenance.get(source_name)
            if isinstance(raw_provenance, Mapping) and isinstance(source_name, str)
            else None
        )
        observation, reason = _probe_observation(
            source,
            generated_at=generated_at,
            trade_date=trade_date,
            raw_identity=raw_identity if isinstance(raw_identity, Mapping) else None,
        )
        if observation is None:
            return _blocked_gate(
                f"persisted intraday confirmation is unavailable: {reason}"
            )
        observations.append(observation)
    if len(observations) < 2:
        return None
    required_sources = frozenset(item.source for item in observations)
    if required_sources != frozenset({"tencent", "akshare"}):
        return _blocked_gate(
            "persisted intraday confirmation has unsupported source pair"
        )
    gate = SourceGateVerdict(
        status="available",
        allowed=True,
        reason="persisted intraday confirmation is available",
        observations=tuple(observations),
    )
    return source_gate_to_dict(
        gate,
        required_sources=required_sources,
        expected_data_date=trade_date.isoformat(),
    )


def _intraday_features_from_artifacts(
    thscode: str,
    trade_date: date,
    probe_artifacts: Sequence[Any],
) -> dict[str, object]:
    fallback: dict[str, object] = {
        "intraday_vwap": "unknown",
        "last_above_intraday_vwap": "unknown",
        "new_low_15m": "unknown",
        "new_low_30m": "unknown",
        "probe_validation": "unknown",
        "probe_window_end": "unknown",
        "intraday_provenance": [],
    }
    expected_date = trade_date.strftime("%Y%m%d")
    for artifact in probe_artifacts:
        if getattr(artifact, "audit_capability", None) != "complete":
            continue
        content = getattr(artifact, "content", None)
        if not isinstance(content, Mapping):
            continue
        if (
            content.get("thscode") != thscode
            or content.get("trade_date") != expected_date
        ):
            continue
        validation = content.get("validation")
        sources = content.get("sources")
        if (
            not isinstance(validation, Mapping)
            or not _intraday_confirmation_allowed(validation)
            or not isinstance(sources, list)
        ):
            continue
        source_rows = [
            item
            for item in sources
            if isinstance(item, Mapping) and "error" not in item
        ]
        if len(source_rows) != 2:
            continue
        if not _same_probe_window_identity(source_rows):
            continue
        vwaps = [_json_number(item.get("vwap")) for item in source_rows]
        if any(value is None for value in vwaps):
            continue
        numeric_vwaps = [value for value in vwaps if value is not None]
        if (
            min(numeric_vwaps) <= 0
            or (max(numeric_vwaps) / min(numeric_vwaps) - 1.0) * 100 > 0.15
        ):
            continue
        above = [_probe_bool(item.get("last_above_vwap")) for item in source_rows]
        low_15_value = _merged_new_low_value(source_rows, "15m")
        low_30_value = _merged_new_low_value(source_rows, "30m")
        if not (
            _same_known_bool(above)
            and low_15_value is not None
            and low_30_value is not None
        ):
            continue
        # 尾盘抢筹证据（TODO 189）：30m 窗口量能占比 + 现价距全天高点，
        # 双源一致（占比差 ≤ 0.05、高点距离差 ≤ 0.5pct）才落键；旧工件无
        # 量能摘要时为 None——缺证据不伪造，键不出现。
        tail_shares = [
            _probe_window_number(item, "30m", "window_volume_share")
            for item in source_rows
        ]
        tail_highs = [
            _probe_window_number(item, "30m", "last_vs_day_high_pct")
            for item in source_rows
        ]
        tail_volume_share = _agreed_pair_mean(tail_shares, tolerance=0.05)
        last_vs_day_high_pct = _agreed_pair_mean(tail_highs, tolerance=0.5)
        # 窗口 VWAP 证据（TODO 191 日内支撑分层）：30m 窗口 VWAP 与现价相对
        # 它的位置。双源一致用与当日 VWAP 相同的 0.15% 相对容差（价位不同
        # 绝对差会漂移）；布尔位置双源相同才落键。旧工件无窗口 VWAP 摘要时
        # 键不出现——日内支撑的窗口层届时缺席，不伪造。
        window_vwaps = [
            _probe_window_number(item, "30m", "vwap") for item in source_rows
        ]
        window_vwap = _agreed_pair_mean_relative(window_vwaps, tolerance_pct=0.15)
        above_window = [
            _probe_window_bool(item, "30m", "last_above_window_vwap")
            for item in source_rows
        ]
        refs = [f"probe:sha256:{getattr(artifact, 'sha256', 'unknown')}"]
        raw_provenance = content.get("raw_provenance")
        if isinstance(raw_provenance, Mapping):
            for source_name in sorted(raw_provenance):
                item = raw_provenance.get(source_name)
                if isinstance(item, Mapping) and isinstance(item.get("sha256"), str):
                    refs.append(f"raw:{item['sha256']}")
        features = {
            "intraday_vwap": sum(numeric_vwaps) / len(numeric_vwaps),
            "last_above_intraday_vwap": above[0],
            "new_low_15m": low_15_value,
            "new_low_30m": low_30_value,
            "probe_validation": "available",
        }
        if tail_volume_share is not None:
            features["tail_volume_share"] = tail_volume_share
        if last_vs_day_high_pct is not None:
            features["last_vs_day_high_pct"] = last_vs_day_high_pct
        if window_vwap is not None:
            features["window_vwap"] = window_vwap
        if _same_known_bool(above_window):
            features["last_above_window_vwap"] = above_window[0]
        return {
            **features,
            # How far into the session the probe evidence actually reaches.
            # The 30m window end is the coarsest horizon both sources agree
            # on; the pipeline uses it to detect an early session window.
            "probe_window_end": _window_end(
                (source_rows[0].get("windows") or {}).get("30m")
            ),
            "intraday_provenance": refs,
        }
    return fallback


def _probe_bool(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def _probe_window_bool(
    source: Mapping[str, object], window: str, field: str
) -> bool | None:
    windows = source.get("windows")
    if not isinstance(windows, Mapping):
        return None
    value = windows.get(window)
    if not isinstance(value, Mapping) or value.get("available") is not True:
        return None
    return _probe_bool(value.get(field))


def _probe_window_number(
    source: Mapping[str, object], window: str, field: str
) -> float | None:
    windows = source.get("windows")
    if not isinstance(windows, Mapping):
        return None
    value = windows.get(window)
    if not isinstance(value, Mapping) or value.get("available") is not True:
        return None
    return _json_number(value.get(field))


def _agreed_pair_mean(values: list[float | None], *, tolerance: float) -> float | None:
    """双源一致（差 ≤ tolerance）时取均值，否则 None——不一致即无证据。"""

    if len(values) != 2:
        return None
    first, second = values[0], values[1]
    if first is None or second is None:
        return None
    if abs(first - second) > tolerance:
        return None
    return (first + second) / 2


def _agreed_pair_mean_relative(
    values: list[float | None], *, tolerance_pct: float
) -> float | None:
    """双源一致（相对差 ≤ tolerance_pct%）时取均值，否则 None。

    价位型证据（VWAP 等）用相对容差：不同价位下同样的供应商口径差对应
    不同的绝对差，绝对 tolerance 会随价位漂移。口径与当日 VWAP 的
    双源校验（`_intraday_features_from_artifacts` 内的 0.15% 判断）一致。
    """

    if len(values) != 2:
        return None
    first, second = values[0], values[1]
    if first is None or second is None or first <= 0 or second <= 0:
        return None
    if (max(first, second) / min(first, second) - 1.0) * 100 > tolerance_pct:
        return None
    return (first + second) / 2


def _same_known_bool(values: Sequence[bool | None]) -> bool:
    return len(values) == 2 and values[0] is not None and values[0] == values[1]


def _merged_new_low_value(
    source_rows: Sequence[Mapping[str, object]], window: str
) -> bool | None:
    """批次 46：新低字段的值聚合，与 field_status 的合并规则同源。

    两源 ``made_new_low`` 一致 → 一致值；翻转但窗口 low 差在 tick 噪声带
    内（batch 44 口径 30bps，快照型源漏分钟内极值）→ 取**或**（保守，
    等价于"极值以 bar 型源为准"）；翻转超带或任一源不可判定 → None
    （不落键，fail-closed）。gate（``_intraday_confirmation_allowed`` 读
    field_status）与本函数必须同一套规则 —— gate 放行而值聚合拒绝，
    字段会静默降级 unknown，比 conflict 更糟。
    """

    from tools.a_share_intraday_probe import window_new_low_verdict

    entries: list[object] = []
    for source in source_rows:
        windows = source.get("windows")
        entries.append(windows.get(window) if isinstance(windows, Mapping) else None)
    label, merged = window_new_low_verdict(entries)
    if label != "available":
        return None
    if merged:
        return True
    first = entries[0]
    if not isinstance(first, Mapping):
        raise AssertionError("first entry is not a Mapping")
    flag = first.get("made_new_low")
    return flag if isinstance(flag, bool) else None


def _same_probe_window_identity(sources: Sequence[Mapping[str, object]]) -> bool:
    identities: list[tuple[object, object]] = []
    for source in sources:
        windows = source.get("windows")
        if not isinstance(windows, Mapping):
            return False
        identities.append(
            (
                _window_end(windows.get("15m")),
                _window_end(windows.get("30m")),
            )
        )
    return len(identities) == 2 and identities[0] == identities[1]


def _window_end(value: object) -> object:
    return value.get("end_time") if isinstance(value, Mapping) else None


def _sector_strength_observation(
    sector_row: pd.Series,
    sector_features: pd.DataFrame,
    anchor_date: date,
) -> dict[str, object]:
    """板块当日强度观测：**只记录，不参与任何判定**。

    存在理由：``sector_stage`` 是均线排列口径（``close``/``ma5``/``ma20`` 的
    相对位置），天生滞后。``retreat`` 的含义是"均线还没转"，不是"板块今天弱"。
    2026-11-27 通信服务当日 +8.37% 仍判 ``retreat`` 就是典型：MA5 2193 要到
    2302 才追上 MA20，得再涨三四天。读者看到 ``retreat`` 会以为板块在跌，
    实际是它在放量反攻而系统不认 —— 这个落差必须能被报告解释，而不是留给
    人瞎猜。加这四个字段只为了让 bundle 能回答"是没转，还是没救"，不改变
    任何 gate 的通过与否。

    fail-closed：任一数值无法确定就置 ``None``，绝不用 0、上一交易日或板块
    均值顶替。``None`` 在报告里读作"未取证"，不是"弱"。
    """

    observation: dict[str, object] = {
        "sector_day_change_pct": None,
        "sector_volume_ratio_5": None,
        "sector_above_ma5": None,
        "sector_distance_ma5_pct": None,
    }
    close_value = _json_number(sector_row.get("close"))
    ma5_value = _json_number(sector_row.get("ma5"))

    # ``_history_frame`` 按 ``end_date=anchor_date`` 截断，所以 anchor 必须是
    # 最后一根。对不上说明 frame 混入了未来数据或漏了当日 bar，此时宁可不给
    # 观测值，也不能拿错位的收盘价当"前收"。
    frame_dates = sector_features.get("trade_date")
    anchor_is_last = False
    if frame_dates is not None and len(frame_dates) > 0:
        last_date = frame_dates.iloc[-1]
        # ``build_features`` 的 trade_date 列可能是 ``date``、``datetime`` 或
        # ``Timestamp``，只有后两者有 ``.date()``；``date`` 自身没有。
        normalized = last_date.date() if isinstance(last_date, datetime) else last_date
        anchor_is_last = normalized == anchor_date
    if anchor_is_last and len(sector_features) >= 2 and close_value is not None:
        previous_close = _json_number(sector_features["close"].iloc[-2])
        if previous_close is not None and previous_close > 0:
            observation["sector_day_change_pct"] = (
                close_value / previous_close - 1.0
            ) * 100.0

    observation["sector_volume_ratio_5"] = _json_number(
        sector_row.get("volume_ratio_5")
    )
    observation["sector_distance_ma5_pct"] = _json_number(
        sector_row.get("distance_ma5_pct")
    )
    if close_value is not None and ma5_value is not None and ma5_value > 0:
        observation["sector_above_ma5"] = close_value > ma5_value

    return observation


def _sector_probe_snapshot(
    thscode: str | None,
    trade_date: date,
    probe_artifacts: Sequence[Any],
) -> dict[str, object] | None:
    if thscode is None:
        return None
    expected_date = trade_date.strftime("%Y%m%d")
    for artifact in probe_artifacts:
        if getattr(artifact, "audit_capability", None) != "complete":
            continue
        content = getattr(artifact, "content", None)
        if not isinstance(content, Mapping) or content.get("thscode") != thscode:
            continue
        validation = content.get("validation")
        sources = content.get("sources")
        if not isinstance(validation, Mapping) or not isinstance(sources, list):
            continue
        usable = [
            item
            for item in sources
            if isinstance(item, Mapping) and "error" not in item
        ]
        if len(usable) != 2:
            continue
        if not _same_probe_window_identity(usable):
            continue
        first = usable[0]
        windows = first.get("windows")
        if not isinstance(windows, Mapping):
            continue
        probe_ref = f"probe:sha256:{getattr(artifact, 'sha256', 'unknown')}"
        return {
            "thscode": thscode,
            "trade_date": expected_date,
            "validation": validation.get("status"),
            # 逐字段可比性一并带上：顶层 status 是 last/high/low 的最严合取，
            # 极值分歧会连坐。消费端（evaluate_sector_sync）需要按它真正读取的
            # 字段判定，而不是被极值的供应商精度差异一票否决。
            "field_status": validation.get("field_status"),
            "probe_ref": probe_ref,
            "last_above_vwap": first.get("last_above_vwap"),
            "windows": windows,
        }
    return None


def _probe_observation(
    source: Any,
    *,
    generated_at: datetime,
    trade_date: date,
    raw_identity: Mapping[str, object] | None = None,
) -> tuple[SourceObservation | None, str | None]:
    if not isinstance(source, Mapping) or "error" in source:
        return None, "probe source must be an object without error payload"
    source_name = source.get("source")
    if not isinstance(source_name, str) or not source_name.strip():
        return None, "probe source name is required"
    data_date = _probe_source_date(source.get("date"))
    if data_date is None:
        if source.get("date") is None:
            return None, "probe source date is required"
        return None, "probe source date must be compact YYYYMMDD"
    return SourceObservation(
        source=source_name,
        status="available",
        checked_at=generated_at,
        last_success_at=generated_at,
        provider=source_name if raw_identity is not None else None,
        requested_adjust=None,
        effective_adjust=None,
        error_message=None,
        data_date=data_date,
        content_hash=(
            str(raw_identity["sha256"])
            if raw_identity is not None and isinstance(raw_identity.get("sha256"), str)
            else None
        ),
    ), None


def _compact_date_to_iso(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) != 8 or not value.isdigit():
        return None
    return f"{value[:4]}-{value[4:6]}-{value[6:8]}"


def _probe_source_date(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        return None
    if len(value) != 8 or not value.isdigit():
        return None
    return f"{value[:4]}-{value[4:6]}-{value[6:8]}"


def _aware_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


def _indicator_provenance(result: IndicatorResult) -> dict[str, object]:
    """把一个 producer 的产出压成可入 row 的审计摘要（不带大数组）。"""

    return {
        "name": result.name,
        "status": result.status.value,
        "algorithm": result.algorithm,
        "algorithm_version": result.algorithm_version,
        "window": result.window,
        "input_digest": result.input_digest,
        "adjustment_mode": result.adjustment_mode,
        "data_date": result.data_date,
        "confidence": result.confidence,
        "error": result.error,
    }


def _extended_indicator_fields(
    history: pd.DataFrame,
    *,
    code: str,
    data_date: str,
    adjust: str,
    source: str,
    atr_window: int = 14,
    benchmark_close: pd.Series | None = None,
    minute_bars: pd.DataFrame | None = None,
) -> dict[str, object]:
    """从真实 OHLCV 序列生产批次 9 的扩展指标，并摊平成 row 字段。

    这里只做适配，不重算任何东西 —— 每个指标都由 ``panfeng.indicators`` 下带完整
    provenance 的 producer 产出，审计摘要原样带进 row。

    一条容易搞错的规则：数据不足时**不写该键**，而不是写 ``False``。
    ``bearish_divergence=False`` 的含义是"已经比较过，确认没有顶背离"；数据不够时
    我们并不知道有没有。风险层用 ``is True`` 判定，两种情况都不会误触发，但下游
    读到的语义不同，混起来就是拿"不知道"冒充"没有"。
    """

    fields: dict[str, object] = {}
    required = {"trade_date", "high", "low", "close", "volume"}
    missing = sorted(required - set(history.columns))
    if missing or history.empty:
        return fields

    frame = history.sort_values("trade_date").reset_index(drop=True)
    highs = pd.to_numeric(frame["high"], errors="coerce")
    lows = pd.to_numeric(frame["low"], errors="coerce")
    closes = pd.to_numeric(frame["close"], errors="coerce")
    volumes = pd.to_numeric(frame["volume"], errors="coerce")
    latest_close = float(closes.iloc[-1]) if closes.notna().all() else None

    provenance: dict[str, object] = {}

    def _record(key: str, result: IndicatorResult) -> None:
        provenance[key] = _indicator_provenance(result)

    # --- MACD / 布林 / VWAP：已有 producer，此前从未接入生产链 ---
    macd_result = macd(closes, data_date=data_date, adjustment_mode=adjust)
    _record("macd", macd_result)
    if macd_result.status is IndicatorStatus.OK:
        fields["macd_dif"] = macd_result.values["dif"]
        fields["macd_dea"] = macd_result.values["dea"]
        fields["macd_histogram"] = macd_result.values["histogram"]
        # 前日柱：prelaunch_turn 的"MACD 改善"确认判据要用（柱状转正或放大），
        # producer 本就产出，此前只是没摊平进 row。
        fields["macd_histogram_prev"] = macd_result.values["previous_histogram"]
        fields["macd_cross"] = macd_result.values["cross"]
        fields["macd_above_zero_axis"] = macd_result.values["above_zero_axis"]
        fields["macd_histogram_state"] = macd_result.values["histogram_state"]

    bollinger_result = bollinger(closes, data_date=data_date, adjustment_mode=adjust)
    _record("bollinger", bollinger_result)
    if bollinger_result.status is IndicatorStatus.OK:
        fields["bollinger_upper"] = bollinger_result.values["upper"]
        fields["bollinger_lower"] = bollinger_result.values["lower"]
        fields["bollinger_percent_b"] = bollinger_result.values["percent_b"]
        # P2-4：带宽状态与沿上轨事实。这里只有事实，没有判空结论 —— 沿上轨
        # 运行不得自动判空，上轨外加速要等 assess_acceleration_risk 叠加
        # 放量滞涨等证据后才升级为风险。
        fields["bollinger_middle"] = bollinger_result.values["middle"]
        fields["bollinger_bandwidth"] = bollinger_result.values["bandwidth"]
        fields["bollinger_bandwidth_state"] = bollinger_result.values["bandwidth_state"]
        fields["bollinger_ride_upper_days"] = bollinger_result.values["ride_upper_days"]
        fields["bollinger_outside_band"] = bollinger_result.values["outside_band"]

    vwap_result = vwap(
        high=highs,
        low=lows,
        close=closes,
        volume=volumes,
        data_date=data_date,
        adjustment_mode=adjust,
    )
    _record("vwap", vwap_result)
    if vwap_result.status is IndicatorStatus.OK:
        fields["vwap_20"] = vwap_result.values["vwap"]
        fields["vwap_distance_pct"] = vwap_result.values["distance_pct"]

    # --- 日内 VWAP（TODO 552）：绑定真实分钟线，只进 auxiliary_evidence ---
    # 与上面的日线 vwap_20 是两回事：这是同一交易日的分钟线读数。它**只作为
    # 报告/展示证据**，绝不进 _RISK_INPUT_FIELDS —— 决策链上的 vwap_lost /
    # last_above_vwap 仍然只认经两源交叉校验的 probe 读数，单源分钟线无权移动
    # 决策。数据不足时按既有约定不写读数键，只留状态。
    if minute_bars is not None and not minute_bars.empty:
        stamps = minute_bars["timestamp"].astype(str).str.replace(" ", "T", regex=False)
        intraday_result = intraday_vwap(
            timestamp=stamps,
            high=minute_bars["high"],
            low=minute_bars["low"],
            close=minute_bars["close"],
            volume=minute_bars["volume"],
            turnover=minute_bars["turnover"]
            if "turnover" in minute_bars.columns
            else None,
            source=minute_bars["source"] if "source" in minute_bars.columns else None,
            data_date=data_date,
            adjustment_mode=adjust,
        )
        _record("intraday_vwap", intraday_result)
        if intraday_result.status is IndicatorStatus.OK:
            fields["minute_vwap_day"] = intraday_result.values["day_vwap"]
            fields["minute_vwap_window"] = intraday_result.values["window_vwap"]
            fields["minute_vwap_basis"] = intraday_result.values["vwap_basis"]
            fields["minute_vwap_left_low"] = intraday_result.values["left_low"]
            fields["minute_vwap_tail_repaired"] = intraday_result.values[
                "tail_repaired"
            ]
            fields["minute_vwap_last_above"] = intraday_result.values["last_above_vwap"]
            fields["minute_vwap_bars"] = intraday_result.values["bar_count"]
            fields["minute_vwap_source"] = intraday_result.values["sources"][0]
        else:
            fields["minute_vwap_status"] = "unavailable"
    else:
        fields["minute_vwap_status"] = "unavailable"

    # --- 背离：三类独立证据（MACD / RSI / 相对板块强度），分别保存，互不冒充 ---
    # 风险层与 T+1 早就在读 bearish_divergence / divergence_grade。这里把三类读数的
    # 方向 OR 汇总进 bearish_divergence，但每一类的原始 kind 单独落库；任一类缺失
    # 不会用另两类的值冒充（P2-2）。"比较过且确认无背离"才写 False，三类都没法比较
    # 时保持键缺失（与既有语义一致：缺失 != 没有）。
    macd_div_result = macd_divergence(
        closes, data_date=data_date, adjustment_mode=adjust
    )
    _record("macd_divergence", macd_div_result)
    macd_divergence_kind = "unknown"
    if macd_div_result.status is IndicatorStatus.OK:
        macd_divergence_kind = macd_div_result.values["divergence"]
        fields["macd_divergence_kind"] = macd_divergence_kind
        fields["divergence_price_pivot_new"] = macd_div_result.values["price_pivot_new"]
        fields["divergence_dif_pivot_new"] = macd_div_result.values["dif_pivot_new"]

    # RSI 序列（背离要逐日点数）+ RSI 背离
    rsi_series = _rsi_series(closes, 14)
    rsi_result = rsi_indicator(closes, data_date=data_date, adjustment_mode=adjust)
    _record("rsi", rsi_result)
    if rsi_result.status is IndicatorStatus.OK:
        fields["rsi14"] = rsi_result.values["rsi"]
        fields["rsi_state"] = rsi_result.values["state"]
    rsi_div_result = rsi_divergence(
        closes, rsi_series, data_date=data_date, adjustment_mode=adjust
    )
    _record("rsi_divergence", rsi_div_result)
    rsi_divergence_kind = (
        rsi_div_result.values["divergence"]
        if rsi_div_result.status is IndicatorStatus.OK
        else "unknown"
    )
    fields["rsi_divergence_kind"] = rsi_divergence_kind

    # 相对板块强度 + 相对强度背离（板块基准缺失时 producer 自己输出 unknown，
    # 但 provenance 仍记录，不能让"没有基准"悄悄消失）
    bench_for_rs = (
        benchmark_close
        if benchmark_close is not None
        else pd.Series([float("nan")] * len(closes))
    )
    rs_result = relative_strength_indicator(
        closes, bench_for_rs, data_date=data_date, adjustment_mode=adjust
    )
    _record("relative_strength", rs_result)
    if rs_result.status is IndicatorStatus.OK:
        fields["relative_strength"] = rs_result.values["relative_strength"]

    rs_series = (
        _relative_strength_series(closes, benchmark_close, 20)
        if benchmark_close is not None
        else None
    )
    rs_div_result = (
        relative_strength_divergence(
            closes, rs_series, data_date=data_date, adjustment_mode=adjust
        )
        if rs_series is not None
        else None
    )
    if rs_div_result is not None:
        _record("relative_strength_divergence", rs_div_result)
    rs_divergence_kind = (
        rs_div_result.values["divergence"]
        if rs_div_result is not None and rs_div_result.status is IndicatorStatus.OK
        else "unknown"
    )
    fields["relative_strength_divergence_kind"] = rs_divergence_kind

    divergence_kinds = {
        "macd": macd_divergence_kind,
        "rsi": rsi_divergence_kind,
        "relative_strength": rs_divergence_kind,
    }
    comparable = [kind for kind in divergence_kinds.values() if kind != "unknown"]
    if any(kind == "bearish" for kind in comparable):
        fields["bearish_divergence"] = True
        # macd 分级最细（early_warning / tactical_downgrade / risk_veto），
        # rsi / 相对强度只给 early_warning；取最严重者。
        grade = "early_warning"
        if macd_divergence_kind == "bearish":
            grade = _divergence_grade(macd_div_result)
        fields["divergence_grade"] = grade
    elif comparable:
        fields["bearish_divergence"] = False
    if any(kind == "bullish" for kind in comparable):
        fields["bullish_divergence"] = True
    elif comparable:
        fields["bullish_divergence"] = False

    # --- 顶部结构 / 放量滞涨：high_volume_stalling 同样是既有的空字段 ---
    top_result = top_structure(
        high=highs,
        low=lows,
        close=closes,
        volume=volumes,
        data_date=data_date,
        adjustment_mode=adjust,
    )
    _record("top_structure", top_result)
    if top_result.status is IndicatorStatus.OK:
        values = top_result.values
        fields["top_structure"] = values["top_structure"]
        fields["top_structure_position"] = values["position_in_window"]
        fields["top_structure_volume_ratio"] = values["volume_ratio"]
        # 放量滞涨不要求处于高位：它是"量放出来了但价格没走上去"，
        # 高位只是顶部结构额外要求的第三个条件。
        fields["high_volume_stalling"] = (
            values["volume_ratio"] >= VOLUME_EXPANSION_THRESHOLD
            and values["close_position_in_range"] <= WEAK_CLOSE_THRESHOLD
        )

    # --- 筹码：source/raw 适配 + 同口径连续比较 ---
    chip_fields, chip_provenance = _chip_fields(
        frame,
        code=code,
        data_date=data_date,
        adjust=adjust,
        source=source,
        latest_close=latest_close,
    )
    fields.update(chip_fields)
    provenance.update(chip_provenance)

    # --- ATR：仓位按波动率归一化的输入（P1-2）---
    # 只有 ATR 一件事需要它：同一个百分比止损在不同股性上不是同一个止损，
    # 高波动标的的"3% 止损"可能只有 0.4 个 ATR，落在日常噪声里。把 ATR 带进
    # row，下游才能把这个差异显式化，而不是藏在百分比后面。
    atr_result = atr(
        high=highs,
        low=lows,
        close=closes,
        window=atr_window,
        data_date=data_date,
        adjustment_mode=adjust,
    )
    _record("atr", atr_result)
    if atr_result.status is IndicatorStatus.OK:
        fields["atr"] = atr_result.values["atr"]
        fields["atr_pct"] = atr_result.values["atr_pct"]

    # --- VCP 上下文：compression_turn 的辅助确认（P2-4）---
    # 五类线索只作支撑证据，不进入必需条件/否决/硬动作；组合裁决在
    # setup_evaluator（required=False，且只在 compression_turn 阶段读取）。
    vcp_result = vcp_context(
        frame,
        data_date=data_date,
        adjustment_mode=adjust,
    )
    _record("vcp_context", vcp_result)
    if vcp_result.status is IndicatorStatus.OK:
        vcp_values = vcp_result.values
        fields["vcp_clues_met"] = vcp_values["clues_met"]
        fields["vcp_ma_convergence"] = vcp_values["ma_convergence"]
        fields["vcp_bollinger_squeeze"] = vcp_values["bollinger_squeeze"]
        fields["vcp_range_contraction"] = vcp_values["range_contraction"]
        fields["vcp_volume_contraction"] = vcp_values["volume_contraction"]
        fields["vcp_breakout_moderate_volume"] = vcp_values["breakout_moderate_volume"]

    # --- 锚定 VWAP（P2-4）：事件锚点日参考位，与筹码同样只作解释证据 ---
    anchored_result = anchored_vwap(
        frame,
        data_date=data_date,
        adjustment_mode=adjust,
    )
    _record("anchored_vwap", anchored_result)
    if anchored_result.status is IndicatorStatus.OK:
        anchored_values = anchored_result.values
        fields["anchored_vwap"] = anchored_values["anchored_vwap"]
        fields["anchored_vwap_kind"] = anchored_values["anchor_kind"]
        fields["anchored_vwap_date"] = anchored_values.get("anchor_date")
        fields["anchored_vwap_distance_pct"] = anchored_values["distance_pct"]

    fields["extended_indicators"] = provenance
    return fields


def _divergence_grade(result: IndicatorResult) -> str:
    """按 DIF 相对回落幅度给顶背离分级。

    只根据背离自身的证据分级（价格新高而 DIF 回落多深），不去替风险层判断结构破坏
    或放量滞涨 —— 那是 overlay 拿多个证据族联合裁决的事，在这里提前下结论就是越权。
    """

    previous = result.values["dif_pivot_previous"]
    current = result.values["dif_pivot_new"]
    if previous is None or current is None or previous == 0:
        return "early_warning"
    retreat = (previous - current) / abs(previous)
    if retreat >= 0.5:
        return "tactical_downgrade"
    return "early_warning"


def _chip_fields(
    frame: pd.DataFrame,
    *,
    code: str,
    data_date: str,
    adjust: str,
    source: str,
    latest_close: float | None,
) -> tuple[dict[str, object], dict[str, object]]:
    """生产筹码分布字段，并做同口径连续比较。

    前一期用同一批数据"去掉最后一根"构造：这样两期必然同 source / 同复权 / 同算法
    版本 / 同 bin 数，比较的是筹码自身的移动，而不是口径差异。
    """

    fields: dict[str, object] = {}
    provenance: dict[str, object] = {}

    current = build_chip_distribution(
        frame,
        symbol=code,
        source=source,
        adjustment_mode=adjust,
        data_date=data_date,
    )
    provenance["chip_distribution"] = {
        "symbol": current.symbol,
        "source": current.source,
        "status": current.status.value,
        "algorithm": current.algorithm,
        "algorithm_version": current.algorithm_version,
        "parameters": dict(current.parameters),
        "window": current.window,
        "input_digest": current.input_digest,
        "adjustment_mode": current.adjustment_mode,
        "data_date": current.data_date,
        "confidence": current.confidence,
        "total_weight": current.total_weight,
        "dense_zone_count": len(current.dense_zones),
        "error": current.error,
    }
    fields["chip_status"] = current.status.value
    fields["chip_context_json"] = json.dumps(
        {
            "chip_distribution": provenance["chip_distribution"],
            "chip_context": None,
        },
        default=str,
    )
    if current.status is not IndicatorStatus.OK:
        return fields, provenance

    fields["chip_source"] = current.source
    fields["chip_adjustment_mode"] = current.adjustment_mode
    fields["chip_algorithm_version"] = current.algorithm_version
    fields["chip_input_digest"] = current.input_digest
    fields["chip_price_low"] = current.price_low
    fields["chip_price_high"] = current.price_high
    if current.dense_zones:
        zone = current.dense_zones[0]
        fields["chip_dense_zone_low"] = zone.price_low
        fields["chip_dense_zone_high"] = zone.price_high
        fields["chip_dense_zone_share"] = zone.share

    if len(frame) < 2:
        return fields, provenance

    previous = build_chip_distribution(
        frame.iloc[:-1],
        symbol=code,
        source=source,
        adjustment_mode=adjust,
        data_date=str(frame["trade_date"].iloc[-2]),
    )
    if previous.status is not IndicatorStatus.OK:
        return fields, provenance

    context = build_chip_context(current, previous, latest_close=latest_close)
    fields["chip_dense_zone_shift"] = context.dense_zone_shift
    fields["chip_price_vs_dense_zone"] = context.price_vs_dense_zone
    provenance["chip_context"] = {
        **context.to_dict(),
        "status": IndicatorStatus.OK.value,
    }
    fields["chip_context_json"] = json.dumps(
        {
            "chip_distribution": provenance["chip_distribution"],
            "chip_context": provenance["chip_context"],
        },
        default=str,
    )
    return fields, provenance
