"""Human-readable rendering for Phase-5 backtest reports."""

from __future__ import annotations

import html
import json
import re
from typing import Any, Mapping


def _cell(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        text = f"{value:.6f}".rstrip("0").rstrip(".")
    elif isinstance(value, (dict, list, tuple)):
        text = json.dumps(value, ensure_ascii=True, sort_keys=True)
    else:
        text = str(value)
    text = " ".join(text.splitlines())
    text = html.escape(text, quote=True).replace("`", "&#96;")
    text = text.replace("\\", r"\\")
    text = re.sub(r"([\[\]\(\)!*_>+{}~])", r"\\\1", text)
    return text.replace("|", r"\|")


def _table(headers: list[str], rows: list[list[Any]]) -> list[str]:
    output = ["| " + " | ".join(_cell(item) for item in headers) + " |"]
    output.append("| " + " | ".join("---" for _ in headers) + " |")
    output.extend("| " + " | ".join(_cell(item) for item in row) + " |" for row in rows)
    return output


def _breakdown_rows(values: Mapping[str, Mapping[str, Any]]) -> list[list[Any]]:
    return [
        [
            key,
            item.get("trade_count", 0),
            item.get("win_rate_pct", 0.0),
            item.get("net_pnl", 0.0),
            item.get("average_net_pnl", 0.0),
        ]
        for key, item in sorted(values.items())
    ]


def render_backtest_markdown(report: Mapping[str, Any]) -> str:
    """Render the stable report contract without allowing Markdown/HTML injection."""

    data = report.get("data", {})
    summary = report.get("summary", {})
    performance = report.get("performance", {})
    lines = [
        "# Backtest Research Report",
        "",
        f"- Strategy: {_cell(report.get('strategy'))}",
        f"- Data: {_cell(data.get('start'))} to {_cell(data.get('end'))}",
        f"- Source / adjust: {_cell(data.get('source'))} / {_cell(data.get('adjust'))}",
        "- Scope: research only; no live broker or order-submission path",
        "",
        "## Summary",
        "",
        *_table(
            [
                "Start cash",
                "End cash",
                "End value",
                "Return %",
                "Open positions",
                "Trades",
                "Win rate %",
                "Avg net PnL",
                "Max drawdown %",
            ],
            [
                [
                    summary.get("start_cash"),
                    summary.get("end_cash"),
                    summary.get("end_value"),
                    summary.get("total_return_pct"),
                    summary.get("open_position_count"),
                    performance.get("trade_count"),
                    performance.get("win_rate_pct"),
                    performance.get("average_net_pnl"),
                    performance.get("max_drawdown_pct"),
                ]
            ],
        ),
        "",
        "## Risk And Holding",
        "",
        *_table(
            [
                "Max consecutive losses",
                "Average holding days",
                "Peak date",
                "Trough date",
                "Recovery date",
            ],
            [
                [
                    performance.get("max_consecutive_losses"),
                    performance.get("average_holding_days"),
                    performance.get("worst_period", {}).get("peak_date"),
                    performance.get("worst_period", {}).get("trough_date"),
                    performance.get("worst_period", {}).get("recovery_date"),
                ]
            ],
        ),
    ]

    annual_rows = [
        [
            year,
            item.get("trade_count", 0),
            item.get("win_rate_pct", 0.0),
            item.get("net_pnl", 0.0),
            item.get("return_pct", 0.0),
        ]
        for year, item in sorted(report.get("annual", {}).items())
    ]
    lines.extend(
        [
            "",
            "## Annual",
            "",
            *_table(
                ["Year", "Trades", "Win rate %", "Net PnL", "Return %"], annual_rows
            ),
        ]
    )
    for title, key in (
        ("By Symbol", "by_symbol"),
        ("By Group", "by_group"),
        ("By Market Regime", "by_regime"),
    ):
        lines.extend(
            [
                "",
                f"## {title}",
                "",
                *_table(
                    [
                        title.removeprefix("By "),
                        "Trades",
                        "Win rate %",
                        "Net PnL",
                        "Average net PnL",
                    ],
                    _breakdown_rows(report.get(key, {})),
                ),
            ]
        )

    reasons = report.get("orders", {}).get("rejected_reasons", {})
    lines.extend(
        [
            "",
            "## Rejected Orders",
            "",
            *_table(
                ["Reason", "Count"],
                [[reason, count] for reason, count in sorted(reasons.items())],
            ),
            "",
            "## Execution Assumptions",
            "",
            *_table(
                ["Assumption", "Value"],
                [
                    [key, value]
                    for key, value in sorted(report.get("assumptions", {}).items())
                ],
            ),
            "",
            "## Data Limitations",
            "",
        ]
    )
    limitations = report.get("data_limitations", [])
    lines.extend(f"- {_cell(item)}" for item in limitations)
    parameters = report.get("strategy_params", {})
    parameter_rows = (
        [[key, value] for key, value in sorted(parameters.items())]
        if isinstance(parameters, Mapping)
        else []
    )
    lines.extend(
        [
            "",
            "## Strategy Parameters",
            "",
            *_table(["Parameter", "Value"], parameter_rows),
            "",
        ]
    )
    return "\n".join(lines)


__all__ = ["render_backtest_markdown"]
