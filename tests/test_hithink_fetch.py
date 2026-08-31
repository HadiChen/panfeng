from datetime import date
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from panfeng.symbols import normalize_thscode
import tools.fetch_hithink as fetch_hithink
from tools.fetch_hithink import (
    _effective_history_adjust,
    _history_default_adjust,
    _record_hithink_failure,
    _snapshot_fills_missing_history_date,
    date_ms,
    symbols_for,
)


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
            raise RuntimeError(message)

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
