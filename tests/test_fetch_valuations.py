"""估值快照前向摄取的合成数据单测（不联网）。

口径（数据债「基本面/估值」收口 2026-12-26）：估值历史不可回补——上游只能给
当前截面，所以本链路只在交易日抓当日截面、前向攒时间序列。fail-closed：
任一批失败整体不落库（缺一块的截面会静默偏置因子研究）；同 as_of 重跑幂等。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from panfeng.data.hithink import DataSourceError, HithinkResponse
from panfeng.factors.fundamentals import ingest_valuation_snapshots

AS_OF = date(2026, 12, 25)


def _item(thscode: str, pe: float = 20.0) -> dict:
    return {
        "thscode": thscode,
        "ticker": thscode.split(".")[0],
        "name": "测试股",
        "pe_ttm": pe,
        "pe_mrq": pe - 1,
        "pb_mrq": 4.6,
        "ps_ttm": 5.4,
        "pcf_ttm": 23.4,
    }


def _payload(codes: list[str]) -> dict:
    return {
        "ok": True,
        "data": {"item": [_item(c) for c in codes], "total": len(codes)},
    }


class FakeClient:
    def __init__(self, payloads: Sequence[dict | Exception]) -> None:
        self._payloads = list(payloads)
        self.calls: list[tuple[list[str], str]] = []

    def run(self, command: Sequence[str], request_key: str) -> HithinkResponse:
        self.calls.append((list(command), request_key))
        result = self._payloads.pop(0)
        if isinstance(result, Exception):
            raise result
        return HithinkResponse("valuation.snapshot", result, "/tmp/raw.json")


def _store(tmp_path: Path):
    from panfeng.storage.duckdb_store import DuckDBStore

    store = DuckDBStore(tmp_path / "test.duckdb")
    store.initialize()
    return store


def test_ingest_splits_batches_writes_and_is_idempotent(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        codes = [f"{600000 + i}.SH" for i in range(250)]
        client = FakeClient(
            [
                _payload(codes[:100]),
                _payload(codes[100:200]),
                _payload(codes[200:]),
            ]
        )
        rows, responses = ingest_valuation_snapshots(
            store,
            client,
            thscodes=codes,
            as_of=AS_OF,
            ingest_at=datetime(2026, 12, 25, 8, 50, tzinfo=timezone.utc),
        )
        assert rows == 250
        assert len(responses) == 3
        assert len(client.calls) == 3
        command, key = client.calls[0]
        assert command[:2] == ["valuation", "snapshot"]
        assert len(command[3].split(",")) == 100
        assert key.startswith("valuation-snapshot:2026-12-25:")
        # 同 as_of 重跑：按键替换，不重复
        rows2, _ = ingest_valuation_snapshots(
            store,
            FakeClient(
                [_payload(codes[:100]), _payload(codes[100:200]), _payload(codes[200:])]
            ),
            thscodes=codes,
            as_of=AS_OF,
            ingest_at=datetime(2026, 12, 25, 9, 0, tzinfo=timezone.utc),
        )
        assert rows2 == 250
        assert store.connection.execute(
            "SELECT COUNT(*) FROM valuation_snapshots"
        ).fetchone() == (250,)
        # 不同 as_of 各自成行，互不覆盖
        ingest_valuation_snapshots(
            store,
            FakeClient([_payload(codes[:2])]),
            thscodes=codes[:2],
            as_of=date(2026, 12, 24),
            ingest_at=datetime(2026, 12, 24, 9, 0, tzinfo=timezone.utc),
        )
        assert store.connection.execute(
            "SELECT COUNT(*) FROM valuation_snapshots"
        ).fetchone() == (252,)
    finally:
        store.close()


def test_ingest_is_fail_closed_on_batch_error(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        codes = [f"{600000 + i}.SH" for i in range(120)]
        client = FakeClient(
            [
                _payload(codes[:100]),
                DataSourceError("hithink valuation.snapshot failed: boom"),
            ]
        )
        with pytest.raises(DataSourceError):
            ingest_valuation_snapshots(
                store,
                client,
                thscodes=codes,
                as_of=AS_OF,
                ingest_at=datetime.now(timezone.utc),
            )
        # 半批成功也绝不落库
        assert store.connection.execute(
            "SELECT COUNT(*) FROM valuation_snapshots"
        ).fetchone() == (0,)
    finally:
        store.close()


def test_ingest_rejects_empty_batch_result(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        with pytest.raises(ValueError):
            ingest_valuation_snapshots(
                store,
                FakeClient([{"ok": True, "data": {"item": []}}]),
                thscodes=["600809.SH"],
                as_of=AS_OF,
            )
    finally:
        store.close()


def test_ingest_rejects_bad_args(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        with pytest.raises(ValueError):
            ingest_valuation_snapshots(store, FakeClient([]), thscodes=[], as_of=AS_OF)
        with pytest.raises(ValueError):
            ingest_valuation_snapshots(
                store,
                FakeClient([]),
                thscodes=["600809.SH"],
                as_of=AS_OF,
                chunk_size=0,
            )
    finally:
        store.close()


# ---------------------------------------------------------------------------
# 工具层（tools/fetch_valuations.py）
# ---------------------------------------------------------------------------


def test_universe_from_store_uses_live_daily_bars(tmp_path: Path) -> None:
    from tools.fetch_valuations import universe_from_store

    store = _store(tmp_path)
    try:
        store.connection.execute(
            "INSERT INTO daily_bars (thscode, trade_date, adjust, timestamp, source, ingested_at) "
            "VALUES ('600809.SH', DATE '2026-12-25', 'none', 1798000000000, 'hithink', NOW())"
        )
        assert universe_from_store(store, ["301536.SZ"]) == ["600809.SH", "301536.SZ"]
    finally:
        store.close()


def test_tool_guard_rejects_non_trading_day(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """周六运行必须拒绝且不产生任何抓取/写库动作。"""

    from tools.fetch_valuations import main

    saturday = date(2026, 12, 26)
    monkeypatch.setattr(
        "sys.argv",
        ["fetch_valuations", "--date", saturday.isoformat(), "--root", str(tmp_path)],
    )
    monkeypatch.setattr(
        "tools.fetch_valuations.trading_days", lambda: frozenset({date(2026, 12, 25)})
    )
    assert main() == 1
    payload = __import__("json").loads(capsys.readouterr().out)
    assert payload["rows_written"] == 0
    assert any("not a trading day" in message for message in payload["errors"])


def test_tool_guard_rejects_unavailable_calendar(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from tools.fetch_valuations import main
    from panfeng.data.trading_calendar import TradingCalendarUnavailable

    def _boom():
        raise TradingCalendarUnavailable("no daily_bars yet")

    monkeypatch.setattr(
        "sys.argv",
        ["fetch_valuations", "--date", "2026-12-25", "--root", str(tmp_path)],
    )
    monkeypatch.setattr("tools.fetch_valuations.trading_days", _boom)
    assert main() == 1
    payload = __import__("json").loads(capsys.readouterr().out)
    assert payload["rows_written"] == 0
    assert any("calendar unavailable" in message for message in payload["errors"])
