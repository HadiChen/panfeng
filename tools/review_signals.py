#!/usr/bin/env python3
"""Build and index an immutable Phase 6 signal review."""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.reports.artifacts import (
    make_review_id,
    project_relative_path,
    validate_review_id,
    write_review_bundle,
)
from panfeng.reports.render import render_review_markdown
from panfeng.reports.review import (
    build_fixed_watchlist_asset_type_index,
    build_signal_review,
    resolve_fixed_watchlist_asset_type,
)
from panfeng.reports.snapshot import load_probe_artifact
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None, help="project root")
    parser.add_argument("--db", default=None, help="DuckDB path")
    parser.add_argument(
        "--report-json", default=None, help="Phase 6 daily report JSON path"
    )
    parser.add_argument(
        "--probe-json", action="append", default=[], help="optional probe JSON path"
    )
    parser.add_argument("--review-date", default=None, help="ISO review date")
    parser.add_argument(
        "--evaluation-horizon-trading-days",
        default=None,
        help="positive trading-day horizon",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, *, now: datetime | None = None) -> int:
    try:
        args = parse_args(argv)
        project_root = Path(args.root).resolve() if args.root else Path.cwd().resolve()
        config = load_config(project_root)
        report_path = _require_report_json_path(args.report_json)
        report = _load_daily_report(report_path)
        expected_output_root = config.storage.reports_directory / "daily"
        run_dir, output_root = _validate_report_layout(
            report_path,
            report,
            project_root=project_root,
            expected_output_root=expected_output_root,
        )
        db_path = Path(args.db).expanduser() if args.db else config.storage.database
        _require_existing_database(db_path)
        review_date = _resolve_review_date(args.review_date, now=now)
        horizon = _positive_int(
            args.evaluation_horizon_trading_days,
            field="evaluation_horizon_trading_days",
        )
        generated_at = now or datetime.now().astimezone()
        review_id = _resolve_review_id(
            run_dir,
            report_id=str(report["report_id"]),
            review_date=review_date,
            evaluation_horizon_trading_days=horizon,
            generated_at=generated_at,
        )
        with writer_lease(db_path, owner="review_signals:migrate"):
            store = DuckDBStore(db_path)
            initialize = getattr(store, "initialize", None)
            if callable(initialize):
                initialize()
        try:
            signal_trade_date = date.fromisoformat(str(report["trade_date"]))
            trading_dates = _load_trading_dates(
                store,
                start=signal_trade_date,
                end=review_date,
            )
            realized_bars = _load_realized_bars(
                store,
                report,
                signal_trade_date=signal_trade_date,
                review_date=review_date,
                horizon=horizon,
                trading_dates=trading_dates,
            )
            probes = _load_probe_artifacts(
                tuple(Path(path).expanduser() for path in args.probe_json)
            )
            review = build_signal_review(
                report,
                review_id=review_id,
                review_date=review_date,
                generated_at=generated_at,
                evaluation_horizon_trading_days=horizon,
                trading_dates=trading_dates,
                realized_bars=realized_bars,
                probes=probes,
            )
            markdown = render_review_markdown(review)
            bundle = write_review_bundle(run_dir, review, markdown)
            index_row = {
                "review_id": review["review_id"],
                "report_id": review["report_id"],
                "review_date": review_date,
                "evaluation_horizon_trading_days": review[
                    "evaluation_horizon_trading_days"
                ],
                "confirmed_count": review["summary"]["confirmed_count"],
                "missed_count": review["summary"]["missed_count"],
                "false_positive_count": review["summary"]["false_positive_count"],
                "pending_count": review["summary"]["pending_count"],
                "ambiguous_count": review["summary"]["ambiguous_count"],
                "blocked_count": review["summary"]["blocked_count"],
                "json_path": project_relative_path(
                    bundle["json_path"], project_root=project_root
                ),
                "markdown_path": project_relative_path(
                    bundle["markdown_path"], project_root=project_root
                ),
            }
            with writer_lease(db_path, owner="review_signals"):
                store.index_daily_review(index_row)
        finally:
            close = getattr(store, "close", None)
            if callable(close):
                close()

        summary = {
            "review_id": review["review_id"],
            "report_id": review["report_id"],
            "review_date": review["review_date"],
            "evaluation_horizon_trading_days": review[
                "evaluation_horizon_trading_days"
            ],
            "status": _status_label(review),
            "indexed": True,
            "bundle": {
                "json": project_relative_path(
                    bundle["json_path"], project_root=project_root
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


def _require_report_json_path(raw: str | None) -> Path:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("--report-json is required")
    path = Path(raw).expanduser()
    if not path.exists() or not path.is_file():
        raise ValueError(f"report JSON does not exist: {path}")
    return path


def _load_daily_report(path: Path) -> dict[str, Any]:
    try:
        content = json.loads(
            path.read_text(encoding="utf-8"), parse_constant=_reject_non_finite
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("report JSON must be valid UTF-8 JSON") from exc
    _validate_json_safe(content, path="report")
    if not isinstance(content, dict):
        raise ValueError("report JSON root must be an object")
    if content.get("schema_version") != 1:
        raise ValueError("report schema_version must be 1")
    if content.get("report_type") != "daily_decision_report":
        raise ValueError("report_type must be daily_decision_report")
    if content.get("research_only") is not True:
        raise ValueError("report must be research_only")
    if (
        not isinstance(content.get("report_id"), str)
        or not content["report_id"].strip()
    ):
        raise ValueError("report_id must be a non-empty string")
    trade_date = content.get("trade_date")
    if not isinstance(trade_date, str):
        raise ValueError("trade_date must be an ISO date")
    date.fromisoformat(trade_date)
    return content


def _validate_report_layout(
    path: Path,
    report: dict[str, Any],
    *,
    project_root: Path,
    expected_output_root: Path,
) -> tuple[Path, Path]:
    resolved = path.resolve()
    if resolved.name != "report.json":
        raise ValueError("report JSON must be named report.json")
    canonical_root = expected_output_root.resolve()
    try:
        resolved.relative_to(canonical_root)
    except ValueError as exc:
        raise ValueError(
            f"report JSON must live under {project_relative_path(canonical_root, project_root=project_root)}"
        ) from exc
    run_dir = resolved.parent
    trade_date_dir = run_dir.parent
    output_root = trade_date_dir.parent
    if run_dir.name != str(report["report_id"]):
        raise ValueError("report JSON path must match report_id")
    if trade_date_dir.name != str(report["trade_date"]):
        raise ValueError("report JSON path must match trade_date")
    if output_root != canonical_root:
        raise ValueError(
            f"report JSON must live under {project_relative_path(canonical_root, project_root=project_root)}"
        )
    return run_dir, output_root


def _resolve_review_date(raw: str | None, *, now: datetime | None) -> date:
    if raw is not None:
        try:
            parsed = date.fromisoformat(raw)
        except ValueError as exc:
            raise ValueError(f"invalid ISO date: {raw}") from exc
        if parsed.isoformat() != raw:
            raise ValueError(f"invalid ISO date: {raw}")
        return parsed
    current = now or datetime.now().astimezone()
    return current.astimezone().date()


def _positive_int(raw: Any, *, field: str) -> int:
    if isinstance(raw, bool) or raw is None:
        raise ValueError(f"{field} must be a positive integer")
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a positive integer") from exc
    if value <= 0 or str(value) != str(raw):
        raise ValueError(f"{field} must be a positive integer")
    return value


def _resolve_review_id(
    run_dir: Path,
    *,
    report_id: str,
    review_date: date,
    evaluation_horizon_trading_days: int,
    generated_at: datetime,
) -> str:
    existing = _find_existing_review_id(
        run_dir,
        report_id=report_id,
        review_date=review_date,
        evaluation_horizon_trading_days=evaluation_horizon_trading_days,
    )
    if existing is not None:
        return existing
    return make_review_id(
        report_id, review_date, evaluation_horizon_trading_days, generated_at
    )


def _find_existing_review_id(
    run_dir: Path,
    *,
    report_id: str,
    review_date: date,
    evaluation_horizon_trading_days: int,
) -> str | None:
    review_dir = run_dir / "reviews"
    if not review_dir.exists():
        return None
    prefix = f"{report_id}-review-{review_date.isoformat()}-h{evaluation_horizon_trading_days}-"
    matches = []
    for json_path in sorted(review_dir.glob(f"{prefix}*.json")):
        review_id = json_path.stem
        validate_review_id(
            review_id,
            report_id=report_id,
            review_date=review_date,
            evaluation_horizon_trading_days=evaluation_horizon_trading_days,
        )
        markdown_path = review_dir / f"{review_id}.md"
        if markdown_path.exists():
            matches.append(review_id)
    if len(matches) > 1:
        raise ValueError(
            "multiple existing review bundles match the same report, date, and horizon"
        )
    return matches[0] if matches else None


def _load_trading_dates(
    store: DuckDBStore, *, start: date, end: date
) -> tuple[date, ...]:
    rows = store.connection.execute(
        """
        SELECT DISTINCT trade_date
        FROM index_daily_bars
        WHERE thscode = ?
          AND trade_date >= ?
          AND trade_date <= ?
          AND source = ?
        ORDER BY trade_date ASC
        """,
        ["000001.SH", start, end, "hithink"],
    ).fetchall()
    return tuple(_coerce_sql_date(row[0], field="trading_date") for row in rows)


def _load_realized_bars(
    store: DuckDBStore,
    report: dict[str, Any],
    *,
    signal_trade_date: date,
    review_date: date,
    horizon: int,
    trading_dates: tuple[date, ...],
) -> dict[str, list[dict[str, Any]]]:
    end_date = _window_end(
        trading_dates,
        signal_trade_date=signal_trade_date,
        review_date=review_date,
        horizon=horizon,
    )
    candidates = report.get("opportunity_pool", {}).get("candidates", [])
    if not isinstance(candidates, list):
        raise ValueError("report opportunity_pool candidates must be a list")
    fixed_watchlist_asset_types = build_fixed_watchlist_asset_type_index(report)
    realized: dict[str, list[dict[str, Any]]] = {}
    for item in candidates:
        if not isinstance(item, dict):
            raise ValueError("report candidate rows must be objects")
        code = item.get("code")
        if not isinstance(code, str) or not code.strip():
            raise ValueError("report candidate code must be a non-empty string")
        asset_type = resolve_fixed_watchlist_asset_type(
            code,
            fixed_watchlist_asset_types=fixed_watchlist_asset_types,
        )
        table = "fund_daily_bars" if asset_type == "etf" else "daily_bars"
        source = _candidate_daily_source(item)
        adjust = _candidate_adjust(item, source=source)
        rows = store.connection.execute(
            f"""
            SELECT trade_date, open, high, low, close, source, adjust, ingested_at
            FROM {table}
            WHERE thscode = ?
              AND trade_date > ?
              AND trade_date <= ?
              AND source = ?
              AND adjust IS NOT DISTINCT FROM ?
            ORDER BY trade_date ASC
            """,
            [code, signal_trade_date, end_date, source, adjust],
        ).fetchall()
        realized[code] = [
            {
                "trade_date": _coerce_sql_date(row[0], field="trade_date").isoformat(),
                "open": _finite_positive_float(row[1], field="open"),
                "high": _finite_positive_float(row[2], field="high"),
                "low": _finite_positive_float(row[3], field="low"),
                "close": _finite_positive_float(row[4], field="close"),
                "source": _string(row[5], field="source"),
                "adjust": _string(row[6], field="adjust")
                if row[6] is not None
                else None,
                "ingested_at": _coerce_sql_datetime(
                    row[7], field="ingested_at"
                ).isoformat(),
                "provenance": f"{table}:{_coerce_sql_date(row[0], field='trade_date').isoformat()}",
            }
            for row in rows
        ]
    return realized


def _candidate_daily_source(candidate: dict[str, Any]) -> str:
    source_status = candidate.get("source_status")
    daily = source_status.get("daily") if isinstance(source_status, dict) else None
    observations = daily.get("observations") if isinstance(daily, dict) else None
    available = {
        str(item.get("source", "")).strip().lower()
        for item in observations or ()
        if isinstance(item, dict) and item.get("status") == "available"
    }
    if "hithink" in available:
        return "hithink"
    if "akshare" in available:
        return "akshare"
    return "hithink"


def _candidate_adjust(
    candidate: dict[str, Any], *, source: str = "hithink"
) -> str | None:
    source_status = candidate.get("source_status")
    if not isinstance(source_status, dict):
        return None
    daily = source_status.get("daily")
    if not isinstance(daily, dict):
        return None
    observations = daily.get("observations")
    if not isinstance(observations, list):
        return None
    values = {
        str(item.get("effective_adjust"))
        for item in observations
        if isinstance(item, dict)
        and str(item.get("source", "")).strip().lower() == source
        and isinstance(item.get("effective_adjust"), str)
        and item.get("effective_adjust")
    }
    if len(values) != 1:
        return None
    return next(iter(values))


def _window_end(
    trading_dates: tuple[date, ...],
    *,
    signal_trade_date: date,
    review_date: date,
    horizon: int,
) -> date:
    if signal_trade_date not in trading_dates:
        return review_date
    start_index = trading_dates.index(signal_trade_date)
    future_dates = trading_dates[start_index + 1 :]
    if len(future_dates) >= horizon:
        return future_dates[horizon - 1]
    return review_date


def _load_probe_artifacts(paths: tuple[Path, ...]) -> tuple[Any, ...]:
    artifacts = []
    for path in paths:
        compact_date = _probe_trade_date(path)
        artifacts.append(load_probe_artifact(path, trade_date=compact_date))
    return tuple(artifacts)


def _probe_trade_date(path: Path) -> date:
    try:
        payload = json.loads(
            path.read_text(encoding="utf-8"), parse_constant=_reject_non_finite
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("probe artifact must be valid UTF-8 JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("probe artifact root must be an object")
    trade_date = payload.get("trade_date")
    if (
        not isinstance(trade_date, str)
        or len(trade_date) != 8
        or not trade_date.isdigit()
    ):
        raise ValueError("probe artifact trade_date must be YYYYMMDD")
    return date(int(trade_date[0:4]), int(trade_date[4:6]), int(trade_date[6:8]))


def _coerce_sql_date(value: Any, *, field: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise ValueError(f"{field} must be a date")


def _coerce_sql_datetime(value: Any, *, field: str) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    raise ValueError(f"{field} must be a datetime")


def _string(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _finite_positive_float(value: Any, *, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a positive finite number")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a positive finite number") from exc
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"{field} must be a positive finite number")
    return number


def _reject_non_finite(value: str) -> Any:
    raise ValueError(f"non-finite JSON value is not allowed: {value}")


def _validate_json_safe(value: Any, *, path: str) -> None:
    if value is None or isinstance(value, (bool, str, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} contains non-finite JSON values")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_json_safe(item, path=f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{path} contains a non-string object key")
            _validate_json_safe(item, path=f"{path}.{key}")
        return
    raise ValueError(f"{path} contains a non-JSON-safe value")


def _require_existing_database(path: Path) -> None:
    if not path.exists() or not path.is_file():
        raise ValueError(f"database file does not exist: {path}")


def _status_label(review: dict[str, Any]) -> str:
    summary = review.get("summary", {})
    if not isinstance(summary, dict):
        return "complete"
    if int(summary.get("pending_count", 0)) > 0:
        return "pending"
    return "complete"


if __name__ == "__main__":
    raise SystemExit(main())
