from datetime import datetime, timezone
import hashlib
import json
import sys
from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest

from panfeng.data.raw_cache import RawCache
import tools.fetch_akshare as fetch_akshare
from tools.fetch_akshare import (
    _cache_akshare_failure,
    _successful_source_observation,
    fetch_frame,
)


def test_etf_sina_fallback_marks_unadjusted_data(monkeypatch):
    def unavailable(**_kwargs):
        raise RuntimeError("eastmoney unavailable")

    fallback = pd.DataFrame(
        [
            {
                "date": "2026-08-24",
                "open": 1,
                "high": 2,
                "low": 0.5,
                "close": 1.5,
                "volume": 100,
                "amount": 150,
            }
        ]
    )
    fake_akshare = SimpleNamespace(
        fund_etf_hist_em=unavailable,
        fund_etf_hist_sina=lambda **_kwargs: fallback.copy(),
    )
    monkeypatch.setitem(sys.modules, "akshare", fake_akshare)

    result = fetch_frame("159652.SZ", "2026-08-20", "2026-08-24", "qfq")

    assert result.attrs["provider"] == "fund_etf_hist_sina"
    assert result.attrs["effective_adjust"] == "none"
    assert result.attrs["fallback_reason"] == "eastmoney unavailable"


def test_etf_sina_fallback_still_produces_available_source_observation(monkeypatch):
    def unavailable(**_kwargs):
        raise RuntimeError("eastmoney unavailable")

    fallback = pd.DataFrame(
        [
            {
                "date": "2026-08-24",
                "open": 1,
                "high": 2,
                "low": 0.5,
                "close": 1.5,
                "volume": 100,
                "amount": 150,
            }
        ]
    )
    fake_akshare = SimpleNamespace(
        fund_etf_hist_em=unavailable,
        fund_etf_hist_sina=lambda **_kwargs: fallback.copy(),
    )
    monkeypatch.setitem(sys.modules, "akshare", fake_akshare)

    frame = fetch_frame("159652.SZ", "2026-08-20", "2026-08-24", "qfq")
    observation = _successful_source_observation(
        frame, requested_adjust="qfq", data_date="2026-08-24"
    )

    assert observation.status == "available"
    assert observation.error_message is None
    assert observation.provider == "fund_etf_hist_sina"
    assert observation.requested_adjust == "none"
    assert observation.effective_adjust == "none"


def test_empty_etf_fallback_is_not_reported_as_success(monkeypatch):
    def unavailable(**_kwargs):
        raise RuntimeError("eastmoney unavailable")

    fake_akshare = SimpleNamespace(
        fund_etf_hist_em=unavailable,
        fund_etf_hist_sina=lambda **_kwargs: pd.DataFrame(
            columns=["date", "open", "high", "low", "close", "volume", "amount"]
        ),
    )
    monkeypatch.setitem(sys.modules, "akshare", fake_akshare)

    with pytest.raises(RuntimeError, match="returned no rows"):
        fetch_frame("159652.SZ", "2026-08-20", "2026-08-24", "qfq")


def test_postprocess_failure_does_not_overwrite_upstream_raw_payload(tmp_path):
    cache = RawCache(tmp_path)
    request_key = "akshare:002185.SZ:request"
    upstream = cache.write(
        "akshare", "daily_history", request_key, {"records": [1]}, ok=True
    )
    failure = _cache_akshare_failure(
        cache, request_key, RuntimeError("normalize failed"), upstream_written=True
    )

    assert json.loads(upstream.read_text(encoding="utf-8"))["payload"] == {
        "records": [1]
    }
    assert failure != upstream
    assert "normalize failed" in failure.read_text(encoding="utf-8")


def test_fetch_akshare_asset_type_etf_excludes_stock_requests(tmp_path, monkeypatch):
    storage = SimpleNamespace(
        raw_directory=tmp_path / "raw",
        database=tmp_path / "panfeng.duckdb",
        ensure=lambda: None,
    )
    config = SimpleNamespace(root=tmp_path, storage=storage, akshare_adjust="qfq")
    stock = SimpleNamespace(thscode="002185.SZ", asset_type="stock")
    etf = SimpleNamespace(thscode="159652.SZ", asset_type="etf")
    fetched = []

    frame = pd.DataFrame([{"date": "2026-08-31", "close": 1.0}])
    frame.attrs.update(provider="fund_etf_hist_em", effective_adjust="qfq")
    normalized = pd.DataFrame(
        [
            {
                "thscode": "159652.SZ",
                "trade_date": date(2026, 8, 31),
                "open": 1.0,
                "high": 1.0,
                "low": 1.0,
                "close": 1.0,
                "volume": 1,
                "turnover": 1.0,
                "source": "akshare",
                "adjust": "qfq",
                "timestamp": 1788105600000,
            }
        ]
    )

    class Store:
        upserted = []

        def __init__(self, _path):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def upsert_symbols(self, symbols, *, source):
            self.upserted = list(symbols)

        def write_dataframe(self, *_args):
            return 1

        def record_raw_ingestion(self, *_args):
            pass

        def write_source_status(self, *_args):
            pass

        def write_fact_provenance(self, *_args):
            pass

    store = Store(storage.database)
    monkeypatch.setattr(fetch_akshare, "load_config", lambda _root: config)
    monkeypatch.setattr(fetch_akshare, "load_watchlist", lambda *_args: {})
    monkeypatch.setattr(
        fetch_akshare, "flatten_watchlist", lambda _watchlist: [stock, etf]
    )
    monkeypatch.setattr(fetch_akshare, "DuckDBStore", lambda _path: store)
    monkeypatch.setattr(fetch_akshare, "normalize_akshare", lambda *_args: normalized)

    def fetch(symbol, *_args):
        fetched.append(symbol)
        return frame

    monkeypatch.setattr(fetch_akshare, "fetch_frame", fetch)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "fetch_akshare.py",
            "--start",
            "2026-08-01",
            "--end",
            "2026-08-31",
            "--asset-type",
            "etf",
            "--root",
            str(tmp_path),
        ],
    )

    assert fetch_akshare.main() == 0
    assert [item.thscode for item in store.upserted] == ["159652.SZ"]
    assert fetched == ["159652.SZ"]


def test_fetch_akshare_main_persists_daily_history_fact_provenance(
    tmp_path, monkeypatch, capsys
):
    storage = SimpleNamespace(
        raw_directory=tmp_path / "raw",
        database=tmp_path / "panfeng.duckdb",
        ensure=lambda: None,
    )
    config = SimpleNamespace(root=tmp_path, storage=storage, akshare_adjust="qfq")
    symbol = SimpleNamespace(thscode="159652.SZ", asset_type="etf")

    frame = pd.DataFrame(
        [
            {
                "date": "2026-08-31",
                "open": 1.0,
                "high": 1.2,
                "low": 0.9,
                "close": 1.1,
                "volume": 100,
                "amount": 200.0,
            }
        ]
    )
    frame.attrs.update(provider="fund_etf_hist_sina", effective_adjust="none")

    normalized = pd.DataFrame(
        [
            {
                "thscode": "159652.SZ",
                "trade_date": date(2026, 8, 31),
                "open": 1.0,
                "high": 1.2,
                "low": 0.9,
                "close": 1.1,
                "volume": 100,
                "turnover": 200.0,
                "source": "akshare",
                "adjust": "none",
                "timestamp": 1788105600000,
                "ingested_at": datetime(2026, 8, 31, 15, 1, tzinfo=timezone.utc),
            }
        ]
    )

    class Store:
        def __init__(self, _path):
            self.fact_batches = []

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

        def write_source_status(self, *_args, **_kwargs):
            return None

        def write_fact_provenance(self, manifest, facts):
            self.fact_batches.append((manifest, tuple(facts)))

    store = Store(storage.database)
    monkeypatch.setattr(fetch_akshare, "load_config", lambda _root: config)
    monkeypatch.setattr(fetch_akshare, "load_watchlist", lambda *_args: {})
    monkeypatch.setattr(fetch_akshare, "flatten_watchlist", lambda _watchlist: [symbol])
    monkeypatch.setattr(fetch_akshare, "DuckDBStore", lambda _path: store)
    monkeypatch.setattr(fetch_akshare, "fetch_frame", lambda *_args: frame)
    monkeypatch.setattr(fetch_akshare, "normalize_akshare", lambda *_args: normalized)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "fetch_akshare.py",
            "--start",
            "2026-08-01",
            "--end",
            "2026-08-31",
            "--asset-type",
            "etf",
            "--root",
            str(tmp_path),
        ],
    )

    assert fetch_akshare.main() == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["errors"] == []
    assert len(store.fact_batches) == 1

    manifest, facts = store.fact_batches[0]
    assert manifest.payload["source"] == "akshare"
    assert manifest.payload["start_date"] == "2026-08-01"
    assert manifest.payload["end_date"] == "2026-08-31"
    assert manifest.payload["requested_adjust"] == "qfq"
    assert manifest.payload["symbols"][0]["thscode"] == "159652.SZ"
    assert manifest.payload["symbols"][0]["asset_type"] == "etf"

    fact = facts[0]
    raw_paths = list(
        (storage.raw_directory / "akshare" / "daily_history").glob("*.json")
    )
    assert len(raw_paths) == 1
    raw_path = raw_paths[0]
    envelope = json.loads(raw_path.read_text(encoding="utf-8"))

    assert fact.fact_key == "159652.SZ:akshare:daily_history:2026-08-31:none"
    assert fact.requested_at == datetime.fromisoformat(envelope["requested_at"])
    assert fact.data_date == "2026-08-31"
    assert fact.raw_path == str(raw_path)
    assert (
        fact.raw_content_hash
        == "sha256:" + hashlib.sha256(raw_path.read_bytes()).hexdigest()
    )
    assert fact.asset_type == "etf"
    assert fact.source == "akshare"
    assert fact.requested_adjust == "none"
    assert fact.effective_adjust == "none"
    assert fact.open == 1.0
    assert fact.high == 1.2
    assert fact.low == 0.9
    assert fact.close == 1.1
    assert fact.volume == 100
    assert fact.turnover == 200.0
    assert fact.timestamp_ms == 1788105600000


def test_fetch_akshare_postprocess_failure_does_not_write_unavailable_source_status(
    tmp_path, monkeypatch
):
    storage = SimpleNamespace(
        raw_directory=tmp_path / "raw",
        database=tmp_path / "panfeng.duckdb",
        ensure=lambda: None,
    )
    config = SimpleNamespace(root=tmp_path, storage=storage, akshare_adjust="qfq")
    symbol = SimpleNamespace(thscode="159652.SZ", asset_type="etf")
    frame = pd.DataFrame(
        [
            {
                "date": "2026-08-31",
                "open": 1.0,
                "high": 1.2,
                "low": 0.9,
                "close": 1.1,
                "volume": 100,
                "amount": 200.0,
            }
        ]
    )
    frame.attrs.update(provider="fund_etf_hist_sina", effective_adjust="none")

    class Store:
        def __init__(self, _path):
            self.source_status = []
            self.raw_ingestions = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def upsert_symbols(self, *_args, **_kwargs):
            return None

        def record_raw_ingestion(self, *args, **_kwargs):
            self.raw_ingestions.append(args)

        def write_source_status(self, thscode, data_kind, observation):
            self.source_status.append((thscode, data_kind, observation.status))

    store = Store(storage.database)
    monkeypatch.setattr(fetch_akshare, "load_config", lambda _root: config)
    monkeypatch.setattr(fetch_akshare, "load_watchlist", lambda *_args: {})
    monkeypatch.setattr(fetch_akshare, "flatten_watchlist", lambda _watchlist: [symbol])
    monkeypatch.setattr(fetch_akshare, "DuckDBStore", lambda _path: store)
    monkeypatch.setattr(fetch_akshare, "fetch_frame", lambda *_args: frame)
    monkeypatch.setattr(
        fetch_akshare,
        "normalize_akshare",
        lambda *_args: (_ for _ in ()).throw(ValueError("normalize failed")),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "fetch_akshare.py",
            "--start",
            "2026-08-01",
            "--end",
            "2026-08-31",
            "--asset-type",
            "etf",
            "--root",
            str(tmp_path),
        ],
    )

    with pytest.raises(ValueError, match="normalize failed"):
        fetch_akshare.main()

    assert store.source_status == []
    assert len(store.raw_ingestions) == 1
    assert store.raw_ingestions[0][1:4] == ("akshare", "daily_history", False)
    assert store.raw_ingestions[0][4] == "normalize failed"
