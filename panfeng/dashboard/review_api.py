"""批次 58：复盘组端点 —— anomalies 透传 + MFE/MAE 聚合。

MFE/MAE 是全库唯一新增服务端计算（UI 分析文档 §补充三）：
- 数据源 = 复盘工件（``daily_reviews.json_path`` 指向的 signal_review JSON）
  的 ``reviewed_signals`` + ``daily_bars``；
- baseline = 信号日收盘价；窗口 = evaluation_window 的 start..end；
- MFE/MAE 用窗口内 high/low 极值，outcome 收益与次日开盘 gap 逐信号算出后
  按 ``signal_classification`` 分组聚合；
- 缺失数据全部走 skipped 计数（missing_baseline / missing_window_bars），
  绝不猜默认值；outcome 缺失时 win_rate 为 None。
"""

from __future__ import annotations

import statistics
from datetime import date
from pathlib import Path
from typing import Any

import duckdb

from panfeng.dashboard.artifact_files import (
    ArtifactInvalidError,
    ArtifactMissingError,
    FlaggedArtifactStore,
)
from panfeng.dashboard.db_unavailable import connect_read_only, raise_for_query_error
from panfeng.dashboard.repository import _require_relative_path
from panfeng.dashboard.review_schemas import (
    AnomaliesResponse,
    MfeMaeGroup,
    MfeMaeResponse,
    MfeMaeWindow,
)

DEFAULT_LOOKBACK_DAYS = 90
P27_SCAN_DIR = "p2-7-scans"
P27_SCAN_GLOB = "p2-7-scan-*.json"
MISSING_BASELINE = "missing_baseline"
MISSING_WINDOW_BARS = "missing_window_bars"


class ReviewFilterError(ValueError):
    """非法查询参数（422）。"""


def _parse_date_str(value: str | None, *, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) != 10:
        raise ReviewFilterError(f"{field} must be YYYY-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ReviewFilterError(f"{field} must be YYYY-MM-DD") from exc
    return value


def _parse_iso_date(value: Any) -> date | None:
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _finite_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


class ReviewAggregateService:
    """复盘组只读查询。"""

    def __init__(
        self,
        database_path: str | Any,
        *,
        project_root: str | Any,
    ) -> None:
        self._database_path = database_path
        self._connection: duckdb.DuckDBPyConnection | None = None
        self._project_root = Path(project_root).resolve()
        self._v2_root = self._project_root / "data" / "reports" / "v2"
        self._store = FlaggedArtifactStore(root=self._v2_root)
        # daily_reviews.json_path 相对 project_root（库里实测如此），与
        # p2-7 扫描（相对 v2 根）的基准不同，各用各的 store，不混拼。
        self._project_store = FlaggedArtifactStore(root=self._project_root)

    def _ensure_connection(self) -> duckdb.DuckDBPyConnection | None:
        if self._connection is None and not Path(self._database_path).exists():
            return None
        if self._connection is None:
            self._connection = connect_read_only(self._database_path)
        return self._connection

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    def _execute(self, sql: str, params: list[Any]) -> list[tuple[Any, ...]]:
        connection = self._ensure_connection()
        if connection is None:
            return []
        try:
            return connection.execute(sql, params).fetchall()
        except duckdb.Error as exc:
            raise_for_query_error(exc)
            return []

    # -- anomalies ----------------------------------------------------------

    def anomalies(self, *, date_value: str | None) -> AnomaliesResponse:
        day = _parse_date_str(date_value, field="date")
        scan_root = self._v2_root / P27_SCAN_DIR
        if day is None:
            try:
                entries = tuple(scan_root.iterdir())
            except (FileNotFoundError, NotADirectoryError):
                entries = ()
            dates = sorted(
                (
                    entry.name
                    for entry in entries
                    if entry.is_dir() and len(entry.name) == 10
                ),
                reverse=True,
            )
            if not dates:
                raise ArtifactMissingError("p2-7 scan artifact not found")
            day = dates[0]
        else:
            if not (scan_root / day).is_dir():
                raise ArtifactMissingError("p2-7 scan artifact not found")
        files = sorted((scan_root / day).glob(P27_SCAN_GLOB))
        if not files:
            raise ArtifactMissingError("p2-7 scan artifact not found")
        _, payload = self._store.load(str(files[-1].relative_to(self._v2_root)))
        return AnomaliesResponse(date=day, artifact=payload)

    # -- MFE/MAE 聚合 -------------------------------------------------------

    def mfe_mae(
        self, *, from_value: str | None, to_value: str | None
    ) -> MfeMaeResponse:
        to_day = _parse_date_str(to_value, field="to")
        from_day = _parse_date_str(from_value, field="from")
        if to_day is None:
            rows = self._execute("SELECT MAX(review_date) FROM daily_reviews", [])
            latest = rows[0][0] if rows and rows[0][0] is not None else None
            if latest is None:
                return self._empty_response(from_day, to_day)
            to_day = latest.isoformat()
        if from_day is None:
            latest_date = date.fromisoformat(to_day)
            lookback = date.fromordinal(
                max(latest_date.toordinal() - DEFAULT_LOOKBACK_DAYS, 1)
            )
            from_day = lookback.isoformat()
        if from_day > to_day:
            raise ReviewFilterError("from must be on or before to")

        review_rows = self._execute(
            """
            SELECT review_id, review_date, json_path
            FROM daily_reviews
            WHERE review_date BETWEEN ? AND ?
            ORDER BY review_date, review_id
            """,
            [from_day, to_day],
        )

        signals: list[dict[str, Any]] = []
        result_dist: dict[str, int] = {}
        artifact_count = 0
        for _, _, json_path in review_rows:
            payload = self._load_review_artifact(json_path)
            artifact_count += 1
            artifact_signal_date = payload.get("signal_trade_date")
            for item in payload.get("reviewed_signals") or []:
                if not isinstance(item, dict):
                    continue
                # signal_trade_date 在真实工件里是工件级字段（信号级可覆盖）
                merged = {
                    "signal_trade_date": artifact_signal_date,
                    **item,
                }
                signals.append(merged)
                result = item.get("review_result")
                if isinstance(result, str):
                    result_dist[result] = result_dist.get(result, 0) + 1

        skipped = {MISSING_BASELINE: 0, MISSING_WINDOW_BARS: 0}
        # 第一遍：解析全部信号的 (code, signal_date, window)，同时累计 skipped。
        parsed: list[dict[str, Any] | None] = []
        for signal in signals:
            parsed.append(self._parse_signal(signal, skipped))
        # 第二遍：一次批量拉全部涉及的 daily_bars（生产库 577 万行，
        # 逐信号查询是 O(n) 全表扫，必须合并为一次范围查询）。
        bars = self._fetch_bars_for(parsed)
        computed = [
            self._evaluate(entry, bars, skipped)
            for entry in parsed
            if entry is not None
        ]

        return MfeMaeResponse(
            window=MfeMaeWindow.model_validate({"from": from_day, "to": to_day}),
            artifact_count=artifact_count,
            signal_count=len(signals),
            skipped_counts=skipped,
            review_result_dist=result_dist,
            groups=self._aggregate([item for item in computed if item is not None]),
        )

    # ------------------------------------------------------------------ #

    def _empty_response(
        self, from_day: str | None, to_day: str | None
    ) -> MfeMaeResponse:
        return MfeMaeResponse(
            window=MfeMaeWindow.model_validate({"from": from_day, "to": to_day}),
            artifact_count=0,
            signal_count=0,
            skipped_counts={MISSING_BASELINE: 0, MISSING_WINDOW_BARS: 0},
            review_result_dist={},
            groups=[],
        )

    def _load_review_artifact(self, json_path: Any) -> dict[str, Any]:
        try:
            relative = _require_relative_path(json_path, field="json_path")
        except ValueError as exc:
            raise ArtifactInvalidError("review artifact path is invalid") from exc
        _, payload = self._project_store.load(relative)
        return payload

    def _parse_signal(
        self, signal: dict[str, Any], skipped: dict[str, int]
    ) -> dict[str, Any] | None:
        """提取信号的可计算字段；不可计算即累计 skipped 并返回 None。"""

        code = signal.get("code")
        signal_date = _parse_iso_date(signal.get("signal_trade_date"))
        if not isinstance(code, str) or not code or signal_date is None:
            skipped[MISSING_BASELINE] += 1
            return None
        window = signal.get("evaluation_window")
        window = window if isinstance(window, dict) else {}
        start = _parse_iso_date(window.get("start_date"))
        end = _parse_iso_date(
            window.get("observed_through_date") or window.get("target_end_date")
        )
        if start is None or end is None:
            skipped[MISSING_WINDOW_BARS] += 1
            return None
        outcome_close = _finite_float(signal.get("outcome_close"))
        outcome_date = _parse_iso_date(signal.get("outcome_date"))
        return {
            "code": code,
            "signal_date": signal_date,
            "start": start,
            "end": end,
            "classification": signal.get("signal_classification") or "unknown",
            "complete": window.get("complete") is True,
            "outcome_close": (
                outcome_close
                if outcome_close is not None and outcome_date is not None
                else None
            ),
        }

    def _fetch_bars_for(
        self, parsed: list[dict[str, Any] | None]
    ) -> dict[str, dict[date, tuple[Any, ...]]]:
        """一次范围查询拉全部 (code × 日期) 的 daily_bars，按 code 分组索引。"""

        active = [entry for entry in parsed if entry is not None]
        if not active:
            return {}
        codes = sorted({entry["code"] for entry in active})
        min_day = min(min(entry["start"], entry["signal_date"]) for entry in active)
        max_day = max(max(entry["end"], entry["signal_date"]) for entry in active)
        rows = self._execute(
            """
            SELECT thscode, trade_date, open, high, low, close
            FROM daily_bars
            WHERE thscode IN ({placeholders})
              AND trade_date >= ? AND trade_date <= ?
            ORDER BY thscode, trade_date
            """.format(placeholders=", ".join("?" for _ in codes)),
            [*codes, min_day, max_day],
        )
        bars: dict[str, dict[date, tuple[Any, ...]]] = {}
        for thscode, trade_date, open_, high, low, close in rows:
            bars.setdefault(thscode, {})[trade_date] = (
                open_,
                high,
                low,
                close,
            )
        return bars

    def _evaluate(
        self,
        entry: dict[str, Any],
        bars: dict[str, dict[date, tuple[Any, ...]]],
        skipped: dict[str, int],
    ) -> dict[str, Any] | None:
        """对单个已解析信号计算 MFE/MAE/outcome/gap；数据缺失再累计 skipped。"""

        code_bars = bars.get(entry["code"], {})
        baseline_row = code_bars.get(entry["signal_date"])
        baseline = _finite_float(baseline_row[3]) if baseline_row is not None else None
        if baseline is None:
            skipped[MISSING_BASELINE] += 1
            return None
        highs: list[float] = []
        lows: list[float] = []
        for day in sorted(code_bars):
            if entry["start"] <= day <= entry["end"]:
                high = _finite_float(code_bars[day][1])
                low = _finite_float(code_bars[day][2])
                if high is not None:
                    highs.append(high)
                if low is not None:
                    lows.append(low)
        if not highs or not lows:
            skipped[MISSING_WINDOW_BARS] += 1
            return None
        outcome_close = entry["outcome_close"]
        outcome_ret = (
            (outcome_close / baseline - 1) * 100 if outcome_close is not None else None
        )
        next_dates = [day for day in sorted(code_bars) if day > entry["signal_date"]]
        next_open = _finite_float(code_bars[next_dates[0]][0]) if next_dates else None
        gap = (next_open / baseline - 1) * 100 if next_open is not None else None
        return {
            "classification": entry["classification"],
            "complete": entry["complete"],
            "mfe": (max(highs) / baseline - 1) * 100,
            "mae": (min(lows) / baseline - 1) * 100,
            "outcome_ret": outcome_ret,
            "gap": gap,
        }

    @staticmethod
    def _aggregate(computed: list[dict[str, Any]]) -> list[MfeMaeGroup]:
        grouped: dict[str, list[dict[str, Any]]] = {}
        for entry in computed:
            grouped.setdefault(entry["classification"], []).append(entry)

        groups: list[MfeMaeGroup] = []
        for classification in sorted(grouped):
            entries = grouped[classification]
            mfe_values = [entry["mfe"] for entry in entries]
            mae_values = [entry["mae"] for entry in entries]
            outcome_values = [
                entry["outcome_ret"]
                for entry in entries
                if entry["outcome_ret"] is not None
            ]
            gap_values = [entry["gap"] for entry in entries if entry["gap"] is not None]
            win_count = sum(1 for value in outcome_values if value > 0)
            outcome_samples = len(outcome_values)
            groups.append(
                MfeMaeGroup(
                    classification=classification,
                    signal_count=len(entries),
                    mfe_samples=len(mfe_values),
                    mfe_mean=statistics.fmean(mfe_values),
                    mfe_median=statistics.median(mfe_values),
                    mae_samples=len(mae_values),
                    mae_mean=statistics.fmean(mae_values),
                    mae_median=statistics.median(mae_values),
                    outcome_samples=outcome_samples,
                    win_count=win_count,
                    win_rate_pct=(
                        win_count / outcome_samples * 100 if outcome_samples else None
                    ),
                    gap_samples=len(gap_values),
                    gap_mean=(statistics.fmean(gap_values) if gap_values else None),
                    gap_median=(statistics.median(gap_values) if gap_values else None),
                    incomplete_window_count=sum(
                        1 for entry in entries if not entry["complete"]
                    ),
                )
            )
        return groups
