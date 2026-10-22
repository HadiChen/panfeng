#!/usr/bin/env python3
"""Build an offline OOS validation report from a frozen manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from datetime import date
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence, cast

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.validation import (
    UniverseMember,
    build_rolling_windows,
    build_train_test_windows,
    build_validation_universe,
    evaluate_returns,
)
from panfeng.reports.artifacts import atomic_write_immutable


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--refresh", default="none")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        if args.refresh != "none":
            raise ValueError("only --refresh none is supported")
        raw = args.input.read_bytes()
        manifest_hash = f"sha256:{hashlib.sha256(raw).hexdigest()}"
        manifest = json.loads(raw.decode("utf-8"))
        report = build_oos_report(manifest, input_manifest_hash=manifest_hash)
        rendered = render_oos_markdown(report)
        _write_bundle(
            args.output,
            args.output / "report.json",
            args.output / "report.md",
            report,
            rendered,
        )
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"oos validation blocked: {exc}", file=sys.stderr)
        return 1
    return 0


def build_oos_report(
    manifest: dict[str, object], *, input_manifest_hash: str
) -> dict[str, object]:
    report_id = str(manifest.get("report_id", "")).strip()
    config = _mapping(manifest.get("config", {}))
    universe = build_validation_universe(
        tuple(
            _universe_member(item) for item in _sequence(manifest.get("universe", ()))
        ),
        _coerce_date(config.get("as_of")),
        allowed_asset_types=_string_sequence(
            config.get("allowed_asset_types", ("stock",))
        ),
    )
    windows = _build_windows(config)
    evaluation = evaluate_returns(
        _float_sequence(manifest.get("returns", ())),
        benchmark_returns=_float_sequence(manifest.get("benchmark_returns", ())),
        turnover=_coerce_float(manifest.get("turnover", 0.0)),
        commission=_coerce_float(manifest.get("commission", 0.0)),
        stamp_tax=_coerce_float(manifest.get("stamp_tax", 0.0)),
        slippage=_coerce_float(manifest.get("slippage", 0.0)),
        limit_rejects=_coerce_int(manifest.get("limit_rejects", 0)),
        missing_bars=_coerce_int(manifest.get("missing_bars", 0)),
        trade_outcomes=_sequence_of_mappings(manifest.get("trade_outcomes", ())),
    )
    outcome_counts = Counter(
        _status(item) for item in _sequence(manifest.get("outcomes", ()))
    )
    return {
        "report_id": report_id,
        "input_manifest_hash": input_manifest_hash,
        "research_only": True,
        "mode": "oos",
        "preregistered_params": config,
        "universe": {
            "as_of": universe.as_of.isoformat(),
            "symbols": list(universe.symbols),
            "excluded": [
                {
                    "symbol": exclusion.symbol,
                    "reason": exclusion.reason,
                    "asset_type": exclusion.asset_type,
                    "valid_from": exclusion.valid_from.isoformat(),
                    "valid_to": exclusion.valid_to.isoformat()
                    if exclusion.valid_to is not None
                    else None,
                    "listed": exclusion.listed,
                }
                for exclusion in universe.excluded
            ],
        },
        "windows": [
            {
                "label": window.label,
                "kind": window.kind,
                "start": window.start.isoformat(),
                "end": window.end.isoformat(),
                "train_start": window.train_start.isoformat(),
                "train_end": window.train_end.isoformat(),
                "test_start": window.test_start.isoformat(),
                "test_end": window.test_end.isoformat(),
            }
            for window in windows
        ],
        "evaluation": evaluation.__dict__,
        "outcome_counts": dict(sorted(outcome_counts.items())),
        "missed": outcome_counts.get("missed", 0),
        "false_positive": outcome_counts.get("false_positive", 0),
        "ambiguous": outcome_counts.get("ambiguous", 0),
        "data_blocked": outcome_counts.get("data_blocked", 0),
    }


def render_oos_markdown(report: Mapping[str, object]) -> str:
    evaluation = _mapping(report.get("evaluation"))
    universe = _mapping(report.get("universe"))
    params = _mapping(report.get("preregistered_params"))
    lines = [
        "# OOS Validation Report",
        "",
        f"- Report ID: {report.get('report_id')}",
        f"- Mode: {report.get('mode')}",
        f"- Input manifest hash: {report.get('input_manifest_hash')}",
        f"- Universe size: {len(_sequence(universe.get('symbols', ())))}",
        "",
        "## Evaluation",
        "",
        f"- Trades: {evaluation.get('trades')}",
        f"- Total return: {evaluation.get('total_return')}",
        f"- Benchmark return: {evaluation.get('benchmark_return')}",
        f"- Max drawdown: {evaluation.get('max_drawdown')}",
        f"- Turnover: {evaluation.get('turnover')}",
        f"- Commission: {evaluation.get('commission')}",
        f"- Stamp tax: {evaluation.get('stamp_tax')}",
        f"- Slippage: {evaluation.get('slippage')}",
        f"- Limit rejects: {evaluation.get('limit_rejects')}",
        f"- Missing bars: {evaluation.get('missing_bars')}",
        "",
        "## Pre-registered Params",
        "",
    ]
    lines.extend(f"- {key}: {value}" for key, value in sorted(params.items()))
    lines.append("")
    return "\n".join(lines)


def _write_bundle(
    output_dir: Path,
    report_path: Path,
    markdown_path: Path,
    report: dict[str, object],
    rendered: str,
) -> None:
    if output_dir.exists() and not output_dir.is_dir():
        raise ValueError("output path must be a directory")
    output_dir.mkdir(parents=True, exist_ok=True)
    report_bytes = _dump_json(report)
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


def _dump_json(payload: dict[str, object]) -> bytes:
    return (
        json.dumps(
            payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
        )
        + "\n"
    ).encode("utf-8")


def _build_windows(config: dict[str, object]):
    start = _coerce_date(config.get("start"))
    end = _coerce_date(config.get("end"))
    train_days = _coerce_int(config.get("train_days", 0))
    test_days = _coerce_int(config.get("test_days", 0))
    mode = str(config.get("mode", "split"))
    if mode == "rolling":
        return build_rolling_windows(
            start=start,
            end=end,
            train_days=train_days,
            test_days=test_days,
            step_days=_coerce_int(config.get("step_days", test_days)),
        )
    train, test = build_train_test_windows(
        start=start,
        end=end,
        train_days=train_days,
        test_days=test_days,
    )
    return (train, test)


def _coerce_date(value: object) -> date:
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValueError("date values must be ISO strings")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("date values must be ISO strings")
    return parsed


def _float_sequence(value: object) -> tuple[float, ...]:
    return tuple(_coerce_float(item) for item in _sequence(value))


def _mapping(value: object) -> dict[str, object]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("config must be an object")
    return dict(value)


def _sequence(value: object) -> tuple[Any, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise ValueError("value must be a sequence")
    return tuple(cast(Sequence[Any], value))


def _string_sequence(value: object) -> tuple[str, ...]:
    result: list[str] = []
    for item in _sequence(value):
        text = str(item).strip()
        if not text:
            raise ValueError("allowed_asset_types must contain non-empty strings")
        result.append(text)
    return tuple(result)


def _sequence_of_mappings(value: object) -> tuple[Mapping[str, Any], ...]:
    result: list[Mapping[str, Any]] = []
    for item in _sequence(value):
        if not isinstance(item, dict):
            raise ValueError("trade_outcomes must contain objects")
        result.append(dict(item))
    return tuple(result)


def _universe_member(value: object) -> UniverseMember:
    if not isinstance(value, dict):
        raise ValueError("universe members must be objects")
    return UniverseMember(
        symbol=str(value.get("symbol", "")),
        asset_type=str(value.get("asset_type", "stock")),
        valid_from=_coerce_date(value.get("valid_from")),
        valid_to=None
        if value.get("valid_to") is None
        else _coerce_date(value.get("valid_to")),
        listed=bool(value.get("listed", True)),
        evidence_refs=_string_sequence(value.get("evidence_refs", ())),
    )


def _status(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("status", "unknown"))
    return str(value)


def _coerce_float(value: object) -> float:
    if isinstance(value, bool):
        raise ValueError("numeric values must be finite")
    number = float(cast(Any, value))
    if number != number or number in {float("inf"), float("-inf")}:
        raise ValueError("numeric values must be finite")
    return number


def _coerce_int(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("integer values must be integers")
    return int(cast(Any, value))


if __name__ == "__main__":
    raise SystemExit(main())
