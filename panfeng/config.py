"""Configuration loading and project path resolution."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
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


def load_watchlist(
    path: str | Path | None = None, root: str | Path | None = None
) -> dict[str, list[str]]:
    project_root = Path(root or Path(__file__).resolve().parents[1]).resolve()
    watchlist_path = Path(path or project_root / "configs" / "watchlist.yaml")
    if not watchlist_path.is_absolute():
        watchlist_path = project_root / watchlist_path
    data = _read_yaml(watchlist_path)
    result: dict[str, list[str]] = {}
    for group, values in data.items():
        if not isinstance(values, list) or not all(
            isinstance(item, str) for item in values
        ):
            raise ValueError(f"watchlist group must be a list of strings: {group}")
        result[group] = values
    return result
