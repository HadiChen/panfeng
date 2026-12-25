"""竞价快照前向摄取的合成数据单测（不联网）。

预注册口径（event-intraday-family-plan.md §Task 2）：
- hithink ``market auction-snapshot`` 是 ``window=today-only``：首摄取日之前无任何
  历史，本模块只写当天 ``data_status=final`` 的竞价快照，任何可能伪造历史或
  错标日期的输入一律拒绝。
- 上游一次最多 100 只（实测 CLI 上限 ``at most 100 raw tokens``），全市场分批。
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from panfeng.data.auction import (
    AuctionNotFinalError,
    AuctionSnapshotError,
    ingest_auction_snapshot,
    parse_auction_payload,
)
from panfeng.data.hithink import DataSourceError, HithinkResponse

MIGRATION = Path("panfeng/storage/migrations/024_auction_snapshot.sql")

TZ_SH = timezone(timedelta(hours=8), name="Asia/Shanghai")
TRADE_DAY = date(2026, 12, 25)
TRADING_DAYS = frozenset({TRADE_DAY, date(2026, 12, 24)})


def _ms_at(hour: int, minute: int, day: date = TRADE_DAY) -> int:
    return int(
        datetime(day.year, day.month, day.day, hour, minute, tzinfo=TZ_SH).timestamp()
        * 1000
    )


def _item(thscode: str, **overrides: object) -> dict:
    base: dict = {
        "thscode": thscode,
        "ticker": thscode.split(".")[0],
        "name": "测试股",
        "auction_price": 10.5,
        "auction_pct": 0.35,
        "auction_volume": 175,
        "auction_amount": 2629550.0,
        "auction_unmatched": 45,
        "auction_turnover_pct": 0.0014,
        "auction_yesterday_ratio_pct": 0.3725,
        "auction_volume_ratio": 1.129,
        "pre_close_price": 10.46,
        "open_price": 10.5,
        "last_price": 10.62,
        "float_market_cap": 186508130259.36,
    }
    base.update(overrides)
    return base


def _payload(
    items: list[dict],
    *,
    data_status: str = "final",
    auction_phase: str = "closed",
    timestamp_ms: int | None = None,
    omit_timestamp: bool = False,
) -> dict:
    data: dict = {
        "item": items,
        "auction_phase": auction_phase,
        "data_status": data_status,
        "total": len(items),
    }
    if not omit_timestamp:
        data["timestamp"] = _ms_at(9, 26) if timestamp_ms is None else timestamp_ms
    return {"ok": True, "data": data}


@pytest.fixture()
def memory_store() -> Iterator[duckdb.DuckDBPyConnection]:
    conn = duckdb.connect(":memory:")
    conn.execute(MIGRATION.read_text(encoding="utf-8"))
    yield conn
    conn.close()


class FakeClient:
    """按调用次序回放 payload 或抛 DataSourceError。"""

    def __init__(
        self,
        payloads: Sequence[dict | Exception],
    ) -> None:
        self._payloads = list(payloads)
        self.calls: list[tuple[list[str], str]] = []

    def run(self, command: Sequence[str], request_key: str) -> HithinkResponse:
        self.calls.append((list(command), request_key))
        result = self._payloads.pop(0)
        if isinstance(result, Exception):
            raise result
        return HithinkResponse("market.auction-snapshot", result, "/tmp/raw.json")


# ---------------------------------------------------------------------------
# 迁移
# ---------------------------------------------------------------------------


def test_migration_creates_auction_snapshot_table(
    memory_store: duckdb.DuckDBPyConnection,
) -> None:
    tables = {
        r[0]
        for r in memory_store.execute(
            "SELECT table_name FROM information_schema.tables"
        ).fetchall()
    }
    assert "auction_snapshot" in tables


def test_auction_snapshot_pk_blocks_duplicate_row(
    memory_store: duckdb.DuckDBPyConnection,
) -> None:
    values = (
        "600809.SH",
        TRADE_DAY,
        None,
        10.5,
        0.35,
        175.0,
        2629550.0,
        45.0,
        0.0014,
        0.3725,
        1.129,
        10.46,
        10.5,
        10.62,
        186508130259.36,
        "closed",
        "final",
        _ms_at(9, 26),
        "hithink",
        datetime(2026, 12, 25, 1, 26, tzinfo=timezone.utc).replace(tzinfo=None),
    )
    memory_store.execute(
        "INSERT INTO auction_snapshot VALUES (" + ",".join(["?"] * len(values)) + ")",
        list(values),
    )
    with pytest.raises(Exception):
        memory_store.execute(
            "INSERT INTO auction_snapshot VALUES ("
            + ",".join(["?"] * len(values))
            + ")",
            list(values),
        )


# ---------------------------------------------------------------------------
# parse_auction_payload
# ---------------------------------------------------------------------------


def test_parse_maps_fields_and_derives_trade_date() -> None:
    frame = parse_auction_payload(
        _payload([_item("600809.SH")]),
        expected_trade_date=TRADE_DAY,
        trading_days=TRADING_DAYS,
        ingest_at=datetime(2026, 12, 25, 1, 26, tzinfo=timezone.utc),
    )
    assert len(frame) == 1
    row = frame.iloc[0]
    assert row["thscode"] == "600809.SH"
    assert row["trade_date"] == TRADE_DAY
    assert row["auction_price"] == pytest.approx(10.5)
    assert row["auction_amount"] == pytest.approx(2629550.0)
    assert row["data_status"] == "final"
    assert row["source"] == "hithink"
    assert row["ingested_at"] == datetime(2026, 12, 25, 1, 26)


def test_parse_rejects_non_final_status() -> None:
    for status in ("matching", "open", ""):
        with pytest.raises(AuctionNotFinalError):
            parse_auction_payload(
                _payload([_item("600809.SH")], data_status=status),
                expected_trade_date=TRADE_DAY,
                trading_days=TRADING_DAYS,
                ingest_at=datetime.now(timezone.utc),
            )
    payload = _payload([_item("600809.SH")])
    del payload["data"]["data_status"]
    with pytest.raises(AuctionNotFinalError):
        parse_auction_payload(
            payload,
            expected_trade_date=TRADE_DAY,
            trading_days=TRADING_DAYS,
            ingest_at=datetime.now(timezone.utc),
        )


def test_parse_rejects_misdated_snapshot() -> None:
    # today-only：派生日与请求日不一致 = 上游回退/错位，拒绝写入。
    with pytest.raises(AuctionSnapshotError):
        parse_auction_payload(
            _payload(
                [_item("600809.SH")], timestamp_ms=_ms_at(9, 26, date(2026, 12, 24))
            ),
            expected_trade_date=TRADE_DAY,
            trading_days=TRADING_DAYS,
            ingest_at=datetime.now(timezone.utc),
        )
    # 无 timestamp 不知道数据属于哪天，fail-closed 不猜。
    with pytest.raises(AuctionSnapshotError):
        parse_auction_payload(
            _payload([_item("600809.SH")], omit_timestamp=True),
            expected_trade_date=TRADE_DAY,
            trading_days=TRADING_DAYS,
            ingest_at=datetime.now(timezone.utc),
        )


def test_parse_rejects_non_trading_day_snapshot() -> None:
    saturday = date(2026, 12, 26)
    assert saturday not in TRADING_DAYS
    with pytest.raises(AuctionSnapshotError):
        parse_auction_payload(
            _payload([_item("600809.SH")], timestamp_ms=_ms_at(9, 26, saturday)),
            expected_trade_date=saturday,
            trading_days=TRADING_DAYS,
            ingest_at=datetime.now(timezone.utc),
        )


def test_parse_drops_items_without_thscode() -> None:
    frame = parse_auction_payload(
        _payload([_item("600809.SH"), {"name": "萃华退", "thscode": None}]),
        expected_trade_date=TRADE_DAY,
        trading_days=TRADING_DAYS,
        ingest_at=datetime.now(timezone.utc),
    )
    assert list(frame["thscode"]) == ["600809.SH"]


def test_parse_rejects_all_invalid_items() -> None:
    with pytest.raises(AuctionSnapshotError):
        parse_auction_payload(
            _payload([{"name": "无代码", "thscode": None}]),
            expected_trade_date=TRADE_DAY,
            trading_days=TRADING_DAYS,
            ingest_at=datetime.now(timezone.utc),
        )
    with pytest.raises(AuctionSnapshotError):
        parse_auction_payload(
            _payload([]),
            expected_trade_date=TRADE_DAY,
            trading_days=TRADING_DAYS,
            ingest_at=datetime.now(timezone.utc),
        )


def test_parse_tolerates_missing_optional_fields() -> None:
    item = _item("600809.SH")
    for key in (
        "auction_unmatched",
        "auction_volume_ratio",
        "float_market_cap",
        "last_price",
    ):
        del item[key]
    frame = parse_auction_payload(
        _payload([item]),
        expected_trade_date=TRADE_DAY,
        trading_days=TRADING_DAYS,
        ingest_at=datetime.now(timezone.utc),
    )
    row = frame.iloc[0]
    assert pd.isna(row["auction_unmatched"])
    assert pd.isna(row["float_market_cap"])
    assert row["auction_price"] == pytest.approx(10.5)


# ---------------------------------------------------------------------------
# ingest_auction_snapshot（DuckDBStore 走 write_dataframe 通道）
# ---------------------------------------------------------------------------


def _store(tmp_path: Path):
    from panfeng.storage.duckdb_store import DuckDBStore

    store = DuckDBStore(tmp_path / "test.duckdb")
    store.initialize()
    return store


def test_ingest_splits_batches_and_writes_rows(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        codes = [f"{600000 + i}.SH" for i in range(250)]
        client = FakeClient(
            [
                _payload([_item(c) for c in codes[:100]]),
                _payload([_item(c) for c in codes[100:200]]),
                _payload([_item(c) for c in codes[200:]]),
            ]
        )
        rows, _responses = ingest_auction_snapshot(
            store,
            client,
            thscodes=codes,
            trade_date=TRADE_DAY,
            trading_days=TRADING_DAYS,
            ingest_at=datetime(2026, 12, 25, 1, 26, tzinfo=timezone.utc),
        )
        assert rows == 250
        # 每批 ≤100 只，命令与 request_key 正确
        assert len(client.calls) == 3
        command, key = client.calls[0]
        assert command[:2] == ["market", "auction-snapshot"]
        assert len(command[3].split(",")) == 100
        assert key.startswith("auction-snapshot:2026-12-25:")
        stored = store.connection.execute(
            "SELECT COUNT(*) FROM auction_snapshot"
        ).fetchone()
        assert stored == (250,)
    finally:
        store.close()


def test_ingest_is_fail_closed_on_batch_error(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        codes = [f"{600000 + i}.SH" for i in range(120)]
        client = FakeClient(
            [
                _payload([_item(c) for c in codes[:100]]),
                DataSourceError("hithink market.auction-snapshot failed: boom"),
            ]
        )
        with pytest.raises(DataSourceError):
            ingest_auction_snapshot(
                store,
                client,
                thscodes=codes,
                trade_date=TRADE_DAY,
                trading_days=TRADING_DAYS,
                ingest_at=datetime.now(timezone.utc),
            )
        # 半批成功也绝不落库
        assert store.connection.execute(
            "SELECT COUNT(*) FROM auction_snapshot"
        ).fetchone() == (0,)
    finally:
        store.close()


def test_ingest_is_idempotent_per_day(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        codes = ["600809.SH", "601166.SH"]
        payload = _payload([_item(c) for c in codes])

        def _run() -> FakeClient:
            return FakeClient([payload, payload])

        ingest_at = datetime(2026, 12, 25, 1, 26, tzinfo=timezone.utc)
        first, _r1 = ingest_auction_snapshot(
            store,
            _run(),
            thscodes=codes,
            trade_date=TRADE_DAY,
            trading_days=TRADING_DAYS,
            ingest_at=ingest_at,
        )
        second, _r2 = ingest_auction_snapshot(
            store,
            _run(),
            thscodes=codes,
            trade_date=TRADE_DAY,
            trading_days=TRADING_DAYS,
            ingest_at=ingest_at,
        )
        assert (first, second) == (2, 2)
        assert store.connection.execute(
            "SELECT COUNT(*) FROM auction_snapshot"
        ).fetchone() == (2,)
    finally:
        store.close()


def test_ingest_rejects_bad_chunk_size(tmp_path: Path) -> None:
    store = _store(tmp_path)
    try:
        with pytest.raises(ValueError):
            ingest_auction_snapshot(
                store,
                FakeClient([]),
                thscodes=["600809.SH"],
                trade_date=TRADE_DAY,
                trading_days=TRADING_DAYS,
                chunk_size=0,
            )
    finally:
        store.close()


# ---------------------------------------------------------------------------
# 工具层（tools/fetch_auction.py）
# ---------------------------------------------------------------------------


def test_universe_from_store_merges_daily_bars_and_extras(tmp_path: Path) -> None:
    from tools.fetch_auction import universe_from_store

    store = _store(tmp_path)
    try:
        store.connection.execute(
            "INSERT INTO daily_bars (thscode, trade_date, adjust, timestamp, source, ingested_at) "
            "VALUES ('600809.SH', DATE '2026-12-25', 'none', 1798000000000, 'hithink', NOW())"
        )
        store.connection.execute(
            "INSERT INTO daily_bars (thscode, trade_date, adjust, timestamp, source, ingested_at) "
            "VALUES ('601166.SH', DATE '2026-12-25', 'none', 1798000000000, 'hithink', NOW())"
        )
        universe = universe_from_store(store, ["301536.SZ", "600809.SH"])
        assert universe == ["600809.SH", "601166.SH", "301536.SZ"]
    finally:
        store.close()


def test_tool_guard_rejects_non_trading_day(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """周六运行必须拒绝且不产生任何写库动作。"""

    from tools.fetch_auction import main

    saturday = date(2026, 12, 26)
    assert saturday not in TRADING_DAYS
    monkeypatch.setattr(
        "sys.argv",
        ["fetch_auction", "--date", saturday.isoformat(), "--root", str(tmp_path)],
    )
    monkeypatch.setattr("tools.fetch_auction.trading_days", lambda: TRADING_DAYS)
    assert main() == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["rows"] == 0
    assert any("not a trading day" in message for message in payload["errors"])
