from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from panfeng.dashboard.config import (
    DEFAULT_DASHBOARD_HOST,
    DEFAULT_DASHBOARD_PORT,
    DashboardConfig,
    load_dashboard_config,
)


def _write_data_source_config(
    project_root: Path,
    *,
    database: Path | str = "data/panfeng.duckdb",
    reports_directory: Path | str = "data/reports",
) -> None:
    config_dir = project_root / "configs"
    config_dir.mkdir(parents=True)
    (config_dir / "data_sources.yaml").write_text(
        f"storage:\n  database: {database}\n  reports_directory: {reports_directory}\n",
        encoding="utf-8",
    )


def _filesystem_entries(root: Path) -> set[Path]:
    return {path.relative_to(root) for path in root.rglob("*")}


def test_dashboard_config_uses_fixed_local_defaults_and_existing_storage_paths(
    tmp_path,
):
    _write_data_source_config(tmp_path)

    config = load_dashboard_config(tmp_path)

    assert config == DashboardConfig(
        project_root=tmp_path.resolve(),
        database_path=tmp_path.resolve() / "data/panfeng.duckdb",
        daily_reports_root=tmp_path.resolve() / "data/reports/daily",
        static_root=tmp_path.resolve() / "web/dist",
        host=DEFAULT_DASHBOARD_HOST,
        port=DEFAULT_DASHBOARD_PORT,
    )
    assert config.host == "127.0.0.1"
    assert config.port == 8765


def test_dashboard_config_preserves_absolute_storage_paths_outside_project_root(
    tmp_path,
):
    project_root = tmp_path / "project"
    external_root = tmp_path / "external"
    database = external_root / "panfeng.duckdb"
    reports = external_root / "reports"
    _write_data_source_config(
        project_root, database=database, reports_directory=reports
    )

    config = load_dashboard_config(project_root)

    assert config.database_path == database
    assert config.daily_reports_root == reports / "daily"
    assert config.static_root == project_root.resolve() / "web/dist"


@pytest.mark.parametrize(
    "host",
    ["0.0.0.0", "localhost", "::1", "192.168.1.10", "example.com", ""],
)
def test_dashboard_config_rejects_any_host_other_than_ipv4_loopback(tmp_path, host):
    _write_data_source_config(tmp_path)

    with pytest.raises(ValueError, match="127.0.0.1"):
        load_dashboard_config(tmp_path, host=host)


@pytest.mark.parametrize("port", [True, False, 0, -1, 65536, "8765", None])
def test_dashboard_config_rejects_invalid_ports(tmp_path, port):
    _write_data_source_config(tmp_path)

    with pytest.raises(ValueError, match="port"):
        load_dashboard_config(tmp_path, port=port)


def test_loading_dashboard_config_does_not_create_storage_or_static_paths(tmp_path):
    _write_data_source_config(tmp_path)
    before = _filesystem_entries(tmp_path)

    config = load_dashboard_config(tmp_path)

    assert _filesystem_entries(tmp_path) == before
    assert not config.database_path.exists()
    assert not config.daily_reports_root.exists()
    assert not config.static_root.exists()


def test_dashboard_config_is_immutable(tmp_path):
    _write_data_source_config(tmp_path)
    config = load_dashboard_config(tmp_path)

    with pytest.raises(FrozenInstanceError):
        setattr(config, "port", 9000)
