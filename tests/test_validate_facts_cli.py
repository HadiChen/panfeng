from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json

import duckdb
import pytest

from panfeng.data.facts import DailyBarFact, FrozenRunInputManifest
from panfeng.data.time_context import TradingCalendar
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import open_read_connection
from panfeng.symbols import SymbolCatalog
from tools import validate_facts


UTC = timezone.utc


def _fact(raw_path: str, raw_hash: str) -> DailyBarFact:
    return DailyBarFact(
        fact_key="000603.SZ:hithink:2026-09-02",
        thscode="000603.SZ",
        asset_type="stock",
        data_kind="daily_history",
        source="hithink",
        requested_at=datetime(2026, 9, 2, 6, 50, tzinfo=UTC),
        checked_at=datetime(2026, 9, 2, 7, 0, tzinfo=UTC),
        as_of=datetime(2026, 9, 2, 7, 0, tzinfo=UTC),
        data_date="2026-09-02",
        timezone="Asia/Shanghai",
        requested_adjust="qfq",
        effective_adjust="qfq",
        raw_path=raw_path,
        raw_content_hash=raw_hash,
        open=10.0,
        high=11.0,
        low=9.5,
        close=10.5,
        volume=100,
        turnover=1000.0,
    )


def _etf_fact(raw_path: str, raw_hash: str) -> DailyBarFact:
    return DailyBarFact(
        fact_key="159652.SZ:akshare:daily_history:2026-09-02:none",
        thscode="159652.SZ",
        asset_type="etf",
        data_kind="daily_history",
        source="akshare",
        requested_at=datetime(2026, 9, 2, 6, 52, tzinfo=UTC),
        checked_at=datetime(2026, 9, 2, 7, 2, tzinfo=UTC),
        as_of=datetime(2026, 9, 2, 7, 2, tzinfo=UTC),
        data_date="2026-09-02",
        timezone="Asia/Shanghai",
        requested_adjust="none",
        effective_adjust="none",
        raw_path=raw_path,
        raw_content_hash=raw_hash,
        open=1.0,
        high=1.2,
        low=0.9,
        close=1.1,
        volume=100,
        turnover=200.0,
    )


def test_parse_args_accepts_the_planned_cli_contract():
    args = validate_facts.parse_args(
        [
            "--db",
            "data/panfeng.duckdb",
            "--date",
            "2026-09-02",
            "--format",
            "markdown",
        ]
    )

    assert args.db == "data/panfeng.duckdb"
    assert args.trade_date == "2026-09-02"
    assert args.output_format == "markdown"


def test_audit_loads_one_persisted_run_and_verifies_raw_hash(tmp_path):
    raw_path = tmp_path / "data" / "raw" / "hithink" / "market.history" / "raw.json"
    raw_path.parent.mkdir(parents=True)
    envelope = {
        "source": "hithink",
        "command": "market.history",
        "request_key": "history:000603.SZ:2026-01-01:2026-09-02",
        "requested_at": "2026-09-02T06:50:00+00:00",
        "ok": True,
        "payload": {"data": {}},
    }
    raw_path.write_text(json.dumps(envelope), encoding="utf-8")
    digest = "sha256:" + hashlib.sha256(raw_path.read_bytes()).hexdigest()
    database = tmp_path / "panfeng.duckdb"
    manifest = FrozenRunInputManifest.freeze(
        run_id="2026-09-02-close-run",
        payload={"trade_date": "2026-09-02"},
    )
    with DuckDBStore(database) as store:
        store.write_fact_provenance(manifest, [_fact(str(raw_path), digest)])

    catalog = SymbolCatalog.from_watchlist({"metals": ["000603.SZ"]})
    with open_read_connection(database) as connection:
        facts, issues = validate_facts.load_persisted_audit_facts(
            connection,
            symbols=validate_facts._fixed_watchlist(catalog),
            trade_date=date(2026, 9, 2),
            project_root=tmp_path,
        )

    assert [fact.fact_key for fact in facts] == ["000603.SZ:hithink:2026-09-02"]
    assert issues == ()


def test_audit_rejects_a_persisted_raw_hash_mismatch(tmp_path):
    raw_path = tmp_path / "data" / "raw" / "raw.json"
    raw_path.parent.mkdir(parents=True)
    raw_path.write_text("{}", encoding="utf-8")
    database = tmp_path / "panfeng.duckdb"
    manifest = FrozenRunInputManifest.freeze(
        run_id="2026-09-02-close-run",
        payload={"trade_date": "2026-09-02"},
    )
    with DuckDBStore(database) as store:
        store.write_fact_provenance(
            manifest,
            [_fact(str(raw_path), "sha256:" + "1" * 64)],
        )

    catalog = SymbolCatalog.from_watchlist({"metals": ["000603.SZ"]})
    with open_read_connection(database) as connection:
        _, issues = validate_facts.load_persisted_audit_facts(
            connection,
            symbols=validate_facts._fixed_watchlist(catalog),
            trade_date=date(2026, 9, 2),
            project_root=tmp_path,
        )

    assert {issue.code for issue in issues} == {"raw_content_hash_mismatch"}


def test_audit_surfaces_fact_provenance_schema_errors_instead_of_downgrading_to_missing(
    tmp_path,
):
    database = tmp_path / "broken.duckdb"
    with duckdb.connect(str(database)) as connection:
        connection.execute("CREATE TABLE fact_provenance (fact_key VARCHAR)")

    catalog = SymbolCatalog.from_watchlist({"metals": ["000603.SZ"]})
    with open_read_connection(database) as connection:
        with pytest.raises(duckdb.BinderException):
            validate_facts.load_persisted_audit_facts(
                connection,
                symbols=validate_facts._fixed_watchlist(catalog),
                trade_date=date(2026, 9, 2),
                project_root=tmp_path,
            )


def test_raw_audit_rejects_command_that_does_not_match_fact_data_kind(tmp_path):
    raw_path = tmp_path / "data" / "raw" / "hithink" / "market.history" / "raw.json"
    raw_path.parent.mkdir(parents=True)
    raw_path.write_text(
        json.dumps(
            {
                "source": "hithink",
                "command": "market.snapshot",
                "request_key": "history:000603.SZ:2026-01-01:2026-09-02",
                "requested_at": "2026-09-02T06:50:00+00:00",
                "ok": True,
                "payload": {"data": {}},
            }
        ),
        encoding="utf-8",
    )
    fact = _fact(
        str(raw_path),
        "sha256:" + hashlib.sha256(raw_path.read_bytes()).hexdigest(),
    )

    issue = validate_facts._raw_artifact_issue(fact, project_root=tmp_path)

    assert issue is not None
    assert issue.code == "raw_envelope_mismatch"


def test_audit_uses_persisted_run_timestamps_for_post_close_validation(tmp_path):
    raw_path = tmp_path / "data" / "raw" / "hithink" / "market.history" / "raw.json"
    raw_path.parent.mkdir(parents=True)
    envelope = {
        "source": "hithink",
        "command": "market.history",
        "request_key": "history:000603.SZ:2026-01-01:2026-09-02",
        "requested_at": "2026-09-02T07:20:00+00:00",
        "ok": True,
        "payload": {"data": {}},
    }
    raw_path.write_text(json.dumps(envelope), encoding="utf-8")
    digest = "sha256:" + hashlib.sha256(raw_path.read_bytes()).hexdigest()
    database = tmp_path / "panfeng.duckdb"
    manifest = FrozenRunInputManifest.freeze(
        run_id="2026-09-02-close-run-late",
        payload={"trade_date": "2026-09-02"},
    )
    with DuckDBStore(database) as store:
        store.write_fact_provenance(
            manifest,
            [
                DailyBarFact(
                    fact_key="000603.SZ:hithink:daily_history:2026-09-02:qfq",
                    thscode="000603.SZ",
                    asset_type="stock",
                    data_kind="daily_history",
                    source="hithink",
                    requested_at=datetime(2026, 9, 2, 7, 20, tzinfo=UTC),
                    checked_at=datetime(2026, 9, 2, 7, 40, tzinfo=UTC),
                    as_of=datetime(2026, 9, 2, 7, 40, tzinfo=UTC),
                    data_date="2026-09-02",
                    timezone="Asia/Shanghai",
                    requested_adjust="qfq",
                    effective_adjust="qfq",
                    raw_path=str(raw_path),
                    raw_content_hash=digest,
                    open=10.0,
                    high=11.0,
                    low=9.5,
                    close=10.5,
                    volume=100,
                    turnover=1000.0,
                )
            ],
        )

    catalog = SymbolCatalog.from_watchlist({"metals": ["000603.SZ"]})
    with open_read_connection(database) as connection:
        facts, persisted_issues = validate_facts.load_persisted_audit_facts(
            connection,
            symbols=validate_facts._fixed_watchlist(catalog),
            trade_date=date(2026, 9, 2),
            project_root=tmp_path,
        )
        context = validate_facts._build_audit_time_context(
            trade_date=date(2026, 9, 2),
            calendar=TradingCalendar({"2026-09-02": ("preopen", "intraday", "close")}),
            facts=facts,
        )

    issues = persisted_issues + validate_facts.validate_daily_bar_facts(
        facts, time_context=context
    )

    assert issues == ()


def test_audit_accepts_same_trade_date_collection_after_1600() -> None:
    fact = DailyBarFact(
        fact_key="000603.SZ:hithink:daily_history:2026-09-10:forward",
        thscode="000603.SZ",
        asset_type="stock",
        data_kind="daily_history",
        source="hithink",
        requested_at=datetime(2026, 9, 10, 10, 5, tzinfo=UTC),
        checked_at=datetime(2026, 9, 10, 10, 6, tzinfo=UTC),
        as_of=datetime(2026, 9, 10, 10, 6, tzinfo=UTC),
        data_date="2026-09-10",
        timezone="Asia/Shanghai",
        requested_adjust="forward",
        effective_adjust="forward",
        raw_path="data/raw/hithink/example.json",
        raw_content_hash="sha256:" + "1" * 64,
        open=10.0,
        high=11.0,
        low=9.5,
        close=10.5,
        volume=100,
        turnover=1000.0,
    )
    calendar = TradingCalendar(
        {
            "2026-09-09": ("preopen", "intraday", "close"),
            "2026-09-10": ("preopen", "intraday", "close"),
        }
    )

    context = validate_facts._build_audit_time_context(
        trade_date=date(2026, 9, 10),
        calendar=calendar,
        facts=[fact],
    )
    issues = validate_facts.validate_daily_bar_facts([fact], time_context=context)

    assert context.market_as_of.isoformat() == "2026-09-10T15:05:00+08:00"
    assert context.checked_at == fact.checked_at
    assert "future_checked_at" not in {issue.code for issue in issues}


def test_audit_aggregates_across_immutable_runs_without_losing_older_symbols(tmp_path):
    stock_raw_old = (
        tmp_path / "data" / "raw" / "hithink" / "market.history" / "old.json"
    )
    stock_raw_old.parent.mkdir(parents=True, exist_ok=True)
    stock_raw_old.write_text(
        json.dumps(
            {
                "source": "hithink",
                "command": "market.history",
                "request_key": "history:000603.SZ:2026-01-01:2026-09-02",
                "requested_at": "2026-09-02T06:50:00+00:00",
                "ok": True,
                "payload": {"data": {}},
            }
        ),
        encoding="utf-8",
    )
    stock_raw_new = (
        tmp_path / "data" / "raw" / "hithink" / "market.history" / "new.json"
    )
    stock_raw_new.write_text(
        json.dumps(
            {
                "source": "hithink",
                "command": "market.history",
                "request_key": "history:000603.SZ:2026-01-01:2026-09-02",
                "requested_at": "2026-09-02T06:58:00+00:00",
                "ok": True,
                "payload": {"data": {}},
            }
        ),
        encoding="utf-8",
    )
    etf_raw = tmp_path / "data" / "raw" / "akshare" / "daily_history" / "etf.json"
    etf_raw.parent.mkdir(parents=True, exist_ok=True)
    etf_raw.write_text(
        json.dumps(
            {
                "source": "akshare",
                "command": "daily_history",
                "request_key": "akshare:159652.SZ:2026-08-01:2026-09-02:none",
                "requested_at": "2026-09-02T06:52:00+00:00",
                "ok": True,
                "payload": {"records": []},
            }
        ),
        encoding="utf-8",
    )
    database = tmp_path / "panfeng.duckdb"
    old_manifest = FrozenRunInputManifest.freeze(
        run_id="2026-09-02-run-old",
        payload={"trade_date": "2026-09-02", "source": "mixed"},
    )
    new_manifest = FrozenRunInputManifest.freeze(
        run_id="2026-09-02-run-new",
        payload={"trade_date": "2026-09-02", "source": "hithink"},
    )
    old_stock = _fact(
        str(stock_raw_old),
        "sha256:" + hashlib.sha256(stock_raw_old.read_bytes()).hexdigest(),
    )
    newer_stock = DailyBarFact(
        fact_key=old_stock.fact_key,
        thscode=old_stock.thscode,
        asset_type=old_stock.asset_type,
        data_kind=old_stock.data_kind,
        source=old_stock.source,
        requested_at=datetime(2026, 9, 2, 6, 58, tzinfo=UTC),
        checked_at=datetime(2026, 9, 2, 7, 8, tzinfo=UTC),
        as_of=datetime(2026, 9, 2, 7, 8, tzinfo=UTC),
        data_date=old_stock.data_date,
        timezone=old_stock.timezone,
        requested_adjust=old_stock.requested_adjust,
        effective_adjust=old_stock.effective_adjust,
        raw_path=str(stock_raw_new),
        raw_content_hash="sha256:"
        + hashlib.sha256(stock_raw_new.read_bytes()).hexdigest(),
        open=10.2,
        high=11.2,
        low=9.6,
        close=10.8,
        volume=120,
        turnover=1100.0,
    )
    etf_fact = _etf_fact(
        str(etf_raw),
        "sha256:" + hashlib.sha256(etf_raw.read_bytes()).hexdigest(),
    )
    with DuckDBStore(database) as store:
        store.write_fact_provenance(old_manifest, [old_stock, etf_fact])
        store.write_fact_provenance(new_manifest, [newer_stock])

    catalog = SymbolCatalog.from_watchlist(
        {"metals": ["000603.SZ"], "etfs": ["159652.SZ"]}
    )
    with open_read_connection(database) as connection:
        facts, issues = validate_facts.load_persisted_audit_facts(
            connection,
            symbols=validate_facts._fixed_watchlist(catalog),
            trade_date=date(2026, 9, 2),
            project_root=tmp_path,
        )

    assert issues == ()
    assert [fact.fact_key for fact in facts] == [
        "000603.SZ:hithink:2026-09-02",
        "159652.SZ:akshare:daily_history:2026-09-02:none",
    ]
    assert facts[0].close == 10.8
    assert facts[1].close == 1.1
