"""Serve the production dashboard against disposable E2E artifacts."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import duckdb


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from panfeng.dashboard.api import create_dashboard_app  # noqa: E402
from panfeng.dashboard.config import DashboardConfig  # noqa: E402
from tests.dashboard_fixtures import (  # noqa: E402
    build_dashboard_artifacts,
    build_dashboard_index,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=18765)
    return parser.parse_args()


def main() -> int:
    import uvicorn

    args = parse_args()
    if not 1 <= args.port <= 65535:
        raise SystemExit("port must be between 1 and 65535")

    static_root = REPOSITORY_ROOT / "web" / "dist"
    if not (static_root / "index.html").is_file():
        raise SystemExit("production dashboard is not built; run pnpm run build")

    with TemporaryDirectory(prefix="panfeng-dashboard-e2e-") as temporary:
        fixture_root = Path(temporary)
        index = build_dashboard_index(
            fixture_root / "index.duckdb", include_artifact_cases=True
        )
        reports_root = fixture_root / "reports" / "daily"
        build_dashboard_artifacts(reports_root, index=index)
        with duckdb.connect(str(index["path"])) as connection:
            connection.execute(
                "UPDATE report_runs SET generated_at = TIMESTAMP '2099-01-01 00:00:00' "
                "WHERE report_id = ?",
                ["2026-08-29-close-20260829T070000000000Z"],
            )
        config = DashboardConfig(
            project_root=REPOSITORY_ROOT,
            database_path=index["path"],
            daily_reports_root=reports_root,
            static_root=static_root,
            host="127.0.0.1",
            port=args.port,
        )
        uvicorn.run(
            create_dashboard_app(config),
            host=config.host,
            port=config.port,
            access_log=False,
            log_level="warning",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
