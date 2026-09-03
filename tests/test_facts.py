from __future__ import annotations

from datetime import date, datetime, timezone
from types import MappingProxyType

import pytest

from panfeng.data.facts import (
    DailyBarFact,
    FrozenRunInputManifest,
    FactValidationIssue,
    validate_daily_bar_facts,
)
from panfeng.data.time_context import TimeContext, TradingCalendar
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


def test_fact_validation_issue_contract_is_typed():
    issue = FactValidationIssue(
        code="future_data_date",
        message="future rows are not allowed",
        thscode="002185.SZ",
        source="hithink",
    )

    assert issue.code == "future_data_date"
    assert issue.source == "hithink"
