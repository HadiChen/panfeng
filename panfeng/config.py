"""Configuration loading and project path resolution."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
import re
from typing import Any

import yaml


@dataclass(frozen=True)
class StoragePaths:
    database: Path
    raw_directory: Path
    processed_directory: Path
    reports_directory: Path

    def ensure(self) -> None:
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.raw_directory.mkdir(parents=True, exist_ok=True)
        self.processed_directory.mkdir(parents=True, exist_ok=True)
        self.reports_directory.mkdir(parents=True, exist_ok=True)


@dataclass(frozen=True)
class AppConfig:
    root: Path
    storage: StoragePaths
    hithink_executable: str
    hithink_timeout_seconds: float
    akshare_timeout_seconds: float
    akshare_adjust: str
    hithink_min_interval_seconds: float = 0.25
    hithink_max_retries: int = 2
    hithink_backoff_seconds: float = 1.0
    hithink_index_history_cache_ttl_seconds: float = 86400


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = yaml.safe_load(handle) or {}
    if not isinstance(value, dict):
        raise ValueError(f"configuration must be a mapping: {path}")
    return value


def load_config(root: str | Path | None = None) -> AppConfig:
    project_root = Path(root or Path(__file__).resolve().parents[1]).resolve()
    source_path = project_root / "configs" / "data_sources.yaml"
    data = _read_yaml(source_path)
    storage_data = data.get("storage", {})

    def resolve(value: str, default: str) -> Path:
        candidate = Path(value or default)
        return candidate if candidate.is_absolute() else project_root / candidate

    storage = StoragePaths(
        database=resolve(
            storage_data.get("database", "data/panfeng.duckdb"), "data/panfeng.duckdb"
        ),
        raw_directory=resolve(
            storage_data.get("raw_directory", "data/raw"), "data/raw"
        ),
        processed_directory=resolve(
            storage_data.get("processed_directory", "data/processed"), "data/processed"
        ),
        reports_directory=resolve(
            storage_data.get("reports_directory", "data/reports"), "data/reports"
        ),
    )
    hithink = data.get("hithink", {})
    hithink_executable = str(hithink.get("executable", "hithink-finance"))
    if "/" in hithink_executable:
        executable_path = Path(hithink_executable)
        if not executable_path.is_absolute():
            executable_path = project_root / executable_path
        if executable_path.exists():
            hithink_executable = str(executable_path)
    akshare = data.get("akshare", {})
    return AppConfig(
        root=project_root,
        storage=storage,
        hithink_executable=hithink_executable,
        hithink_timeout_seconds=float(hithink.get("timeout_seconds", 60)),
        hithink_min_interval_seconds=float(hithink.get("min_interval_seconds", 0.25)),
        hithink_max_retries=int(hithink.get("max_retries", 2)),
        hithink_backoff_seconds=float(hithink.get("backoff_seconds", 1.0)),
        hithink_index_history_cache_ttl_seconds=float(
            hithink.get("index_history_cache_ttl_seconds", 86400)
        ),
        akshare_timeout_seconds=float(akshare.get("timeout_seconds", 60)),
        akshare_adjust=str(akshare.get("adjust", "qfq")),
    )


WATCHLIST_METADATA_KEYS = frozenset({"added_on", "reason", "rule_snapshot", "sector"})
WATCHLIST_RESERVED_KEYS = frozenset({"version", "change_log"})


@dataclass(frozen=True)
class WatchlistEntry:
    """One watchlist symbol plus its lifecycle metadata (batch 61.1)."""

    symbol: str
    group: str
    added_on: str | None = None
    reason: str | None = None
    rule_snapshot: str | None = None
    sector: str | None = None


def _resolve_watchlist_path(path: str | Path | None, root: str | Path | None) -> Path:
    project_root = Path(root or Path(__file__).resolve().parents[1]).resolve()
    watchlist_path = Path(path or project_root / "configs" / "watchlist.yaml")
    if not watchlist_path.is_absolute():
        watchlist_path = project_root / watchlist_path
    return watchlist_path


def _read_watchlist_entries(
    path: str | Path | None, root: str | Path | None
) -> tuple[dict[str, list[str]], dict[str, WatchlistEntry]]:
    """Parse bare symbols and symbol+metadata mappings into two views.

    The legacy ``dict[str, list[str]]`` view is preserved verbatim so all
    existing consumers (signal_input, flatten_watchlist, snapshot, ...) keep
    their contract; metadata is validated fail-closed and served separately.
    """
    data = _read_yaml(_resolve_watchlist_path(path, root))
    groups: dict[str, list[str]] = {}
    entries: dict[str, WatchlistEntry] = {}
    for group, values in data.items():
        if group in WATCHLIST_RESERVED_KEYS:
            continue
        if not isinstance(values, list):
            raise ValueError(f"watchlist group must be a list of strings: {group}")
        codes: list[str] = []
        for raw in values:
            metadata: dict[str, str] = {}
            if isinstance(raw, str):
                symbol = raw
            elif isinstance(raw, dict):
                unknown = set(raw) - {"symbol", *WATCHLIST_METADATA_KEYS}
                if unknown:
                    raise ValueError(
                        f"watchlist entry has unsupported keys: {sorted(unknown)}"
                    )
                raw_symbol = raw.get("symbol")
                if not isinstance(raw_symbol, str) or not raw_symbol.strip():
                    raise ValueError(
                        f"watchlist entry must declare a non-empty symbol: {group}"
                    )
                symbol = raw_symbol
                for key, value in raw.items():
                    if key == "symbol":
                        continue
                    if not isinstance(value, str):
                        raise ValueError(
                            f"watchlist entry {key} must be a string: {symbol}"
                        )
                    metadata[key] = value
                if "added_on" in metadata:
                    try:
                        date.fromisoformat(metadata["added_on"])
                    except ValueError as exc:
                        raise ValueError(
                            f"watchlist entry added_on must be ISO date: {symbol}"
                        ) from exc
                if "sector" in metadata and not re.fullmatch(
                    r"\d{6}\.TI", metadata["sector"]
                ):
                    raise ValueError(
                        f"watchlist entry sector must be <6 digits>.TI: {symbol}"
                    )
            else:
                raise ValueError(f"watchlist group must be a list of strings: {group}")
            codes.append(symbol)
            entry = WatchlistEntry(
                symbol=symbol,
                group=group,
                added_on=metadata.get("added_on"),
                reason=metadata.get("reason"),
                rule_snapshot=metadata.get("rule_snapshot"),
                sector=metadata.get("sector"),
            )
            existing = entries.get(symbol)
            if existing is not None:
                same_meta = (
                    existing.added_on == entry.added_on
                    and existing.reason == entry.reason
                    and existing.rule_snapshot == entry.rule_snapshot
                    and existing.sector == entry.sector
                )
                if not same_meta:
                    raise ValueError(f"conflicting watchlist metadata for {symbol}")
                continue
            entries[symbol] = entry
        groups[group] = codes
    return groups, entries


def load_watchlist(
    path: str | Path | None = None, root: str | Path | None = None
) -> dict[str, list[str]]:
    return _read_watchlist_entries(path, root)[0]


def load_watchlist_entries(
    path: str | Path | None = None, root: str | Path | None = None
) -> dict[str, WatchlistEntry]:
    return _read_watchlist_entries(path, root)[1]


def load_watchlist_version(
    path: str | Path | None = None, root: str | Path | None = None
) -> int | None:
    value = _read_yaml(_resolve_watchlist_path(path, root)).get("version")
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError("watchlist version must be a positive integer")
    return value


def load_watchlist_change_log(
    path: str | Path | None = None, root: str | Path | None = None
) -> list[dict[str, Any]]:
    value = _read_yaml(_resolve_watchlist_path(path, root)).get("change_log") or []
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError("watchlist change_log must be a list of mappings")
    return list(value)
