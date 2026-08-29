"""Automation-only signal input configuration loading."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
import math
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pandas as pd
import yaml

from panfeng.data.source_status import SourceGate, SourceObservation, source_gate_to_dict
from panfeng.indicators import build_features
from panfeng.regime import market_regime, sector_stage
from panfeng.reports.snapshot import load_probe_artifact
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.symbols import Symbol, flatten_watchlist, normalize_thscode

DAILY_HISTORY_STATUS_KIND = "daily_history"


class _AutomationLoader(yaml.SafeLoader):
    """Dedicated loader that rejects duplicate mapping keys."""


def _construct_unique_mapping(loader: _AutomationLoader, node: yaml.nodes.MappingNode, deep: bool = False) -> dict[Any, Any]:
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


@dataclass(frozen=True)
class AutomationConfig:
    history_lookback_calendar_days: int
    max_probe_candidates: int
    sector_by_symbol: Mapping[str, str]
    output_directory: Path


def load_automation_config(
    path: str | Path,
    *,
    watchlist: Mapping[str, list[str]],
    project_root: str | Path | None = None,
) -> AutomationConfig:
    root = Path(project_root or Path(__file__).resolve().parents[2]).resolve()
    config_path = Path(path)
    if not config_path.is_absolute():
        config_path = (root / config_path).resolve()
    data = _read_automation_yaml(config_path)
    required_keys = {
        "history_lookback_calendar_days",
        "max_probe_candidates",
        "output_directory",
        "sector_by_symbol",
    }
    missing = sorted(required_keys - data.keys())
    if missing:
        raise ValueError(f"automation config is missing required keys: {', '.join(missing)}")
    unknown = sorted(set(data) - required_keys)
    if unknown:
        raise ValueError(f"automation config has unsupported keys: {', '.join(unknown)}")

    watchlist_symbols = {
        symbol.thscode: symbol
        for symbol in flatten_watchlist(dict(watchlist))
    }
    sector_indices = {
        symbol.thscode
        for symbol in flatten_watchlist({"sector_indices": list(watchlist.get("sector_indices", []))})
    }
    sector_by_symbol = _validate_sector_mapping(
        data["sector_by_symbol"],
        watchlist_symbols=watchlist_symbols,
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
        output_directory=_resolve_output_directory(data["output_directory"], project_root=root),
    )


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
        symbol = normalize_thscode(raw_symbol)
        if symbol.thscode in normalized:
            raise ValueError(f"normalized duplicate symbol in sector_by_symbol: {symbol.thscode}")
        watchlist_symbol = watchlist_symbols.get(symbol.thscode)
        if watchlist_symbol is None:
            raise ValueError(f"mapped symbol must exist in watchlist: {symbol.thscode}")
        if watchlist_symbol.asset_type not in {"stock", "etf"}:
            raise ValueError("sector_by_symbol keys must be stock or etf symbols")
        if not isinstance(raw_sector, str):
            raise ValueError(f"sector_by_symbol value must be a sector index symbol: {raw_symbol}")
        sector = normalize_thscode(raw_sector)
        if sector.asset_type != "sector_index":
            raise ValueError(f"sector_by_symbol value must be a sector index symbol: {raw_symbol}")
        if sector.thscode not in sector_indices:
            raise ValueError(f"sector_by_symbol value must come from watchlist sector_indices: {sector.thscode}")
        normalized[symbol.thscode] = sector.thscode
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
    resolved = candidate.resolve() if candidate.is_absolute() else (project_root / candidate).resolve()
    try:
        resolved.relative_to(project_root)
    except ValueError as exc:
        raise ValueError("output_directory must stay inside the project root") from exc
    return resolved


def build_signal_input(
    db_path: str | Path,
    *,
    trade_date: str,
    watchlist: Mapping[str, list[str]],
    config: AutomationConfig,
    probe_paths: Sequence[str | Path] = (),
) -> dict[str, Any]:
    requested_date = _iso_trade_date(trade_date)
    watchlist_symbols = {
        symbol.thscode: symbol
        for symbol in flatten_watchlist(dict(watchlist))
    }
    sector_indices = {
        symbol.thscode
        for symbol in flatten_watchlist({"sector_indices": list(watchlist.get("sector_indices", []))})
    }
    probe_artifacts, probe_error_reason = _load_probe_artifacts(probe_paths, trade_date=requested_date)
    validated_sector_by_symbol = _validate_sector_mapping(
        config.sector_by_symbol,
        watchlist_symbols=watchlist_symbols,
        sector_indices=sector_indices,
    )
    technology_holdings = {
        normalize_thscode(raw, "stock").thscode
        for raw in watchlist.get("technology_holdings", [])
    }

    with DuckDBStore(db_path) as store:
        benchmark_adjust = _preferred_adjust(
            store,
            "000001.SH",
            DAILY_HISTORY_STATUS_KIND,
            table="index_daily_bars",
            trade_date=requested_date,
        )
        benchmark_history = _history_frame(
            store,
            table="index_daily_bars",
            thscode="000001.SH",
            trade_date=requested_date,
            adjust=benchmark_adjust,
        )
        _exact_feature_row(benchmark_history, requested_date, "000001.SH")
        benchmark_features = build_features(benchmark_history.copy())
        _require_finite_fields(
            _exact_feature_row(benchmark_features, requested_date, "000001.SH"),
            symbol="000001.SH",
            fields=("close", "ma20", "ma60"),
            context="market regime",
        )
        market_state = market_regime(benchmark_features.tail(1)).iloc[0]
        if market_state == "unavailable":
            raise ValueError("000001.SH history is insufficient for market regime")
        benchmark_close = benchmark_history.loc[:, ["trade_date", "close"]].rename(columns={"close": "benchmark_close"})

        rows: list[dict[str, Any]] = []
        for code, sector_code in validated_sector_by_symbol.items():
            symbol = watchlist_symbols.get(code)
            if symbol is None or symbol.asset_type not in {"stock", "etf"}:
                raise ValueError(f"signal input mapping must reference a watchlist stock or etf: {code}")
            bar_table = "fund_daily_bars" if symbol.asset_type == "etf" else "daily_bars"
            history_source = _preferred_history_source(store, code, asset_type=symbol.asset_type)
            adjust = _preferred_adjust(
                store,
                code,
                DAILY_HISTORY_STATUS_KIND,
                table=bar_table,
                trade_date=requested_date,
                source=history_source,
            )
            history = _history_frame(
                store,
                table=bar_table,
                thscode=code,
                trade_date=requested_date,
                adjust=adjust,
                source=history_source,
            )
            aligned_history = history.merge(benchmark_close, on="trade_date", how="left")
            features = build_features(aligned_history.copy())
            features["prior_high_20"] = pd.to_numeric(features["close"], errors="coerce").shift(1).rolling(20, min_periods=20).max()
            feature_row = _exact_feature_row(features, requested_date, code)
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
                trade_date=requested_date,
            )
            sector_history = _history_frame(
                store,
                table="index_daily_bars",
                thscode=sector_code,
                trade_date=requested_date,
                adjust=sector_adjust,
            )
            sector_aligned = sector_history.merge(benchmark_close, on="trade_date", how="left")
            sector_features = build_features(sector_aligned.copy())
            sector_row = _exact_feature_row(sector_features, requested_date, sector_code)
            _require_finite_fields(
                sector_row,
                symbol=sector_code,
                fields=("close", "ma5", "ma20", "relative_strength"),
                context="sector stage",
            )
            sector_state = sector_stage(sector_features.loc[[sector_row.name]]).iloc[0]
            if sector_state == "unavailable":
                raise ValueError(f"{sector_code} history is insufficient for sector stage")

            daily_gate = _daily_row_gate(store, code, requested_date, required_source=history_source)
            intraday_gate = _intraday_row_gate(code, requested_date, probe_artifacts, probe_error_reason=probe_error_reason)
            rows.append(
                {
                    "code": code,
                    "name": _row_name(store, code),
                    "trade_date": requested_date.isoformat(),
                    "bar_table": bar_table,
                    "source": history_source,
                    "adjust": adjust,
                    "sector_code": sector_code,
                    "technology_holding": code in technology_holdings,
                    "close": _json_number(feature_row.get("close")),
                    "low": _json_number(feature_row.get("low")),
                    "ma5": _json_number(feature_row.get("ma5")),
                    "ma20": _json_number(feature_row.get("ma20")),
                    "ma60": _json_number(feature_row.get("ma60")),
                    "rsi6": _json_number(feature_row.get("rsi6")),
                    "rsi14": _json_number(feature_row.get("rsi14")),
                    "volume_ratio_5": _json_number(feature_row.get("volume_ratio_5")),
                    "volume_5_vs_prev5_ratio": _json_number(feature_row.get("volume_5_vs_prev5_ratio")),
                    "distance_ma5_pct": _json_number(feature_row.get("distance_ma5_pct")),
                    "distance_ma20_pct": _json_number(feature_row.get("distance_ma20_pct")),
                    "high_20": _json_number(feature_row.get("high_20")),
                    "low_20": _json_number(feature_row.get("low_20")),
                    "prior_high_20": _json_number(feature_row.get("prior_high_20")),
                    "relative_strength": _json_number(feature_row.get("relative_strength")),
                    "market_regime": market_state,
                    "sector_stage": sector_state,
                    "gates": {
                        "daily": daily_gate,
                        "intraday": intraday_gate,
                    },
                }
            )

    return {
        "schema_version": 1,
        "artifact_type": "signal_input",
        "trade_date": requested_date.isoformat(),
        "gates": _fallback_root_gates(),
        "rows": rows,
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
) -> str:
    rows = store.read_source_status(thscode, data_kind)
    available_adjusts: set[str] = set()
    for row in rows:
        row_source, status, _checked_at, _last_success_at, _provider, requested_adjust, effective_adjust, _error_message, _data_date = row
        if str(row_source).strip().lower() != source.lower():
            continue
        if status == "conflict":
            raise ValueError(f"{thscode} history adjust source status is conflicting")
        if status != "available":
            continue
        candidate = _normalize_adjust_token(effective_adjust) or _normalize_adjust_token(requested_adjust)
        if candidate is None:
            raise ValueError(f"{thscode} history adjust is missing from source status")
        available_adjusts.add(candidate)
    if len(available_adjusts) > 1:
        raise ValueError(f"{thscode} history adjust is ambiguous")
    bar_adjusts = _history_adjusts(store, table=table, thscode=thscode, trade_date=trade_date, source=source)
    if len(bar_adjusts) > 1:
        raise ValueError(f"{thscode} history adjust is ambiguous")
    if available_adjusts:
        chosen = next(iter(available_adjusts))
        if bar_adjusts and chosen not in bar_adjusts:
            raise ValueError(f"{thscode} history adjust does not match stored bars")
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
) -> pd.DataFrame:
    if table not in {"daily_bars", "fund_daily_bars", "index_daily_bars"}:
        raise ValueError(f"unsupported history table: {table}")
    frame = store.connection.execute(
        f"""
        SELECT thscode, trade_date, open, high, low, close, volume, turnover, source, adjust, timestamp, ingested_at
        FROM {table}
        WHERE thscode = ? AND source = ? AND adjust = ? AND trade_date <= ?
        ORDER BY trade_date
        """,
        [thscode, source, adjust, trade_date],
    ).fetchdf()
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
    row = store.connection.execute("SELECT name FROM symbols WHERE thscode = ?", [thscode]).fetchone()
    if row is None or not row[0]:
        return thscode
    return str(row[0])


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
        raise ValueError(f"{symbol} history is insufficient for {context}: {', '.join(missing)}")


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


def _fallback_root_gates() -> dict[str, dict[str, Any]]:
    return {
        "daily": _blocked_gate("conservative fallback only"),
        "intraday": _blocked_gate("conservative fallback only"),
    }


def _blocked_gate(reason: str) -> dict[str, Any]:
    return {"status": "unavailable", "allowed": False, "reason": reason, "observations": []}


def _load_probe_artifacts(probe_paths: Sequence[str | Path], *, trade_date: date) -> tuple[list[Any], str | None]:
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
) -> dict[str, Any]:
    gate = store.source_gate(thscode, DAILY_HISTORY_STATUS_KIND)
    return source_gate_to_dict(
        gate,
        required_sources=frozenset({required_source}),
        expected_data_date=trade_date.isoformat(),
    )


def _preferred_history_source(store: DuckDBStore, thscode: str, *, asset_type: str) -> str:
    if asset_type == "etf":
        # Hithink remains the canonical ETF path; AKShare is selected only
        # when the upstream fund endpoint is unavailable for this symbol.
        if _has_available_source(store, thscode, DAILY_HISTORY_STATUS_KIND, "hithink"):
            return "hithink"
        if _has_available_source(store, thscode, DAILY_HISTORY_STATUS_KIND, "akshare"):
            return "akshare"
    return "hithink"


def _has_available_source(store: DuckDBStore, thscode: str, data_kind: str, source: str) -> bool:
    return any(
        str(row[0]).strip().lower() == source.lower() and row[1] == "available"
        for row in store.read_source_status(thscode, data_kind)
    )


def _intraday_row_gate(
    thscode: str,
    trade_date: date,
    probe_artifacts: Sequence[Any],
    *,
    probe_error_reason: str | None = None,
) -> dict[str, Any]:
    trade_date_text = trade_date.strftime("%Y%m%d")
    for artifact in probe_artifacts:
        gate = _intraday_gate_from_artifact(artifact, thscode=thscode, trade_date=trade_date, trade_date_text=trade_date_text)
        if gate is not None:
            return gate
    if probe_error_reason is not None:
        return _blocked_gate(f"persisted intraday confirmation is unavailable: {probe_error_reason}")
    return _blocked_gate("persisted intraday confirmation is unavailable")


def _intraday_gate_from_artifact(
    artifact: Any,
    *,
    thscode: str,
    trade_date: date,
    trade_date_text: str,
) -> dict[str, Any] | None:
    if getattr(artifact, "schema_version", None) != 1 or getattr(artifact, "audit_capability", None) != "complete":
        return None
    content = getattr(artifact, "content", None)
    if not isinstance(content, Mapping):
        return None
    if content.get("thscode") != thscode or content.get("trade_date") != trade_date_text:
        return None
    validation = content.get("validation")
    if not isinstance(validation, Mapping):
        return None
    if validation.get("status") != "available" or validation.get("allowed_for_signal") is not True:
        return None
    generated_at = _aware_datetime(content.get("generated_at"))
    if generated_at is None:
        return None
    sources = content.get("sources")
    if not isinstance(sources, list):
        return None
    observations: list[SourceObservation] = []
    for source in sources:
        observation, reason = _probe_observation(source, generated_at=generated_at, trade_date=trade_date)
        if observation is None:
            return _blocked_gate(f"persisted intraday confirmation is unavailable: {reason}")
        observations.append(observation)
    if len(observations) < 2:
        return None
    gate = SourceGate(
        status="available",
        allowed=True,
        reason="persisted intraday confirmation is available",
        observations=tuple(observations),
    )
    return source_gate_to_dict(
        gate,
        required_sources=frozenset({"tencent", "eastmoney"}),
        expected_data_date=trade_date.isoformat(),
    )


def _probe_observation(source: Any, *, generated_at: datetime, trade_date: date) -> tuple[SourceObservation | None, str | None]:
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
        provider=None,
        requested_adjust=None,
        effective_adjust=None,
        error_message=None,
        data_date=data_date,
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
