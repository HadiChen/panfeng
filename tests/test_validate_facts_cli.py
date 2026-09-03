from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json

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
