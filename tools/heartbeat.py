#!/usr/bin/env python3
"""Run the project-owned research-only heartbeat pipeline."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
import sys
from typing import NoReturn
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.automation.heartbeat import (
    render_heartbeat_text,
    run_heartbeat,
    write_heartbeat_artifacts,
    write_heartbeat_json,
)
from panfeng.automation.signal_input import load_automation_config
from panfeng.config import load_config, load_watchlist
from panfeng.reports.artifacts import make_report_id


SHANGHAI = ZoneInfo("Asia/Shanghai")
RUN_ID_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2})-(preopen|intraday|close|offline|review)-(\d{8}T\d{12}Z)$"
)


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise ValueError(message)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = _Parser(description=__doc__)
    parser.add_argument("--date", default=None)
    parser.add_argument(
        "--session",
        choices=("preopen", "intraday", "close", "offline", "review"),
        default=None,
    )
    parser.add_argument(
        "--refresh", choices=("none", "primary", "all"), default="primary"
    )
    parser.add_argument("--root", default=None)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--generated-at", default=None)
    parser.add_argument("--output-json", default=None)
    parser.add_argument("--format", choices=("json", "text"), default="text")
    return parser.parse_args(argv)


def main(
    argv: list[str] | None = None, *, now: datetime | None = None, runner=None
) -> int:
    try:
        args = parse_args(argv)
        current = now or datetime.now(SHANGHAI)
        if current.tzinfo is None or current.utcoffset() is None:
            raise ValueError("now must be timezone-aware")
        local = current.astimezone(SHANGHAI)
        trade_date = _trade_date(args.date, local)
        session = args.session or _default_session(local)
        generated_at, run_id = _identity(
            args.run_id, args.generated_at, trade_date, session, current
        )
        root = (
            Path(args.root).expanduser().resolve()
            if args.root
            else Path(__file__).resolve().parents[1]
        )
        app = load_config(root)
        watchlist_path = root / "configs" / "watchlist.yaml"
        automation_path = root / "configs" / "automation.yaml"
        watchlist = load_watchlist(path=watchlist_path, root=root)
        automation = load_automation_config(
            automation_path, watchlist=watchlist, project_root=root
        )
        run_dir = automation.output_directory / trade_date.isoformat() / run_id
        result = run_heartbeat(
            trade_date=trade_date.isoformat(),
            session=session,
            refresh=args.refresh,
            root=root,
            db=app.storage.database,
            watchlist=watchlist_path,
            automation_config=automation_path,
            run_dir=run_dir,
            generated_at=generated_at,
            max_probe_candidates=automation.max_probe_candidates,
            history_lookback_calendar_days=automation.history_lookback_calendar_days,
            adjust=app.akshare_adjust,
            runner=runner,
            portfolio_binding=automation.portfolio,
        )
        write_heartbeat_artifacts(run_dir, result, project_root=root)
        if args.output_json:
            destination = Path(args.output_json).expanduser().resolve()
            write_heartbeat_json(destination, result)
        if args.format == "json":
            print(
                json.dumps(
                    result, ensure_ascii=False, separators=(",", ":"), allow_nan=False
                )
            )
        else:
            print(render_heartbeat_text(result), end="")
        return 1 if result["status"] == "failed" else 0
    except Exception as exc:
        print(f"error: {_bounded_error(exc)}", file=sys.stderr)
        return 2


def _trade_date(raw: str | None, local: datetime) -> date:
    if raw is None:
        return local.date()
    try:
        value = date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError("date must be an ISO calendar date") from exc
    if value.isoformat() != raw:
        raise ValueError("date must be an ISO calendar date")
    return value


def _default_session(local: datetime) -> str:
    minutes = local.hour * 60 + local.minute
    if minutes < 9 * 60 + 30:
        return "preopen"
    if minutes < 15 * 60:
        return "intraday"
    return "close"


def _identity(
    raw_id: str | None,
    raw_time: str | None,
    trade_date: date,
    session: str,
    now: datetime,
) -> tuple[datetime, str]:
    explicit_time = _aware_timestamp(raw_time) if raw_time else None
    if raw_id is None:
        generated = explicit_time or now.astimezone(timezone.utc)
        return generated, make_report_id(trade_date, session, generated)
    match = RUN_ID_RE.fullmatch(raw_id)
    if (
        match is None
        or match.group(1) != trade_date.isoformat()
        or match.group(2) != session
    ):
        raise ValueError("run_id must match date and session")
    encoded = datetime.strptime(match.group(3), "%Y%m%dT%H%M%S%fZ").replace(
        tzinfo=timezone.utc
    )
    if explicit_time is not None and explicit_time.astimezone(timezone.utc) != encoded:
        raise ValueError("run_id and generated_at must encode the same UTC timestamp")
    return explicit_time or encoded, raw_id


def _aware_timestamp(raw: str) -> datetime:
    try:
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("generated_at must be a timezone-aware ISO timestamp") from exc
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("generated_at must be a timezone-aware ISO timestamp")
    return value


def _bounded_error(exc: Exception) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    text = re.sub(r"(?:[A-Za-z]:)?[/\\][^\s:]+", "<path>", text)
    return text[:240]


if __name__ == "__main__":
    raise SystemExit(main())
