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
    # 批次 57：研究族工件根。缺省从 project_root 派生，且必须位于其之内
    # —— 端点只在这些目录里读工件，越界即拒绝。
    factor_reports_root: Path | None = None
    rotation_reports_root: Path | None = None
    event_reports_root: Path | None = None
    evidence_root: Path | None = None

    def __post_init__(self) -> None:
        if self.host != DEFAULT_DASHBOARD_HOST:
            raise ValueError("dashboard host must be 127.0.0.1")
        if isinstance(self.port, bool) or not isinstance(self.port, int):
            raise ValueError("dashboard port must be an integer")
        if not 1 <= self.port <= 65535:
            raise ValueError("dashboard port must be between 1 and 65535")
        project_root = Path(self.project_root).resolve(strict=False)
        for name, default in (
            (
                "factor_reports_root",
                project_root / "data" / "reports" / "factors",
            ),
            (
                "rotation_reports_root",
                project_root / "data" / "reports" / "rotation",
            ),
            (
                "event_reports_root",
                project_root / "data" / "reports" / "event",
            ),
            (
                "evidence_root",
                project_root / "docs" / "v2" / "implementation-plan" / "evidence",
            ),
        ):
            value = getattr(self, name)
            resolved = (
                Path(default) if value is None else Path(value).resolve(strict=False)
            )
            if not resolved.is_relative_to(project_root):
                raise ValueError(f"{name} must live inside the project root")
            object.__setattr__(self, name, resolved)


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
        factor_reports_root=app_config.root / "data" / "reports" / "factors",
        rotation_reports_root=app_config.root / "data" / "reports" / "rotation",
        event_reports_root=app_config.root / "data" / "reports" / "event",
        evidence_root=app_config.root
        / "docs"
        / "v2"
        / "implementation-plan"
        / "evidence",
        host=host,
        port=port,
    )
