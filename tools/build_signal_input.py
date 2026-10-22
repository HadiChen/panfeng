#!/usr/bin/env python3
"""Build a deterministic, offline signal-input artifact."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
import sys
from typing import Any, NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.automation.signal_input import build_signal_input, load_automation_config
from panfeng.config import load_config, load_watchlist
from panfeng.data.time_context import MARKET_TZ
from panfeng.reports.artifacts import (
    _bundle_lock,
    atomic_write_immutable,
    project_relative_path,
)


class _ArgumentParser(argparse.ArgumentParser):
    """Raise a regular exception so callers get one bounded error line."""

    def error(self, message: str) -> NoReturn:
        raise ValueError(message)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = _ArgumentParser(description=__doc__)
    parser.add_argument(
        "--date", required=True, dest="trade_date", help="ISO trade date"
    )
    parser.add_argument(
        "--session", default="close", choices=("preopen", "intraday", "close")
    )
    parser.add_argument("--root", default=None, help="project root")
    parser.add_argument("--db", default=None, help="DuckDB path")
    parser.add_argument("--watchlist", default=None, help="watchlist YAML path")
    parser.add_argument(
        "--automation-config", default=None, help="automation YAML path"
    )
    parser.add_argument(
        "--probe-json", action="append", default=[], help="persisted probe JSON path"
    )
    parser.add_argument(
        "--output-json", required=True, help="signal-input artifact path"
    )
    parser.add_argument(
        "--generated-at", default=None, help="timezone-aware ISO timestamp"
    )
    return parser.parse_args(argv)


def main(
    argv: list[str] | None = None,
    *,
    now: datetime | None = None,
) -> int:
    try:
        args = parse_args(argv)
        root = (
            Path(args.root).expanduser().resolve()
            if args.root
            else Path(__file__).resolve().parents[1]
        )
        config = load_config(root)
        watchlist_path = _resolve_path(
            args.watchlist, root / "configs" / "watchlist.yaml", root
        )
        automation_path = _resolve_path(
            args.automation_config, root / "configs" / "automation.yaml", root
        )
        db_path = _resolve_path(args.db, config.storage.database, root)
        output_path = Path(args.output_json).expanduser().resolve()
        generated_at = (
            _parse_timestamp(args.generated_at)
            if args.generated_at
            else (now or datetime.now(timezone.utc))
        )
        if generated_at.tzinfo is None or generated_at.utcoffset() is None:
            raise ValueError("generated_at must be timezone-aware")
        watchlist = load_watchlist(path=watchlist_path, root=root)
        automation = load_automation_config(
            automation_path, watchlist=watchlist, project_root=root
        )
        payload = build_signal_input(
            db_path,
            run_id=output_path.parent.name,
            trade_date=args.trade_date,
            generated_at=generated_at,
            mode=args.session,
            watchlist=watchlist,
            config=automation,
            probe_paths=tuple(Path(value).expanduser() for value in args.probe_json),
            project_root=root,
            # 登记真实池子：universe manifest 不再写死 configs/watchlist.yaml。
            watchlist_path=watchlist_path,
            allow_universe_create=(
                (now or datetime.now(timezone.utc)).astimezone(MARKET_TZ).date()
                == date.fromisoformat(args.trade_date)
            ),
        )
        payload = dict(payload)
        payload["generated_at"] = generated_at.isoformat()
        artifact_bytes = _dump_json(payload)
        with _bundle_lock(output_path.parent / f".{output_path.name}.lock"):
            if output_path.exists():
                if output_path.read_bytes() != artifact_bytes:
                    raise ValueError("immutable signal input output conflict")
            else:
                atomic_write_immutable(output_path, artifact_bytes)
        summary = {
            "artifact_type": "signal_input",
            "trade_date": payload["trade_date"],
            "row_count": len(payload.get("rows", [])),
            "output_json": project_relative_path(output_path, project_root=root),
        }
        print(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
        return 0
    except Exception as exc:
        print(f"error: {_bounded_error(exc)}", file=sys.stderr)
        return 2


def _resolve_path(raw: str | None, default: Path, root: Path) -> Path:
    if raw is None:
        return default.resolve()
    candidate = Path(raw).expanduser()
    return (
        (root / candidate).resolve()
        if not candidate.is_absolute()
        else candidate.resolve()
    )


def _parse_timestamp(raw: str) -> datetime:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("generated_at must be a timezone-aware ISO timestamp")
    try:
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("generated_at must be a timezone-aware ISO timestamp") from exc
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("generated_at must be a timezone-aware ISO timestamp")
    return value


def _dump_json(payload: dict[str, Any]) -> bytes:
    try:
        text = json.dumps(
            payload, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "signal input contains non-finite or non-serializable values"
        ) from exc
    return (text + "\n").encode("utf-8")


def _bounded_error(exc: Exception) -> str:
    message = str(exc).strip() or exc.__class__.__name__
    # Keep diagnostics useful without exposing local filesystem layout.
    message = re.sub(r"(?:[A-Za-z]:)?[/\\][^\s:]+", "<path>", message)
    return message[:240]


if __name__ == "__main__":
    raise SystemExit(main())
