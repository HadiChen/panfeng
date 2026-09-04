#!/usr/bin/env python3
"""Build an offline OOS validation report from a frozen manifest."""

from __future__ import annotations

import argparse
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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--refresh", default="none")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.refresh != "none":
        print("error: only --refresh none is supported", file=sys.stderr)
        return 2
    try:
        manifest = json.loads(args.input.read_text(encoding="utf-8"))
        report = build_oos_report(manifest)
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "report.json").write_text(
            json.dumps(report, sort_keys=True, indent=2, default=str) + "\n",
            encoding="utf-8",
        )
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"oos validation blocked: {exc}", file=sys.stderr)
        return 1
    return 0


def build_oos_report(manifest: dict[str, object]) -> dict[str, object]:
    report_id = str(manifest.get("report_id", "")).strip()
    input_manifest_hash = str(manifest.get("input_manifest_hash", "")).strip()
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
            "excluded": [exclusion.__dict__ for exclusion in universe.excluded],
        },
        "windows": [window.__dict__ for window in windows],
        "evaluation": evaluation.__dict__,
        "outcome_counts": dict(sorted(outcome_counts.items())),
        "missed": outcome_counts.get("missed", 0),
        "false_positive": outcome_counts.get("false_positive", 0),
        "ambiguous": outcome_counts.get("ambiguous", 0),
        "data_blocked": outcome_counts.get("data_blocked", 0),
    }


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
