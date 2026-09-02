"""Run the local read-only Panfeng dashboard."""

from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn

from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import (
    DEFAULT_DASHBOARD_HOST,
    DEFAULT_DASHBOARD_PORT,
    load_dashboard_config,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _loopback_host(value: str) -> str:
    if value != DEFAULT_DASHBOARD_HOST:
        raise argparse.ArgumentTypeError(
            f"dashboard host must be {DEFAULT_DASHBOARD_HOST}"
        )
    return value


def _port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("dashboard port must be an integer") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("dashboard port must be between 1 and 65535")
    return port


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=PROJECT_ROOT,
        help="Panfeng project root (default: repository root)",
    )
    parser.add_argument(
        "--host",
        type=_loopback_host,
        default=DEFAULT_DASHBOARD_HOST,
        help=f"listen host (fixed to {DEFAULT_DASHBOARD_HOST})",
    )
    parser.add_argument(
        "--port",
        type=_port,
        default=DEFAULT_DASHBOARD_PORT,
        help=f"listen port (default: {DEFAULT_DASHBOARD_PORT})",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config = load_dashboard_config(
        args.root,
        host=args.host,
        port=args.port,
    )
    uvicorn.run(
        create_dashboard_app(config),
        host=config.host,
        port=config.port,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
