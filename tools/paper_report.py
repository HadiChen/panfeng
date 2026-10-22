#!/usr/bin/env python3
"""Build an immutable paper report from v2 decision bundle report.json artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Mapping

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.reports.artifacts import atomic_write_immutable
from panfeng.validation.paper_evidence import (
    build_empty_paper_report_from_manifest,
    build_paper_report_from_decision_reports,
    revalidate_decision_preregistration_bindings,
    validate_persisted_settlement_review,
)
from panfeng.validation.preregistration import load_preregistration_binding


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    sources = parser.add_mutually_exclusive_group(required=True)
    sources.add_argument("--decision-report", type=Path, action="append")
    sources.add_argument("--empty-manifest", type=Path)
    parser.add_argument("--settlement-report", type=Path, action="append", default=[])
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
        root = Path(project_root).resolve()
        if args.empty_manifest is not None:
            if args.settlement_report:
                raise ValueError("empty paper manifest cannot use settlement reports")
            manifest_path = _resolve_report_source(
                args.empty_manifest,
                project_root=root,
                label="empty paper manifest",
            )
            manifest_raw = manifest_path.read_bytes()
            manifest = _json_object(manifest_raw, artifact="empty paper manifest")
            preregistration_reference = None
            if args.preregistration_artifact is not None:
                empty_preregistration_path = _resolve_report_source(
                    args.preregistration_artifact,
                    project_root=root,
                    label="preregistration artifact",
                )
                preregistration_reference = load_preregistration_binding(
                    empty_preregistration_path,
                    project_root=root,
                ).reference()
            report = build_empty_paper_report_from_manifest(
                _verify_empty_inventory_sources(manifest, project_root=root),
                input_manifest_hash=(
                    f"sha256:{hashlib.sha256(manifest_raw).hexdigest()}"
                ),
                preregistration_artifact=preregistration_reference,
            )
        else:
            reports = tuple(
                _read_decision_report(path, project_root=root)
                for path in args.decision_report or []
            )
            preregistration_path = (
                _resolve_report_source(
                    args.preregistration_artifact,
                    project_root=root,
                    label="preregistration artifact",
                )
                if args.preregistration_artifact is not None
                else None
            )
            revalidate_decision_preregistration_bindings(
                reports,
                preregistration_path=preregistration_path,
                project_root=root,
            )
            settlements = tuple(
                _read_settlement_report(
                    path,
                    project_root=root,
                    source_decisions=reports,
                )
                for path in args.settlement_report
            )
            report = build_paper_report_from_decision_reports(
                reports, settlement_reports=settlements
            )
        rendered = render_paper_markdown(report)
        _write_bundle(
            args.output,
            args.output / "report.json",
            args.output / "report.md",
            report,
            rendered,
        )
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"paper report blocked: {exc}", file=sys.stderr)
        return 1
    return 0


def render_paper_markdown(report: Mapping[str, object]) -> str:
    observations = report.get("observations")
    count = len(observations) if isinstance(observations, list) else 0
    lines = [
        "# Paper Evidence Report",
        "",
        f"- Report ID: {report.get('report_id')}",
        f"- Artifact digest: {report.get('artifact_digest')}",
        f"- Input manifest hash: {report.get('input_manifest_hash')}",
        f"- Observations: {count}",
        f"- Promotion paper trades: {report.get('promotion_paper_trade_count')}",
        "- Scope: research only; no live broker or order-submission path",
        "",
    ]
    return "\n".join(lines)


def _read_decision_report(
    path: Path,
    *,
    project_root: Path,
) -> Mapping[str, object]:
    resolved = _resolve_report_source(
        path,
        project_root=project_root,
        label="decision report",
    )
    if resolved.name != "report.json":
        raise ValueError("decision report must be a persistent report.json artifact")
    return _json_object(resolved.read_bytes(), artifact="decision report")


def _read_settlement_report(
    path: Path,
    *,
    project_root: Path,
    source_decisions: tuple[Mapping[str, object], ...],
) -> Mapping[str, object]:
    resolved = _resolve_report_source(
        path,
        project_root=project_root,
        label="settlement report",
    )
    if resolved.name != "report.json":
        raise ValueError("settlement report must be a persistent report.json artifact")
    report = _json_object(resolved.read_bytes(), artifact="settlement report")
    validate_persisted_settlement_review(
        report,
        project_root=project_root,
        source_decisions=source_decisions,
    )
    return report


def _resolve_report_source(
    path: Path,
    *,
    project_root: Path,
    label: str,
) -> Path:
    candidate = path if path.is_absolute() else project_root / path
    resolved = candidate.resolve()
    try:
        resolved.relative_to(project_root)
    except ValueError as exc:
        raise ValueError(f"{label} must be inside project root") from exc
    return resolved


def _json_object(raw: bytes, *, artifact: str) -> dict[str, object]:
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{artifact} must be a JSON object")
    return value


def _verify_empty_inventory_sources(
    manifest: Mapping[str, object], *, project_root: Path
) -> dict[str, object]:
    verified = dict(manifest)
    inventory = manifest.get("source_inventory")
    if not isinstance(inventory, list):
        return verified
    root = project_root.resolve()
    daily_root = (root / "data" / "reports" / "daily").resolve()
    verified_inventory: list[dict[str, object]] = []
    report_ids: set[str] = set()
    for item in inventory:
        if not isinstance(item, Mapping):
            continue
        report_id = _required_text(item.get("report_id"), "source_inventory.report_id")
        if report_id in report_ids:
            raise ValueError("source_inventory must contain unique monitored reports")
        report_ids.add(report_id)
    for item in inventory:
        if not isinstance(item, Mapping):
            verified_inventory.append(dict(item) if isinstance(item, dict) else {})
            continue
        row = dict(item)
        report_id = _required_text(row.get("report_id"), "source_inventory.report_id")
        trade_date = _required_text(
            row.get("trade_date"), "source_inventory.trade_date"
        )
        expected_digest = _required_text(
            row.get("artifact_digest"), "source_inventory.artifact_digest"
        )
        expected_classification = _required_text(
            row.get("classification"), "source_inventory.classification"
        )
        report_path = (daily_root / trade_date / report_id / "report.json").resolve()
        try:
            report_path.relative_to(daily_root)
        except ValueError as exc:
            raise ValueError(
                "inventory source report escapes the daily report root"
            ) from exc
        if not report_path.is_file():
            raise ValueError("inventory source report is missing")
        raw = report_path.read_bytes()
        actual_digest = f"sha256:{hashlib.sha256(raw).hexdigest()}"
        if actual_digest != expected_digest:
            raise ValueError("inventory source report digest mismatch")
        source = _json_object(raw, artifact="inventory source report")
        if (
            source.get("schema_version") != 1
            or source.get("report_type") != "daily_decision_report"
        ):
            raise ValueError("inventory source report schema is invalid")
        if source.get("research_only") is not True or source.get("offline") is not True:
            raise ValueError("inventory source report safety flags are invalid")
        if source.get("report_id") != report_id:
            raise ValueError("inventory source report ID mismatch")
        if source.get("trade_date") != trade_date:
            raise ValueError("inventory source report trade date mismatch")
        actions = source.get("final_actions")
        if not isinstance(actions, list):
            raise ValueError("inventory source report final actions are invalid")
        if any(
            isinstance(action, Mapping) and action.get("executable") is True
            for action in actions
        ):
            raise ValueError("inventory source report contains an executable action")
        status = source.get("decision_status")
        actual_classification = (
            "monitored_no_signal"
            if status == "ready"
            else "data_blocked"
            if status in {"partial", "blocked"}
            else None
        )
        if actual_classification is None:
            raise ValueError("inventory source report decision status is invalid")
        if actual_classification != expected_classification:
            raise ValueError("inventory source report classification mismatch")
        row["source_path"] = report_path.relative_to(root).as_posix()
        verified_inventory.append(row)
    verified["source_inventory"] = verified_inventory
    return verified


def _required_text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value.strip()


def _write_bundle(
    output_dir: Path,
    report_path: Path,
    markdown_path: Path,
    report: Mapping[str, object],
    rendered: str,
) -> None:
    if output_dir.exists() and not output_dir.is_dir():
        raise ValueError("output path must be a directory")
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = dict(report)
    report_bytes = _dump_json(payload)
    normalized_payload = json.loads(report_bytes.decode("utf-8"))
    markdown_bytes = rendered.encode("utf-8")
    if report_path.exists() or markdown_path.exists():
        _verify_existing_bundle(
            report_path, markdown_path, normalized_payload, rendered
        )
        return
    written: list[Path] = []
    try:
        atomic_write_immutable(report_path, report_bytes)
        written.append(report_path)
        atomic_write_immutable(markdown_path, markdown_bytes)
        written.append(markdown_path)
    except Exception:
        for path in written:
            path.unlink(missing_ok=True)
        raise


def _verify_existing_bundle(
    report_path: Path,
    markdown_path: Path,
    payload: object,
    rendered: str,
) -> None:
    if not report_path.exists() or not markdown_path.exists():
        raise ValueError("immutable bundle conflict")
    try:
        existing = json.loads(report_path.read_text(encoding="utf-8"))
        existing_markdown = markdown_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("immutable bundle conflict") from exc
    if existing != payload or existing_markdown != rendered:
        raise ValueError("immutable bundle conflict")


def _dump_json(payload: Mapping[str, object]) -> bytes:
    return (
        json.dumps(
            payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
        )
        + "\n"
    ).encode("utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
