from __future__ import annotations

from datetime import date, datetime, timezone
import json
from types import MappingProxyType

import pandas as pd
import pytest

from panfeng.data.fact_provenance import daily_bar_facts_from_frame
from panfeng.data.facts import (
    DailyBarFact,
    FrozenRunInputManifest,
    FactValidationIssue,
    validate_daily_bar_facts,
)
from panfeng.data.time_context import TimeContext, TradingCalendar
from panfeng.storage.duckdb_store import DuckDBStore
import panfeng.symbols as symbols_module
from panfeng.symbols import SymbolCatalog, resolve_symbol_context


UTC = timezone.utc


def _calendar() -> TradingCalendar:
    return TradingCalendar(
        {
            "2026-09-02": ("preopen", "intraday", "close"),
            "2026-09-03": ("preopen", "intraday", "close"),
        }
    )


def _context(*, session: str = "close", as_of: datetime | None = None) -> TimeContext:
    return TimeContext(
        trade_date=date(2026, 9, 3),
        session=session,
        as_of=as_of or datetime(2026, 9, 3, 7, 5, tzinfo=UTC),
        checked_at=datetime(2026, 9, 3, 7, 10, tzinfo=UTC),
        calendar=_calendar(),
    )


def _fact(
    thscode: str,
    asset_type: str,
    *,
    source: str = "hithink",
    data_date: str = "2026-09-03",
    requested_adjust: str | None = "qfq",
    effective_adjust: str | None = "qfq",
    volume: int | None = 1,
    checked_at: datetime | None = None,
    fact_key: str | None = None,
) -> DailyBarFact:
    return DailyBarFact(
        fact_key=fact_key or f"{thscode}:{source}:{data_date}",
        thscode=thscode,
        asset_type=asset_type,
        data_kind="daily_history",
        source=source,
        requested_at=datetime(2026, 9, 3, 6, 55, tzinfo=UTC),
        checked_at=checked_at or datetime(2026, 9, 3, 7, 0, tzinfo=UTC),
        as_of=datetime(2026, 9, 3, 7, 0, tzinfo=UTC),
        data_date=data_date,
        timezone="Asia/Shanghai",
        requested_adjust=requested_adjust,
        effective_adjust=effective_adjust,
        raw_path="data/raw/hithink/history/example.json",
        raw_content_hash="sha256:" + "1" * 64,
        reason_codes=(),
        open=1.0,
        high=1.1,
        low=0.9,
        close=1.05,
        volume=volume,
        turnover=100.0,
        timestamp_ms=1788393600000,
    )


def test_symbol_catalog_resolves_ambiguous_symbols_from_explicit_context():
    watchlist = {
        "indices": ["000001.SH"],
        "etfs": ["159652.SZ"],
        "metals": ["000603.SZ"],
        "sector_indices": ["885530.TI"],
    }
    catalog = SymbolCatalog.from_watchlist(watchlist)

    assert catalog.resolve("000603.SZ").asset_type == "stock"
    assert catalog.resolve("159652.SZ").asset_type == "etf"
    assert catalog.resolve("000001.SH").asset_type == "index"
    assert catalog.resolve("885530.TI").asset_type == "sector_index"
    assert resolve_symbol_context("000603.SZ", group="metals").asset_type == "stock"

    with pytest.raises(ValueError, match="explicit catalog or group context"):
        resolve_symbol_context("000603.SZ")


def test_canonical_thscode_never_guesses_market_or_asset_type():
    canonical_thscode = getattr(symbols_module, "canonical_thscode", None)
    assert callable(canonical_thscode), "symbols must expose strict canonical_thscode"
    assert canonical_thscode("000603.SZ") == "000603.SZ"
    assert canonical_thscode("sz000603") == "000603.SZ"

    with pytest.raises(ValueError, match="explicit catalog or group context"):
        canonical_thscode("000603")


def test_validate_daily_bar_facts_flags_quality_failures():
    issues = validate_daily_bar_facts(
        [
            _fact("002185.SZ", "stock"),
            _fact("002185.SZ", "stock"),
            _fact("002156.SZ", "stock", data_date="2026-09-02", fact_key="stale"),
            _fact("600183.SH", "stock", data_date="2026-09-04", fact_key="future"),
            _fact(
                "600584.SH",
                "stock",
                requested_adjust="qfq",
                effective_adjust="none",
                fact_key="adjust",
            ),
        ],
        time_context=_context(),
    )

    assert {issue.code for issue in issues} >= {
        "duplicate_fact",
        "stale_data_date",
        "future_data_date",
        "adjustment_mismatch",
    }


def test_validate_daily_bar_facts_flags_suspended_zero_volume_stock():
    issues = validate_daily_bar_facts(
        [
            _fact("002185.SZ", "stock", volume=0, fact_key="stock-zero"),
            _fact("000001.SH", "index", volume=0, fact_key="index-zero"),
        ],
        time_context=_context(),
    )

    assert any(
        issue.code == "zero_volume_bar" and issue.thscode == "002185.SZ"
        for issue in issues
    )
    assert not any(
        issue.code == "zero_volume_bar" and issue.thscode == "000001.SH"
        for issue in issues
    )


def test_frozen_run_input_manifest_is_immutable_and_hash_is_deterministic():
    payload_a = {
        "watchlist": {"metals": ["000603.SZ"], "etfs": ["159652.SZ"]},
        "sources": ["hithink", "akshare"],
    }
    payload_b = {
        "sources": ["hithink", "akshare"],
        "watchlist": {"etfs": ["159652.SZ"], "metals": ["000603.SZ"]},
    }

    manifest_a = FrozenRunInputManifest.freeze(run_id="run-1", payload=payload_a)
    manifest_b = FrozenRunInputManifest.freeze(run_id="run-1", payload=payload_b)

    assert manifest_a.digest == manifest_b.digest
    assert isinstance(manifest_a.payload, MappingProxyType)
    assert manifest_a.payload["watchlist"]["metals"] == ("000603.SZ",)
    with pytest.raises(TypeError):
        manifest_a.payload["watchlist"]["metals"] += ("002185.SZ",)


def test_store_reads_fact_provenance_at_historical_audit_cutoff(tmp_path):
    db_path = tmp_path / "facts.duckdb"
    old_fact = _fact(
        "002185.SZ",
        "stock",
        checked_at=datetime(2026, 9, 3, 7, 0, tzinfo=UTC),
        fact_key="002185.SZ:hithink:daily_history:2026-09-03:qfq",
    )
    new_fact = DailyBarFact(
        **(
            old_fact.__dict__
            | {
                "checked_at": datetime(2026, 9, 3, 8, 0, tzinfo=UTC),
                "as_of": datetime(2026, 9, 3, 8, 0, tzinfo=UTC),
                "close": 2.0,
            }
        )
    )
    with DuckDBStore(db_path) as store:
        store.write_fact_provenance(
            FrozenRunInputManifest.freeze(run_id="old", payload={"version": 1}),
            [old_fact],
        )
        store.write_fact_provenance(
            FrozenRunInputManifest.freeze(run_id="new", payload={"version": 2}),
            [new_fact],
        )

        facts = store.read_fact_provenance_as_of(
            thscodes=("002185.SZ",),
            data_date=date(2026, 9, 3),
            checked_at=datetime(2026, 9, 3, 7, 30, tzinfo=UTC),
        )

    assert len(facts) == 1
    assert facts[0].close == 1.05
    assert facts[0].checked_at == datetime(2026, 9, 3, 7, 0, tzinfo=UTC)


def test_daily_fact_validation_rejects_as_of_after_audit_cutoff():
    fact = _fact("002185.SZ", "stock")
    late = DailyBarFact(
        **(fact.__dict__ | {"as_of": datetime(2026, 9, 3, 8, 0, tzinfo=UTC)})
    )

    issues = validate_daily_bar_facts(
        [late],
        time_context=TimeContext(
            trade_date=date(2026, 9, 3),
            session="close",
            as_of=datetime(2026, 9, 3, 7, 5, tzinfo=UTC),
            checked_at=datetime(2026, 9, 3, 7, 10, tzinfo=UTC),
            calendar=_calendar(),
        ),
    )

    assert any(issue.code == "future_as_of" for issue in issues)


def test_fact_validation_issue_contract_is_typed():
    issue = FactValidationIssue(
        code="future_data_date",
        message="future rows are not allowed",
        thscode="002185.SZ",
        source="hithink",
    )

    assert issue.code == "future_data_date"
    assert issue.source == "hithink"


@pytest.mark.parametrize(
    ("data_kind", "envelope", "expected_message"),
    [
        ("daily_history", [], "raw envelope must be an object"),
        (
            "daily_history",
            {
                "source": "hithink",
                "command": "market.history",
                "request_key": "history:002185.SZ:2026-09-01:2026-09-03",
                "requested_at": "2026-09-03T06:55:00+00:00",
                "ok": False,
            },
            "raw envelope must be successful",
        ),
        (
            "daily_history",
            {
                "source": "akshare",
                "command": "market.history",
                "request_key": "history:002185.SZ:2026-09-01:2026-09-03",
                "requested_at": "2026-09-03T06:55:00+00:00",
                "ok": True,
            },
            "raw envelope source does not match fact source",
        ),
        (
            "daily_history",
            {
                "source": "hithink",
                "command": "market.history",
                "request_key": "",
                "requested_at": "2026-09-03T06:55:00+00:00",
                "ok": True,
            },
            "raw envelope request_key must be a non-empty string",
        ),
        (
            "daily_history",
            {
                "source": "hithink",
                "command": "market.history",
                "request_key": "history:159516.SZ:2026-09-01:2026-09-03",
                "requested_at": "2026-09-03T06:55:00+00:00",
                "ok": True,
            },
            "raw envelope request_key must include the fact symbol",
        ),
        (
            "daily_history",
            {
                "source": "hithink",
                "command": "market.history",
                "request_key": "history:002185.SZ:2026-09-01:2026-09-02",
                "requested_at": "2026-09-03T06:55:00+00:00",
                "ok": True,
            },
            "raw envelope request_key must cover the fact data_date",
        ),
        (
            "daily_snapshot",
            {
                "source": "hithink",
                "command": "market.history",
                "request_key": "snapshot:002185.SZ:2026-09-03",
                "requested_at": "2026-09-03T06:55:00+00:00",
                "ok": True,
            },
            "raw envelope command does not match fact data_kind",
        ),
    ],
)
def test_daily_bar_fact_provenance_rejects_invalid_raw_envelopes(
    tmp_path,
    data_kind,
    envelope,
    expected_message,
):
    raw_path = tmp_path / "data" / "raw" / "example.json"
    raw_path.parent.mkdir(parents=True)
    raw_path.write_text(json.dumps(envelope), encoding="utf-8")
    frame = pd.DataFrame(
        [
            {
                "thscode": "002185.SZ",
                "trade_date": date(2026, 9, 3),
                "open": 1.0,
                "high": 1.1,
                "low": 0.9,
                "close": 1.05,
                "volume": 1,
                "turnover": 100.0,
                "source": "hithink",
                "adjust": "qfq",
                "timestamp": 1788393600000,
            }
        ]
    )

    with pytest.raises(ValueError, match=expected_message):
        daily_bar_facts_from_frame(
            frame,
            symbol=SymbolCatalog.from_watchlist({"metals": ["002185.SZ"]}).resolve(
                "002185.SZ"
            ),
            data_kind=data_kind,
            raw_path=raw_path,
        )
