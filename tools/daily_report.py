#!/usr/bin/env python3
"""Build and index an immutable Phase 6 daily decision report."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import cast

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.reports.artifacts import (
    make_report_id,
    project_relative_path,
    resolve_report_run_dir,
    validate_report_id,
    write_daily_bundle,
)
from panfeng.reports.daily import build_daily_report
from panfeng.reports.render import render_daily_markdown
from panfeng.reports.snapshot import build_report_snapshot
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import open_snapshot_store, writer_lease


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None, help="project root")
    parser.add_argument("--db", default=None, help="DuckDB path")
    parser.add_argument("--watchlist", default=None, help="watchlist YAML path")
    parser.add_argument("--signal-json", default=None, help="optional signal JSON path")
    parser.add_argument(
        "--probe-json", action="append", default=[], help="optional probe JSON path"
    )
    parser.add_argument("--output-root", default=None, help="daily output root")
    parser.add_argument(
        "--date", dest="date", default=None, type=_iso_date, help="ISO trade date"
    )
    parser.add_argument(
        "--trade-date",
        dest="trade_date_legacy",
        default=None,
        type=_iso_date,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--session", default="close", choices=sorted({"preopen", "intraday", "close"})
    )
    parser.add_argument(
        "--generated-at",
        default=None,
        type=_aware_timestamp,
        help="UTC timestamp override",
    )
    parser.add_argument("--report-id", default=None, help="explicit report identifier")
    parser.add_argument(
        "--run-id",
        dest="run_id",
        default=None,
        help="heartbeat run identifier for the artifact header (TODO:761)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, *, now: datetime | None = None) -> int:
    try:
        args = parse_args(argv)
        trade_date = _resolve_trade_date(args)
        project_root = Path(args.root).resolve() if args.root else Path.cwd().resolve()
        config = load_config(project_root)
        db_path = Path(args.db).expanduser() if args.db else config.storage.database
        watchlist_path = (
            Path(args.watchlist).expanduser()
            if args.watchlist
            else project_root / "configs" / "watchlist.yaml"
        )
        output_root = (
            Path(args.output_root).expanduser()
            if args.output_root
            else config.storage.reports_directory / "daily"
        )
        generated_at = args.generated_at or now or datetime.now(timezone.utc)
        report_id = _report_id(
            args.report_id,
            trade_date=trade_date,
            session=args.session,
            generated_at=generated_at,
        )
        run_dir = resolve_report_run_dir(
            output_root,
            trade_date=trade_date,
            session=args.session,
            report_id=report_id,
        )
        existing_summary = _existing_report_summary(
            run_dir,
            project_root=project_root,
            report_id=report_id,
            trade_date=trade_date,
            session=args.session,
            generated_at=generated_at,
        )
        if existing_summary is not None:
            print(json.dumps(existing_summary, ensure_ascii=False))
            return 0
        signal_path = Path(args.signal_json).expanduser() if args.signal_json else None
        probe_paths = tuple(Path(path).expanduser() for path in args.probe_json)
        _require_existing_database(db_path)

        with open_snapshot_store(
            db_path, owner="daily_report:migrate"
        ) as snapshot_store:
            snapshot = build_report_snapshot(
                snapshot_store,
                project_root=project_root,
                trade_date=trade_date,
                generated_at=generated_at,
                watchlist_path=watchlist_path,
                signal_path=signal_path,
                probe_paths=probe_paths,
            )
        snapshot_payload = snapshot.to_dict()
        report = build_daily_report(
            snapshot,
            report_id=report_id,
            session=args.session,
            run_id=args.run_id or os.environ.get("PANFENG_RUN_ID") or None,
            upstream=_upstream_descriptors(
                project_root, signal_path=signal_path, probe_paths=probe_paths
            ),
        )
        markdown = render_daily_markdown(report)
        bundle = write_daily_bundle(run_dir, snapshot_payload, report, markdown)
        run_row = {
            "report_id": report_id,
            "trade_date": trade_date,
            "session": args.session,
            "generated_at": generated_at,
            "decision_status": report["decision_status"],
            "schema_version": report["schema_version"],
            "input_digest": bundle["input_digest"],
            "snapshot_path": project_relative_path(
                bundle["snapshot_path"], project_root=project_root
            ),
            "json_path": project_relative_path(
                bundle["report_path"], project_root=project_root
            ),
            "markdown_path": project_relative_path(
                bundle["markdown_path"], project_root=project_root
            ),
        }
        signals = _signal_rows(report, snapshot_payload)
        with writer_lease(db_path, owner="daily_report"):
            store = DuckDBStore(db_path)
            try:
                store.index_daily_report(run_row, signals)
            finally:
                close = getattr(store, "close", None)
                if callable(close):
                    close()

        summary = {
            "report_id": report_id,
            "trade_date": trade_date.isoformat(),
            "session": args.session,
            "decision_status": report["decision_status"],
            "indexed": True,
            "signal_count": len(signals),
            "bundle": {
                "run_dir": project_relative_path(
                    bundle["run_dir"], project_root=project_root
                ),
                "snapshot": project_relative_path(
                    bundle["snapshot_path"], project_root=project_root
                ),
                "report": project_relative_path(
                    bundle["report_path"], project_root=project_root
                ),
                "markdown": project_relative_path(
                    bundle["markdown_path"], project_root=project_root
                ),
            },
        }
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _upstream_descriptors(
    project_root: Path,
    *,
    signal_path: Path | None,
    probe_paths: tuple[Path, ...],
) -> list[dict[str, str]]:
    """Upstream artifact paths + digests for the artifact header (TODO:761)."""

    descriptors: list[dict[str, str]] = []
    for path in (signal_path, *probe_paths):
        if path is None or not path.is_file():
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        descriptors.append(
            {
                "path": project_relative_path(path, project_root=project_root),
                "sha256": f"sha256:{digest}",
            }
        )
    return descriptors


def _signal_rows(
    report: dict[str, object], snapshot: dict[str, object]
) -> list[dict[str, object]]:
    inputs = snapshot.get("inputs")
    if not isinstance(inputs, dict):
        return []
    signal_artifact = inputs.get("signal_artifact")
    if (
        not isinstance(signal_artifact, dict)
        or signal_artifact.get("status") != "present"
    ):
        return []
    artifact_path = signal_artifact.get("path")
    if not isinstance(artifact_path, str) or not artifact_path:
        return []

    report_id = str(report["report_id"])
    trade_date = date.fromisoformat(str(report["trade_date"]))
    final_actions = cast(list[object], report.get("final_actions", []))
    executable_codes = {
        str(action.get("code"))
        for action in final_actions
        if isinstance(action, dict)
        and action.get("executable") is True
        and action.get("code") is not None
    }
    rows = []
    opportunity_pool = report.get("opportunity_pool")
    candidates = (
        opportunity_pool.get("candidates") if isinstance(opportunity_pool, dict) else []
    )
    if not isinstance(candidates, list):
        return []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        rows.append(
            {
                "report_id": report_id,
                "code": candidate.get("code"),
                "trade_date": trade_date,
                "classification": candidate.get("classification"),
                "action_strength": candidate.get("action_strength"),
                "signal_stage": candidate.get("signal_stage"),
                "executable": str(candidate.get("code")) in executable_codes,
                "artifact_path": artifact_path,
            }
        )
    return rows


def _existing_report_summary(
    run_dir: Path,
    *,
    project_root: Path,
    report_id: str,
    trade_date: date,
    session: str,
    generated_at: datetime,
) -> dict[str, object] | None:
    """Replay a complete immutable bundle without rebuilding mutable DB provenance."""
    report_path = run_dir / "report.json"
    snapshot_path = run_dir / "snapshot.json"
    markdown_path = run_dir / "report.md"
    present = [path.exists() for path in (report_path, snapshot_path, markdown_path)]
    if not any(present):
        return None
    if not all(present):
        raise ValueError("immutable report bundle is incomplete")
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("immutable report bundle is invalid") from exc
    if not isinstance(report, dict):
        raise ValueError("immutable report bundle is invalid")
    if (
        report.get("report_id") != report_id
        or report.get("trade_date") != trade_date.isoformat()
        or report.get("session") != session
        or report.get("generated_at") != generated_at.isoformat()
    ):
        raise ValueError("immutable report identity conflict")
    opportunity_pool = report.get("opportunity_pool", {})
    candidates = (
        opportunity_pool.get("candidates", [])
        if isinstance(opportunity_pool, dict)
        else []
    )
    return {
        "report_id": report_id,
        "trade_date": trade_date.isoformat(),
        "session": session,
        "decision_status": report.get("decision_status"),
        "indexed": True,
        "signal_count": len(candidates) if isinstance(candidates, list) else 0,
        "bundle": {
            "run_dir": project_relative_path(run_dir, project_root=project_root),
            "snapshot": project_relative_path(snapshot_path, project_root=project_root),
            "report": project_relative_path(report_path, project_root=project_root),
            "markdown": project_relative_path(markdown_path, project_root=project_root),
        },
    }


def _report_id(
    explicit: str | None,
    *,
    trade_date: date,
    session: str,
    generated_at: datetime,
) -> str:
    if explicit is None:
        return make_report_id(trade_date, session, generated_at)
    return validate_report_id(explicit, trade_date=trade_date, session=session)


def _require_existing_database(path: Path) -> None:
    if not path.exists() or not path.is_file():
        raise ValueError(f"database file does not exist: {path}")


def _resolve_trade_date(args: argparse.Namespace) -> date:
    date_value = getattr(args, "date", None)
    legacy_value = getattr(args, "trade_date_legacy", None)
    if date_value is None and legacy_value is None:
        raise ValueError("--date is required")
    if date_value is None:
        return cast(date, legacy_value)
    if legacy_value is None:
        return date_value
    if date_value != legacy_value:
        raise ValueError("--date and --trade-date must match when both are provided")
    return date_value


def _iso_date(raw: str) -> date:
    try:
        parsed = date.fromisoformat(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid ISO date: {raw}") from exc
    if parsed.isoformat() != raw:
        raise argparse.ArgumentTypeError(f"invalid ISO date: {raw}")
    return parsed


def _aware_timestamp(raw: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid ISO timestamp: {raw}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise argparse.ArgumentTypeError(f"invalid ISO timestamp: {raw}")
    return parsed


if __name__ == "__main__":
    raise SystemExit(main())
