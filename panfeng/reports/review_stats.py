"""P2-7 复盘统计聚合层（TODO 679-682 行）。

纯函数、只读。三路输入、全部可选降级：

- ``reports`` + ``realized_bars``：次日缺口分类、1/3/5 日 MFE/MAE（无需复盘工件）；
- ``reviews``：``build_signal_review`` 产出的 signal_review 工件。v2 链路尚未持久化
  该工件时，结果类统计如实输出 ``insufficient_sample``——不伪造胜率；
- ``positions`` / ``t_leg_events`` / ``equity_curve``：账户级统计（正T/反T成功率、
  回撤、锁定仓次日风险）。真实成交出现前全部 ``insufficient_sample``。

样本纪律（TODO 859 行）：任一分组样本数 < ``min_samples``（默认 20）时输出
``insufficient_sample``，禁止输出胜率/盈亏比等结论性数字。

口径（批次 31 文档）：MFE/MAE 基准 = 信号次日 open；窗口 = 1/3/5 交易日；
MFE = (max(high) − 基准)/基准，MAE = (基准 − min(low))/基准；缺任一窗口 bar
→ 该样本 pending，不计入完整统计。次日缺口阈值默认 ±0.5%，可配置。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
import math
from typing import Any

from panfeng.contracts import POSITION_LOT_ROLES
from panfeng.portfolio.ledger import canonical_position_role

_MFE_WINDOWS = (1, 3, 5)
_DEFAULT_MIN_SAMPLES = 20

_INSUFFICIENT = "insufficient_sample"


def build_review_statistics(
    reports: Sequence[Mapping[str, Any]],
    realized_bars: Mapping[str, Sequence[Mapping[str, Any]]],
    trading_dates: Sequence[str],
    *,
    reviews: Sequence[Mapping[str, Any]] | None = None,
    positions: Sequence[Mapping[str, Any]] | None = None,
    t_leg_events: Sequence[Mapping[str, Any]] | None = None,
    equity_curve: Sequence[Mapping[str, Any]] | None = None,
    gap_high_threshold: float = 0.005,
    gap_low_threshold: float = -0.005,
    min_samples: int = _DEFAULT_MIN_SAMPLES,
) -> dict[str, Any]:
    """Aggregate P2-7 statistics over ordered close reports and realized bars."""
    days = _validated_days(reports)
    calendar = _validated_calendar(trading_dates)
    if not (gap_low_threshold < gap_high_threshold):
        raise ValueError("gap_low_threshold must be below gap_high_threshold")
    if min_samples < 1:
        raise ValueError("min_samples must be >= 1")
    bars_by_code = _validated_bars(realized_bars)
    review_index = _validated_reviews(reviews)

    # (报告交易日, 候选) 二元序列，报告日期取自工件身份。
    flat: list[tuple[str, Mapping[str, Any]]] = []
    for day in days:
        for candidate in day["strategy_candidates"]:
            flat.append((day["trade_date"], candidate))

    by_setup = _group_by(flat, key=lambda c: c.get("setup_type"))
    by_stage = _group_by(flat, key=lambda c: c.get("structure_stage"))

    signal_groups = {
        "by_setup": {
            name: _signal_group(
                rows,
                calendar=calendar,
                bars_by_code=bars_by_code,
                review_index=review_index,
                gap_high_threshold=gap_high_threshold,
                gap_low_threshold=gap_low_threshold,
                min_samples=min_samples,
            )
            for name, rows in sorted(by_setup.items())
        },
        "by_structure_stage": {
            name: _signal_group(
                rows,
                calendar=calendar,
                bars_by_code=bars_by_code,
                review_index=review_index,
                gap_high_threshold=gap_high_threshold,
                gap_low_threshold=gap_low_threshold,
                min_samples=min_samples,
            )
            for name, rows in sorted(by_stage.items())
        },
    }

    return {
        "schema_version": 1,
        "report_type": "review_statistics",
        "research_only": True,
        "scan_date": days[-1]["trade_date"],
        "reports_scanned": len(days),
        "min_samples": min_samples,
        "signal_groups": signal_groups,
        "account": {
            "core_vs_tactical": _core_vs_tactical(positions, min_samples=min_samples),
            "t_leg_success": _t_leg_success(t_leg_events, min_samples=min_samples),
            "max_drawdown": _max_drawdown(equity_curve, min_samples=min_samples),
            "miss_rate": _miss_rate(review_index, min_samples=min_samples),
            "missed_cost": _missed_cost(review_index, min_samples=min_samples),
            "locked_next_day_risk": _locked_next_day_risk(
                positions, bars_by_code, calendar, min_samples=min_samples
            ),
        },
    }


# ---------------------------------------------------------------------------
# 信号分组统计
# ---------------------------------------------------------------------------


def _group_by(
    rows: Sequence[tuple[str, Mapping[str, Any]]],
    *,
    key,
) -> dict[str, list[tuple[str, Mapping[str, Any]]]]:
    grouped: dict[str, list[tuple[str, Mapping[str, Any]]]] = {}
    for trade_date, candidate in rows:
        value = key(candidate)
        if not isinstance(value, str) or not value.strip():
            continue
        grouped.setdefault(value, []).append((trade_date, candidate))
    return grouped


def _signal_group(
    rows: Sequence[tuple[str, Mapping[str, Any]]],
    *,
    calendar: tuple[date, ...],
    bars_by_code: Mapping[str, Mapping[date, Mapping[str, float]]],
    review_index: Mapping[tuple[str, str], Mapping[str, Any]],
    gap_high_threshold: float,
    gap_low_threshold: float,
    min_samples: int,
) -> dict[str, Any]:
    group_n = len(rows)
    mfe_mae = {
        str(window): _mfe_mae_stats(
            rows,
            window=window,
            calendar=calendar,
            bars_by_code=bars_by_code,
            min_samples=min_samples,
        )
        for window in _MFE_WINDOWS
    }
    gaps = _gap_counts(
        rows,
        calendar=calendar,
        bars_by_code=bars_by_code,
        gap_high_threshold=gap_high_threshold,
        gap_low_threshold=gap_low_threshold,
    )
    outcome = _outcome_stats(rows, review_index=review_index, min_samples=min_samples)
    return {
        "n": group_n,
        "status": "ok" if group_n >= min_samples else _INSUFFICIENT,
        "next_day_gap": gaps,
        "mfe_mae": mfe_mae,
        "outcome": outcome,
    }


def _mfe_mae_stats(
    rows: Sequence[tuple[str, Mapping[str, Any]]],
    *,
    window: int,
    calendar: tuple[date, ...],
    bars_by_code: Mapping[str, Mapping[date, Mapping[str, float]]],
    min_samples: int,
) -> dict[str, Any]:
    mfe_values: list[float] = []
    mae_values: list[float] = []
    pending = 0
    for trade_date_text, candidate in rows:
        code = candidate["code"]
        signal_date = _parse_date(trade_date_text)
        try:
            start_index = calendar.index(signal_date)
        except ValueError:
            pending += 1
            continue
        future = calendar[start_index + 1 : start_index + 1 + window]
        if len(future) < window:
            pending += 1
            continue
        code_bars = bars_by_code.get(code, {})
        window_bars: list[Mapping[str, float]] = []
        for day in future:
            bar = code_bars.get(day)
            if bar is None:
                window_bars = []
                break
            window_bars.append(bar)
        if not window_bars:
            pending += 1
            continue
        baseline = window_bars[0]["open"]
        highest = max(bar["high"] for bar in window_bars)
        lowest = min(bar["low"] for bar in window_bars)
        mfe_values.append((highest - baseline) / baseline)
        mae_values.append((baseline - lowest) / baseline)
    n_complete = len(mfe_values)
    if n_complete < min_samples:
        return {
            "status": _INSUFFICIENT,
            "n_complete": n_complete,
            "n_pending": pending,
        }
    return {
        "status": "ok",
        "n_complete": n_complete,
        "n_pending": pending,
        "mfe_mean": sum(mfe_values) / n_complete,
        "mae_mean": sum(mae_values) / n_complete,
        "mfe_max": max(mfe_values),
        "mae_max": max(mae_values),
    }


def _gap_counts(
    rows: Sequence[tuple[str, Mapping[str, Any]]],
    *,
    calendar: tuple[date, ...],
    bars_by_code: Mapping[str, Mapping[date, Mapping[str, float]]],
    gap_high_threshold: float,
    gap_low_threshold: float,
) -> dict[str, int]:
    counts = {"high_open": 0, "flat_open": 0, "low_open": 0, "n_with_next_bar": 0}
    for trade_date_text, candidate in rows:
        signal_date = _parse_date(trade_date_text)
        try:
            start_index = calendar.index(signal_date)
        except ValueError:
            continue
        if start_index + 1 >= len(calendar):
            continue
        next_bar = bars_by_code.get(candidate["code"], {}).get(
            calendar[start_index + 1]
        )
        if next_bar is None:
            continue
        # 缺口以信号价为分母；真实工件里 watch_only 候选可以没有
        # current_price——缺它时该候选整体跳过，不计入 n_with_next_bar
        # （分母虚高会稀释缺口率），也不猜一个基准价。
        current_price = candidate.get("current_price")
        if (
            not isinstance(current_price, (int, float))
            or isinstance(current_price, bool)
            or current_price <= 0
        ):
            continue
        counts["n_with_next_bar"] += 1
        gap = (next_bar["open"] - current_price) / current_price
        if gap > gap_high_threshold:
            counts["high_open"] += 1
        elif gap < gap_low_threshold:
            counts["low_open"] += 1
        else:
            counts["flat_open"] += 1
    return counts


def _outcome_stats(
    rows: Sequence[tuple[str, Mapping[str, Any]]],
    *,
    review_index: Mapping[tuple[str, str], Mapping[str, Any]],
    min_samples: int,
) -> dict[str, Any]:
    counts = {
        "confirmed": 0,
        "missed": 0,
        "not_missed": 0,
        "false_positive": 0,
        "ambiguous": 0,
        "pending": 0,
        "review_blocked": 0,
    }
    entry_mids: dict[tuple[str, str], float] = {}
    for row_date, candidate in rows:
        key = (candidate["code"], row_date)
        row = review_index.get(key)
        if row is None:
            continue
        result = row["review_result"]
        if result not in counts:
            raise ValueError(f"unsupported review result: {result}")
        counts[result] += 1
        mid = _entry_mid(candidate)
        if mid is not None:
            entry_mids[key] = mid
    decided = counts["confirmed"] + counts["false_positive"]
    if decided < min_samples:
        return {"status": _INSUFFICIENT, "n_reviewed": sum(counts.values()), **counts}
    wins = counts["confirmed"]
    win_rate = wins / decided
    ratio = _profit_loss_ratio(rows, review_index=review_index, entry_mids=entry_mids)
    return {
        "status": "ok",
        "n_reviewed": sum(counts.values()),
        **counts,
        "win_rate": win_rate,
        "profit_loss_ratio": ratio,
    }


def _profit_loss_ratio(
    rows: Sequence[tuple[str, Mapping[str, Any]]],
    *,
    review_index: Mapping[tuple[str, str], Mapping[str, Any]],
    entry_mids: Mapping[tuple[str, str], float],
) -> float | None:
    """盈亏比 = 确认样本平均计划收益 / 失效样本平均计划亏损（按 entry 中价几何）。"""
    gains: list[float] = []
    losses: list[float] = []
    for row_date, candidate in rows:
        key = (candidate["code"], row_date)
        row = review_index.get(key)
        if row is None:
            continue
        mid = entry_mids.get(key)
        if mid is None:
            continue
        pressure = row.get("pressure")
        invalidation = row.get("invalidation")
        result = row.get("review_result")
        if result == "confirmed":
            if (
                isinstance(pressure, (int, float))
                and not isinstance(pressure, bool)
                and pressure > 0
            ):
                gains.append((float(pressure) - mid) / mid)
        elif result == "false_positive":
            if (
                isinstance(invalidation, (int, float))
                and not isinstance(invalidation, bool)
                and invalidation > 0
            ):
                losses.append((mid - float(invalidation)) / mid)
    if not gains or not losses:
        return None
    avg_gain = sum(gains) / len(gains)
    avg_loss = sum(losses) / len(losses)
    if avg_loss <= 0:
        return None
    return avg_gain / avg_loss


# ---------------------------------------------------------------------------
# 账户级统计
# ---------------------------------------------------------------------------


def _core_vs_tactical(
    positions: Sequence[Mapping[str, Any]] | None,
    *,
    min_samples: int,
) -> dict[str, Any]:
    if not positions:
        return {"status": _INSUFFICIENT, "n": 0}
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for position in positions:
        # P0-2: the role vocabulary now comes from contracts via the ledger
        # normaliser -- this used to be a third, invented {"core", "tactical"}
        # set that rejected every real ledger role.
        role = canonical_position_role(str(position.get("role") or ""))
        grouped.setdefault(role, []).append(position)
    result: dict[str, Any] = {"status": "ok", "n": len(positions)}
    for role in sorted(POSITION_LOT_ROLES):
        rows = grouped.get(role, [])
        pnls: list[float] = []
        for row in rows:
            value = _optional_number(row.get("realized_pnl"), f"{role} realized_pnl")
            if value is not None:
                pnls.append(value)
        if len(rows) < min_samples:
            result[role] = {"status": _INSUFFICIENT, "n": len(rows)}
        else:
            result[role] = {
                "status": "ok",
                "n": len(rows),
                "realized_pnl_sum": sum(pnls),
                "realized_pnl_mean": sum(pnls) / len(pnls) if pnls else None,
            }
    return result


def _t_leg_success(
    events: Sequence[Mapping[str, Any]] | None,
    *,
    min_samples: int,
) -> dict[str, Any]:
    if not events:
        return {"status": _INSUFFICIENT, "n": 0}
    per_kind: dict[str, dict[str, int]] = {}
    for event in events:
        kind = event.get("kind")
        if kind not in {"positive_t", "inverse_t"}:
            raise ValueError("t leg kind must be positive_t or inverse_t")
        bucket = per_kind.setdefault(kind, {"n": 0, "success": 0})
        bucket["n"] += 1
        if (
            event.get("first_leg_filled") is True
            and event.get("second_leg_filled") is True
        ):
            bucket["success"] += 1
    result: dict[str, Any] = {"status": "ok", "n": len(events)}
    for kind, bucket in sorted(per_kind.items()):
        if bucket["n"] < min_samples:
            result[kind] = {"status": _INSUFFICIENT, **bucket}
        else:
            result[kind] = {
                "status": "ok",
                **bucket,
                "success_rate": bucket["success"] / bucket["n"],
            }
    return result


def _max_drawdown(
    equity_curve: Sequence[Mapping[str, Any]] | None,
    *,
    min_samples: int,
) -> dict[str, Any]:
    if not equity_curve or len(equity_curve) < min_samples:
        return {"status": _INSUFFICIENT, "n": len(equity_curve) if equity_curve else 0}
    peak = -math.inf
    max_dd = 0.0
    for point in equity_curve:
        equity = point.get("equity")
        if (
            not isinstance(equity, (int, float))
            or isinstance(equity, bool)
            or equity <= 0
        ):
            raise ValueError("equity must be a positive number")
        peak = max(peak, float(equity))
        max_dd = max(max_dd, (peak - float(equity)) / peak)
    return {"status": "ok", "n": len(equity_curve), "max_drawdown": max_dd}


def _miss_rate(
    review_index: Mapping[tuple[str, str], Mapping[str, Any]],
    *,
    min_samples: int,
) -> dict[str, Any]:
    decided = [
        row
        for row in review_index.values()
        if row.get("review_result")
        in {"confirmed", "missed", "not_missed", "false_positive"}
    ]
    if len(decided) < min_samples:
        return {"status": _INSUFFICIENT, "n": len(decided)}
    missed = sum(1 for row in decided if row["review_result"] == "missed")
    return {
        "status": "ok",
        "n": len(decided),
        "missed": missed,
        "miss_rate": missed / len(decided),
    }


def _missed_cost(
    review_index: Mapping[tuple[str, str], Mapping[str, Any]],
    *,
    min_samples: int,
) -> dict[str, Any]:
    """卖飞成本：missed 样本从 entry 到 pressure 的计划涨幅均值。

    需要 review 行携带 entry_mid（由调用侧把候选 entry_band 并入 review 行），
    缺失时如实 insufficient——不猜测入场价。
    """
    costs: list[float] = []
    for row in review_index.values():
        if row.get("review_result") != "missed":
            continue
        entry_mid = row.get("entry_mid")
        pressure = row.get("pressure")
        if (
            not isinstance(entry_mid, (int, float))
            or isinstance(entry_mid, bool)
            or entry_mid <= 0
            or not isinstance(pressure, (int, float))
            or isinstance(pressure, bool)
            or pressure <= 0
        ):
            continue
        costs.append((float(pressure) - float(entry_mid)) / float(entry_mid))
    if len(costs) < min_samples:
        return {"status": _INSUFFICIENT, "n": len(costs)}
    return {
        "status": "ok",
        "n": len(costs),
        "missed_cost_mean": sum(costs) / len(costs),
    }


def _locked_next_day_risk(
    positions: Sequence[Mapping[str, Any]] | None,
    bars_by_code: Mapping[str, Mapping[date, Mapping[str, float]]],
    calendar: tuple[date, ...],
    *,
    min_samples: int,
) -> dict[str, Any]:
    """锁定仓次日风险：locked_quantity > 0 的持仓在次一交易日的 (close−open)/open。"""
    if not positions:
        return {"status": _INSUFFICIENT, "n": 0}
    moves: list[float] = []
    for position in positions:
        locked = position.get("locked_quantity")
        if (
            not isinstance(locked, (int, float))
            or isinstance(locked, bool)
            or locked <= 0
        ):
            continue
        trade_date = position.get("trade_date")
        if not isinstance(trade_date, str):
            raise ValueError("position trade_date must be an ISO date string")
        position_date = _parse_date(trade_date)
        try:
            index = calendar.index(position_date)
        except ValueError:
            continue
        if index + 1 >= len(calendar):
            continue
        code = position.get("code")
        if not isinstance(code, str) or not code.strip():
            raise ValueError("position code must be a non-empty string")
        next_bar = bars_by_code.get(code, {}).get(calendar[index + 1])
        if next_bar is None:
            continue
        if next_bar["open"] <= 0:
            continue
        moves.append((next_bar["close"] - next_bar["open"]) / next_bar["open"])
    if len(moves) < min_samples:
        return {"status": _INSUFFICIENT, "n": len(moves)}
    return {
        "status": "ok",
        "n": len(moves),
        "adverse_move_mean": sum(m for m in moves if m < 0)
        / max(1, sum(1 for m in moves if m < 0)),
        "move_mean": sum(moves) / len(moves),
    }


# ---------------------------------------------------------------------------
# 输入解析与校验
# ---------------------------------------------------------------------------


def _validated_days(reports: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(reports, Sequence) or isinstance(reports, (str, bytes)):
        raise ValueError("reports must be a sequence")
    if len(reports) == 0:
        raise ValueError("reports must not be empty")
    days: list[dict[str, Any]] = []
    previous: date | None = None
    for index, raw in enumerate(reports):
        if not isinstance(raw, Mapping):
            raise ValueError(f"reports[{index}] must be a mapping")
        trade_date = raw.get("trade_date")
        if not isinstance(trade_date, str) or not trade_date.strip():
            # 真实 v2 工件把日期标在 source_dates.signal（candidate 各自带同一日期）。
            source_dates = raw.get("source_dates")
            if isinstance(source_dates, Mapping):
                signal_date = source_dates.get("signal")
                if isinstance(signal_date, str) and signal_date.strip():
                    trade_date = signal_date
        if not isinstance(trade_date, str) or not trade_date.strip():
            raise ValueError(
                f"reports[{index}] must carry trade_date or source_dates.signal"
            )
        parsed = _parse_date(trade_date)
        if previous is not None and parsed <= previous:
            raise ValueError(
                "reports trade_date must be strictly increasing and unique"
            )
        previous = parsed
        candidates_raw = raw.get("strategy_candidates", [])
        if not isinstance(candidates_raw, Sequence) or isinstance(
            candidates_raw, (str, bytes)
        ):
            raise ValueError(f"reports[{index}] strategy_candidates must be a sequence")
        candidates = []
        for c_index, item in enumerate(candidates_raw):
            if not isinstance(item, Mapping):
                raise ValueError(f"strategy_candidates[{c_index}] must be a mapping")
            code = item.get("code")
            if not isinstance(code, str) or not code.strip():
                raise ValueError(
                    f"strategy_candidates[{c_index}] code must be a non-empty string"
                )
            price = item.get("current_price")
            if price is not None and (
                not isinstance(price, (int, float))
                or isinstance(price, bool)
                or price <= 0
            ):
                raise ValueError(
                    f"strategy_candidates[{c_index}] current_price must be positive"
                )
            candidates.append(item)
        days.append({"trade_date": trade_date, "strategy_candidates": candidates})
    return days


def _validated_calendar(trading_dates: Sequence[str]) -> tuple[date, ...]:
    if not isinstance(trading_dates, Sequence) or isinstance(
        trading_dates, (str, bytes)
    ):
        raise ValueError("trading_dates must be a sequence")
    if len(trading_dates) == 0:
        raise ValueError("trading_dates must not be empty")
    parsed = [_parse_date(value) for value in trading_dates]
    if any(left >= right for left, right in zip(parsed, parsed[1:], strict=False)):
        raise ValueError("trading_dates must be strictly increasing and unique")
    return tuple(parsed)


def _validated_bars(
    realized_bars: Mapping[str, Sequence[Mapping[str, Any]]],
) -> dict[str, dict[date, dict[str, float]]]:
    if not isinstance(realized_bars, Mapping):
        raise ValueError("realized_bars must be a mapping")
    result: dict[str, dict[date, dict[str, float]]] = {}
    for code, bars in realized_bars.items():
        if not isinstance(bars, Sequence) or isinstance(bars, (str, bytes)):
            raise ValueError(f"realized_bars[{code}] must be a sequence")
        by_date: dict[date, dict[str, float]] = {}
        for index, bar in enumerate(bars):
            if not isinstance(bar, Mapping):
                raise ValueError(f"realized_bars[{code}][{index}] must be a mapping")
            trade_date = bar.get("trade_date")
            if not isinstance(trade_date, str):
                raise ValueError(
                    f"realized_bars[{code}][{index}] trade_date must be an ISO date"
                )
            parsed = _parse_date(trade_date)
            if parsed in by_date:
                raise ValueError(
                    f"realized_bars[{code}] duplicate trade_date {trade_date}"
                )
            fields = {}
            for field in ("open", "high", "low", "close"):
                value = bar.get(field)
                if (
                    not isinstance(value, (int, float))
                    or isinstance(value, bool)
                    or value <= 0
                ):
                    raise ValueError(
                        f"realized_bars[{code}][{index}] {field} must be positive"
                    )
                fields[field] = float(value)
            by_date[parsed] = fields
        result[code] = by_date
    return result


def _validated_reviews(
    reviews: Sequence[Mapping[str, Any]] | None,
) -> dict[tuple[str, str], Mapping[str, Any]]:
    index: dict[tuple[str, str], Mapping[str, Any]] = {}
    if reviews is None:
        return index
    if not isinstance(reviews, Sequence) or isinstance(reviews, (str, bytes)):
        raise ValueError("reviews must be a sequence")
    for r_index, review in enumerate(reviews):
        if not isinstance(review, Mapping):
            raise ValueError(f"reviews[{r_index}] must be a mapping")
        signal_date = review.get("signal_trade_date")
        if not isinstance(signal_date, str):
            raise ValueError(
                f"reviews[{r_index}] signal_trade_date must be an ISO date string"
            )
        rows = review.get("reviewed_signals", [])
        if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
            raise ValueError(f"reviews[{r_index}] reviewed_signals must be a sequence")
        for row in rows:
            if not isinstance(row, Mapping):
                raise ValueError(
                    f"reviews[{r_index}] reviewed_signals entries must be mappings"
                )
            code = row.get("code")
            if not isinstance(code, str) or not code.strip():
                raise ValueError(
                    f"reviews[{r_index}] reviewed_signals code must be non-empty"
                )
            key = (code, signal_date)
            if key in index:
                raise ValueError(f"duplicate review row for {code} on {signal_date}")
            index[key] = row
    return index


def _entry_mid(candidate: Mapping[str, Any]) -> float | None:
    band = candidate.get("entry_band")
    if not isinstance(band, Mapping):
        return None
    low_value = band.get("low")
    high_value = band.get("high")
    if (
        not isinstance(low_value, (int, float))
        or isinstance(low_value, bool)
        or low_value <= 0
    ):
        return None
    if (
        not isinstance(high_value, (int, float))
        or isinstance(high_value, bool)
        or high_value <= 0
    ):
        return None
    low, high = float(low_value), float(high_value)
    if high <= low:
        return None
    return (low + high) / 2


def _optional_number(value: Any, field: str) -> float | None:
    if value is None:
        return None
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{field} must be a number")
    return float(value)


def _parse_date(value: str) -> date:
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"invalid ISO date: {value!r}") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"invalid ISO date: {value!r}")
    return parsed


__all__ = ["build_review_statistics"]
