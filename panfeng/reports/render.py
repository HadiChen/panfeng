"""Pure Markdown renderers for daily and review DTOs."""

from __future__ import annotations

import html
import json
import math
import re
from collections.abc import Mapping, Sequence
from typing import Any


_INLINE_ESCAPE_RE = re.compile(r"([\[\]\(\)!*+{}~])")


def render_daily_markdown(report: Mapping[str, Any]) -> str:
    """Render a daily decision report without mutating the DTO."""
    opportunity_pool = _mapping_or_none(report.get("opportunity_pool"))
    return "\n".join(
        [
            "# Daily Decision Report",
            "",
            "## Overview",
            "",
            *_table(
                ["Field", "Value"],
                [
                    ["report_id", report.get("report_id")],
                    ["trade_date", report.get("trade_date")],
                    ["session", report.get("session")],
                    ["generated_at", report.get("generated_at")],
                    ["decision_status", report.get("decision_status")],
                    ["research_only", report.get("research_only")],
                    ["offline", report.get("offline")],
                ],
                raw_columns=frozenset({0}),
            ),
            "",
            "## Data Integrity",
            "",
            *_table(
                ["Field", "Value"],
                [
                    ["status", _mapping_value(report.get("data_integrity"), "status")],
                    [
                        "blocked_sections",
                        _mapping_value(
                            report.get("data_integrity"), "blocked_sections"
                        ),
                    ],
                    [
                        "reason_codes",
                        _mapping_value(report.get("data_integrity"), "reason_codes"),
                    ],
                    [
                        "source_gates",
                        _mapping_value(report.get("data_integrity"), "source_gates"),
                    ],
                    [
                        "failed_ingestions",
                        _mapping_value(
                            report.get("data_integrity"), "failed_ingestions"
                        ),
                    ],
                ],
                raw_columns=frozenset({0}),
            ),
            "",
            "## Market State",
            "",
            *_table(
                ["Field", "Value"],
                [
                    ["symbol", _mapping_value(report.get("market_state"), "symbol")],
                    ["name", _mapping_value(report.get("market_state"), "name")],
                    ["state", _mapping_value(report.get("market_state"), "state")],
                    [
                        "verified",
                        _mapping_value(report.get("market_state"), "verified"),
                    ],
                    [
                        "data_date",
                        _mapping_value(report.get("market_state"), "data_date"),
                    ],
                    ["source", _mapping_value(report.get("market_state"), "source")],
                    [
                        "checked_at",
                        _mapping_value(report.get("market_state"), "checked_at"),
                    ],
                    [
                        "last_success_at",
                        _mapping_value(report.get("market_state"), "last_success_at"),
                    ],
                    [
                        "indicators",
                        _mapping_value(report.get("market_state"), "indicators"),
                    ],
                    [
                        "reason_codes",
                        _mapping_value(report.get("market_state"), "reason_codes"),
                    ],
                ],
                raw_columns=frozenset({0}),
            ),
            "",
            "## Sector Rotation",
            "",
            *_table(
                ["Field", "Value"],
                [
                    [
                        "leading",
                        _mapping_value(report.get("sector_rotation"), "leading"),
                    ],
                    *(
                        [
                            [
                                "repairing",
                                _mapping_value(
                                    report.get("sector_rotation"), "repairing"
                                ),
                            ]
                        ]
                        if isinstance(report.get("sector_rotation"), Mapping)
                        and "repairing" in report["sector_rotation"]
                        else []
                    ),
                    [
                        "retreating",
                        _mapping_value(report.get("sector_rotation"), "retreating"),
                    ],
                    [
                        "overheated",
                        _mapping_value(report.get("sector_rotation"), "overheated"),
                    ],
                    [
                        "unavailable",
                        _mapping_value(report.get("sector_rotation"), "unavailable"),
                    ],
                ],
                raw_columns=frozenset({0}),
            ),
            "",
            "## Opportunity Pool",
            "",
            *_table(
                ["Field", "Value"],
                [
                    [
                        "candidate_count",
                        _mapping_value(opportunity_pool, "candidate_count"),
                    ],
                    [
                        "actionable_count",
                        _mapping_value(opportunity_pool, "actionable_count"),
                    ],
                    [
                        "blocked_count",
                        _mapping_value(opportunity_pool, "blocked_count"),
                    ],
                ],
                raw_columns=frozenset({0}),
            ),
            "",
            "### Candidates",
            "",
            *_collection_or_empty(
                _mapping_sequence(opportunity_pool, "candidates"),
                headers=[
                    "code",
                    "name",
                    "classification",
                    "signal_stage",
                    "action_strength",
                    "no_chase",
                    "pressure",
                    "invalidation",
                    "market_regime",
                    "sector_stage",
                    "entry_band",
                    "t1_plan",
                    "source_status",
                    "reason_codes",
                ],
                row_builder=_daily_candidate_row,
            ),
            "",
            "## Fixed Watchlist",
            "",
            *_collection_or_empty(
                report.get("fixed_watchlist", []),
                headers=[
                    "code",
                    "name",
                    "asset_type",
                    "groups",
                    "data_date",
                    "source",
                    "close",
                    "signal_classification",
                    "watch_status",
                    "reason_codes",
                ],
                row_builder=_generic_row,
            ),
            "",
            "## Final Actions",
            "",
            *_collection_or_empty(
                report.get("final_actions", []),
                headers=[
                    "rank",
                    "action_type",
                    "code",
                    "classification",
                    "executable",
                    "summary",
                    "reason_codes",
                    "evidence_refs",
                    "entry_band",
                    "t1_plan",
                ],
                row_builder=_final_action_row,
            ),
            "",
            "## Review",
            "",
            *_table(
                ["Field", "Value"],
                [
                    ["status", _mapping_value(report.get("review"), "status")],
                    ["review_id", _mapping_value(report.get("review"), "review_id")],
                    [
                        "review_date",
                        _mapping_value(report.get("review"), "review_date"),
                    ],
                    [
                        "evaluation_horizon_trading_days",
                        _mapping_value(
                            report.get("review"), "evaluation_horizon_trading_days"
                        ),
                    ],
                    ["summary", _mapping_value(report.get("review"), "summary")],
                    [
                        "missed_signals",
                        _mapping_value(report.get("review"), "missed_signals"),
                    ],
                    [
                        "false_positives",
                        _mapping_value(report.get("review"), "false_positives"),
                    ],
                    [
                        "reason_codes",
                        _mapping_value(report.get("review"), "reason_codes"),
                    ],
                ],
                raw_columns=frozenset({0}),
            ),
            "",
            "## Warnings",
            "",
            *_warning_lines(report.get("warnings", [])),
        ]
    )


def render_review_markdown(review: Mapping[str, Any]) -> str:
    """Render a review DTO without mutating the DTO."""
    source_status = _mapping_or_none(review.get("source_status"))
    return "\n".join(
        [
            "# Signal Review",
            "",
            "## Overview",
            "",
            *_table(
                ["Field", "Value"],
                [
                    ["review_id", review.get("review_id")],
                    ["report_id", review.get("report_id")],
                    ["signal_trade_date", review.get("signal_trade_date")],
                    ["review_date", review.get("review_date")],
                    [
                        "evaluation_horizon_trading_days",
                        review.get("evaluation_horizon_trading_days"),
                    ],
                    ["generated_at", review.get("generated_at")],
                    ["research_only", review.get("research_only")],
                    ["report_type", review.get("report_type")],
                ],
                raw_columns=frozenset({0}),
            ),
            "",
            "## Source Status",
            "",
            *_mapping_section(source_status),
            "",
            "## Summary",
            "",
            *_table(
                ["Field", "Value"],
                [
                    [
                        "total_count",
                        _mapping_value(review.get("summary"), "total_count"),
                    ],
                    [
                        "confirmed_count",
                        _mapping_value(review.get("summary"), "confirmed_count"),
                    ],
                    [
                        "missed_count",
                        _mapping_value(review.get("summary"), "missed_count"),
                    ],
                    [
                        "not_missed_count",
                        _mapping_value(review.get("summary"), "not_missed_count"),
                    ],
                    [
                        "false_positive_count",
                        _mapping_value(review.get("summary"), "false_positive_count"),
                    ],
                    [
                        "pending_count",
                        _mapping_value(review.get("summary"), "pending_count"),
                    ],
                    [
                        "ambiguous_count",
                        _mapping_value(review.get("summary"), "ambiguous_count"),
                    ],
                    [
                        "blocked_count",
                        _mapping_value(review.get("summary"), "blocked_count"),
                    ],
                    [
                        "execution_error_count",
                        _mapping_value(review.get("summary"), "execution_error_count"),
                    ],
                ],
                raw_columns=frozenset({0}),
            ),
            "",
            "## Reviewed Signals",
            "",
            *_collection_or_empty(
                review.get("reviewed_signals", []),
                headers=[
                    "code",
                    "name",
                    "signal_classification",
                    "was_final_action",
                    "review_result",
                    "counterfactual_only",
                    "evaluation_window",
                    "outcome_date",
                    "outcome_close",
                    "pressure",
                    "invalidation",
                    "signal_reason_codes",
                    "review_reason_codes",
                    "evidence_refs",
                    "note",
                ],
                row_builder=_review_row,
            ),
            "",
            "## Missed Signals",
            "",
            *_warning_lines(review.get("missed_signals", [])),
            "",
            "## False Positives",
            "",
            *_warning_lines(review.get("false_positives", [])),
        ]
    )


def _collection_or_empty(
    rows: Sequence[Any] | Any,
    *,
    headers: list[str],
    row_builder,
) -> list[str]:
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        return ["- null"]
    if len(rows) == 0:
        return ["- []"]
    normalized: list[Sequence[Any]] = []
    for item in rows:
        if not isinstance(item, Mapping):
            raise ValueError("render rows must be mappings")
        normalized.append(row_builder(item))
    return _table(headers, normalized)


def _warning_lines(values: Sequence[Any] | Any) -> list[str]:
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
        return ["- null"]
    if len(values) == 0:
        return ["- []"]
    return [f"- {_escape_inline(_display_value(item))}" for item in values]


def _mapping_section(value: Any) -> list[str]:
    if not isinstance(value, Mapping):
        return ["- null"]
    headers = ["Field", "Value"]
    rows = [[key, item] for key, item in value.items()]
    return _table(headers, rows)


def _daily_candidate_row(candidate: Mapping[str, Any]) -> list[Any]:
    return [
        candidate.get("code"),
        candidate.get("name"),
        candidate.get("classification"),
        candidate.get("signal_stage"),
        candidate.get("action_strength"),
        candidate.get("no_chase"),
        candidate.get("pressure"),
        candidate.get("invalidation"),
        candidate.get("market_regime"),
        candidate.get("sector_stage"),
        candidate.get("entry_band"),
        candidate.get("t1_plan"),
        candidate.get("source_status"),
        candidate.get("reason_codes"),
    ]


def _final_action_row(action: Mapping[str, Any]) -> list[Any]:
    return [
        action.get("rank"),
        action.get("action_type"),
        action.get("code"),
        action.get("classification"),
        action.get("executable"),
        action.get("summary"),
        action.get("reason_codes"),
        action.get("evidence_refs"),
        action.get("entry_band"),
        action.get("t1_plan"),
    ]


def _review_row(item: Mapping[str, Any]) -> list[Any]:
    return [
        item.get("code"),
        item.get("name"),
        item.get("signal_classification"),
        item.get("was_final_action"),
        item.get("review_result"),
        item.get("counterfactual_only"),
        item.get("evaluation_window"),
        item.get("outcome_date"),
        item.get("outcome_close"),
        item.get("pressure"),
        item.get("invalidation"),
        item.get("signal_reason_codes"),
        item.get("review_reason_codes"),
        item.get("evidence_refs"),
        item.get("note"),
    ]


def _generic_row(item: Mapping[str, Any]) -> list[Any]:
    return [
        item.get(key)
        for key in [
            "code",
            "name",
            "asset_type",
            "groups",
            "data_date",
            "source",
            "close",
            "signal_classification",
            "watch_status",
            "reason_codes",
        ]
    ]


def _mapping_value(container: Any, key: str) -> Any:
    if not isinstance(container, Mapping):
        return None
    return container.get(key)


def _mapping_or_none(value: Any) -> Mapping[str, Any] | None:
    if isinstance(value, Mapping):
        return value
    return None


def _mapping_sequence(container: Any, key: str) -> Sequence[Any]:
    if not isinstance(container, Mapping):
        return ()
    value = container.get(key)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return value
    return ()


def _table(
    headers: list[str],
    rows: Sequence[Sequence[Any]],
    *,
    raw_columns: frozenset[int] = frozenset(),
) -> list[str]:
    table = ["| " + " | ".join(str(header) for header in headers) + " |"]
    table.append("| " + " | ".join("---" for _ in headers) + " |")
    table.extend(
        "| "
        + " | ".join(
            _display_value(item) if index in raw_columns else _escape_cell(item)
            for index, item in enumerate(row)
        )
        + " |"
        for row in rows
    )
    return table


def _escape_cell(value: Any) -> str:
    text = _display_value(value)
    text = " ".join(text.splitlines())
    text = html.escape(text, quote=True).replace("`", "&#96;")
    text = text.replace("\\", r"\\")
    text = _INLINE_ESCAPE_RE.sub(r"\\\1", text)
    return text.replace("|", r"\|")


def _escape_inline(value: Any) -> str:
    return _escape_cell(value)


def _display_value(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("render values must be finite")
        return str(value)
    if isinstance(value, str):
        return value
    if isinstance(value, Mapping):
        return json.dumps(_jsonable(value), ensure_ascii=False)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return "[" + ", ".join(_display_value(item) for item in value) + "]"
    return str(value)


def _jsonable(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("render values must be finite")
    return value


__all__ = ["render_daily_markdown", "render_review_markdown"]
