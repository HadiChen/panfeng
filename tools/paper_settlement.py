#!/usr/bin/env python3
"""Derive immutable paper settlement evidence from a persisted signal review."""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.reports.artifacts import (
    atomic_write_immutable,
    validate_report_id,
    validate_review_id,
)
from panfeng.validation.paper_evidence import (
    build_paper_settlement_from_review,
    revalidate_decision_preregistration_bindings,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
_REPORT_SESSIONS = ("preopen", "intraday", "close")
_DECISION_STATUSES = frozenset({"ready", "partial", "blocked"})


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decision-report", type=Path, required=True)
    parser.add_argument("--review-report", type=Path, required=True)
    parser.add_argument("--preregistration-artifact", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--refresh", default="none")
    return parser.parse_args(argv)


def main(
    argv: list[str] | None = None,
    *,
    project_root: Path = PROJECT_ROOT,
) -> int:
    try:
        args = parse_args(argv)
        if args.refresh != "none":
            raise ValueError("only --refresh none is supported")
        decision = _read_json(
            args.decision_report,
            required_name="report.json",
            project_root=project_root,
        )
        root = Path(project_root).resolve()
        preregistration_path = (
            _read_preregistration_path(
                args.preregistration_artifact,
                project_root=root,
            )
            if args.preregistration_artifact is not None
            else None
        )
        revalidate_decision_preregistration_bindings(
            (decision,),
            preregistration_path=preregistration_path,
            project_root=root,
        )
        review, review_raw, review_path = _read_persisted_review(
            args.review_report,
            project_root=project_root,
        )
        report = build_paper_settlement_from_review(
            decision,
            review,
            review_artifact_path=review_path,
            review_artifact_digest=f"sha256:{hashlib.sha256(review_raw).hexdigest()}",
        )
        rendered = render_settlement_markdown(report)
        _write_bundle(args.output, report, rendered)
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"paper settlement blocked: {exc}", file=sys.stderr)
        return 1
    return 0


def _read_preregistration_path(path: Path, *, project_root: Path) -> Path:
    candidate = path if path.is_absolute() else project_root / path
    resolved = candidate.resolve()
    try:
        resolved.relative_to(project_root)
    except ValueError as exc:
        raise ValueError(
            "preregistration artifact must be inside project root"
        ) from exc
    return resolved


def render_settlement_markdown(report: Mapping[str, object]) -> str:
    settlements = report.get("settlements")
    count = len(settlements) if isinstance(settlements, list) else 0
    return "\n".join(
        [
            "# Paper Settlement Report",
            "",
            f"- Report ID: {report.get('report_id')}",
            f"- Artifact digest: {report.get('artifact_digest')}",
            f"- Settled at: {report.get('settled_at')}",
            f"- Settlements: {count}",
            "- Scope: research only; derived from persisted review evidence",
            "",
        ]
    )


def _read_json(
    path: Path,
    *,
    required_name: str,
    project_root: Path,
) -> dict[str, object]:
    root = Path(project_root).resolve()
    candidate = path if path.is_absolute() else root / path
    resolved = candidate.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("decision report must be inside project root") from exc
    if resolved.name != required_name:
        raise ValueError(
            f"decision report must be a persistent {required_name} artifact"
        )
    return _json_object(resolved.read_bytes())


def _json_object(raw: bytes) -> dict[str, object]:
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("artifact must be a JSON object")
    return value


def _read_persisted_review(
    path: Path,
    *,
    project_root: Path,
) -> tuple[dict[str, object], bytes, str]:
    root = Path(project_root).resolve()
    daily_root = (root / "data" / "reports" / "daily").resolve()
    raw_path = Path(path)
    candidate = raw_path if raw_path.is_absolute() else root / raw_path
    resolved = candidate.resolve()
    try:
        resolved.relative_to(daily_root)
    except ValueError as exc:
        raise ValueError(
            "review artifact must be inside the daily report root"
        ) from exc

    raw = resolved.read_bytes()
    review = _json_object(raw)
    if (
        review.get("schema_version") != 1
        or review.get("report_type") != "signal_review"
        or review.get("research_only") is not True
    ):
        raise ValueError("review artifact schema is invalid")

    report_id = _required_text(review.get("report_id"), "review report_id")
    signal_trade_date = _required_date(
        review.get("signal_trade_date"), "review signal_trade_date"
    )
    review_date = _required_date(review.get("review_date"), "review review_date")
    horizon = _positive_int(
        review.get("evaluation_horizon_trading_days"),
        "review evaluation_horizon_trading_days",
    )
    review_id = validate_review_id(
        _required_text(review.get("review_id"), "review_id"),
        report_id=report_id,
        review_date=review_date,
        evaluation_horizon_trading_days=horizon,
    )
    session = _report_session(report_id, trade_date=signal_trade_date)
    validate_report_id(report_id, trade_date=signal_trade_date, session=session)

    expected = (
        daily_root
        / signal_trade_date.isoformat()
        / report_id
        / "reviews"
        / f"{review_id}.json"
    ).resolve()
    if resolved != expected:
        raise ValueError("review artifact path does not match its identity")
    markdown_path = resolved.with_suffix(".md")
    if not markdown_path.is_file():
        raise ValueError("review artifact markdown sibling is missing")
    _require_under_daily_root(markdown_path, daily_root=daily_root)

    daily_report_path = resolved.parent.parent / "report.json"
    _require_under_daily_root(daily_report_path, daily_root=daily_root)
    daily_report = _json_object(daily_report_path.read_bytes())
    _validate_parent_daily_report(
        daily_report,
        report_id=report_id,
        trade_date=signal_trade_date,
        session=session,
    )
    return review, raw, resolved.relative_to(root).as_posix()


def _validate_parent_daily_report(
    report: Mapping[str, object],
    *,
    report_id: str,
    trade_date: date,
    session: str,
) -> None:
    if (
        report.get("schema_version") != 1
        or report.get("report_type") != "daily_decision_report"
    ):
        raise ValueError("parent daily report schema is invalid")
    if report.get("research_only") is not True or report.get("offline") is not True:
        raise ValueError("parent daily report safety flags are invalid")
    if report.get("report_id") != report_id:
        raise ValueError("parent daily report ID mismatch")
    if report.get("trade_date") != trade_date.isoformat():
        raise ValueError("parent daily report trade date mismatch")
    if "session" in report and report.get("session") != session:
        raise ValueError("parent daily report session mismatch")
    if report.get("decision_status") not in _DECISION_STATUSES:
        raise ValueError("parent daily report decision status is invalid")
    actions = report.get("final_actions")
    if not isinstance(actions, Sequence) or isinstance(actions, (str, bytes)):
        raise ValueError("parent daily report final actions are invalid")
    if any(not isinstance(action, Mapping) for action in actions):
        raise ValueError("parent daily report final actions are invalid")


def _require_under_daily_root(path: Path, *, daily_root: Path) -> None:
    try:
        path.resolve().relative_to(daily_root)
    except ValueError as exc:
        raise ValueError("review bundle escapes the daily report root") from exc


def _report_session(report_id: str, *, trade_date: date) -> str:
    for session in _REPORT_SESSIONS:
        if report_id.startswith(f"{trade_date.isoformat()}-{session}-"):
            return session
    raise ValueError("review report_id must identify a daily report session")


def _required_text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _required_date(value: object, field: str) -> date:
    text = _required_text(value, field)
    parsed = date.fromisoformat(text)
    if parsed.isoformat() != text:
        raise ValueError(f"{field} must be an ISO date")
    return parsed


def _positive_int(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field} must be a positive integer")
    return value


def _write_bundle(
    output_dir: Path, report: Mapping[str, object], rendered: str
) -> None:
    if output_dir.exists() and not output_dir.is_dir():
        raise ValueError("output path must be a directory")
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "report.json"
    markdown_path = output_dir / "report.md"
    report_bytes = _dump_json(report)
    normalized = json.loads(report_bytes.decode("utf-8"))
    if report_path.exists() or markdown_path.exists():
        if not report_path.exists() or not markdown_path.exists():
            raise ValueError("immutable bundle conflict")
        existing = json.loads(report_path.read_text(encoding="utf-8"))
        existing_markdown = markdown_path.read_text(encoding="utf-8")
        if existing != normalized or existing_markdown != rendered:
            raise ValueError("immutable bundle conflict")
        return
    written: list[Path] = []
    try:
        atomic_write_immutable(report_path, report_bytes)
        written.append(report_path)
        atomic_write_immutable(markdown_path, rendered.encode("utf-8"))
    except Exception:
        for path in written:
            path.unlink(missing_ok=True)
        raise


def _dump_json(payload: Mapping[str, object]) -> bytes:
    return (
        json.dumps(
            payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
        )
        + "\n"
    ).encode("utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
