"""Factor family P2-1 Task 1: full-universe daily-bar ingestion.

Pure orchestration around injected dependencies so tests never touch the
network or a real database:

* ``client`` — anything with the ``HithinkClient.run(command, request_key)``
  contract (market.history per symbol, raw-cache backed, rate-limited).
* ``store`` — anything with ``write_dataframe(table, frame, keys)``.

Fail-closed semantics: a symbol whose history fetch or normalization fails is
recorded in the progress report and skipped; the ingest never fabricates
replacement data.  Idempotency comes from the store's delete-then-insert on
``(thscode, trade_date, source, adjust)``: re-running the same window replaces
the same rows.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any

from panfeng.data.normalize import normalize_history

TZ_SHANGHAI = timezone.utc  # date_ms computed by caller; see tools wrapper


@dataclass(frozen=True)
class BarIngestReport:
    started_at: datetime
    finished_at: datetime
    trade_start: date
    trade_end: date
    total_symbols: int
    ok_symbols: int
    empty_symbols: tuple[str, ...]
    failed: tuple[tuple[str, str], ...]  # (thscode, error)
    rows_written: int
    elapsed_seconds: float
    failures: tuple[dict[str, str], ...] = field(default=())

    @property
    def coverage_ratio(self) -> float:
        if self.total_symbols == 0:
            return 0.0
        return self.ok_symbols / self.total_symbols

    def to_dict(self) -> dict[str, Any]:
        return {
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat(),
            "trade_start": self.trade_start.isoformat(),
            "trade_end": self.trade_end.isoformat(),
            "total_symbols": self.total_symbols,
            "ok_symbols": self.ok_symbols,
            "empty_symbols": list(self.empty_symbols),
            "failed": [list(item) for item in self.failed],
            "rows_written": self.rows_written,
            "elapsed_seconds": round(self.elapsed_seconds, 3),
            "coverage_ratio": round(self.coverage_ratio, 6),
        }


def ingest_universe_daily_bars(
    client: Any,
    store: Any,
    thscodes: Sequence[str],
    *,
    trade_start: date,
    trade_end: date,
    date_ms: Any,
    adjust: str = "forward",
    source: str = "hithink",
    progress_every: int = 200,
    progress: Any = None,
) -> BarIngestReport:
    """Fetch and persist daily bars for each thscode in ``thscodes``.

    ``date_ms(day)`` must return the millisecond epoch used by the CLI
    (Asia/Shanghai midnight) — injected so this module stays timezone-agnostic
    and unit-testable.
    """

    started = datetime.now(timezone.utc)
    start_ms = str(date_ms(trade_start))
    end_ms = str(date_ms(trade_end))
    ok = 0
    empty: list[str] = []
    failed: list[tuple[str, str]] = []
    rows_written = 0
    total = len(thscodes)
    for index, thscode in enumerate(thscodes, start=1):
        try:
            response = client.run(
                [
                    "market",
                    "history",
                    "--thscode",
                    thscode,
                    "--start-ms",
                    start_ms,
                    "--end-ms",
                    end_ms,
                    "--adjust",
                    adjust,
                ],
                f"history:{thscode}:{trade_start.isoformat()}:{trade_end.isoformat()}",
            )
            frame = normalize_history(response.payload, thscode, default_adjust=adjust)
        except Exception as exc:  # recorded, never synthesized
            failed.append((thscode, f"{type(exc).__name__}: {exc}"))
        else:
            if frame.empty:
                empty.append(thscode)
            else:
                rows_written += store.write_dataframe(
                    "daily_bars",
                    frame,
                    ["thscode", "trade_date", "source", "adjust"],
                )
                ok += 1
        if progress is not None and progress_every > 0 and index % progress_every == 0:
            progress(index, total)
    finished = datetime.now(timezone.utc)
    return BarIngestReport(
        started_at=started,
        finished_at=finished,
        trade_start=trade_start,
        trade_end=trade_end,
        total_symbols=total,
        ok_symbols=ok,
        empty_symbols=tuple(empty),
        failed=tuple(failed),
        rows_written=rows_written,
        elapsed_seconds=(finished - started).total_seconds(),
    )
