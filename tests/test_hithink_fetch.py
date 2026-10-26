from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from panfeng.symbols import normalize_thscode
import tools.fetch_hithink as fetch_hithink
from tools.fetch_hithink import (
    _effective_history_adjust,
    _history_default_adjust,
    _protected_history_start,
    _record_hithink_failure,
    _snapshot_fills_missing_history_date,
    date_ms,
    symbols_for,
)

UTC = timezone.utc

# 抓取入口现在先问交易日历：休市日跑抓取会把上一交易日的行复制成占位行
# （2026-09-12 周六、2026-09-25 中秋都实际污染过库）。测试注入固定日历，既避免联网，
# 也保证夹具里的日期是真实交易日 —— 拿周日当历史行会被闸门拦下，那是夹具错了不是闸门错了。
TEST_CALENDAR = frozenset({date(2026, 8, 28), date(2026, 8, 31)})


def _inject_calendar(monkeypatch):
    monkeypatch.setattr(fetch_hithink, "trading_days", lambda **_kwargs: TEST_CALENDAR)


def test_hithink_history_end_boundary_is_target_trading_day_midnight():
    # The hithink history endpoint includes its end-ms boundary.
    assert date_ms(date(2026, 8, 24)) == 1787500800000


@pytest.mark.parametrize("symbol", ["000001.SH", "885756.TI", "159516.SZ"])
def test_hithink_history_without_adjust_is_explicitly_unadjusted_for_supported_asset_types(
    symbol,
):
    assert _history_default_adjust(normalize_thscode(symbol)) == "none"


def test_hithink_stock_history_does_not_guess_a_missing_adjustment():
    assert _history_default_adjust(normalize_thscode("002185.SZ")) is None


def test_scoped_freeze_protects_only_benchmark_history_before_boundary(tmp_path):
    manifest = (
        tmp_path
        / "docs"
        / "v2"
        / "implementation-plan"
        / "evidence"
        / "ma5-scoped-freeze-2026-09-08"
        / "freeze-manifest.json"
    )
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        json.dumps(
            {
                "purpose": "task7_scoped_promotion_freeze",
                "freeze_date": "2026-09-08",
                "benchmark_slice": {"symbols": ["000001.SH"]},
            }
        ),
        encoding="utf-8",
    )

    assert _protected_history_start(
        tmp_path,
        normalize_thscode("000001.SH"),
        date(2025, 1, 2),
        date(2026, 9, 10),
    ) == date(2026, 9, 9)
    assert _protected_history_start(
        tmp_path,
        normalize_thscode("002185.SZ"),
        date(2025, 1, 2),
        date(2026, 9, 10),
    ) == date(2025, 1, 2)


def test_hithink_effective_history_adjust_matches_unadjusted_index_storage():
    symbol = normalize_thscode("000001.SH")

    assert _effective_history_adjust(symbol, {"data": {"adjust": None}}) == "none"


def test_hithink_effective_history_adjust_preserves_stock_provider_value():
    symbol = normalize_thscode("002185.SZ")

    assert (
        _effective_history_adjust(symbol, {"data": {"adjust": "forward"}}) == "forward"
    )


def test_hithink_snapshot_does_not_duplicate_an_existing_history_date():
    history = pd.DataFrame({"trade_date": [date(2026, 8, 28)]})

    assert _snapshot_fills_missing_history_date(history, date(2026, 8, 28)) is False


def test_hithink_snapshot_can_fill_a_date_missing_from_history():
    history = pd.DataFrame({"trade_date": [date(2026, 8, 27)]})

    assert _snapshot_fills_missing_history_date(history, date(2026, 8, 28)) is True


def test_extra_etf_cannot_reclassify_a_watchlist_stock(tmp_path):
    watchlist = tmp_path / "watchlist.yaml"
    watchlist.write_text("metals:\n  - 002185.SZ\n", encoding="utf-8")
    with pytest.raises(ValueError, match="conflicting asset types"):
        symbols_for(tmp_path, watchlist, ["002185.SZ"])


def test_post_fetch_hithink_failure_is_added_to_audit_log():
    class Store:
        def __init__(self):
            self.calls = []

        def record_raw_ingestion(self, *args):
            self.calls.append(args)

    class Response:
        raw_path = "/tmp/raw-success.json"

    store = Store()
    _record_hithink_failure(
        store, Response(), "market.history", ValueError("malformed payload")
    )
    assert store.calls == [
        (
            "/tmp/raw-success.json",
            "hithink",
            "market.history",
            False,
            "malformed payload",
        )
    ]


def test_known_unsupported_hithink_etf_failure_is_non_fatal():
    from tools.fetch_hithink import _is_expected_etf_failure

    assert (
        _is_expected_etf_failure(
            normalize_thscode("159652.SZ"),
            RuntimeError("FUYAO_3004: This fund does not support market data"),
        )
        is True
    )


def test_hithink_stock_failure_is_not_treated_as_known_etf_failure():
    from tools.fetch_hithink import _is_expected_etf_failure

    assert (
        _is_expected_etf_failure(
            normalize_thscode("002185.SZ"),
            RuntimeError("FUYAO_3004: This fund does not support market data"),
        )
        is False
    )


@pytest.mark.parametrize(
    ("message", "expected_returncode", "expected_error_count"),
    [
        ("FUYAO_3004: This fund does not support market data", 0, 0),
        ("unexpected upstream failure", 1, 2),
    ],
)
def test_fetch_hithink_main_only_suppresses_known_etf_unsupported_failures(
    tmp_path,
    monkeypatch,
    capsys,
    message,
    expected_returncode,
    expected_error_count,
):
    class Storage:
        database = tmp_path / "panfeng.duckdb"
        raw_directory = tmp_path / "raw"

        @staticmethod
        def ensure():
            return None

    config = SimpleNamespace(
        root=tmp_path,
        storage=Storage(),
        hithink_executable="hithink-finance",
        hithink_timeout_seconds=1,
        hithink_min_interval_seconds=0,
        hithink_max_retries=0,
        hithink_backoff_seconds=0,
        hithink_index_history_cache_ttl_seconds=60,
    )

    class Client:
        def run(self, _command, _request_key):
            raise fetch_hithink.DataSourceError(message)

    class Store:
        def __init__(self):
            self.source_status = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def upsert_symbols(self, *_args, **_kwargs):
            return None

        def record_raw_ingestion(self, *_args, **_kwargs):
            return None

        def write_source_status(self, thscode, data_kind, observation):
            self.source_status.append((thscode, data_kind, observation.status))

    store = Store()
    monkeypatch.setattr(fetch_hithink, "load_config", lambda _root: config)
    _inject_calendar(monkeypatch)
    monkeypatch.setattr(
        fetch_hithink,
        "load_watchlist",
        lambda *_args, **_kwargs: {"etfs": ["159652.SZ"]},
    )
    monkeypatch.setattr(
        fetch_hithink, "HithinkClient", lambda *_args, **_kwargs: Client()
    )
    monkeypatch.setattr(fetch_hithink, "DuckDBStore", lambda _path: store)
    monkeypatch.setattr(
        "sys.argv",
        [
            "fetch_hithink.py",
            "--date",
            "2026-08-31",
            "--root",
            str(tmp_path),
            "--no-limit-up-pool",
            "--no-limit-down-pool",
        ],
    )

    returncode = fetch_hithink.main()
    payload = json.loads(capsys.readouterr().out)

    assert returncode == expected_returncode
    assert len(payload["errors"]) == expected_error_count
    assert store.source_status == [
        ("159652.SZ", "daily_history", "unavailable"),
        ("159652.SZ", "daily_snapshot", "unavailable"),
    ]


def test_fetch_hithink_main_persists_history_and_snapshot_fact_provenance(
    tmp_path, monkeypatch, capsys
):
    class Storage:
        database = tmp_path / "panfeng.duckdb"
        raw_directory = tmp_path / "raw"

        @staticmethod
        def ensure():
            return None

    config = SimpleNamespace(
        root=tmp_path,
        storage=Storage(),
        hithink_executable="hithink-finance",
        hithink_timeout_seconds=1,
        hithink_min_interval_seconds=0,
        hithink_max_retries=0,
        hithink_backoff_seconds=0,
        hithink_index_history_cache_ttl_seconds=60,
    )

    history_raw = tmp_path / "raw" / "hithink" / "market.history" / "history.json"
    history_raw.parent.mkdir(parents=True, exist_ok=True)
    history_raw.write_text(
        json.dumps(
            {
                "source": "hithink",
                "command": "market.history",
                "request_key": "history:002185.SZ:2026-08-28:2026-08-31",
                "requested_at": "2026-08-31T06:50:00+00:00",
                "ok": True,
                "payload": {},
            }
        ),
        encoding="utf-8",
    )
    snapshot_raw = tmp_path / "raw" / "hithink" / "market.snapshot" / "snapshot.json"
    snapshot_raw.parent.mkdir(parents=True, exist_ok=True)
    snapshot_raw.write_text(
        json.dumps(
            {
                "source": "hithink",
                "command": "market.snapshot",
                "request_key": "snapshot:002185.SZ:2026-08-31",
                "requested_at": "2026-08-31T06:55:00+00:00",
                "ok": True,
                "payload": {},
            }
        ),
        encoding="utf-8",
    )

    history_payload = {
        "data": {
            "adjust": "qfq",
            "item": [
                {
                    "date_ms": date_ms(date(2026, 8, 28)),
                    "open_price": 10.0,
                    "high_price": 11.0,
                    "low_price": 9.5,
                    "close_price": 10.5,
                    "volume": 100,
                    "turnover": 1000.0,
                }
            ],
        }
    }
    snapshot_payload = {
        "data": {
            "timestamp": int(
                datetime(2026, 8, 31, tzinfo=timezone(timedelta(hours=8))).timestamp()
                * 1000
            ),
            "item": [
                {
                    "open_price": 10.2,
                    "high_price": 10.9,
                    "low_price": 10.0,
                    "last_price": 10.7,
                    "volume": 120,
                    "turnover": 1200.0,
                }
            ],
        }
    }

    class Client:
        def run(self, command, _request_key):
            if command[1] == "history":
                return SimpleNamespace(
                    command="market.history",
                    payload=history_payload,
                    raw_path=str(history_raw),
                )
            if command[1] == "snapshot":
                return SimpleNamespace(
                    command="market.snapshot",
                    payload=snapshot_payload,
                    raw_path=str(snapshot_raw),
                )
            raise AssertionError(command)

    class Store:
        def __init__(self):
            self.fact_batches = []
            self.source_status = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def upsert_symbols(self, *_args, **_kwargs):
            return None

        def write_dataframe(self, *_args, **_kwargs):
            return 1

        def record_raw_ingestion(self, *_args, **_kwargs):
            return None

        def write_source_status(self, thscode, data_kind, observation):
            self.source_status.append((thscode, data_kind, observation.status))

        def write_fact_provenance(self, manifest, facts):
            self.fact_batches.append((manifest, tuple(facts)))

    store = Store()
    monkeypatch.setattr(fetch_hithink, "load_config", lambda _root: config)
    _inject_calendar(monkeypatch)
    monkeypatch.setattr(
        fetch_hithink,
        "load_watchlist",
        lambda *_args, **_kwargs: {"metals": ["002185.SZ"]},
    )
    monkeypatch.setattr(
        fetch_hithink, "HithinkClient", lambda *_args, **_kwargs: Client()
    )
    monkeypatch.setattr(fetch_hithink, "DuckDBStore", lambda _path: store)
    monkeypatch.setattr(
        "sys.argv",
        [
            "fetch_hithink.py",
            "--date",
            "2026-08-31",
            "--start-date",
            "2026-08-28",
            "--root",
            str(tmp_path),
            "--no-limit-up-pool",
            "--no-limit-down-pool",
        ],
    )

    assert fetch_hithink.main() == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["errors"] == []
    assert [status[:2] for status in store.source_status] == [
        ("002185.SZ", "daily_history"),
        ("002185.SZ", "daily_snapshot"),
    ]
    assert [facts[0].data_kind for _, facts in store.fact_batches] == [
        "daily_history",
        "daily_snapshot",
    ]
    assert len({manifest.run_id for manifest, _facts in store.fact_batches}) == 1

    manifest = store.fact_batches[0][0]
    assert manifest.payload["source"] == "hithink"
    assert manifest.payload["trade_date"] == "2026-08-31"
    assert manifest.payload["start_date"] == "2026-08-28"
    assert manifest.payload["symbols"][0]["thscode"] == "002185.SZ"
    assert manifest.payload["symbols"][0]["asset_type"] == "stock"

    history_fact = store.fact_batches[0][1][0]
    snapshot_fact = store.fact_batches[1][1][0]
    assert history_fact.fact_key == "002185.SZ:hithink:daily_history:2026-08-28:qfq"
    assert history_fact.requested_at == datetime(2026, 8, 31, 6, 50, tzinfo=UTC)
    assert history_fact.data_date == "2026-08-28"
    assert history_fact.raw_path == str(history_raw)
    assert (
        history_fact.raw_content_hash
        == "sha256:" + hashlib.sha256(history_raw.read_bytes()).hexdigest()
    )
    assert history_fact.open == 10.0
    assert history_fact.close == 10.5
    assert history_fact.volume == 100
    assert history_fact.turnover == 1000.0
    assert history_fact.requested_adjust == "qfq"
    assert history_fact.effective_adjust == "qfq"

    assert snapshot_fact.fact_key == "002185.SZ:hithink:daily_snapshot:2026-08-31:none"
    assert snapshot_fact.requested_at == datetime(2026, 8, 31, 6, 55, tzinfo=UTC)
    assert snapshot_fact.data_date == "2026-08-31"
    assert snapshot_fact.raw_path == str(snapshot_raw)
    assert (
        snapshot_fact.raw_content_hash
        == "sha256:" + hashlib.sha256(snapshot_raw.read_bytes()).hexdigest()
    )
    assert snapshot_fact.open == 10.2
    assert snapshot_fact.close == 10.7
    assert snapshot_fact.volume == 120
    assert snapshot_fact.turnover == 1200.0
    assert snapshot_fact.requested_adjust == "none"
    assert snapshot_fact.effective_adjust == "none"


def test_fetch_hithink_postprocess_failure_does_not_write_unavailable_source_status(
    tmp_path, monkeypatch
):
    class Storage:
        database = tmp_path / "panfeng.duckdb"
        raw_directory = tmp_path / "raw"

        @staticmethod
        def ensure():
            return None

    config = SimpleNamespace(
        root=tmp_path,
        storage=Storage(),
        hithink_executable="hithink-finance",
        hithink_timeout_seconds=1,
        hithink_min_interval_seconds=0,
        hithink_max_retries=0,
        hithink_backoff_seconds=0,
        hithink_index_history_cache_ttl_seconds=60,
    )
    history_raw = tmp_path / "raw" / "hithink" / "market.history" / "history.json"
    history_raw.parent.mkdir(parents=True, exist_ok=True)
    history_raw.write_text(
        json.dumps(
            {
                "source": "hithink",
                "command": "market.history",
                "request_key": "history:002185.SZ:2026-08-30:2026-08-31",
                "requested_at": "2026-08-31T06:50:00+00:00",
                "ok": True,
                "payload": {},
            }
        ),
        encoding="utf-8",
    )

    class Client:
        def run(self, command, _request_key):
            if command[1] != "history":
                raise AssertionError(command)
            return SimpleNamespace(
                command="market.history",
                payload={"data": {"adjust": "qfq", "item": [{}]}},
                raw_path=str(history_raw),
            )

    class Store:
        def __init__(self):
            self.source_status = []
            self.raw_ingestions = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def upsert_symbols(self, *_args, **_kwargs):
            return None

        def record_raw_ingestion(self, *args):
            self.raw_ingestions.append(args)

        def write_source_status(self, thscode, data_kind, observation):
            self.source_status.append((thscode, data_kind, observation.status))

    store = Store()
    monkeypatch.setattr(fetch_hithink, "load_config", lambda _root: config)
    _inject_calendar(monkeypatch)
    monkeypatch.setattr(
        fetch_hithink,
        "load_watchlist",
        lambda *_args, **_kwargs: {"metals": ["002185.SZ"]},
    )
    monkeypatch.setattr(
        fetch_hithink, "HithinkClient", lambda *_args, **_kwargs: Client()
    )
    monkeypatch.setattr(fetch_hithink, "DuckDBStore", lambda _path: store)
    monkeypatch.setattr(
        fetch_hithink,
        "normalize_history",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("normalize failed")),
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "fetch_hithink.py",
            "--date",
            "2026-08-31",
            "--start-date",
            "2026-08-30",
            "--root",
            str(tmp_path),
            "--no-snapshots",
            "--no-limit-up-pool",
            "--no-limit-down-pool",
        ],
    )

    with pytest.raises(ValueError, match="normalize failed"):
        fetch_hithink.main()

    assert store.source_status == []
    assert store.raw_ingestions == [
        (str(history_raw), "hithink", "market.history", False, "normalize failed")
    ]


def test_pool_items_with_thscode_drops_delisted_null_code_rows():
    # 上游涨/跌停池对退市股（如萃华退 002731）返回 thscode=null；
    # limit_up_pool/limit_down_pool 表对 thscode 有 NOT NULL 约束，
    # 放行会让整次抓取炸在写库上。无代码的行无法关联任何标的，应直接跳过。
    items: list[dict[str, object]] = [
        {"thscode": "600202.SH", "name": "哈空调", "last_price": 4.97},
        {"thscode": None, "ticker": "002731", "name": "萃华退", "last_price": 0.28},
        {"thscode": "002343.SZ", "name": "慈文传媒", "last_price": 9.8},
        {"name": "无代码占位行"},
    ]

    kept = fetch_hithink._pool_items_with_thscode(items)

    assert [item["thscode"] for item in kept] == ["600202.SH", "002343.SZ"]
