"""Immutable, loopback-only configuration for the local dashboard."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from panfeng.config import load_config

DEFAULT_DASHBOARD_HOST = "127.0.0.1"
DEFAULT_DASHBOARD_PORT = 8765


@dataclass(frozen=True)
class DashboardConfig:
    """Resolved paths and network boundary for the read-only dashboard."""

    project_root: Path
    database_path: Path
    daily_reports_root: Path
    static_root: Path
    host: str = DEFAULT_DASHBOARD_HOST
    port: int = DEFAULT_DASHBOARD_PORT

    def __post_init__(self) -> None:
        if self.host != DEFAULT_DASHBOARD_HOST:
            raise ValueError("dashboard host must be 127.0.0.1")
        if isinstance(self.port, bool) or not isinstance(self.port, int):
            raise ValueError("dashboard port must be an integer")
        if not 1 <= self.port <= 65535:
            raise ValueError("dashboard port must be between 1 and 65535")


def load_dashboard_config(
    root: str | Path | None = None,
    *,
    host: str = DEFAULT_DASHBOARD_HOST,
    port: int = DEFAULT_DASHBOARD_PORT,
) -> DashboardConfig:
    """Resolve dashboard paths without initializing storage or creating files."""

    app_config = load_config(root)
    return DashboardConfig(
        project_root=app_config.root,
        database_path=app_config.storage.database,
        daily_reports_root=app_config.storage.reports_directory / "daily",
        static_root=app_config.root / "web" / "dist",
        host=host,
        port=port,
    )
