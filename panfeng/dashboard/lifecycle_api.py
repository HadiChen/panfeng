"""Read-only projections for pool lifecycle, P&L calendar and today's runs.

All three services are strictly GET-only and never mutate configs, the database
or report artifacts. Missing data is surfaced explicitly (gap / unavailable),
never substituted with fabricated zeros or defaults.
"""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import re
from typing import Any

import yaml

from panfeng.config import (
    WATCHLIST_RESERVED_KEYS,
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
    PnlCalendarResponse,
    TodayRun,
    TodayRunsResponse,
)

_DIFF_NAME = re.compile(r"^pool-rotation-diff-(\d{4}-\d{2}-\d{2})\.json$")
_MONTH = re.compile(r"^\d{4}-\d{2}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_V2_DIR = re.compile(r"^(\d{4}-\d{2}-\d{2})-(preopen|intraday|close)-(.+)$")
_PAPER_DIR = re.compile(r"^(\d{4}-\d{2}-\d{2})-paper$")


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
        raw_watchlist = _yaml(watchlist_path)
        groups = {
            group: [entry["symbol"] for entry in entries]
            for group, entries in raw_watchlist.items()
            if group not in WATCHLIST_RESERVED_KEYS
            and isinstance(entries, list)
            and all(
                isinstance(row, dict) and isinstance(row.get("symbol"), str)
                for row in entries
            )
        }
        entries_by_symbol = load_watchlist_entries(watchlist_path)
        entries = [
            PoolEntry(
                symbol=row["symbol"],
                group=group,
                sector=row.get("sector"),
                added_on=row.get("added_on"),
                reason=row.get("reason"),
                rule_snapshot=row.get("rule_snapshot"),
            )
            for group, rows in groups.items()
            for row in raw_watchlist[group]
        ]
        sector_by_symbol = _yaml(automation_path).get("sector_by_symbol", {})
        if not isinstance(sector_by_symbol, dict):
            sector_by_symbol = {}
        stock_symbols = {
            row["symbol"]
            for group, rows in raw_watchlist.items()
            if group not in WATCHLIST_RESERVED_KEYS and isinstance(rows, list)
            for row in rows
            if isinstance(row, dict) and isinstance(row.get("symbol"), str)
        }
        unlabelled = [
            symbol
            for symbol in sorted(stock_symbols)
            if symbol not in _yaml(automation_path).get("industry_by_symbol", {})
        ]
        mapping = {
            str(symbol): str(sector) for symbol, sector in sector_by_symbol.items()
        }
        inconsistent = (
            any(
                entries_by_symbol[symbol].sector != mapping.get(symbol)
                for symbol in stock_symbols
                if symbol in entries_by_symbol and symbol in mapping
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

    def _snapshots(self) -> dict[date, dict[str, Any]]:
        snapshots: dict[date, dict[str, Any]] = {}
        if not self.v2_root.is_dir():
            return snapshots
        for child in sorted(self.v2_root.iterdir()):
            match = _PAPER_DIR.match(child.name)
            if not match or not child.is_dir():
                continue
            payload = _json(child / "paper_round.json")
            if payload is None:
                continue
            settlement = payload.get("settlement")
            if not isinstance(settlement, dict):
                continue
            equity = settlement.get("total_equity")
            if equity is None:
                continue
            try:
                snapshots[date.fromisoformat(match.group(1))] = {
                    "equity": float(equity),
                    "fills": int(settlement.get("fills") or 0),
                    "realized_pnl": (payload.get("pnl") or {}).get("realized_pnl"),
                    "violations": list(
                        (payload.get("reconciliation") or {}).get("violations") or []
                    ),
                    "account_id": settlement.get("account_id"),
                    "artifact": str(
                        (child / "paper_round.json").relative_to(self.project_root)
                    ),
                }
            except (TypeError, ValueError):
                continue
        return snapshots

    def month(self, month: str) -> PnlCalendarResponse:
        if not _MONTH.match(month):
            raise ValueError("month must be YYYY-MM")
        calendar, available = self._calendar()
        snapshots = self._snapshots()
        days: list[PnlCalendarDay] = []
        total_pnl = 0.0
        has_pnl = False
        peak: float | None = None
        max_drawdown = 0.0
        account_id: str | None = None
        # 权益曲线按全库已落快照有序计算，跨月边界也能拿到前一交易日权益。
        ordered_dates = sorted(snapshots)
        for day in ordered_dates:
            if not day.isoformat().startswith(month):
                continue
            snap = snapshots[day]
            equity = snap["equity"]
            account_id = account_id or snap["account_id"]
            prev = None
            if available and calendar is not None:
                candidates = [d for d in calendar if d < day]
                if candidates:
                    prev = max(candidates)
            else:
                earlier = [d for d in ordered_dates if d < day]
                prev = max(earlier) if earlier else None
            prev_snap = snapshots.get(prev) if prev is not None else None
            gap = prev_snap is None
            pnl: float | None = None
            if prev_snap is not None:
                pnl = equity - prev_snap["equity"]
                total_pnl += pnl
                has_pnl = True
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
                    fills=snap["fills"],
                    realized_pnl=snap["realized_pnl"],
                    violations=snap["violations"],
                    artifact=snap["artifact"],
                )
            )
        return PnlCalendarResponse(
            month=month,
            account_id=account_id,
            calendar_available=available,
            days=days,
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
                    final_actions = payload.get("final_actions")
                    runs.append(
                        TodayRun(
                            run_id=str(
                                payload.get("run_id")
                                or report.get("run_id")
                                or child.name
                            ),
                            kind=kind,
                            status=str(report.get("status") or "unknown"),
                            final_actions=(
                                len(final_actions)
                                if isinstance(final_actions, list)
                                else None
                            ),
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
