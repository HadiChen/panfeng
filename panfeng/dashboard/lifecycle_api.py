"""Read-only projections for pool lifecycle, P&L calendar and today's runs.

All three services are strictly GET-only and never mutate configs, the database
or report artifacts. Missing data is surfaced explicitly (gap / unavailable),
never substituted with fabricated zeros or defaults.
"""

from __future__ import annotations

import calendar as std_calendar
from datetime import date
import json
from pathlib import Path
import re
from typing import Any

import yaml

from panfeng.config import (
    load_watchlist,
    load_watchlist_change_log,
    load_watchlist_entries,
    load_watchlist_version,
)
from panfeng.data.trading_calendar import (
    TradingCalendarUnavailable,
    trading_days,
)
from panfeng.dashboard.lifecycle_schemas import (
    PoolCurrentResponse,
    PoolDiffResponse,
    PoolEntry,
    PoolVersion,
    PoolVersionsResponse,
    PnlCalendarDay,
    PnlCalendarFill,
    PnlCalendarResponse,
    TodayRun,
    TodayRunsResponse,
)

_RESERVED_WATCHLIST_GROUPS = frozenset({"indices", "etfs", "sector_indices"})
_DIFF_NAME = re.compile(r"^pool-rotation-diff-(\d{4}-\d{2}-\d{2})\.json$")
_MONTH = re.compile(r"^\d{4}-\d{2}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_V2_DIR = re.compile(r"^(\d{4}-\d{2}-\d{2})-(preopen|intraday|close)-(.+)$")
_PAPER_DIR = re.compile(r"^(\d{4}-\d{2}-\d{2})-paper$")


def _float_or_none(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _count_v2_actions(payload: dict[str, Any]) -> int | None:
    """Count actionable (non-no_action) execution plans in a v2 decision payload."""
    plans = payload.get("execution_plans")
    if not isinstance(plans, list):
        return None
    count = 0
    for item in plans:
        if not isinstance(item, dict):
            continue
        plan = item.get("plan")
        if not isinstance(plan, dict):
            continue
        action = plan.get("action_type")
        if isinstance(action, str) and action not in ("", "no_action"):
            count += 1
    return count


def _json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _apply_command(screener: str) -> str:
    """Human-run confirmation command; the dashboard itself never mutates configs."""
    return (
        "python -m tools.pool_rotation"
        f" --screener {screener}"
        " --watchlist configs/watchlist.yaml"
        " --automation configs/automation.yaml"
        f" --rule-snapshot {screener}"
        " --apply --confirm"
    )


def _yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


class PoolLifecycleService:
    """Read current watchlist metadata, diff and version history."""

    def __init__(self, project_root: Path, evidence_root: Path | None = None) -> None:
        self.project_root = Path(project_root).resolve()
        self.configs_root = self.project_root / "configs"
        self.evidence_root = (
            Path(evidence_root).resolve()
            if evidence_root is not None
            else self.project_root / "docs" / "v2" / "implementation-plan" / "evidence"
        )

    def current(self) -> PoolCurrentResponse:
        watchlist_path = self.configs_root / "watchlist.yaml"
        automation_path = self.configs_root / "automation.yaml"
        if not watchlist_path.is_file():
            return PoolCurrentResponse(
                version=None,
                groups={},
                entries=[],
                sector_by_symbol={},
                unlabelled_symbols=[],
                config_inconsistent=False,
            )
        raw_groups = load_watchlist(watchlist_path)
        entries_by_symbol = load_watchlist_entries(watchlist_path)
        groups = {
            group: list(symbols)
            for group, symbols in raw_groups.items()
            if group not in _RESERVED_WATCHLIST_GROUPS
        }
        entries = [
            PoolEntry(
                symbol=symbol,
                group=group,
                sector=entries_by_symbol[symbol].sector
                if symbol in entries_by_symbol
                else None,
                added_on=entries_by_symbol[symbol].added_on
                if symbol in entries_by_symbol
                else None,
                reason=entries_by_symbol[symbol].reason
                if symbol in entries_by_symbol
                else None,
                rule_snapshot=entries_by_symbol[symbol].rule_snapshot
                if symbol in entries_by_symbol
                else None,
            )
            for group, symbols in groups.items()
            for symbol in symbols
        ]
        automation = _yaml(automation_path)
        sector_by_symbol = automation.get("sector_by_symbol", {})
        if not isinstance(sector_by_symbol, dict):
            sector_by_symbol = {}
        industry_by_symbol = automation.get("industry_by_symbol", {})
        if not isinstance(industry_by_symbol, dict):
            industry_by_symbol = {}
        stock_symbols = {symbol for symbols in groups.values() for symbol in symbols}
        unlabelled = [
            symbol
            for symbol in sorted(stock_symbols)
            if symbol not in industry_by_symbol
        ]
        mapping = {
            str(symbol): str(sector) for symbol, sector in sector_by_symbol.items()
        }
        inconsistent = (
            any(
                entries_by_symbol[symbol].sector is not None
                and entries_by_symbol[symbol].sector != mapping.get(symbol)
                for symbol in stock_symbols
                if symbol in entries_by_symbol
            )
            or set(mapping) != stock_symbols
        )
        return PoolCurrentResponse(
            version=load_watchlist_version(watchlist_path),
            groups=groups,
            entries=entries,
            sector_by_symbol=mapping,
            unlabelled_symbols=unlabelled,
            config_inconsistent=inconsistent,
        )

    def versions(self) -> PoolVersionsResponse:
        rows = load_watchlist_change_log(self.configs_root / "watchlist.yaml")
        versions = [
            PoolVersion(
                version=int(row.get("version", 0)),
                as_of=row.get("as_of"),
                rule_snapshot=row.get("rule_snapshot"),
                entries_in=list(row.get("entries_in") or []),
                entries_out=list(row.get("entries_out") or []),
                entries_held_locked=list(row.get("entries_held_locked") or []),
            )
            for row in rows
            if isinstance(row, dict)
        ]
        return PoolVersionsResponse(versions=versions)

    def _latest_diff_path(self) -> Path | None:
        candidates: list[tuple[str, Path]] = []
        if self.evidence_root.is_dir():
            for path in self.evidence_root.rglob("pool-rotation-diff-*.json"):
                match = _DIFF_NAME.match(path.name)
                if match:
                    candidates.append((match.group(1), path))
        factors_root = self.project_root / "data" / "reports" / "factors"
        if factors_root.is_dir():
            for path in factors_root.rglob("pool-rotation-diff.json"):
                if _DATE.match(path.parent.name):
                    candidates.append((path.parent.name, path))
        if not candidates:
            return None
        return max(candidates, key=lambda item: item[0])[1]

    def _applied_version(self, as_of: str, screener: str | None) -> int | None:
        """Version whose change_log entry records this rotation as applied.

        Artifacts written before ``screener`` was recorded fall back to matching
        ``as_of``; once a screener path is present it must match the logged
        ``rule_snapshot`` so a same-day rerun is never mistaken for applied.
        """
        rows = load_watchlist_change_log(self.configs_root / "watchlist.yaml")
        for row in reversed(rows):
            if not isinstance(row, dict) or row.get("as_of") != as_of:
                continue
            snapshot = row.get("rule_snapshot")
            if screener and isinstance(snapshot, str) and snapshot != screener:
                continue
            version = row.get("version")
            return version if isinstance(version, int) else 0
        return None

    def diff(self) -> PoolDiffResponse:
        path = self._latest_diff_path()
        if path is None:
            return PoolDiffResponse(
                status="unavailable", reason="no rotation diff artifact found"
            )
        payload = _json(path)
        if payload is None or not isinstance(payload.get("as_of"), str):
            return PoolDiffResponse(
                status="unavailable", reason="rotation diff artifact is invalid"
            )
        as_of = str(payload["as_of"])
        raw_screener = payload.get("screener")
        screener = (
            raw_screener if isinstance(raw_screener, str) and raw_screener else None
        )
        applied_version = self._applied_version(as_of, screener)
        applied = applied_version is not None
        return PoolDiffResponse(
            status="available",
            source=str(path.relative_to(self.project_root)),
            as_of=as_of,
            rules=dict(payload.get("rules") or {}),
            entries_in=list(payload.get("entries_in") or []),
            entries_out=list(payload.get("entries_out") or []),
            entries_kept=list(payload.get("entries_kept") or []),
            entries_held_locked=list(payload.get("entries_held_locked") or []),
            new_industry_unlabelled=list(payload.get("new_industry_unlabelled") or []),
            applied=applied,
            applied_version=applied_version,
            apply_command=(
                None if applied or screener is None else _apply_command(screener)
            ),
        )


class PaperCalendarService:
    """Daily P&L calendar reconstructed from paper_round settlement snapshots."""

    def __init__(
        self,
        project_root: Path,
        *,
        trading_day_set: frozenset[date] | None = None,
    ) -> None:
        self.project_root = Path(project_root).resolve()
        self.v2_root = self.project_root / "data" / "reports" / "v2"
        self._trading_day_set = trading_day_set

    def _calendar(self) -> tuple[frozenset[date] | None, bool]:
        if self._trading_day_set is not None:
            return self._trading_day_set, True
        try:
            return trading_days(), True
        except TradingCalendarUnavailable:
            return None, False

    def _extract_fills(
        self, payload: dict[str, Any]
    ) -> tuple[list[PnlCalendarFill], float | None]:
        raw_batches = payload.get("fill_batches")
        if not isinstance(raw_batches, list):
            return [], None
        items: list[PnlCalendarFill] = []
        fee_sum = 0.0
        for batch in raw_batches:
            if not isinstance(batch, dict):
                continue
            raw_fills = batch.get("fills")
            if not isinstance(raw_fills, list):
                continue
            for raw in raw_fills:
                if not isinstance(raw, dict):
                    continue
                symbol = raw.get("symbol")
                side = raw.get("side")
                quantity = raw.get("quantity")
                if (
                    not isinstance(symbol, str)
                    or not isinstance(side, str)
                    or isinstance(quantity, bool)
                    or not isinstance(quantity, (int, float))
                ):
                    continue
                fee = _float_or_none(raw.get("fee"))
                if fee is not None:
                    fee_sum += fee
                fill_basis = raw.get("fill_basis")
                executed_at = raw.get("executed_at")
                items.append(
                    PnlCalendarFill(
                        symbol=symbol,
                        side=side,
                        quantity=int(quantity),
                        price=_float_or_none(raw.get("price")),
                        fee=fee,
                        fill_basis=fill_basis if isinstance(fill_basis, str) else None,
                        executed_at=(
                            executed_at if isinstance(executed_at, str) else None
                        ),
                    )
                )
        return items, round(fee_sum, 6)

    def _snapshots(
        self,
    ) -> tuple[dict[date, dict[str, Any]], dict[date, dict[str, Any]]]:
        settled: dict[date, dict[str, Any]] = {}
        unsettled: dict[date, dict[str, Any]] = {}
        if not self.v2_root.is_dir():
            return settled, unsettled
        for child in sorted(self.v2_root.iterdir()):
            match = _PAPER_DIR.match(child.name)
            if not match or not child.is_dir():
                continue
            artifact_path = child / "paper_round.json"
            payload = _json(artifact_path)
            if payload is None:
                continue
            try:
                day = date.fromisoformat(match.group(1))
            except ValueError:
                continue
            md_path = child / "paper_round.md"
            markdown_artifact = (
                str(md_path.relative_to(self.project_root))
                if md_path.is_file()
                else None
            )
            artifact_rel = str(artifact_path.relative_to(self.project_root))
            violations = list(
                (payload.get("reconciliation") or {}).get("violations") or []
            )
            settlement = payload.get("settlement")
            equity = (
                settlement.get("total_equity") if isinstance(settlement, dict) else None
            )
            if not isinstance(settlement, dict) or equity is None:
                unsettled[day] = {
                    "violations": violations,
                    "artifact": artifact_rel,
                    "markdown_artifact": markdown_artifact,
                }
                continue
            try:
                equity_val = float(equity)
                fills_val = int(settlement.get("fills") or 0)
            except (TypeError, ValueError):
                unsettled[day] = {
                    "violations": violations,
                    "artifact": artifact_rel,
                    "markdown_artifact": markdown_artifact,
                }
                continue
            fill_items, fees = self._extract_fills(payload)
            settled[day] = {
                "equity": equity_val,
                "fills": fills_val,
                "realized_pnl": _float_or_none(
                    (payload.get("pnl") or {}).get("realized_pnl")
                ),
                "fees": fees,
                "fill_items": fill_items,
                "violations": violations,
                "account_id": settlement.get("account_id"),
                "artifact": artifact_rel,
                "markdown_artifact": markdown_artifact,
            }
        return settled, unsettled

    def month(self, month: str) -> PnlCalendarResponse:
        if not _MONTH.match(month):
            raise ValueError("month must be YYYY-MM")
        year_str, mon_str = month.split("-")
        year, mon = int(year_str), int(mon_str)
        if not (1 <= mon <= 12):
            raise ValueError("month must be YYYY-MM")
        calendar, available = self._calendar()
        settled, unsettled = self._snapshots()
        non_trading_days: list[str] = []
        if available and calendar is not None:
            last_day = std_calendar.monthrange(year, mon)[1]
            for day_num in range(1, last_day + 1):
                cur = date(year, mon, day_num)
                if cur not in calendar:
                    non_trading_days.append(cur.isoformat())

        ordered_settled = sorted(settled)
        emitted_dates: set[date] = {
            d for d in set(settled) | set(unsettled) if d.isoformat().startswith(month)
        }
        if available and calendar is not None and ordered_settled:
            min_settled = ordered_settled[0]
            max_settled = ordered_settled[-1]
            for d in calendar:
                if min_settled < d < max_settled and d.isoformat().startswith(month):
                    emitted_dates.add(d)

        days: list[PnlCalendarDay] = []
        total_pnl = 0.0
        has_pnl = False
        peak: float | None = None
        max_drawdown = 0.0
        account_id: str | None = None
        # 权益曲线按全库已落快照有序计算，跨月边界也能拿到前一交易日权益。
        for day in sorted(emitted_dates):
            if day not in settled:
                raw_unsettled = unsettled.get(day) or {}
                days.append(
                    PnlCalendarDay(
                        date=day.isoformat(),
                        trading_day=(day in calendar if calendar is not None else None),
                        equity=None,
                        pnl=None,
                        gap=True,
                        has_snapshot=False,
                        fills=0,
                        realized_pnl=None,
                        daily_realized_pnl=None,
                        daily_unrealized_pnl=None,
                        fees=None,
                        fill_items=[],
                        violations=list(raw_unsettled.get("violations") or []),
                        artifact=raw_unsettled.get("artifact"),
                        markdown_artifact=raw_unsettled.get("markdown_artifact"),
                    )
                )
                continue
            snap = settled[day]
            equity = snap["equity"]
            account_id = account_id or snap["account_id"]
            prev = None
            if available and calendar is not None:
                candidates = [d for d in calendar if d < day]
                if candidates:
                    prev = max(candidates)
            else:
                earlier = [d for d in ordered_settled if d < day]
                prev = max(earlier) if earlier else None
            prev_snap = settled.get(prev) if prev is not None else None
            gap = prev_snap is None
            pnl: float | None = None
            daily_realized_pnl: float | None = None
            daily_unrealized_pnl: float | None = None
            if prev_snap is not None:
                pnl = equity - prev_snap["equity"]
                total_pnl += pnl
                has_pnl = True
                if (
                    snap["realized_pnl"] is not None
                    and prev_snap["realized_pnl"] is not None
                ):
                    daily_realized_pnl = round(
                        snap["realized_pnl"] - prev_snap["realized_pnl"], 6
                    )
                    daily_unrealized_pnl = round(pnl - daily_realized_pnl, 6)
            if peak is None or equity > peak:
                peak = equity
            if peak:
                drawdown = (peak - equity) / peak * 100
                if drawdown > max_drawdown:
                    max_drawdown = drawdown
            days.append(
                PnlCalendarDay(
                    date=day.isoformat(),
                    trading_day=(day in calendar if calendar is not None else None),
                    equity=equity,
                    pnl=pnl,
                    gap=gap,
                    has_snapshot=True,
                    fills=snap["fills"],
                    realized_pnl=snap["realized_pnl"],
                    daily_realized_pnl=daily_realized_pnl,
                    daily_unrealized_pnl=daily_unrealized_pnl,
                    fees=snap["fees"],
                    fill_items=snap["fill_items"],
                    violations=snap["violations"],
                    artifact=snap["artifact"],
                    markdown_artifact=snap["markdown_artifact"],
                )
            )
        return PnlCalendarResponse(
            month=month,
            account_id=account_id,
            calendar_available=available,
            days=days,
            non_trading_days=non_trading_days,
            month_total=total_pnl if has_pnl else None,
            max_drawdown=round(max_drawdown, 4) if has_pnl else None,
            gap_days=sum(1 for row in days if row.gap),
        )


class TodayRunsService:
    """Read-only view of today's persisted decision runs and settlement."""

    def __init__(self, project_root: Path) -> None:
        self.project_root = Path(project_root).resolve()
        self.v2_root = self.project_root / "data" / "reports" / "v2"

    def date_runs(self, day: str) -> TodayRunsResponse:
        if not _DATE.match(day):
            raise ValueError("date must be YYYY-MM-DD")
        runs: list[TodayRun] = []
        if self.v2_root.is_dir():
            for child in sorted(self.v2_root.iterdir()):
                if not child.is_dir():
                    continue
                report = _json(child / "report.json")
                match = _V2_DIR.match(child.name)
                if report is not None and match is not None and match.group(1) == day:
                    payload = report.get("payload") or {}
                    if not isinstance(payload, dict):
                        payload = {}
                    kind = str(payload.get("mode") or match.group(2))
                    runs.append(
                        TodayRun(
                            run_id=str(
                                payload.get("run_id")
                                or report.get("run_id")
                                or child.name
                            ),
                            kind=kind,
                            status=str(report.get("status") or "unknown"),
                            final_actions=_count_v2_actions(payload),
                            artifact=str(
                                (child / "report.json").relative_to(self.project_root)
                            ),
                        )
                    )
                paper_match = _PAPER_DIR.match(child.name)
                if paper_match and paper_match.group(1) == day:
                    payload = _json(child / "paper_round.json")
                    settlement = (payload or {}).get("settlement") or {}
                    if isinstance(settlement, dict):
                        runs.append(
                            TodayRun(
                                run_id=child.name,
                                kind="paper_round",
                                status="completed"
                                if settlement.get("total_equity") is not None
                                else "degraded",
                                fills=int(settlement.get("fills") or 0),
                                artifact=str(
                                    (child / "paper_round.json").relative_to(
                                        self.project_root
                                    )
                                ),
                            )
                        )
        return TodayRunsResponse(date=day, runs=runs)
