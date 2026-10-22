"""Phase-4 replay scaffolding (design §15 stage 4, §16).

The real forward replay against historical daily+minute data is a time-gated
acceptance item — it needs sample windows, not more code.  What ships now is
the **contract** every replay run must satisfy, enforced before a single bar
is read:

- the experiment manifest carries every §16 field, so a run is reproducible
  and its thresholds are registered **before** results exist;
- acceptance thresholds must cover all five dimensions at once (wrong exits,
  extra loss from confirmation delay, max drawdown, sold-too-early cost,
  execution failures) — optimising one number alone is forbidden (§16 末);
- :func:`visible_bars` is the no-lookahead hard cut: a decision at time T may
  only see bars at or before T, never the window that closes after it.

The five §16 baselines are registered as names here; their comparative
results belong to the time-gated replay, not to this scaffold.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping, Sequence

from panfeng.stop.windows import MinuteBar

#: §16 首段 experiment 清单字段（顺序即设计文档顺序）。
EXPERIMENT_MANIFEST_FIELDS: tuple[str, ...] = (
    "experiment_id",
    "symbols",
    "date_range",
    "market_regime",
    "data_sources",
    "adjustment_mode",
    "decision_interval",
    "confirmation_parameters",
    "transaction_cost_model",
    "slippage_model",
    "limit_up_down_rules",
    "suspension_rules",
    "label_horizon",
    "baseline_strategies",
    "acceptance_thresholds",
)

#: §16：至少比较的五个基准。
BASELINE_STRATEGIES: tuple[str, ...] = (
    "fixed_pct_2",
    "fixed_pct_3",
    "close_below_ma5",
    "close_below_ma20",
    "daily_structure_only",
)

#: §16 末：验收阈值必须同时覆盖的五个维度。
REQUIRED_THRESHOLD_KEYS: tuple[str, ...] = (
    "max_wrong_exits",
    "max_extra_loss_from_confirmation_bps",
    "max_drawdown_pct",
    "max_sold_too_early_cost_bps",
    "max_execution_failures",
)


@dataclass(frozen=True)
class ReplayManifest:
    experiment_id: str
    symbols: tuple[str, ...]
    date_range: tuple[str, str]
    market_regime: str
    data_sources: tuple[str, ...]
    adjustment_mode: str
    decision_interval: str
    confirmation_parameters: Mapping[str, Any]
    transaction_cost_model: Mapping[str, Any]
    slippage_model: Mapping[str, Any]
    limit_up_down_rules: Mapping[str, Any]
    suspension_rules: Mapping[str, Any]
    label_horizon: Mapping[str, Any]
    baseline_strategies: Sequence[str]
    acceptance_thresholds: Mapping[str, Any]


def validate_manifest(manifest: ReplayManifest) -> None:
    """Fail-closed manifest validation: no thresholds, no run (§16 末)."""
    if not manifest.experiment_id.strip():
        raise ValueError("experiment_id 不能为空")
    if not manifest.symbols:
        raise ValueError("symbols 不能为空")
    if not manifest.acceptance_thresholds:
        raise ValueError(
            "验收阈值必须在运行前登记（§16）：acceptance_thresholds 为空，禁止开跑"
        )
    missing = [
        key
        for key in REQUIRED_THRESHOLD_KEYS
        if key not in manifest.acceptance_thresholds
    ]
    if missing:
        raise ValueError(
            "验收阈值必须同时覆盖五个维度（§16 末），缺失: " + ", ".join(missing)
        )
    unknown_baselines = set(manifest.baseline_strategies) - set(BASELINE_STRATEGIES)
    if unknown_baselines:
        raise ValueError(f"未知基线策略: {sorted(unknown_baselines)}")


def visible_bars(bars: Sequence[MinuteBar], *, cutoff: datetime) -> list[MinuteBar]:
    """No-lookahead cut: only bars at or before ``cutoff`` are visible.

    The replay must call this before every decision evaluation; anything
    later is future information and would fabricate hindsight accuracy.
    """
    return [bar for bar in bars if bar.timestamp <= cutoff]
