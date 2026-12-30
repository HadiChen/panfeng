from __future__ import annotations

from copy import deepcopy
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import hashlib
import importlib
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from panfeng.data.source_status import evaluate, observe
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.strategies.rules import scan_records


UTC = timezone.utc


def ready_daily():
    return evaluate(
        [
            observe(
                "hithink",
                ok=True,
                checked_at=datetime(2026, 8, 25, tzinfo=UTC),
                data_date="2026-08-25",
            )
        ]
    )


def ready_intraday():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    return evaluate(
        [
            observe("tencent", ok=True, checked_at=checked, data_date="2026-08-25"),
            observe("akshare", ok=True, checked_at=checked, data_date="2026-08-25"),
        ],
        require_dual=True,
    )


def base_row(**overrides):
    row = {
        "code": "002185.SZ",
        "name": "fixture",
        "trade_date": "2026-08-25",
        "close": 100.0,
        "low": 98.0,
        "ma5": 99.0,
        "ma20": 95.0,
        "ma60": 90.0,
        "rsi6": 58.0,
        "rsi14": 62.0,
        "volume_ratio_5": 1.05,
        "distance_ma5_pct": 1.01,
        "distance_ma20_pct": 5.26,
        "high_20": 110.0,
        "low_20": 88.0,
        "prior_high_20": 105.0,
        "relative_strength": 2.0,
        "market_regime": "range",
        "sector_stage": "right_side_confirmed",
        "technology_holding": False,
    }
    row.update(overrides)
    return row


def legacy_signal_report():
    return scan_records(
        [base_row()], daily_gate=ready_daily(), intraday_gate=ready_intraday()
    )


def legacy_probe_result():
    return {
        "ok": True,
        "thscode": "002185.SZ",
        "tencent_code": "sz002185",
        "eastmoney_code": "0.002185",
        "trade_date": "20260825",
        "validation": {
            "status": "available",
            "allowed_for_signal": True,
            "usable_sources": 2,
            "last_diff_pct": 0.0,
            "high_diff_pct": 0.0,
            "low_diff_pct": 0.0,
        },
        "sources": [
            {
                "source": "tencent",
                "date": "20260825",
                "quote_time": "150000",
                "period": "minute",
                "points": 240,
                "last": 10.0,
                "prev_close": 9.8,
                "high": 10.2,
                "high_time": "103000",
                "low": 9.7,
                "low_time": "094500",
                "vwap": 9.95,
                "last_above_vwap": True,
                "last_vs_low_pct": 3.093,
                "windows": {
                    "15m": {
                        "available": True,
                        "points": 15,
                        "start_time": "143100",
                        "end_time": "150000",
                        "low": 9.9,
                        "high": 10.1,
                        "made_new_low": False,
                        "last_vs_window_low_pct": 1.01,
                        "last_vs_day_low_pct": 3.093,
                        "day_low": 9.7,
                        "day_high": 10.2,
                        "vwap": 9.98,
                        "last_above_window_vwap": True,
                    },
                    "30m": {
                        "available": True,
                        "points": 30,
                        "start_time": "140100",
                        "end_time": "150000",
                        "low": 9.85,
                        "high": 10.1,
                        "made_new_low": False,
                        "last_vs_window_low_pct": 1.523,
                        "last_vs_day_low_pct": 3.093,
                        "day_low": 9.7,
                        "day_high": 10.2,
                        "vwap": 9.97,
                        "last_above_window_vwap": True,
                    },
                },
            },
            {
                "source": "akshare",
                "date": "20260825",
                "quote_time": None,
                "period": "trends-1m",
                "points": 240,
                "last": 10.0,
                "prev_close": 9.8,
                "high": 10.2,
                "high_time": "103000",
                "low": 9.7,
                "low_time": "094500",
                "vwap": 9.95,
                "last_above_vwap": True,
                "last_vs_low_pct": 3.093,
                "windows": {
                    "15m": {
                        "available": True,
                        "points": 15,
                        "start_time": "143100",
                        "end_time": "150000",
                        "low": 9.9,
                        "high": 10.1,
                        "made_new_low": False,
                        "last_vs_window_low_pct": 1.01,
                        "last_vs_day_low_pct": 3.093,
                        "day_low": 9.7,
                        "day_high": 10.2,
                        "vwap": 9.98,
                        "last_above_window_vwap": True,
                    },
                    "30m": {
                        "available": True,
                        "points": 30,
                        "start_time": "140100",
                        "end_time": "150000",
                        "low": 9.85,
                        "high": 10.1,
                        "made_new_low": False,
                        "last_vs_window_low_pct": 1.523,
                        "last_vs_day_low_pct": 3.093,
                        "day_low": 9.7,
                        "day_high": 10.2,
                        "vwap": 9.97,
                        "last_above_window_vwap": True,
                    },
                },
            },
        ],
        "signal_ready": True,
    }


def load_snapshot_module():
    return importlib.import_module("panfeng.reports.snapshot")


def write_json(path: Path, payload: object) -> str:
    body = json.dumps(payload, ensure_ascii=False, allow_nan=True, indent=2) + "\n"
    path.write_text(body, encoding="utf-8")
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def write_yaml(path: Path, payload: object) -> None:
    import yaml

    path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )


def make_bars(
    thscode: str,
    dates: list[date],
    *,
    start_close: float,
    close_step: float,
    source: str = "hithink",
    adjust: str = "forward",
    volume_base: int = 1_000,
) -> pd.DataFrame:
    rows = []
    for index, trade_date in enumerate(dates):
        close = start_close + (close_step * index)
        rows.append(
            {
                "thscode": thscode,
                "trade_date": trade_date,
                "open": close - 0.5,
                "high": close + 1.0,
                "low": close - 1.0,
                "close": close,
                "volume": volume_base + index,
                "turnover": (volume_base + index) * close,
                "source": source,
                "adjust": adjust,
                "timestamp": 1787587200000 + index,
                "ingested_at": pd.Timestamp(
                    datetime(2026, 8, 25, 9, 0) + pd.Timedelta(days=index)
                ),
            }
        )
    return pd.DataFrame(rows)


def seed_symbol(
    store: DuckDBStore, thscode: str, *, name: str | None, asset_type: str
) -> None:
    store.connection.execute(
        "INSERT INTO symbols (thscode, ticker, market, asset_type, name, source, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            thscode,
            thscode.split(".")[0],
            thscode.split(".")[1],
            asset_type,
            name,
            "fixture",
            datetime(2026, 8, 25, 0, 0),
        ],
    )


def seed_source_status(
    store: DuckDBStore,
    thscode: str,
    data_kind: str,
    *,
    checked_at: datetime,
    data_date: str | None,
    source: str = "hithink",
    requested_adjust: str = "forward",
    effective_adjust: str = "forward",
) -> None:
    store.write_source_status(
        thscode,
        data_kind,
        observe(
            source,
            ok=True,
            checked_at=checked_at,
            last_success_at=checked_at,
            data_date=data_date,
            requested_adjust=requested_adjust,
            effective_adjust=effective_adjust,
        ),
    )


def make_signal_v1() -> dict[str, Any]:
    import tools.signal_scan as signal_module

    payload = signal_module.build_signal_artifact(
        legacy_signal_report(), trade_date="2026-08-25"
    )
    payload["candidates"][0]["classification"] = "watch_only"
    payload["candidates"][0]["action_strength"] = "small_watch"
    payload["candidates"][0]["reason_codes"] = ["intraday_confirmation_missing"]
    payload["candidate_count"] = 1
    payload["actionable_count"] = 0
    payload["blocked_count"] = 1
    return payload


def make_probe_v1() -> dict[str, object]:
    import tools.a_share_intraday_probe as probe_module

    return probe_module.build_probe_artifact(
        legacy_probe_result(), generated_at=datetime(2026, 8, 26, tzinfo=UTC)
    )


def custom_watchlist_payload() -> dict[str, list[str]]:
    return {
        "indices": ["000001.SH"],
        "group_a": ["002185.SZ", "600183.SH"],
        "group_b": ["002185.SZ"],
        "etfs": ["159652.SZ"],
        "sector_indices": ["885756.TI"],
    }


def make_review_payload(
    *,
    review_id: str,
    report_id: str,
    signal_trade_date: str,
    review_date: str,
    evaluation_horizon_trading_days: int,
    missed_signals: list[str],
    false_positives: list[str],
    summary: dict[str, int] | None = None,
) -> dict[str, object]:
    if summary is None:
        summary = {
            "total_count": 3,
            "confirmed_count": 1,
            "missed_count": len(missed_signals),
            "not_missed_count": 0,
            "false_positive_count": len(false_positives),
            "pending_count": 1,
            "ambiguous_count": 0,
            "blocked_count": 0,
            "execution_error_count": len(missed_signals) + len(false_positives),
        }
    return {
        "schema_version": 1,
        "report_type": "signal_review",
        "research_only": True,
        "review_id": review_id,
        "report_id": report_id,
        "signal_trade_date": signal_trade_date,
        "review_date": review_date,
        "evaluation_horizon_trading_days": evaluation_horizon_trading_days,
        "generated_at": "2026-08-25T08:00:00+00:00",
        "source_status": {
            "report": {"status": "available", "reason": "ok"},
            "probe": {"status": "unavailable", "reason": "missing"},
        },
        "reviewed_signals": [],
        "missed_signals": missed_signals,
        "false_positives": false_positives,
        "pending": [],
        "ambiguous": [],
        "summary": summary,
        "window_start": signal_trade_date,
        "window_end": review_date,
    }


def write_review_bundle(
    project_root: Path, relative_json_path: str, payload: dict[str, object]
) -> None:
    json_path = project_root / relative_json_path
    json_path.parent.mkdir(parents=True, exist_ok=True)
    write_json(json_path, payload)
    markdown_path = json_path.with_suffix(".md")
    markdown_path.write_text("# review\n", encoding="utf-8")


def index_daily_review_from_payload(
    store: DuckDBStore,
    *,
    payload: dict[str, object],
    relative_json_path: str,
) -> None:
    summary = payload["summary"]
    assert isinstance(summary, dict)
    store.index_daily_review(
        {
            "review_id": payload["review_id"],
            "report_id": payload["report_id"],
            "review_date": date.fromisoformat(str(payload["review_date"])),
            "evaluation_horizon_trading_days": payload[
                "evaluation_horizon_trading_days"
            ],
            "confirmed_count": summary["confirmed_count"],
            "missed_count": summary["missed_count"],
            "false_positive_count": summary["false_positive_count"],
            "pending_count": summary["pending_count"],
            "ambiguous_count": summary["ambiguous_count"],
            "blocked_count": summary["blocked_count"],
            "json_path": relative_json_path,
            "markdown_path": relative_json_path.replace(".json", ".md"),
        }
    )


@contextmanager
def seeded_snapshot_context(
    tmp_path: Path,
    *,
    market_dates: list[date],
    sector_dates: list[date],
    stock_dates: list[date],
    etf_dates: list[date],
    market_data_date: str | None,
    sector_data_date: str | None,
    stock_data_date: str | None,
    etf_data_date: str | None,
    signal_payload: dict[str, object] | None,
    probe_payloads: list[dict[str, object]],
    watchlist_payload: dict[str, list[str]] | None = None,
    project_root: Path | None = None,
):
    db_path = tmp_path / "snapshot.duckdb"
    watchlist_path = tmp_path / "watchlist.yaml"
    signal_path = None
    probe_paths: list[Path] = []
    project_root = Path.cwd() if project_root is None else Path(project_root)
    if watchlist_payload is None:
        watchlist_payload = custom_watchlist_payload()
    write_yaml(watchlist_path, watchlist_payload)
    if signal_payload is not None:
        signal_path = tmp_path / "signal.json"
        write_json(signal_path, signal_payload)
    for index, payload in enumerate(probe_payloads):
        probe_path = tmp_path / f"probe-{index}.json"
        write_json(probe_path, payload)
        probe_paths.append(probe_path)
    with DuckDBStore(db_path) as store:
        store.write_dataframe(
            "index_daily_bars",
            make_bars("000001.SH", market_dates, start_close=100.0, close_step=1.0),
            ["thscode", "trade_date", "source", "adjust"],
        )
        store.write_dataframe(
            "index_daily_bars",
            make_bars("885756.TI", sector_dates, start_close=50.0, close_step=1.5),
            ["thscode", "trade_date", "source", "adjust"],
        )
        store.write_dataframe(
            "daily_bars",
            make_bars("002185.SZ", stock_dates, start_close=20.0, close_step=0.5),
            ["thscode", "trade_date", "source", "adjust"],
        )
        store.write_dataframe(
            "fund_daily_bars",
            make_bars("159652.SZ", etf_dates, start_close=10.0, close_step=0.2),
            ["thscode", "trade_date", "source", "adjust"],
        )
        seed_symbol(store, "002185.SZ", name="嘉元科技", asset_type="stock")
        seed_symbol(store, "159652.SZ", name="ETF Alpha", asset_type="etf")
        seed_source_status(
            store,
            "000001.SH",
            "daily",
            checked_at=datetime(2026, 8, 25, 16, 0, tzinfo=UTC),
            data_date=market_data_date,
        )
        seed_source_status(
            store,
            "885756.TI",
            "daily",
            checked_at=datetime(2026, 8, 25, 16, 0, tzinfo=UTC),
            data_date=sector_data_date,
        )
        seed_source_status(
            store,
            "002185.SZ",
            "daily",
            checked_at=datetime(2026, 8, 25, 16, 0, tzinfo=UTC),
            data_date=stock_data_date,
        )
        seed_source_status(
            store,
            "002185.SZ",
            "intraday",
            checked_at=datetime(2026, 8, 25, 16, 0, tzinfo=UTC),
            data_date=stock_data_date,
        )
        seed_source_status(
            store,
            "159652.SZ",
            "daily",
            checked_at=datetime(2026, 8, 25, 16, 0, tzinfo=UTC),
            data_date=etf_data_date,
        )
        yield store, project_root, watchlist_path, signal_path, probe_paths


def test_load_signal_artifact_detects_legacy_v0_and_infers_trade_date_from_observations(
    tmp_path,
):
    module = load_snapshot_module()
    payload = legacy_signal_report()
    path = tmp_path / "signal-v0.json"
    digest = write_json(path, payload)

    artifact = module.load_signal_artifact(path, trade_date=date(2026, 8, 25))

    assert artifact.artifact_type == "signal_scan"
    assert artifact.schema_version == 0
    assert artifact.compatibility == "legacy_unversioned"
    assert artifact.sha256 == digest
    assert artifact.content == payload


@pytest.mark.parametrize(
    "payload",
    [
        {
            "candidate_count": 0,
            "actionable_count": 0,
            "blocked_count": 0,
            "candidates": [],
        },
        {
            **legacy_signal_report(),
            "candidate_count": True,
        },
    ],
)
def test_load_signal_artifact_rejects_empty_or_malformed_legacy_roots(
    tmp_path, payload
):
    module = load_snapshot_module()
    path = tmp_path / "signal-invalid-v0.json"
    write_json(path, payload)

    with pytest.raises(ValueError, match="signal artifact"):
        module.load_signal_artifact(path, trade_date=date(2026, 8, 25))


def test_load_signal_artifact_rejects_inconsistent_or_mismatched_legacy_trade_date(
    tmp_path,
):
    module = load_snapshot_module()
    inconsistent = deepcopy(legacy_signal_report())
    inconsistent["candidates"].append(deepcopy(inconsistent["candidates"][0]))
    inconsistent["candidates"][1]["code"] = "002186.SZ"
    inconsistent["candidates"][1]["source_status"]["daily"]["observations"][0][
        "data_date"
    ] = "2026-08-24"
    inconsistent["candidate_count"] = 2
    inconsistent["actionable_count"] = 2
    inconsistent["blocked_count"] = 0
    inconsistent_path = tmp_path / "signal-inconsistent-v0.json"
    write_json(inconsistent_path, inconsistent)

    with pytest.raises(ValueError, match="trade_date"):
        module.load_signal_artifact(inconsistent_path, trade_date=date(2026, 8, 25))

    path = tmp_path / "signal-v0.json"
    write_json(path, legacy_signal_report())
    with pytest.raises(ValueError, match="trade_date"):
        module.load_signal_artifact(path, trade_date=date(2026, 8, 24))


def test_load_probe_artifact_detects_legacy_v0_as_diagnostic_only(tmp_path):
    module = load_snapshot_module()
    payload = legacy_probe_result()
    path = tmp_path / "probe-v0.json"
    digest = write_json(path, payload)

    artifact = module.load_probe_artifact(path, trade_date=date(2026, 8, 25))

    assert artifact.artifact_type == "intraday_probe"
    assert artifact.schema_version == 0
    assert artifact.compatibility == "legacy_unversioned"
    assert artifact.audit_capability == "diagnostic_only"
    assert artifact.sha256 == digest
    assert artifact.content["trade_date"] == "20260825"
    assert artifact.content == payload


def test_load_probe_artifact_v2_verifies_raw_provider_provenance(tmp_path):
    module = load_snapshot_module()
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    raw_files = {}
    provenance = {}
    for source in ("tencent", "akshare"):
        raw_path = raw_dir / f"{source}.response.json"
        content = f'{{"source":"{source}","date":"20260825"}}'.encode()
        raw_path.write_bytes(content)
        raw_files[source] = raw_path
        provenance[source] = {
            "source": source,
            "path": f"raw/{raw_path.name}",
            "sha256": "sha256:" + hashlib.sha256(content).hexdigest(),
            "endpoint": f"https://example.test/{source}",
            "request": {"code": "002185.SZ"},
            "collected_at": "2026-08-26T00:00:00+00:00",
        }
    import tools.a_share_intraday_probe as probe_module

    payload = probe_module.build_probe_artifact(
        legacy_probe_result(),
        generated_at=datetime(2026, 8, 26, tzinfo=UTC),
        raw_provenance=provenance,
    )
    path = tmp_path / "probe-v2.json"
    write_json(path, payload)

    artifact = module.load_probe_artifact(path, trade_date=date(2026, 8, 25))

    assert artifact.schema_version == 2
    assert artifact.audit_capability == "complete"

    raw_files["tencent"].write_bytes(b"tampered")
    with pytest.raises(ValueError, match="content hash"):
        module.load_probe_artifact(path, trade_date=date(2026, 8, 25))


def test_load_probe_artifact_rejects_wrong_trade_date_and_legacy_timestamp_gate(
    tmp_path,
):
    module = load_snapshot_module()
    path = tmp_path / "probe-v0.json"
    write_json(path, legacy_probe_result())

    with pytest.raises(ValueError, match="trade_date"):
        module.load_probe_artifact(path, trade_date=date(2026, 8, 24))

    artifact = module.load_probe_artifact(path, trade_date=date(2026, 8, 25))
    assert artifact.audit_capability == "diagnostic_only"


@pytest.mark.parametrize("schema_version", [0, 1])
def test_load_probe_artifact_rejects_source_trade_date_mismatch(
    tmp_path, schema_version
):
    module = load_snapshot_module()
    payload = legacy_probe_result()
    if schema_version == 1:
        payload["schema_version"] = 1
        payload["artifact_type"] = "intraday_probe"
        payload["generated_at"] = "2026-08-26T00:00:00+00:00"
    payload["sources"][0]["date"] = "20260824"
    path = tmp_path / f"probe-date-mismatch-v{schema_version}.json"
    write_json(path, payload)

    with pytest.raises(ValueError, match="date"):
        module.load_probe_artifact(path, trade_date=date(2026, 8, 25))


@pytest.mark.parametrize("schema_version", [0, 1])
def test_load_probe_artifact_rejects_fake_or_duplicate_sources_and_usable_source_mismatch(
    tmp_path, schema_version
):
    module = load_snapshot_module()
    payload = legacy_probe_result()
    if schema_version == 1:
        payload["schema_version"] = 1
        payload["artifact_type"] = "intraday_probe"
        payload["generated_at"] = "2026-08-26T00:00:00+00:00"

    fake_source = deepcopy(payload)
    fake_source["sources"][1]["source"] = "fake_vendor"
    fake_source_path = tmp_path / f"probe-fake-v{schema_version}.json"
    write_json(fake_source_path, fake_source)
    with pytest.raises(ValueError, match="source"):
        module.load_probe_artifact(fake_source_path, trade_date=date(2026, 8, 25))

    duplicate_source = deepcopy(payload)
    duplicate_source["sources"][1]["source"] = "Tencent"
    duplicate_source_path = tmp_path / f"probe-duplicate-v{schema_version}.json"
    write_json(duplicate_source_path, duplicate_source)
    with pytest.raises(ValueError, match="duplicate"):
        module.load_probe_artifact(duplicate_source_path, trade_date=date(2026, 8, 25))

    wrong_usable = deepcopy(payload)
    wrong_usable["validation"]["usable_sources"] = 1
    wrong_usable_path = tmp_path / f"probe-usable-mismatch-v{schema_version}.json"
    write_json(wrong_usable_path, wrong_usable)
    with pytest.raises(ValueError, match="usable_sources"):
        module.load_probe_artifact(wrong_usable_path, trade_date=date(2026, 8, 25))


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda payload: payload["validation"].update(
                {"status": "available", "allowed_for_signal": False}
            ),
            "allowed_for_signal",
        ),
        (
            lambda payload: payload["validation"].update(
                {"status": "conflict", "allowed_for_signal": True}
            ),
            "status",
        ),
    ],
)
def test_load_probe_artifact_rejects_forged_validation_status_or_allowed(
    tmp_path, mutate, message
):
    module = load_snapshot_module()
    payload = legacy_probe_result()
    payload["schema_version"] = 1
    payload["artifact_type"] = "intraday_probe"
    payload["generated_at"] = "2026-08-26T00:00:00+00:00"
    mutate(payload)
    path = tmp_path / "probe-forged-validation-v1.json"
    write_json(path, payload)

    with pytest.raises(ValueError, match=message):
        module.load_probe_artifact(path, trade_date=date(2026, 8, 25))


@pytest.mark.parametrize(
    "mutate",
    [
        lambda payload: payload["sources"][0].update({"quote_time": "15:00:00"}),
        lambda payload: payload["sources"][0].update({"high_time": "250000"}),
        lambda payload: payload["sources"][0].update({"low_time": "09AA00"}),
        lambda payload: payload["sources"][0]["windows"]["15m"].update(
            {"start_time": "1431"}
        ),
        lambda payload: payload["sources"][0]["windows"]["30m"].update(
            {"end_time": "240000"}
        ),
    ],
)
def test_load_probe_artifact_rejects_malformed_clock_strings(tmp_path, mutate):
    module = load_snapshot_module()
    payload = legacy_probe_result()
    payload["schema_version"] = 1
    payload["artifact_type"] = "intraday_probe"
    payload["generated_at"] = "2026-08-26T00:00:00+00:00"
    mutate(payload)
    path = tmp_path / "probe-bad-clock-v1.json"
    write_json(path, payload)

    with pytest.raises(ValueError, match="time"):
        module.load_probe_artifact(path, trade_date=date(2026, 8, 25))


@pytest.mark.parametrize(
    ("loader_name", "payload"),
    [
        (
            "load_signal_artifact",
            {
                **legacy_signal_report(),
                "schema_version": 9,
                "artifact_type": "signal_scan",
            },
        ),
        (
            "load_probe_artifact",
            {
                **legacy_probe_result(),
                "schema_version": 9,
                "artifact_type": "intraday_probe",
            },
        ),
    ],
)
def test_load_artifact_rejects_unknown_explicit_schema_version(
    tmp_path, loader_name, payload
):
    module = load_snapshot_module()
    path = tmp_path / f"{loader_name}-unknown-version.json"
    write_json(path, payload)

    loader = getattr(module, loader_name)
    with pytest.raises(ValueError, match="schema_version"):
        loader(path, trade_date=date(2026, 8, 25))


def test_load_artifact_rejects_wrong_artifact_type_and_naive_generated_at(tmp_path):
    module = load_snapshot_module()

    signal_wrong_type = {
        **legacy_signal_report(),
        "schema_version": 1,
        "artifact_type": "intraday_probe",
        "trade_date": "2026-08-25",
    }
    signal_path = tmp_path / "signal-wrong-type.json"
    write_json(signal_path, signal_wrong_type)
    with pytest.raises(ValueError, match="artifact_type"):
        module.load_signal_artifact(signal_path, trade_date=date(2026, 8, 25))

    probe_naive = {
        **legacy_probe_result(),
        "schema_version": 1,
        "artifact_type": "intraday_probe",
        "generated_at": "2026-08-26T00:00:00",
    }
    probe_path = tmp_path / "probe-naive-v1.json"
    write_json(probe_path, probe_naive)
    with pytest.raises(ValueError, match="generated_at"):
        module.load_probe_artifact(probe_path, trade_date=date(2026, 8, 25))


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda payload: payload.update({"trade_date": None}), "trade_date"),
        (lambda payload: payload.pop("trade_date"), "shape"),
        (lambda payload: payload.update({"trade_date": "20260825"}), "trade_date"),
    ],
)
def test_load_signal_artifact_rejects_null_missing_or_invalid_v1_trade_date(
    tmp_path, mutate, message
):
    module = load_snapshot_module()
    import tools.signal_scan as signal_module

    payload = signal_module.build_signal_artifact(
        legacy_signal_report(), trade_date="2026-08-25"
    )
    mutate(payload)
    path = tmp_path / "signal-bad-v1-trade-date.json"
    write_json(path, payload)

    with pytest.raises(ValueError, match=message):
        module.load_signal_artifact(path, trade_date=date(2026, 8, 25))


@pytest.mark.parametrize("schema_version", [0, 1])
def test_load_signal_artifact_rejects_unknown_or_duplicate_gate_sources(
    tmp_path, schema_version
):
    module = load_snapshot_module()
    import tools.signal_scan as signal_module

    payload = legacy_signal_report()
    if schema_version == 1:
        payload = signal_module.build_signal_artifact(payload, trade_date="2026-08-25")

    fake_daily = deepcopy(payload)
    fake_daily["candidates"][0]["source_status"]["daily"]["observations"].append(
        {
            "source": "fake_vendor",
            "status": "available",
            "checked_at": "2026-08-25T00:00:00+00:00",
            "last_success_at": "2026-08-25T00:00:00+00:00",
            "provider": None,
            "requested_adjust": None,
            "effective_adjust": None,
            "error": None,
            "data_date": "2026-08-25",
        }
    )
    fake_daily["candidates"][0]["source_status"]["daily"]["observations"][0][
        "checked_at"
    ] = "2026-08-25T00:00:00+00:00"
    fake_daily["candidates"][0]["source_status"]["daily"]["observations"][0][
        "last_success_at"
    ] = "2026-08-25T00:00:00+00:00"
    fake_daily_path = tmp_path / f"signal-fake-gate-v{schema_version}.json"
    write_json(fake_daily_path, fake_daily)
    with pytest.raises(ValueError, match="source"):
        module.load_signal_artifact(fake_daily_path, trade_date=date(2026, 8, 25))

    duplicate_intraday = deepcopy(payload)
    duplicate_intraday["candidates"][0]["source_status"]["intraday"]["observations"][1][
        "source"
    ] = "Tencent"
    duplicate_intraday["candidates"][0]["source_status"]["intraday"]["observations"][0][
        "checked_at"
    ] = "2026-08-25T00:00:00+00:00"
    duplicate_intraday["candidates"][0]["source_status"]["intraday"]["observations"][0][
        "last_success_at"
    ] = "2026-08-25T00:00:00+00:00"
    duplicate_intraday["candidates"][0]["source_status"]["intraday"]["observations"][1][
        "checked_at"
    ] = "2026-08-25T00:00:00+00:00"
    duplicate_intraday["candidates"][0]["source_status"]["intraday"]["observations"][1][
        "last_success_at"
    ] = "2026-08-25T00:00:00+00:00"
    duplicate_intraday_path = tmp_path / f"signal-duplicate-gate-v{schema_version}.json"
    write_json(duplicate_intraday_path, duplicate_intraday)
    with pytest.raises(ValueError, match="duplicate"):
        module.load_signal_artifact(
            duplicate_intraday_path, trade_date=date(2026, 8, 25)
        )


def test_load_signal_artifact_accepts_akshare_as_supplementary_daily_source(tmp_path):
    module = load_snapshot_module()
    import tools.signal_scan as signal_module

    payload = signal_module.build_signal_artifact(
        legacy_signal_report(), trade_date="2026-08-25"
    )
    payload["candidates"][0]["source_status"]["daily"]["observations"].append(
        {
            "source": "akshare",
            "status": "available",
            "checked_at": "2026-08-25T00:00:00+00:00",
            "last_success_at": "2026-08-25T00:00:00+00:00",
            "provider": "stock_zh_a_hist",
            "requested_adjust": "qfq",
            "effective_adjust": "qfq",
            "error": None,
            "data_date": "2026-08-25",
        }
    )
    path = tmp_path / "signal-akshare-supplement.json"
    write_json(path, payload)

    loaded = module.load_signal_artifact(path, trade_date=date(2026, 8, 25))

    assert (
        loaded.content["candidates"][0]["source_status"]["daily"]["observations"][-1][
            "source"
        ]
        == "akshare"
    )


def test_load_signal_artifact_accepts_akshare_as_required_daily_source(tmp_path):
    module = load_snapshot_module()
    import tools.signal_scan as signal_module

    payload = signal_module.build_signal_artifact(
        legacy_signal_report(), trade_date="2026-08-25"
    )
    daily = payload["candidates"][0]["source_status"]["daily"]
    daily["observations"] = [
        {
            "source": "akshare",
            "status": "available",
            "checked_at": "2026-08-25T00:00:00+00:00",
            "last_success_at": "2026-08-25T00:00:00+00:00",
            "provider": "stock_zh_a_hist",
            "requested_adjust": "qfq",
            "effective_adjust": "qfq",
            "error": None,
            "data_date": "2026-08-25",
        }
    ]
    daily["status"] = "available"
    daily["allowed"] = True
    daily["reason"] = "AKShare ETF fallback is available"
    path = tmp_path / "signal-akshare-required.json"
    write_json(path, payload)

    loaded = module.load_signal_artifact(path, trade_date=date(2026, 8, 25))

    assert (
        loaded.content["candidates"][0]["source_status"]["daily"]["observations"][0][
            "source"
        ]
        == "akshare"
    )


@pytest.mark.parametrize(
    ("loader_name", "payload"),
    [
        (
            "load_signal_artifact",
            {
                **legacy_signal_report(),
                "candidates": [
                    {
                        **legacy_signal_report()["candidates"][0],
                        "indicators": {
                            **legacy_signal_report()["candidates"][0]["indicators"],
                            "close": float("nan"),
                        },
                    }
                ],
            },
        ),
        (
            "load_probe_artifact",
            {
                **legacy_probe_result(),
                "sources": [
                    {**legacy_probe_result()["sources"][0], "last": float("nan")}
                ],
            },
        ),
    ],
)
def test_load_artifact_rejects_nonfinite_json_values(tmp_path, loader_name, payload):
    module = load_snapshot_module()
    path = tmp_path / f"{loader_name}-nonfinite.json"
    write_json(path, payload)

    loader = getattr(module, loader_name)
    with pytest.raises(ValueError, match="non-finite"):
        loader(path, trade_date=date(2026, 8, 25))


def test_load_v1_signal_and_probe_succeed_without_rewriting_content(tmp_path):
    module = load_snapshot_module()
    import tools.a_share_intraday_probe as probe_module
    import tools.signal_scan as signal_module

    signal_payload = signal_module.build_signal_artifact(
        legacy_signal_report(), trade_date="2026-08-25"
    )
    signal_path = tmp_path / "signal-v1.json"
    signal_digest = write_json(signal_path, signal_payload)
    signal_artifact = module.load_signal_artifact(
        signal_path, trade_date=date(2026, 8, 25)
    )
    assert signal_artifact.schema_version == 1
    assert signal_artifact.sha256 == signal_digest
    assert signal_artifact.content == signal_payload

    probe_payload = probe_module.build_probe_artifact(
        legacy_probe_result(),
        generated_at=datetime(2026, 8, 26, 0, 0, tzinfo=UTC),
    )
    probe_path = tmp_path / "probe-v1.json"
    probe_digest = write_json(probe_path, probe_payload)
    probe_artifact = module.load_probe_artifact(
        probe_path, trade_date=date(2026, 8, 25)
    )
    assert probe_artifact.schema_version == 1
    assert probe_artifact.audit_capability == "complete"
    assert probe_artifact.sha256 == probe_digest
    assert probe_artifact.content == probe_payload


def test_load_signal_artifact_accepts_valid_no_rule_match_candidate(tmp_path):
    module = load_snapshot_module()
    payload = make_signal_v1()
    candidate = payload["candidates"][0]
    candidate.update(
        {
            "classification": "reject",
            "action_strength": "delete",
            "signal_stage": "unclassified",
            "entry_band": None,
            "no_chase": True,
            "reason_codes": ["no_rule_match"],
        }
    )
    payload["actionable_count"] = 0
    payload["blocked_count"] = 0
    path = tmp_path / "signal-no-rule-match.json"
    write_json(path, payload)

    artifact = module.load_signal_artifact(path, trade_date=date(2026, 8, 25))

    assert artifact.content["candidates"][0]["signal_stage"] == "unclassified"


def test_probe_producer_round_trip_allows_quote_extrema_but_downgrades_v1_audit_capability(
    tmp_path,
):
    module = load_snapshot_module()
    import tools.a_share_intraday_probe as probe_module

    points = [
        probe_module.MinutePoint(
            time=f"{14 + ((31 + index) // 60):02d}{(31 + index) % 60:02d}00",
            price=10.0 + (0.01 * (index % 5)),
            volume=100 + index,
            amount=(100 + index) * (10.0 + (0.01 * (index % 5))),
        )
        for index in range(30)
    ]
    tencent_summary = probe_module.summarize_source(
        {
            "source": "tencent",
            "date": "20260825",
            "quote_time": "150000",
            "points": points,
            "last_price": points[-1].price,
            "prev_close": 9.8,
            "high": 10.5,
            "low": 9.5,
        },
        cumulative=False,
    )
    eastmoney_summary = probe_module.summarize_source(
        {
            "source": "akshare",
            "date": "20260825",
            "period": "trends-1m",
            "quote_time": None,
            "points": points,
            "last_price": points[-1].price,
            "prev_close": 9.8,
            "high": 10.5,
            "low": 9.5,
        },
        cumulative=False,
    )
    assert tencent_summary["high_time"] == "quote"
    assert tencent_summary["low_time"] == "quote"

    result = {
        "ok": True,
        "thscode": "002185.SZ",
        "tencent_code": "sz002185",
        "eastmoney_code": "0.002185",
        "trade_date": "20260825",
        "validation": probe_module.cross_validate(
            [tencent_summary, eastmoney_summary], expected_date="20260825"
        ),
        "sources": [tencent_summary, eastmoney_summary],
        "signal_ready": True,
    }
    payload = probe_module.build_probe_artifact(
        result, generated_at=datetime(2026, 8, 26, 0, 0, tzinfo=UTC)
    )
    path = tmp_path / "probe-quote-v1.json"
    write_json(path, payload)

    artifact = module.load_probe_artifact(path, trade_date=date(2026, 8, 25))

    assert artifact.schema_version == 1
    assert artifact.audit_capability == "diagnostic_only"
    assert artifact.content == payload


def _probe_round_trip_payload(tmp_path, module, tmp_name: str):
    """生产形状的 probe v1 载荷 + load 往返（批次 46 校验用例的底座）。"""
    import tools.a_share_intraday_probe as probe_module

    points = [
        probe_module.MinutePoint(
            time=f"{14 + ((31 + index) // 60):02d}{(31 + index) % 60:02d}00",
            price=10.0 + (0.01 * (index % 5)),
            volume=100 + index,
            amount=(100 + index) * (10.0 + (0.01 * (index % 5))),
        )
        for index in range(30)
    ]
    summaries = [
        probe_module.summarize_source(
            {
                "source": source,
                "date": "20260825",
                "quote_time": "150000",
                "points": points,
                "last_price": points[-1].price,
                "prev_close": 9.8,
                "high": 10.5,
                "low": 9.5,
            },
            cumulative=False,
        )
        for source in ("tencent", "akshare")
    ]
    result = {
        "ok": True,
        "thscode": "002185.SZ",
        "tencent_code": "sz002185",
        "eastmoney_code": "0.002185",
        "trade_date": "20260825",
        "validation": probe_module.cross_validate(summaries, expected_date="20260825"),
        "sources": summaries,
        "signal_ready": True,
    }
    payload = probe_module.build_probe_artifact(
        result, generated_at=datetime(2026, 8, 26, 0, 0, tzinfo=UTC)
    )
    path = tmp_path / tmp_name
    write_json(path, payload)
    return path


def test_load_probe_artifact_accepts_new_low_merged_windows_key(tmp_path):
    """批次 46：validation 可携带 new_low_merged_windows（可选键）。"""
    module = load_snapshot_module()
    path = _probe_round_trip_payload(tmp_path, module, "probe-merged-ok-v1.json")

    artifact = module.load_probe_artifact(path, trade_date=date(2026, 8, 25))

    assert artifact.content["validation"]["new_low_merged_windows"] == []


@pytest.mark.parametrize(
    "value",
    ["15m", {"15m": True}, [15], [None], [["15m"]]],
)
def test_load_probe_artifact_rejects_malformed_new_low_merged_windows(tmp_path, value):
    module = load_snapshot_module()
    path = _probe_round_trip_payload(tmp_path, module, "probe-merged-bad-v1.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["validation"]["new_low_merged_windows"] = value
    write_json(path, payload)

    with pytest.raises(ValueError, match="new_low_merged_windows"):
        module.load_probe_artifact(path, trade_date=date(2026, 8, 25))


def test_legacy_probe_allows_quote_extrema_and_stays_diagnostic_only(tmp_path):
    module = load_snapshot_module()
    import tools.a_share_intraday_probe as probe_module

    points = [
        probe_module.MinutePoint(
            time=f"{14 + ((31 + index) // 60):02d}{(31 + index) % 60:02d}00",
            price=10.0 + (0.01 * (index % 5)),
            volume=100 + index,
            amount=(100 + index) * (10.0 + (0.01 * (index % 5))),
        )
        for index in range(30)
    ]
    tencent_summary = probe_module.summarize_source(
        {
            "source": "tencent",
            "date": "20260825",
            "quote_time": "150000",
            "points": points,
            "last_price": points[-1].price,
            "prev_close": 9.8,
            "high": 10.5,
            "low": 9.5,
        },
        cumulative=False,
    )
    eastmoney_summary = probe_module.summarize_source(
        {
            "source": "akshare",
            "date": "20260825",
            "period": "trends-1m",
            "quote_time": None,
            "points": points,
            "last_price": points[-1].price,
            "prev_close": 9.8,
            "high": 10.5,
            "low": 9.5,
        },
        cumulative=False,
    )
    result = {
        "ok": True,
        "thscode": "002185.SZ",
        "tencent_code": "sz002185",
        "eastmoney_code": "0.002185",
        "trade_date": "20260825",
        "validation": probe_module.cross_validate(
            [tencent_summary, eastmoney_summary], expected_date="20260825"
        ),
        "sources": [tencent_summary, eastmoney_summary],
        "signal_ready": True,
    }
    path = tmp_path / "probe-quote-v0.json"
    write_json(path, result)

    artifact = module.load_probe_artifact(path, trade_date=date(2026, 8, 25))

    assert artifact.schema_version == 0
    assert artifact.audit_capability == "diagnostic_only"
    assert artifact.content == result


def test_signal_producer_write_and_loader_round_trip_requires_trade_date(tmp_path):
    module = load_snapshot_module()
    import tools.signal_scan as signal_module

    payload = signal_module.build_signal_artifact(
        legacy_signal_report(), trade_date="2026-08-25"
    )
    path = tmp_path / "signal-producer-roundtrip.json"
    digest = write_json(path, payload)

    artifact = module.load_signal_artifact(path, trade_date=date(2026, 8, 25))

    assert artifact.schema_version == 1
    assert artifact.sha256 == digest
    assert artifact.content == payload


def test_build_report_snapshot_root_contract_and_preserves_candidate_payload(tmp_path):
    module = load_snapshot_module()
    signal_payload = make_signal_v1()
    probe_payload = make_probe_v1()
    market_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    sector_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    stock_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    etf_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    with seeded_snapshot_context(
        tmp_path,
        market_dates=market_dates,
        sector_dates=sector_dates,
        stock_dates=stock_dates,
        etf_dates=etf_dates,
        market_data_date=None,
        sector_data_date="2026-08-25",
        stock_data_date="2026-08-25",
        etf_data_date="2026-08-25",
        signal_payload=signal_payload,
        probe_payloads=[probe_payload],
    ) as (store, project_root, watchlist_path, signal_path, probe_paths):
        snapshot = module.build_report_snapshot(
            store,
            project_root=project_root,
            trade_date=date(2026, 8, 25),
            generated_at=datetime(2026, 8, 26, 7, 10, tzinfo=UTC),
            watchlist_path=watchlist_path,
            signal_path=signal_path,
            probe_paths=probe_paths,
        )

        payload = snapshot.to_dict()
        assert payload["schema_version"] == 1
        assert payload["inputs"]["project_root"] == "<project>"
        assert payload["trade_date"] == "2026-08-25"
        assert payload["generated_at"].endswith("+00:00")
        assert payload["review"] == {
            "status": "not_available",
            "review_id": None,
            "reason_codes": ["review_artifact_missing"],
            "missed_signals": [],
            "false_positives": [],
        }
        assert payload["market_state"]["verified"] is False
        assert payload["market_state"]["state"] in {
            "trend",
            "range",
            "weak",
            "unavailable",
        }
        assert payload["market_state"]["indicators"]["close"] is not None
        sector_rows = [
            row for rows in payload["sector_rotation"].values() for row in rows
        ]
        assert sector_rows
        assert sector_rows[0]["code"]
        assert payload["opportunity_pool"]["candidate_count"] == 1
        assert (
            payload["opportunity_pool"]["candidates"][0]["classification"]
            == "watch_only"
        )
        watchlist = {row["code"]: row for row in payload["fixed_watchlist"]}
        assert "000001.SH" not in watchlist
        assert "885756.TI" not in watchlist
        assert watchlist["002185.SZ"]["name"] == "嘉元科技"
        assert watchlist["002185.SZ"]["groups"] == ["group_a", "group_b"]
        assert watchlist["600183.SH"]["name"] == "600183.SH"
        assert watchlist["159652.SZ"]["asset_type"] == "etf"
        assert "signal.json" not in payload["inputs"]["signal_artifact"]["path"]
        assert "watchlist.yaml" not in payload["inputs"]["watchlist_path"]["path"]
        assert "snapshot.duckdb" not in payload["inputs"]["database"]["path"]
        assert json.dumps(payload, ensure_ascii=False, allow_nan=False)

        signal_payload["candidates"][0]["classification"] = "reject"
        signal_payload["candidates"][0]["reason_codes"] = ["mutated"]
        assert (
            snapshot.to_dict()["opportunity_pool"]["candidates"][0]["classification"]
            == "watch_only"
        )


def test_build_report_snapshot_uses_akshare_for_etf_watchlist_when_hithink_is_unavailable(
    tmp_path,
):
    module = load_snapshot_module()
    market_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    sector_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    stock_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    etf_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    with seeded_snapshot_context(
        tmp_path,
        market_dates=market_dates,
        sector_dates=sector_dates,
        stock_dates=stock_dates,
        etf_dates=etf_dates,
        market_data_date="2026-08-25",
        sector_data_date="2026-08-25",
        stock_data_date="2026-08-25",
        etf_data_date=None,
        signal_payload=None,
        probe_payloads=[],
    ) as (store, project_root, watchlist_path, signal_path, probe_paths):
        store.write_dataframe(
            "fund_daily_bars",
            make_bars(
                "159652.SZ",
                etf_dates,
                start_close=10.0,
                close_step=0.2,
                source="akshare",
                adjust="qfq",
            ),
            ["thscode", "trade_date", "source", "adjust"],
        )
        checked_at = datetime(2026, 8, 25, 16, 0, tzinfo=UTC)
        store.write_source_status(
            "159652.SZ",
            "daily_history",
            observe(
                "hithink",
                ok=False,
                checked_at=checked_at,
                data_date=None,
                error_message="FUYAO_3004",
            ),
        )
        seed_source_status(
            store,
            "159652.SZ",
            "daily_history",
            checked_at=checked_at,
            data_date="2026-08-25",
            source="akshare",
            requested_adjust="qfq",
            effective_adjust="qfq",
        )

        snapshot = module.build_report_snapshot(
            store,
            project_root=project_root,
            trade_date=date(2026, 8, 25),
            generated_at=datetime(2026, 8, 26, 7, 10, tzinfo=UTC),
            watchlist_path=watchlist_path,
            signal_path=signal_path,
            probe_paths=probe_paths,
        ).to_dict()

    etf_row = next(
        row for row in snapshot["fixed_watchlist"] if row["code"] == "159652.SZ"
    )
    assert etf_row["source"] == "akshare"
    assert etf_row["data_date"] == "2026-08-25"
    assert etf_row["watch_status"] != "unavailable"
    assert (
        snapshot["data_integrity"]["source_gates"]["watchlist:159652.SZ:daily"][
            "allowed"
        ]
        is True
    )
    assert "market_state" not in snapshot["data_integrity"]["blocked_sections"]


def test_build_report_snapshot_embeds_latest_applicable_historical_review_summary(
    tmp_path,
):
    module = load_snapshot_module()
    signal_payload = make_signal_v1()
    probe_payload = make_probe_v1()
    market_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    sector_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    stock_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    etf_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    project_root = tmp_path / "project"
    with seeded_snapshot_context(
        tmp_path,
        market_dates=market_dates,
        sector_dates=sector_dates,
        stock_dates=stock_dates,
        etf_dates=etf_dates,
        market_data_date="2026-08-25",
        sector_data_date="2026-08-25",
        stock_data_date="2026-08-25",
        etf_data_date="2026-08-25",
        signal_payload=signal_payload,
        probe_payloads=[probe_payload],
        project_root=project_root,
    ) as (store, seeded_project_root, watchlist_path, signal_path, probe_paths):
        older_payload = make_review_payload(
            review_id="review-older",
            report_id="2026-08-23-close-older",
            signal_trade_date="2026-08-23",
            review_date="2026-08-24",
            evaluation_horizon_trading_days=2,
            missed_signals=["000001.SH"],
            false_positives=[],
        )
        latest_payload = make_review_payload(
            review_id="review-latest",
            report_id="2026-08-24-close-latest",
            signal_trade_date="2026-08-24",
            review_date="2026-08-25",
            evaluation_horizon_trading_days=3,
            missed_signals=["002185.SZ"],
            false_positives=["600183.SH"],
            summary={
                "total_count": 4,
                "confirmed_count": 1,
                "missed_count": 1,
                "not_missed_count": 1,
                "false_positive_count": 1,
                "pending_count": 0,
                "ambiguous_count": 1,
                "blocked_count": 0,
                "execution_error_count": 2,
            },
        )
        future_payload = make_review_payload(
            review_id="review-future",
            report_id="2026-08-25-close-future",
            signal_trade_date="2026-08-25",
            review_date="2026-08-26",
            evaluation_horizon_trading_days=1,
            missed_signals=[],
            false_positives=["159652.SZ"],
        )
        write_review_bundle(
            seeded_project_root, "data/reviews/review-older.json", older_payload
        )
        write_review_bundle(
            seeded_project_root, "data/reviews/review-latest.json", latest_payload
        )
        write_review_bundle(
            seeded_project_root, "data/reviews/review-future.json", future_payload
        )
        index_daily_review_from_payload(
            store,
            payload=older_payload,
            relative_json_path="data/reviews/review-older.json",
        )
        index_daily_review_from_payload(
            store,
            payload=latest_payload,
            relative_json_path="data/reviews/review-latest.json",
        )
        index_daily_review_from_payload(
            store,
            payload=future_payload,
            relative_json_path="data/reviews/review-future.json",
        )

        snapshot = module.build_report_snapshot(
            store,
            project_root=seeded_project_root,
            trade_date=date(2026, 8, 25),
            generated_at=datetime(2026, 8, 26, 7, 10, tzinfo=UTC),
            watchlist_path=watchlist_path,
            signal_path=signal_path,
            probe_paths=probe_paths,
        )

        assert snapshot.to_dict()["review"] == {
            "status": "available",
            "review_id": "review-latest",
            "review_date": "2026-08-25",
            "evaluation_horizon_trading_days": 3,
            "summary": latest_payload["summary"],
            "missed_signals": ["002185.SZ"],
            "false_positives": ["600183.SH"],
            "reason_codes": [],
        }


@pytest.mark.parametrize(
    ("label", "relative_json_path", "payload", "expected_reason"),
    [
        (
            "missing_file",
            "data/reviews/review-missing.json",
            None,
            "review_artifact_missing",
        ),
        (
            "schema_mismatch",
            "data/reviews/review-schema-mismatch.json",
            {
                **make_review_payload(
                    review_id="review-schema-mismatch",
                    report_id="2026-08-24-close-schema-mismatch",
                    signal_trade_date="2026-08-24",
                    review_date="2026-08-25",
                    evaluation_horizon_trading_days=2,
                    missed_signals=["002185.SZ"],
                    false_positives=[],
                ),
                "summary": {
                    "total_count": 1,
                    "confirmed_count": 0,
                    "missed_count": 2,
                    "not_missed_count": 0,
                    "false_positive_count": 0,
                    "pending_count": 0,
                    "ambiguous_count": 0,
                    "blocked_count": 0,
                    "execution_error_count": 1,
                },
            },
            "review_schema_mismatch",
        ),
        (
            "not_historical",
            "data/reviews/review-not-historical.json",
            make_review_payload(
                review_id="review-not-historical",
                report_id="2026-08-25-close-not-historical",
                signal_trade_date="2026-08-25",
                review_date="2026-08-25",
                evaluation_horizon_trading_days=1,
                missed_signals=[],
                false_positives=["159652.SZ"],
            ),
            "review_artifact_not_applicable",
        ),
        (
            "research_only_false",
            "data/reviews/review-research-only-false.json",
            {
                **make_review_payload(
                    review_id="review-research-only-false",
                    report_id="2026-08-24-close-research-only-false",
                    signal_trade_date="2026-08-24",
                    review_date="2026-08-25",
                    evaluation_horizon_trading_days=2,
                    missed_signals=["002185.SZ"],
                    false_positives=[],
                ),
                "research_only": False,
            },
            "review_schema_mismatch",
        ),
    ],
)
def test_build_report_snapshot_review_fails_closed_without_leaking_paths(
    tmp_path,
    label,
    relative_json_path,
    payload,
    expected_reason,
):
    module = load_snapshot_module()
    signal_payload = make_signal_v1()
    probe_payload = make_probe_v1()
    market_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    sector_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    stock_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    etf_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    project_root = tmp_path / f"project-{label}"
    with seeded_snapshot_context(
        tmp_path,
        market_dates=market_dates,
        sector_dates=sector_dates,
        stock_dates=stock_dates,
        etf_dates=etf_dates,
        market_data_date="2026-08-25",
        sector_data_date="2026-08-25",
        stock_data_date="2026-08-25",
        etf_data_date="2026-08-25",
        signal_payload=signal_payload,
        probe_payloads=[probe_payload],
        project_root=project_root,
    ) as (store, seeded_project_root, watchlist_path, signal_path, probe_paths):
        review_payload = payload or make_review_payload(
            review_id=f"review-{label}",
            report_id=f"2026-08-24-close-{label}",
            signal_trade_date="2026-08-24",
            review_date="2026-08-25",
            evaluation_horizon_trading_days=1,
            missed_signals=[],
            false_positives=[],
        )
        if payload is not None:
            write_review_bundle(seeded_project_root, relative_json_path, review_payload)
        index_daily_review_from_payload(
            store, payload=review_payload, relative_json_path=relative_json_path
        )

        snapshot = module.build_report_snapshot(
            store,
            project_root=seeded_project_root,
            trade_date=date(2026, 8, 25),
            generated_at=datetime(2026, 8, 26, 7, 10, tzinfo=UTC),
            watchlist_path=watchlist_path,
            signal_path=signal_path,
            probe_paths=probe_paths,
        )

        payload_dict = snapshot.to_dict()
        assert payload_dict["review"] == {
            "status": "not_available",
            "review_id": None,
            "reason_codes": [expected_reason],
            "missed_signals": [],
            "false_positives": [],
        }
        assert str(seeded_project_root) not in json.dumps(
            payload_dict, ensure_ascii=False
        )


def test_build_report_snapshot_review_rejects_invalid_index_path_without_leaking_absolute_path(
    tmp_path,
):
    module = load_snapshot_module()
    signal_payload = make_signal_v1()
    probe_payload = make_probe_v1()
    market_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    sector_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    stock_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    etf_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    project_root = tmp_path / "project-invalid-path"
    absolute_json_path = (tmp_path / "outside-review.json").resolve()
    write_json(
        absolute_json_path,
        make_review_payload(
            review_id="review-invalid-path",
            report_id="2026-08-24-close-invalid-path",
            signal_trade_date="2026-08-24",
            review_date="2026-08-25",
            evaluation_horizon_trading_days=1,
            missed_signals=["002185.SZ"],
            false_positives=[],
        ),
    )
    absolute_json_path.with_suffix(".md").write_text("# review\n", encoding="utf-8")
    with seeded_snapshot_context(
        tmp_path,
        market_dates=market_dates,
        sector_dates=sector_dates,
        stock_dates=stock_dates,
        etf_dates=etf_dates,
        market_data_date="2026-08-25",
        sector_data_date="2026-08-25",
        stock_data_date="2026-08-25",
        etf_data_date="2026-08-25",
        signal_payload=signal_payload,
        probe_payloads=[probe_payload],
        project_root=project_root,
    ) as (store, seeded_project_root, watchlist_path, signal_path, probe_paths):
        store.connection.execute(
            """INSERT INTO daily_reviews
            (review_id, report_id, review_date, evaluation_horizon_trading_days, confirmed_count,
             missed_count, false_positive_count, pending_count, ambiguous_count, blocked_count,
             json_path, markdown_path)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                "review-invalid-path",
                "2026-08-24-close-invalid-path",
                date(2026, 8, 25),
                1,
                0,
                1,
                0,
                0,
                0,
                0,
                str(absolute_json_path),
                str(absolute_json_path.with_suffix(".md")),
            ],
        )

        snapshot = module.build_report_snapshot(
            store,
            project_root=seeded_project_root,
            trade_date=date(2026, 8, 25),
            generated_at=datetime(2026, 8, 26, 7, 10, tzinfo=UTC),
            watchlist_path=watchlist_path,
            signal_path=signal_path,
            probe_paths=probe_paths,
        )

        payload_dict = snapshot.to_dict()
        assert payload_dict["review"] == {
            "status": "not_available",
            "review_id": None,
            "reason_codes": ["review_artifact_missing"],
            "missed_signals": [],
            "false_positives": [],
        }
        assert str(absolute_json_path) not in json.dumps(
            payload_dict, ensure_ascii=False
        )
        assert str(seeded_project_root) not in json.dumps(
            payload_dict, ensure_ascii=False
        )


def test_build_report_snapshot_marks_unverified_market_state_and_keeps_exact_trade_date(
    tmp_path,
):
    module = load_snapshot_module()
    signal_payload = make_signal_v1()
    probe_payload = make_probe_v1()
    market_dates = [date(2026, 8, 24), date(2026, 8, 26)]
    sector_dates = [date(2026, 8, 16) + timedelta(days=index) for index in range(10)]
    stock_dates = [date(2026, 8, 16) + timedelta(days=index) for index in range(10)]
    etf_dates = [date(2026, 8, 16) + timedelta(days=index) for index in range(10)]
    with seeded_snapshot_context(
        tmp_path,
        market_dates=market_dates,
        sector_dates=sector_dates,
        stock_dates=stock_dates,
        etf_dates=etf_dates,
        market_data_date="2026-08-25",
        sector_data_date="2026-08-25",
        stock_data_date="2026-08-25",
        etf_data_date="2026-08-25",
        signal_payload=signal_payload,
        probe_payloads=[probe_payload],
    ) as (store, project_root, watchlist_path, signal_path, probe_paths):
        snapshot = module.build_report_snapshot(
            store,
            project_root=project_root,
            trade_date=date(2026, 8, 25),
            generated_at=datetime(2026, 8, 26, 7, 10, tzinfo=UTC),
            watchlist_path=watchlist_path,
            signal_path=signal_path,
            probe_paths=probe_paths,
        )

        payload = snapshot.to_dict()
        assert payload["market_state"]["state"] == "unavailable"
        assert payload["market_state"]["data_date"] is None
        assert "exact_trade_date_missing" in payload["market_state"]["reason_codes"]
        assert payload["sector_rotation"]["unavailable"][0]["stage"] == "unavailable"
        assert (
            "benchmark_missing"
            in payload["sector_rotation"]["unavailable"][0]["reason_codes"]
        )


def test_build_report_snapshot_keeps_exact_market_row_but_marks_missing_provenance_unverified(
    tmp_path,
):
    module = load_snapshot_module()
    signal_payload = make_signal_v1()
    probe_payload = make_probe_v1()
    market_dates = [date(2026, 8, 24), date(2026, 8, 25), date(2026, 8, 26)]
    sector_dates = [date(2026, 8, 24), date(2026, 8, 25), date(2026, 8, 26)]
    stock_dates = [date(2026, 8, 24), date(2026, 8, 25), date(2026, 8, 26)]
    etf_dates = [date(2026, 8, 24), date(2026, 8, 25), date(2026, 8, 26)]
    with seeded_snapshot_context(
        tmp_path,
        market_dates=market_dates,
        sector_dates=sector_dates,
        stock_dates=stock_dates,
        etf_dates=etf_dates,
        market_data_date=None,
        sector_data_date="2026-08-25",
        stock_data_date="2026-08-25",
        etf_data_date="2026-08-25",
        signal_payload=signal_payload,
        probe_payloads=[probe_payload],
    ) as (store, project_root, watchlist_path, signal_path, probe_paths):
        snapshot = module.build_report_snapshot(
            store,
            project_root=project_root,
            trade_date=date(2026, 8, 25),
            generated_at=datetime(2026, 8, 26, 7, 10, tzinfo=UTC),
            watchlist_path=watchlist_path,
            signal_path=signal_path,
            probe_paths=probe_paths,
        )

        payload = snapshot.to_dict()
        assert payload["market_state"]["data_date"] == "2026-08-25"
        assert payload["market_state"]["verified"] is False
        assert "source_gate_unverified" in payload["market_state"]["reason_codes"]
        assert (
            "source data_date provenance is missing or inconsistent"
            in payload["data_integrity"]["source_gates"]["market:000001.SH:daily"][
                "reason"
            ]
        )


def test_build_report_snapshot_marks_sector_warmup_missing_as_unavailable(tmp_path):
    module = load_snapshot_module()
    signal_payload = make_signal_v1()
    probe_payload = make_probe_v1()
    market_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    sector_dates = [date(2026, 8, 16) + timedelta(days=index) for index in range(10)]
    stock_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    etf_dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    with seeded_snapshot_context(
        tmp_path,
        market_dates=market_dates,
        sector_dates=sector_dates,
        stock_dates=stock_dates,
        etf_dates=etf_dates,
        market_data_date="2026-08-25",
        sector_data_date="2026-08-25",
        stock_data_date="2026-08-25",
        etf_data_date="2026-08-25",
        signal_payload=signal_payload,
        probe_payloads=[probe_payload],
    ) as (store, project_root, watchlist_path, signal_path, probe_paths):
        snapshot = module.build_report_snapshot(
            store,
            project_root=project_root,
            trade_date=date(2026, 8, 25),
            generated_at=datetime(2026, 8, 26, 7, 10, tzinfo=UTC),
            watchlist_path=watchlist_path,
            signal_path=signal_path,
            probe_paths=probe_paths,
        )

        payload = snapshot.to_dict()
        assert payload["sector_rotation"]["unavailable"][0]["stage"] == "unavailable"
        assert (
            "warmup_missing"
            in payload["sector_rotation"]["unavailable"][0]["reason_codes"]
        )


def test_build_report_snapshot_uses_trade_date_aligned_benchmark_close_for_relative_strength(
    tmp_path,
):
    module = load_snapshot_module()
    signal_payload = make_signal_v1()
    probe_payload = make_probe_v1()
    target_date = date(2026, 8, 25)
    sector_dates = [date(2026, 8, 1) + timedelta(days=index) for index in range(25)]
    benchmark_dates = [
        date(2026, 7, 31) + timedelta(days=index) for index in range(24)
    ] + [target_date]
    stock_dates = [date(2026, 8, 1) + timedelta(days=index) for index in range(25)]
    etf_dates = [date(2026, 8, 1) + timedelta(days=index) for index in range(25)]
    with seeded_snapshot_context(
        tmp_path,
        market_dates=benchmark_dates,
        sector_dates=sector_dates,
        stock_dates=stock_dates,
        etf_dates=etf_dates,
        market_data_date="2026-08-25",
        sector_data_date="2026-08-25",
        stock_data_date="2026-08-25",
        etf_data_date="2026-08-25",
        signal_payload=signal_payload,
        probe_payloads=[probe_payload],
    ) as (store, project_root, watchlist_path, signal_path, probe_paths):
        snapshot = module.build_report_snapshot(
            store,
            project_root=project_root,
            trade_date=target_date,
            generated_at=datetime(2026, 8, 26, 7, 10, tzinfo=UTC),
            watchlist_path=watchlist_path,
            signal_path=signal_path,
            probe_paths=probe_paths,
        )

        payload = snapshot.to_dict()
        sector_rows = [
            row for rows in payload["sector_rotation"].values() for row in rows
        ]
        assert sector_rows
        row = sector_rows[0]
        benchmark_frame = store.connection.execute(
            """
            SELECT trade_date, close, volume
            FROM index_daily_bars
            WHERE thscode = ? AND source = ? AND adjust = ? AND trade_date <= ?
            ORDER BY trade_date
            """,
            ["000001.SH", "hithink", "forward", target_date],
        ).fetchdf()
        sector_frame = store.connection.execute(
            """
            SELECT trade_date, close, volume
            FROM index_daily_bars
            WHERE thscode = ? AND source = ? AND adjust = ? AND trade_date <= ?
            ORDER BY trade_date
            """,
            ["885756.TI", "hithink", "forward", target_date],
        ).fetchdf()
        merged = sector_frame.merge(
            benchmark_frame.rename(columns={"close": "benchmark_close"}),
            on="trade_date",
            how="left",
            suffixes=("", "_benchmark"),
        )
        merged = merged.assign(
            close=merged["close"].astype(float),
            benchmark_close=merged["benchmark_close"].astype(float),
        )
        expected = module.build_features(merged.copy()).iloc[-1]["relative_strength"]
        assert row["indicators"]["relative_strength"] == pytest.approx(
            float(expected), rel=1e-6
        )


def test_build_report_snapshot_without_signal_records_missing_artifact(tmp_path):
    module = load_snapshot_module()
    probe_payload = make_probe_v1()
    dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]
    with seeded_snapshot_context(
        tmp_path,
        market_dates=dates,
        sector_dates=dates,
        stock_dates=dates,
        etf_dates=dates,
        market_data_date="2026-08-25",
        sector_data_date="2026-08-25",
        stock_data_date="2026-08-25",
        etf_data_date="2026-08-25",
        signal_payload=None,
        probe_payloads=[probe_payload],
    ) as (store, project_root, watchlist_path, signal_path, probe_paths):
        snapshot = module.build_report_snapshot(
            store,
            project_root=project_root,
            trade_date=date(2026, 8, 25),
            generated_at=datetime(2026, 8, 26, 7, 10, tzinfo=UTC),
            watchlist_path=watchlist_path,
            signal_path=signal_path,
            probe_paths=probe_paths,
        )

        payload = snapshot.to_dict()
        assert payload["data_integrity"]["status"] == "blocked"
        assert "signal_artifact_missing" in payload["data_integrity"]["reason_codes"]
        assert payload["opportunity_pool"] == {
            "candidate_count": 0,
            "actionable_count": 0,
            "blocked_count": 0,
            "candidates": [],
        }


def test_build_report_snapshot_keeps_external_paths_private_and_avoids_adapters(
    tmp_path, monkeypatch
):
    module = load_snapshot_module()
    signal_payload = make_signal_v1()
    probe_payload = make_probe_v1()
    dates = [date(2026, 6, 22) + timedelta(days=index) for index in range(65)]

    def boom(*_args, **_kwargs):
        raise AssertionError("adapter/network path should not be reached")

    monkeypatch.setattr("socket.socket", boom)
    monkeypatch.setattr("urllib.request.urlopen", boom, raising=False)
    import tools.a_share_intraday_probe as probe_module

    monkeypatch.setattr(probe_module, "fetch_tencent", boom)
    monkeypatch.setattr(probe_module, "fetch_eastmoney", boom)

    with seeded_snapshot_context(
        tmp_path,
        market_dates=dates,
        sector_dates=dates,
        stock_dates=dates,
        etf_dates=dates,
        market_data_date="2026-08-25",
        sector_data_date="2026-08-25",
        stock_data_date="2026-08-25",
        etf_data_date="2026-08-25",
        signal_payload=signal_payload,
        probe_payloads=[probe_payload],
    ) as (store, project_root, watchlist_path, signal_path, probe_paths):
        snapshot = module.build_report_snapshot(
            store,
            project_root=project_root,
            trade_date=date(2026, 8, 25),
            generated_at=datetime(2026, 8, 26, 7, 10, tzinfo=UTC),
            watchlist_path=watchlist_path,
            signal_path=signal_path,
            probe_paths=probe_paths,
        )

        payload = snapshot.to_dict()
        serialized = json.dumps(payload, ensure_ascii=False)
        assert str(tmp_path) not in serialized
        assert payload["inputs"]["database"]["path"].startswith("external/")
        assert payload["inputs"]["watchlist_path"]["path"].startswith("external/")
        assert payload["inputs"]["signal_artifact"]["path"].startswith("external/")
        assert payload["inputs"]["probe_artifacts"][0]["path"].startswith("external/")
        assert payload["inputs"]["signal_artifact"]["sha256"]
        assert payload["inputs"]["probe_artifacts"][0]["content"]["schema_version"] == 1


def test_build_sector_rotation_puts_repair_watch_in_repairing_not_leading(
    tmp_path, monkeypatch
):
    from panfeng.reports import snapshot as module

    dates = [date(2026, 8, 1) + timedelta(days=i) for i in range(25)]
    with seeded_snapshot_context(
        tmp_path,
        market_dates=dates,
        sector_dates=dates,
        stock_dates=dates,
        etf_dates=dates,
        market_data_date="2026-08-25",
        sector_data_date="2026-08-25",
        stock_data_date="2026-08-25",
        etf_data_date="2026-08-25",
        signal_payload={"candidates": []},
        probe_payloads=[],
    ) as (store, _project_root, _watchlist_path, _signal_path, _probe_paths):
        monkeypatch.setattr(
            module,
            "_sector_row_from_frame",
            lambda **kwargs: {
                "code": kwargs["thscode"],
                "name": kwargs["name"],
                "stage": "repair_watch",
                "verified": True,
                "data_date": "2026-08-25",
                "source": "hithink",
                "checked_at": None,
                "last_success_at": None,
                "indicators": {},
                "reason_codes": (),
            },
        )
        sector_rows, _gates, _section = module._build_sector_rotation(
            store,
            trade_date=date(2026, 8, 25),
            watchlist_payload={"sector_indices": ["885756.TI"]},
        )
        assert sector_rows["leading"] == ()
        assert len(sector_rows["repairing"]) == 1
        assert sector_rows["repairing"][0]["stage"] == "repair_watch"
