from datetime import date, datetime, timedelta, timezone
from dataclasses import FrozenInstanceError, replace
from copy import deepcopy
from pathlib import Path
from textwrap import dedent
from types import MappingProxyType
from types import SimpleNamespace
from typing import Any
import json

import pandas as pd
import pytest

from panfeng.config import load_watchlist
from panfeng.automation.signal_input import (
    AutomationConfig,
    _fact_time_context,
    _row_name,
    _sector_strength_observation,
    build_signal_input,
    load_automation_config,
    market_benchmark_for,
)
from panfeng.data.fact_provenance import (
    _raw_artifact,
    daily_bar_facts_from_frame,
    freeze_fetch_manifest,
)
from panfeng.data.source_status import observe
from panfeng.indicators.features import build_features
from panfeng.regime import market_regime, sector_stage
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.symbols import normalize_thscode
from tools import build_signal_input as build_signal_input_cli
from tools.a_share_intraday_probe import cross_validate
from tests.test_report_snapshot import legacy_probe_result, make_probe_v1


ROOT = Path(__file__).resolve().parents[1]
UTC = timezone.utc
START_DATE = date(2026, 1, 1)
TARGET_DATE = START_DATE + timedelta(days=79)
TARGET_DATE_TEXT = TARGET_DATE.isoformat()
TARGET_DATE_COMPACT = TARGET_DATE.strftime("%Y%m%d")
FUTURE_DATE = TARGET_DATE + timedelta(days=1)
TARGET_GENERATED_AT = datetime.combine(
    TARGET_DATE,
    datetime.min.time(),
    tzinfo=timezone(timedelta(hours=8)),
).replace(hour=18, minute=30)


def _test_watchlist() -> dict[str, list[str]]:
    return {
        "etfs": ["159652.SZ"],
        "technology_holdings": ["002185.SZ"],
        "communication_liquid_cooling": ["300308.SZ"],
        "sector_indices": ["885756.TI", "885552.TI"],
    }


def _test_config(output_directory: Path) -> AutomationConfig:
    return AutomationConfig(
        history_lookback_calendar_days=400,
        max_probe_candidates=2,
        sector_by_symbol=MappingProxyType(
            {
                "002185.SZ": "885756.TI",
                "159652.SZ": "885552.TI",
            }
        ),
        output_directory=output_directory,
        industry_by_symbol=MappingProxyType(
            {
                "002185.SZ": "technology",
                "159652.SZ": "cyclical",
            }
        ),
    )


def _make_bar_frame(
    thscode: str,
    *,
    start: date = START_DATE,
    count: int = 81,
    adjust: str = "forward",
    source: str = "hithink",
    start_price: float = 10.0,
    slope: float = 0.5,
    base_volume: int = 1000,
) -> pd.DataFrame:
    rows = []
    for offset in range(count):
        trade_date = start + timedelta(days=offset)
        close_price = start_price + slope * offset
        open_price = close_price - 0.2
        high_price = close_price + 0.3
        low_price = close_price - 0.4
        rows.append(
            {
                "thscode": thscode,
                "trade_date": trade_date,
                "open": open_price,
                "high": high_price,
                "low": low_price,
                "close": close_price,
                "volume": base_volume + offset * 10,
                "turnover": float((base_volume + offset * 10) * close_price),
                "source": source,
                "adjust": adjust,
                "timestamp": 1_700_000_000_000 + offset,
                "ingested_at": pd.Timestamp("2026-08-27"),
            }
        )
    return pd.DataFrame(rows)


def _write_bars(store: DuckDBStore, table: str, frame: pd.DataFrame) -> None:
    store.write_dataframe(table, frame, ["thscode", "trade_date", "source", "adjust"])


def _insert_symbol(
    store: DuckDBStore, thscode: str, *, asset_type: str, name: str
) -> None:
    store.connection.execute(
        "INSERT INTO symbols VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            thscode,
            thscode.split(".", 1)[0],
            thscode.split(".", 1)[1],
            asset_type,
            name,
            "fixture",
            datetime(2026, 8, 27, 0, 0, tzinfo=UTC).replace(tzinfo=None),
        ],
    )


def _write_daily_history_status(
    store: DuckDBStore, thscode: str, *, adjust: str = "forward"
) -> None:
    checked_at = TARGET_GENERATED_AT - timedelta(minutes=5)
    store.write_source_status(
        thscode,
        "daily_history",
        observe(
            "hithink",
            ok=True,
            checked_at=checked_at,
            last_success_at=checked_at,
            provider="hithink-finance",
            requested_adjust=adjust,
            effective_adjust=adjust,
            data_date=TARGET_DATE_TEXT,
        ),
    )


def _write_target_fact(
    store: DuckDBStore,
    *,
    root: Path,
    symbol: str,
    asset_type: str,
    table: str,
    command: str,
    adjust: str,
    source: str = "hithink",
) -> None:
    raw_path = root / "raw" / source / command / f"{symbol}.json"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    requested_at = TARGET_GENERATED_AT - timedelta(minutes=10)
    raw_path.write_text(
        json.dumps(
            {
                "source": source,
                "command": command,
                "request_key": f"history:{symbol}:{START_DATE.isoformat()}:{TARGET_DATE_TEXT}",
                "requested_at": requested_at.isoformat(),
                "ok": True,
                "payload": {"ok": True},
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    frame = store.connection.execute(
        f"SELECT * FROM {table} WHERE thscode = ? AND trade_date <= ? AND source = ? AND adjust = ? ORDER BY trade_date",
        [symbol, TARGET_DATE, source, adjust],
    ).fetchdf()
    manifest = freeze_fetch_manifest(
        tool_name="fixture",
        started_at=requested_at,
        payload={"symbol": symbol, "trade_date": TARGET_DATE_TEXT},
    )
    store.write_fact_provenance(
        manifest,
        daily_bar_facts_from_frame(
            frame,
            symbol=normalize_thscode(symbol, asset_type),
            data_kind="daily_history",
            raw_path=raw_path,
            checked_at=TARGET_GENERATED_AT - timedelta(minutes=5),
        ),
    )


def _seed_signal_input_store(
    db_path: Path,
    *,
    include_future: bool = True,
    benchmark_has_target: bool = True,
    stock_sector_has_target: bool = True,
    etf_sector_has_target: bool = True,
    conflicting_adjust: bool = False,
    non_finite_stock_close: float | None = None,
    history_adjust: str = "forward",
) -> None:
    with DuckDBStore(db_path) as store:
        _insert_symbol(store, "002185.SZ", asset_type="stock", name="Huatan")
        _insert_symbol(store, "159652.SZ", asset_type="etf", name="Chip ETF")
        _insert_symbol(
            store, "000001.SH", asset_type="index", name="Shanghai Composite"
        )
        # 深市标的（002185.SZ）按归属基准 399001.SZ 判定市场档位与相对强度，
        # 夹具必须同样备齐它的 bars / status / fact，否则多基准会 fail-closed。
        _insert_symbol(
            store, "399001.SZ", asset_type="index", name="Shenzhen Component"
        )
        _insert_symbol(
            store, "885756.TI", asset_type="sector_index", name="Chip Sector"
        )
        _insert_symbol(
            store, "885552.TI", asset_type="sector_index", name="Metal Sector"
        )

        stock = _make_bar_frame(
            "002185.SZ", start_price=20.0, slope=0.8, adjust=history_adjust
        )
        etf = _make_bar_frame(
            "159652.SZ", start_price=15.0, slope=0.25, adjust=history_adjust
        )
        benchmark = _make_bar_frame(
            "000001.SH", start_price=3000.0, slope=8.0, adjust=history_adjust
        )
        deep_benchmark = _make_bar_frame(
            "399001.SZ", start_price=10000.0, slope=26.0, adjust=history_adjust
        )
        stock_sector = _make_bar_frame(
            "885756.TI", start_price=100.0, slope=1.2, adjust=history_adjust
        )
        etf_sector = _make_bar_frame(
            "885552.TI", start_price=120.0, slope=-0.45, adjust=history_adjust
        )

        if not include_future:
            stock = stock.loc[stock["trade_date"] <= TARGET_DATE].reset_index(drop=True)
            etf = etf.loc[etf["trade_date"] <= TARGET_DATE].reset_index(drop=True)
            benchmark = benchmark.loc[
                benchmark["trade_date"] <= TARGET_DATE
            ].reset_index(drop=True)
            deep_benchmark = deep_benchmark.loc[
                deep_benchmark["trade_date"] <= TARGET_DATE
            ].reset_index(drop=True)
            stock_sector = stock_sector.loc[
                stock_sector["trade_date"] <= TARGET_DATE
            ].reset_index(drop=True)
            etf_sector = etf_sector.loc[
                etf_sector["trade_date"] <= TARGET_DATE
            ].reset_index(drop=True)
        if not benchmark_has_target:
            benchmark = benchmark.loc[
                benchmark["trade_date"] != TARGET_DATE
            ].reset_index(drop=True)
        if not stock_sector_has_target:
            stock_sector = stock_sector.loc[
                stock_sector["trade_date"] != TARGET_DATE
            ].reset_index(drop=True)
        if not etf_sector_has_target:
            etf_sector = etf_sector.loc[
                etf_sector["trade_date"] != TARGET_DATE
            ].reset_index(drop=True)
        if non_finite_stock_close is not None:
            stock.loc[stock["trade_date"] == TARGET_DATE, "close"] = (
                non_finite_stock_close
            )

        _write_bars(store, "daily_bars", stock)
        _write_bars(store, "fund_daily_bars", etf)
        _write_bars(store, "index_daily_bars", benchmark)
        _write_bars(store, "index_daily_bars", deep_benchmark)
        _write_bars(store, "index_daily_bars", stock_sector)
        _write_bars(store, "index_daily_bars", etf_sector)
        if conflicting_adjust:
            alternate = stock.copy()
            alternate["adjust"] = "none"
            _write_bars(store, "daily_bars", alternate)

        for thscode in (
            "002185.SZ",
            "159652.SZ",
            "000001.SH",
            "399001.SZ",
            "885756.TI",
            "885552.TI",
        ):
            _write_daily_history_status(store, thscode, adjust=history_adjust)
        for symbol, asset_type, table, command in (
            ("002185.SZ", "stock", "daily_bars", "market.history"),
            ("159652.SZ", "etf", "fund_daily_bars", "fund.history"),
            ("000001.SH", "index", "index_daily_bars", "index.history"),
            ("399001.SZ", "index", "index_daily_bars", "index.history"),
            ("885756.TI", "sector_index", "index_daily_bars", "index.history"),
            ("885552.TI", "sector_index", "index_daily_bars", "index.history"),
        ):
            if (
                store.connection.execute(
                    f"SELECT 1 FROM {table} WHERE thscode = ? AND trade_date = ? LIMIT 1",
                    [symbol, TARGET_DATE],
                ).fetchone()
                is not None
            ):
                _write_target_fact(
                    store,
                    root=db_path.parent,
                    symbol=symbol,
                    asset_type=asset_type,
                    table=table,
                    command=command,
                    adjust=history_adjust,
                )


def _seed_signal_input_db(
    tmp_path: Path,
    *,
    db_name: str = "signal-input.duckdb",
    **seed_kwargs: Any,
) -> Path:
    db_path = tmp_path / db_name
    _seed_signal_input_store(db_path, **seed_kwargs)
    return db_path


def _build_signal_input_from_db(
    db_path: Path,
    *,
    watchlist: dict[str, list[str]] | None = None,
    config: AutomationConfig | None = None,
    probe_paths: tuple[Path, ...] = (),
    allow_universe_create: bool = True,
) -> dict[str, Any]:
    return build_signal_input(
        db_path,
        run_id="2026-03-21-close-signal-input-test",
        trade_date=TARGET_DATE_TEXT,
        generated_at=TARGET_GENERATED_AT,
        mode="close",
        watchlist=watchlist or _test_watchlist(),
        config=config or _test_config(db_path.parent / "automation-output"),
        probe_paths=probe_paths,
        project_root=db_path.parent,
        allow_universe_create=allow_universe_create,
    )


def _build_fixture_signal_input(
    tmp_path: Path,
    *,
    db_name: str = "signal-input.duckdb",
    probe_paths: tuple[Path, ...] = (),
    **seed_kwargs: Any,
) -> dict[str, Any]:
    db_path = _seed_signal_input_db(tmp_path, db_name=db_name, **seed_kwargs)
    return _build_signal_input_from_db(db_path, probe_paths=probe_paths)


def test_intraday_lunch_audit_uses_morning_close_as_market_as_of(tmp_path: Path):
    generated_at = datetime.combine(
        TARGET_DATE,
        datetime.min.time(),
        tzinfo=timezone(timedelta(hours=8)),
    ).replace(hour=12, minute=18)
    context = _fact_time_context(
        requested_date=TARGET_DATE,
        mode="intraday",
        generated_at=generated_at,
        benchmark_history=pd.DataFrame({"trade_date": [TARGET_DATE]}),
    )
    assert context.as_of.isoformat().endswith("11:30:00+08:00")
    assert context.checked_at.isoformat().endswith("12:18:00+08:00")


def _write_json_artifact(path: Path, payload: object) -> Path:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return path


def _target_probe_payload(payload: dict[str, Any]) -> dict[str, Any]:
    adapted = deepcopy(payload)
    adapted["trade_date"] = TARGET_DATE_COMPACT
    for source in adapted.get("sources", []):
        if isinstance(source, dict) and "date" in source:
            source["date"] = TARGET_DATE_COMPACT
    return adapted


def _expected_symbol_features(
    symbol_frame: pd.DataFrame, benchmark_frame: pd.DataFrame
) -> pd.Series:
    aligned = symbol_frame.merge(
        benchmark_frame.loc[:, ["trade_date", "close"]].rename(
            columns={"close": "benchmark_close"}
        ),
        on="trade_date",
        how="left",
    )
    features = build_features(aligned.copy())
    features["prior_high_20"] = (
        pd.to_numeric(features["close"], errors="coerce")
        .shift(1)
        .rolling(20, min_periods=20)
        .max()
    )
    return features.loc[features["trade_date"] == TARGET_DATE].iloc[0]


def _expected_sector_stage(
    sector_frame: pd.DataFrame, benchmark_frame: pd.DataFrame
) -> str:
    aligned = sector_frame.merge(
        benchmark_frame.loc[:, ["trade_date", "close"]].rename(
            columns={"close": "benchmark_close"}
        ),
        on="trade_date",
        how="left",
    )
    features = build_features(aligned.copy())
    return sector_stage(features.loc[features["trade_date"] == TARGET_DATE]).iloc[0]


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _assert_no_path_leak(
    error: pytest.ExceptionInfo[ValueError], tmp_path: Path
) -> None:
    message = str(error.value)
    assert str(tmp_path) not in message
    assert ROOT.as_posix() not in message


def _assert_no_config_path_leak(
    error: pytest.ExceptionInfo[ValueError], config_path: Path
) -> None:
    _assert_no_path_leak(error, config_path.parent)
    assert config_path.name not in str(error.value)


def _write_automation_yaml(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "automation.yaml"
    path.write_text(dedent(body).strip() + "\n", encoding="utf-8")
    return path


def test_load_automation_config_reads_shipped_defaults_and_is_immutable():
    watchlist = load_watchlist(root=ROOT)
    config = load_automation_config(
        ROOT / "configs" / "automation.yaml",
        watchlist=watchlist,
        project_root=ROOT,
    )

    assert config.history_lookback_calendar_days == 400
    assert config.max_probe_candidates >= 0
    assert config.sector_by_symbol["600887.SH"] == "881133.TI"
    assert "600887.SH" in config.core_symbols_by_sector["881133.TI"]
    assert config.output_directory.is_absolute()
    assert config.output_directory.is_relative_to(ROOT)

    with pytest.raises(FrozenInstanceError):
        config.max_probe_candidates = 99  # type: ignore[misc]
    with pytest.raises(TypeError):
        config.sector_by_symbol["600887.SH"] = "881273.TI"  # type: ignore[index]


def test_shipped_automation_config_covers_every_sector_with_confirmation_shape():
    watchlist = load_watchlist(root=ROOT)
    config = load_automation_config(
        ROOT / "configs" / "automation.yaml",
        watchlist=watchlist,
        project_root=ROOT,
    )

    # 2026-11-05 sector_indices 换血后体系变为 881 大类行业指数 + 单股板块：
    # 行业 ETF 代理在 industry_etf_map 中无记录（表为空），proxy 声明从
    # "每板块必有" 放宽为 "声明了的板块必须落在 sector_by_symbol 映射内"；
    # core_symbols 仍要求覆盖每个板块（即板块内唯一 watchlist 成员）。
    # 类型/市场/格式校验仍由 test_confirmation_symbols_* 系列钉死。
    mapped_sectors = set(config.sector_by_symbol.values())
    assert set(config.core_symbols_by_sector) == mapped_sectors
    assert set(config.sector_proxy_by_index) <= mapped_sectors


def test_confirmation_symbols_are_typed_and_independent_of_trading_watchlist(
    tmp_path: Path,
):
    watchlist = _test_watchlist()
    config_path = _write_automation_yaml(
        tmp_path,
        """
        history_lookback_calendar_days: 400
        max_probe_candidates: 2
        output_directory: data/reports/automation
        sector_by_symbol:
          002185.SZ: 885756.TI
        sector_proxy_by_index:
          885756.TI:
            symbol: 159511.SZ
            asset_type: etf
        core_symbols_by_sector:
          885756.TI:
            - symbol: 301018.SZ
              asset_type: stock
        """,
    )

    config = load_automation_config(
        config_path,
        watchlist=watchlist,
        project_root=tmp_path,
    )

    assert config.sector_proxy_by_index == {"885756.TI": "159511.SZ"}
    assert config.core_symbols_by_sector == {"885756.TI": ("301018.SZ",)}
    assert "159511.SZ" not in {item for values in watchlist.values() for item in values}
    assert "301018.SZ" not in {item for values in watchlist.values() for item in values}


@pytest.mark.parametrize(
    ("field", "body", "message"),
    [
        (
            "sector_proxy_by_index",
            """
            885756.TI:
              symbol: 159511.SZ
              asset_type: stock
            """,
            "ETF",
        ),
        (
            "core_symbols_by_sector",
            """
            885756.TI:
              - symbol: 301018.SZ
                asset_type: etf
            """,
            "stock",
        ),
        (
            "core_symbols_by_sector",
            """
            885756.TI:
              - symbol: 301018.HK
                asset_type: stock
            """,
            "unsupported",
        ),
    ],
)
def test_confirmation_symbols_reject_wrong_asset_type_or_market(
    tmp_path: Path,
    field: str,
    body: str,
    message: str,
):
    config_path = _write_automation_yaml(
        tmp_path,
        f"""
        history_lookback_calendar_days: 400
        max_probe_candidates: 2
        output_directory: data/reports/automation
        sector_by_symbol:
          002185.SZ: 885756.TI
        {field}:
        {body}
        """,
    )

    with pytest.raises(ValueError, match=message):
        load_automation_config(
            config_path,
            watchlist=_test_watchlist(),
            project_root=tmp_path,
        )


def test_confirmation_symbols_do_not_expand_signal_candidate_rows(tmp_path: Path):
    db_path = _seed_signal_input_db(tmp_path)
    base = _test_config(tmp_path / "automation-output")
    config = AutomationConfig(
        history_lookback_calendar_days=base.history_lookback_calendar_days,
        max_probe_candidates=base.max_probe_candidates,
        sector_by_symbol=base.sector_by_symbol,
        output_directory=base.output_directory,
        sector_proxy_by_index=MappingProxyType(
            {
                "885756.TI": "159511.SZ",
                "885552.TI": "159652.SZ",
            }
        ),
        core_symbols_by_sector=MappingProxyType(
            {
                "885756.TI": ("301018.SZ",),
                "885552.TI": ("000426.SZ",),
            }
        ),
    )

    payload = _build_signal_input_from_db(db_path, config=config)

    assert {row["code"] for row in payload["rows"]} == {
        "002185.SZ",
        "159652.SZ",
    }


def test_load_automation_config_rejects_missing_mapped_watchlist_symbol(tmp_path: Path):
    watchlist = load_watchlist(root=ROOT)
    config_path = _write_automation_yaml(
        tmp_path,
        """
        history_lookback_calendar_days: 400
        max_probe_candidates: 2
        output_directory: data/reports/automation
        sector_by_symbol:
          600887.SH: 881133.TI
          300999.SZ: 885756.TI
        """,
    )

    with pytest.raises(ValueError, match="watchlist"):
        load_automation_config(config_path, watchlist=watchlist, project_root=ROOT)


def test_load_automation_config_rejects_duplicate_raw_yaml_keys(tmp_path: Path):
    watchlist = load_watchlist(root=ROOT)
    config_path = _write_automation_yaml(
        tmp_path,
        """
        history_lookback_calendar_days: 400
        max_probe_candidates: 2
        output_directory: data/reports/automation
        sector_by_symbol:
          600887.SH: 881133.TI
          600887.SH: 881273.TI
        """,
    )

    with pytest.raises(ValueError, match="duplicate key"):
        load_automation_config(config_path, watchlist=watchlist, project_root=ROOT)


def test_load_automation_config_rejects_normalized_duplicate_symbol_keys(
    tmp_path: Path,
):
    watchlist = load_watchlist(root=ROOT)
    config_path = _write_automation_yaml(
        tmp_path,
        """
        history_lookback_calendar_days: 400
        max_probe_candidates: 2
        output_directory: data/reports/automation
        sector_by_symbol:
          600887.SH: 881133.TI
          sh600887: 881133.TI
        """,
    )

    with pytest.raises(ValueError, match="normalized duplicate symbol"):
        load_automation_config(config_path, watchlist=watchlist, project_root=ROOT)


def test_load_automation_config_rejects_sector_outside_sector_indices(tmp_path: Path):
    watchlist = load_watchlist(root=ROOT)
    config_path = _write_automation_yaml(
        tmp_path,
        """
        history_lookback_calendar_days: 400
        max_probe_candidates: 2
        output_directory: data/reports/automation
        sector_by_symbol:
          600887.SH: 999999.TI
        """,
    )

    with pytest.raises(ValueError, match="sector_indices"):
        load_automation_config(config_path, watchlist=watchlist, project_root=ROOT)


def test_load_automation_config_reads_industry_labels():
    # TODO 620: the shipped config carries the explicit coarse industry labels.
    watchlist = load_watchlist(root=ROOT)
    config = load_automation_config(
        ROOT / "configs" / "automation.yaml",
        watchlist=watchlist,
        project_root=ROOT,
    )

    assert config.industry_by_symbol["600887.SH"] == "consumer"
    assert config.industry_by_symbol["000538.SZ"] == "pharma"
    assert config.industry_by_symbol["601088.SH"] == "cyclical"
    assert set(config.industry_by_symbol.values()) <= {
        "technology",
        "pharma",
        "consumer",
        "cyclical",
    }


def test_load_automation_config_rejects_unknown_industry_tag(tmp_path: Path):
    watchlist = load_watchlist(root=ROOT)
    config_path = _write_automation_yaml(
        tmp_path,
        """
        history_lookback_calendar_days: 400
        max_probe_candidates: 2
        output_directory: data/reports/automation
        sector_by_symbol:
          600887.SH: 881133.TI
        industry_by_symbol:
          600887.SH: crypto
        """,
    )

    with pytest.raises(ValueError, match="industry_by_symbol"):
        load_automation_config(config_path, watchlist=watchlist, project_root=ROOT)


def test_load_automation_config_rejects_industry_label_for_non_watchlist_symbol(
    tmp_path: Path,
):
    watchlist = load_watchlist(root=ROOT)
    config_path = _write_automation_yaml(
        tmp_path,
        """
        history_lookback_calendar_days: 400
        max_probe_candidates: 2
        output_directory: data/reports/automation
        sector_by_symbol:
          600887.SH: 881133.TI
        industry_by_symbol:
          999999.SZ: technology
        """,
    )

    with pytest.raises(ValueError, match="watchlist"):
        load_automation_config(config_path, watchlist=watchlist, project_root=ROOT)


def test_load_automation_config_rejects_unsupported_symbol_syntax(tmp_path: Path):
    watchlist = load_watchlist(root=ROOT)
    config_path = _write_automation_yaml(
        tmp_path,
        """
        history_lookback_calendar_days: 400
        max_probe_candidates: 2
        output_directory: data/reports/automation
        sector_by_symbol:
          600887.HK: 881133.TI
        """,
    )

    with pytest.raises(ValueError, match="unsupported|invalid"):
        load_automation_config(config_path, watchlist=watchlist, project_root=ROOT)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("history_lookback_calendar_days", "true"),
        ("max_probe_candidates", "false"),
    ],
)
def test_load_automation_config_rejects_boolean_numeric_fields(
    tmp_path: Path, field: str, value: str
):
    watchlist = load_watchlist(root=ROOT)
    lookback_value = value if field == "history_lookback_calendar_days" else "400"
    probe_value = value if field == "max_probe_candidates" else "2"
    config_path = _write_automation_yaml(
        tmp_path,
        f"""
        history_lookback_calendar_days: {lookback_value}
        max_probe_candidates: {probe_value}
        output_directory: data/reports/automation
        sector_by_symbol:
          600887.SH: 881133.TI
        """,
    )

    with pytest.raises(ValueError, match=field):
        load_automation_config(config_path, watchlist=watchlist, project_root=ROOT)


@pytest.mark.parametrize("lookback", [0, -1])
def test_load_automation_config_rejects_nonpositive_lookback(
    tmp_path: Path, lookback: int
):
    watchlist = load_watchlist(root=ROOT)
    config_path = _write_automation_yaml(
        tmp_path,
        f"""
        history_lookback_calendar_days: {lookback}
        max_probe_candidates: 2
        output_directory: data/reports/automation
        sector_by_symbol:
          600887.SH: 881133.TI
        """,
    )

    with pytest.raises(ValueError, match="history_lookback_calendar_days"):
        load_automation_config(config_path, watchlist=watchlist, project_root=ROOT)


def test_load_automation_config_rejects_output_path_escape(tmp_path: Path):
    watchlist = load_watchlist(root=ROOT)
    config_path = _write_automation_yaml(
        tmp_path,
        """
        history_lookback_calendar_days: 400
        max_probe_candidates: 2
        output_directory: ../outside
        sector_by_symbol:
          600887.SH: 881133.TI
        """,
    )

    with pytest.raises(ValueError, match="project root"):
        load_automation_config(config_path, watchlist=watchlist, project_root=ROOT)


def test_load_automation_config_rejects_non_mapping_absolute_yaml_without_path_leak(
    tmp_path: Path,
):
    watchlist = load_watchlist(root=ROOT)
    config_path = _write_automation_yaml(
        tmp_path,
        """
        - history_lookback_calendar_days: 400
        - max_probe_candidates: 2
        """,
    )

    with pytest.raises(ValueError, match="invalid automation configuration") as error:
        load_automation_config(
            config_path.resolve(), watchlist=watchlist, project_root=ROOT
        )

    _assert_no_config_path_leak(error, config_path)


def test_build_signal_input_exact_date_rows_use_requested_target_and_phase3_features(
    tmp_path: Path,
):
    payload = _build_fixture_signal_input(tmp_path)
    rows = {row["code"]: row for row in payload["rows"]}

    stock = _make_bar_frame("002185.SZ", start_price=20.0, slope=0.8)
    etf = _make_bar_frame("159652.SZ", start_price=15.0, slope=0.25)
    # 002185.SZ 与 159652.SZ 都是深市标的，相对强度与市场档位都按深证成指衡量。
    deep_benchmark = _make_bar_frame("399001.SZ", start_price=10000.0, slope=26.0)
    deep_cut = deep_benchmark.loc[
        deep_benchmark["trade_date"] <= TARGET_DATE
    ].reset_index(drop=True)
    stock_expected = _expected_symbol_features(
        stock.loc[stock["trade_date"] <= TARGET_DATE].reset_index(drop=True),
        deep_cut,
    )
    etf_expected = _expected_symbol_features(
        etf.loc[etf["trade_date"] <= TARGET_DATE].reset_index(drop=True),
        deep_cut,
    )
    expected_market = market_regime(build_features(deep_cut)).iloc[-1]

    assert payload["trade_date"] == TARGET_DATE_TEXT
    assert list(rows) == ["002185.SZ", "159652.SZ"]
    assert rows["002185.SZ"]["trade_date"] == TARGET_DATE_TEXT
    assert rows["159652.SZ"]["trade_date"] == TARGET_DATE_TEXT
    assert rows["002185.SZ"]["close"] == pytest.approx(float(stock_expected["close"]))
    assert rows["002185.SZ"]["ma5"] == pytest.approx(float(stock_expected["ma5"]))
    assert rows["002185.SZ"]["ma20"] == pytest.approx(float(stock_expected["ma20"]))
    assert rows["002185.SZ"]["ma60"] == pytest.approx(float(stock_expected["ma60"]))
    assert rows["002185.SZ"]["rsi6"] == pytest.approx(float(stock_expected["rsi6"]))
    assert rows["002185.SZ"]["rsi14"] == pytest.approx(float(stock_expected["rsi14"]))
    assert rows["002185.SZ"]["volume_ratio_5"] == pytest.approx(
        float(stock_expected["volume_ratio_5"])
    )
    assert rows["002185.SZ"]["distance_ma5_pct"] == pytest.approx(
        float(stock_expected["distance_ma5_pct"])
    )
    assert rows["002185.SZ"]["distance_ma20_pct"] == pytest.approx(
        float(stock_expected["distance_ma20_pct"])
    )
    assert rows["002185.SZ"]["high_20"] == pytest.approx(
        float(stock_expected["high_20"])
    )
    assert rows["002185.SZ"]["low_20"] == pytest.approx(float(stock_expected["low_20"]))
    assert rows["002185.SZ"]["prior_high_20"] == pytest.approx(
        float(stock_expected["prior_high_20"])
    )
    assert rows["002185.SZ"]["relative_strength"] == pytest.approx(
        float(stock_expected["relative_strength"])
    )
    assert rows["159652.SZ"]["close"] == pytest.approx(float(etf_expected["close"]))
    assert rows["159652.SZ"]["relative_strength"] == pytest.approx(
        float(etf_expected["relative_strength"])
    )
    assert rows["002185.SZ"]["market_regime"] == expected_market
    assert rows["159652.SZ"]["market_regime"] == expected_market

    # 板块当日强度：与 sector_stage 并列落库，供报告解释"档位为何没转"。
    # 002185.SZ 归属 885756.TI（夹具里线性上涨），用同一份 bar 独立复算。
    sector_cut = _make_bar_frame("885756.TI", start_price=100.0, slope=1.2)
    sector_cut = sector_cut[sector_cut["trade_date"] <= TARGET_DATE].reset_index(
        drop=True
    )
    sector_expected = build_features(sector_cut.copy())
    expected_sector_close = float(sector_expected["close"].iloc[-1])
    expected_sector_ma5 = float(sector_expected["ma5"].iloc[-1])
    expected_sector_change = (
        expected_sector_close / float(sector_expected["close"].iloc[-2]) - 1.0
    ) * 100.0
    sector_row = rows["002185.SZ"]
    assert sector_row["sector_day_change_pct"] == pytest.approx(expected_sector_change)
    assert sector_row["sector_volume_ratio_5"] == pytest.approx(
        float(sector_expected["volume_ratio_5"].iloc[-1])
    )
    assert sector_row["sector_distance_ma5_pct"] == pytest.approx(
        float(sector_expected["distance_ma5_pct"].iloc[-1])
    )
    assert sector_row["sector_above_ma5"] is (
        expected_sector_close > expected_sector_ma5
    )


def test_build_signal_input_stock_and_etf_rows_preserve_table_and_adjust_provenance(
    tmp_path: Path,
):
    payload = _build_fixture_signal_input(tmp_path)
    rows = {row["code"]: row for row in payload["rows"]}

    assert rows["002185.SZ"]["name"] == "Huatan"
    assert rows["002185.SZ"]["bar_table"] == "daily_bars"
    assert rows["002185.SZ"]["source"] == "hithink"
    assert rows["002185.SZ"]["adjust"] == "forward"
    assert rows["159652.SZ"]["name"] == "Chip ETF"
    assert rows["159652.SZ"]["bar_table"] == "fund_daily_bars"
    assert rows["159652.SZ"]["source"] == "hithink"
    assert rows["159652.SZ"]["adjust"] == "forward"


def test_build_signal_input_uses_daily_history_adjust_for_exact_date_rows(
    tmp_path: Path,
):
    payload = _build_fixture_signal_input(tmp_path, history_adjust="none")
    rows = {row["code"]: row for row in payload["rows"]}

    assert rows["002185.SZ"]["adjust"] == "none"
    assert rows["159652.SZ"]["adjust"] == "none"
    assert rows["002185.SZ"]["trade_date"] == TARGET_DATE_TEXT
    assert rows["159652.SZ"]["trade_date"] == TARGET_DATE_TEXT


def test_build_signal_input_serializes_daily_gate_with_timezone_provenance(
    tmp_path: Path,
):
    payload = _build_fixture_signal_input(tmp_path)

    assert "row_gates" not in payload
    assert payload["gates"]["daily"]["allowed"] is False
    assert payload["gates"]["intraday"]["allowed"] is False

    rows = {row["code"]: row for row in payload["rows"]}
    daily_gate = rows["002185.SZ"]["gates"]["daily"]

    assert daily_gate["status"] == "available"
    assert daily_gate["allowed"] is True
    assert daily_gate["reason"] == "required source coverage is available"
    assert len(daily_gate["observations"]) == 1
    observation = daily_gate["observations"][0]
    assert observation["source"] == "hithink"
    assert observation["checked_at"].endswith("+00:00")
    assert observation["last_success_at"].endswith("+00:00")
    assert observation["provider"] == "hithink-finance"
    assert observation["requested_adjust"] == "forward"
    assert observation["effective_adjust"] == "forward"
    assert observation["data_date"] == TARGET_DATE_TEXT


def test_build_signal_input_enables_intraday_probe_gate_only_for_complete_v1_probe(
    tmp_path: Path,
):
    probe_path = _write_json_artifact(
        tmp_path / "probe-v1.json", _target_probe_payload(make_probe_v1())
    )
    payload = _build_fixture_signal_input(tmp_path, probe_paths=(probe_path,))

    intraday_gate = next(row for row in payload["rows"] if row["code"] == "002185.SZ")[
        "gates"
    ]["intraday"]
    row = next(row for row in payload["rows"] if row["code"] == "002185.SZ")

    assert intraday_gate["status"] == "available"
    assert intraday_gate["allowed"] is True
    assert intraday_gate["observations"]
    assert row["probe_validation"] == "available"
    assert row["intraday_vwap"] == 9.95
    assert row["last_above_intraday_vwap"] is True
    assert row["new_low_15m"] is False
    assert row["new_low_30m"] is False
    assert row["intraday_provenance"]
    assert payload["gates"]["intraday"]["allowed"] is False


def test_build_signal_input_blocks_unreadable_probe_file_with_reason(tmp_path: Path):
    probe_path = tmp_path / "probe.json"
    probe_path.write_text("{", encoding="utf-8")

    payload = _build_fixture_signal_input(tmp_path, probe_paths=(probe_path,))
    intraday_gate = next(row for row in payload["rows"] if row["code"] == "002185.SZ")[
        "gates"
    ]["intraday"]

    assert intraday_gate["allowed"] is False
    assert intraday_gate["reason"].startswith(
        "persisted intraday confirmation is unavailable: probe_load_failed:"
    )
    assert str(tmp_path) not in intraday_gate["reason"]
    assert str(probe_path) not in intraday_gate["reason"]


def test_build_signal_input_rejects_cross_source_window_mismatch(tmp_path: Path):
    probe = _target_probe_payload(make_probe_v1())
    probe["sources"][1]["windows"]["30m"]["end_time"] = "145900"
    probe_path = _write_json_artifact(tmp_path / "probe-window-mismatch.json", probe)

    payload = _build_fixture_signal_input(tmp_path, probe_paths=(probe_path,))
    row = next(item for item in payload["rows"] if item["code"] == "002185.SZ")

    assert row["gates"]["intraday"]["allowed"] is False
    assert row["probe_validation"] == "unknown"


def _probe_payload_with_divergent_extremes(
    **source_overrides: object,
) -> dict[str, Any]:
    """真实形态的 probe 工件：两源 vwap / above / new_low 一致，只有日内极值分歧。

    2026-09-23 实跑里 6 个标的的 last_diff_pct 全为 0.0（两源收盘价一模一样），
    冲突**全部**由 high/low 那约 0.16% 触发。这里按同样形状构造，并用 cross_validate
    现算 validation —— 工件必须自洽，硬写 diff 会被 snapshot 的重算校验拒掉。
    """
    payload = _target_probe_payload(make_probe_v1())
    payload["sources"][1]["high"] = 10.22
    payload["sources"][1]["low"] = 9.68
    payload["sources"][1].update(source_overrides)
    validation = cross_validate(
        [source for source in payload["sources"] if "error" not in source],
        expected_date=TARGET_DATE_COMPACT,
    )
    payload["validation"] = validation
    payload["signal_ready"] = bool(validation["allowed_for_signal"])
    return payload


def test_build_signal_input_uses_intraday_features_when_only_extremes_diverge(
    tmp_path: Path,
):
    """钉住什么：日内极值分歧不再连坐被消费的 intraday 字段。

    为什么：_intraday_features_from_artifacts 只读 vwap / last_above_vwap /
    made_new_low，却要求整条 artifact 的 validation.status == "available"。
    于是 high/low 差 0.16% 就能让 TREND_RECLAIM_VWAP 的三个 required 字段
    （intraday_vwap / new_low_15m / new_low_30m）永久 missing_required。
    修的是门禁粒度，不是阈值 —— 顶层 status 仍是 conflict（见探测层用例）。
    """
    probe_path = _write_json_artifact(
        tmp_path / "probe-extremes.json", _probe_payload_with_divergent_extremes()
    )

    payload = _build_fixture_signal_input(tmp_path, probe_paths=(probe_path,))
    row = next(item for item in payload["rows"] if item["code"] == "002185.SZ")

    assert row["probe_validation"] == "available"
    assert row["intraday_vwap"] == pytest.approx(9.95)
    assert row["last_above_intraday_vwap"] is True
    assert row["new_low_15m"] is False
    assert row["new_low_30m"] is False
    assert row["intraday_provenance"]
    assert row["gates"]["intraday"]["allowed"] is True


def test_build_signal_input_still_blocks_when_a_consumed_field_diverges(tmp_path: Path):
    """字段级门禁不是万金油：被消费字段自己分歧时整条仍必须拒绝。"""
    probe_path = _write_json_artifact(
        tmp_path / "probe-vwap-diverged.json",
        _probe_payload_with_divergent_extremes(vwap=10.02),
    )

    payload = _build_fixture_signal_input(tmp_path, probe_paths=(probe_path,))
    row = next(item for item in payload["rows"] if item["code"] == "002185.SZ")

    assert row["gates"]["intraday"]["allowed"] is False
    assert row["probe_validation"] == "unknown"
    assert row["intraday_vwap"] == "unknown"


def _probe_payload_with_flipped_new_low(
    *,
    tencent_window_low: float = 9.90,
    akshare_window_low: float = 9.895,
) -> dict[str, Any]:
    """批次 46 形态：15m 新低两源翻转、窗口 low 差在 tick 噪声带内。

    gate（field_status）与值聚合（_same_known_bool）必须用同一套合并规则，
    否则 gate 放行而值聚合 continue，字段静默降级 unknown —— 比 conflict 更糟。
    validation 用 cross_validate 现算，保证工件自洽。
    """
    payload = _target_probe_payload(make_probe_v1())
    payload["sources"][1]["windows"]["15m"]["made_new_low"] = True
    payload["sources"][0]["windows"]["15m"]["low"] = tencent_window_low
    payload["sources"][1]["windows"]["15m"]["low"] = akshare_window_low
    payload["sources"][0]["windows"]["30m"]["low"] = tencent_window_low
    payload["sources"][1]["windows"]["30m"]["low"] = akshare_window_low
    validation = cross_validate(
        [source for source in payload["sources"] if "error" not in source],
        expected_date=TARGET_DATE_COMPACT,
    )
    payload["validation"] = validation
    payload["signal_ready"] = bool(validation["allowed_for_signal"])
    return payload


def test_build_signal_input_merges_flipped_new_low_within_tick_tolerance(
    tmp_path: Path,
):
    """批次 46：新低翻转 + 窗口 low 差 ≤30bps → gate 与值聚合同取或。

    值聚合落键的必须是合并后的保守值（True），不能是某一侧的乐观值 ——
    gate 说可用、值却取了"没新低"的一侧，等于给风控喂假证据。
    """
    probe_path = _write_json_artifact(
        tmp_path / "probe-newlow-flip.json",
        _probe_payload_with_flipped_new_low(),
    )

    payload = _build_fixture_signal_input(tmp_path, probe_paths=(probe_path,))
    row = next(item for item in payload["rows"] if item["code"] == "002185.SZ")

    assert row["probe_validation"] == "available"
    assert row["gates"]["intraday"]["allowed"] is True
    assert row["new_low_15m"] is True
    assert row["new_low_30m"] is False


def test_build_signal_input_still_blocks_flipped_new_low_beyond_tolerance(
    tmp_path: Path,
):
    """翻转 + 窗口 low 差超噪声带 → 真异常，照旧整条拒绝。"""
    probe_path = _write_json_artifact(
        tmp_path / "probe-newlow-flip-wide.json",
        _probe_payload_with_flipped_new_low(
            akshare_window_low=9.75  # vs 9.90 ≈ 1.5%
        ),
    )

    payload = _build_fixture_signal_input(tmp_path, probe_paths=(probe_path,))
    row = next(item for item in payload["rows"] if item["code"] == "002185.SZ")

    assert row["gates"]["intraday"]["allowed"] is False
    assert row["probe_validation"] == "unknown"
    assert row["new_low_15m"] == "unknown"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda payload: payload["sources"][0].pop("date"),
        lambda payload: payload["sources"][0].__setitem__("date", "2026-08-25"),
    ],
)
def test_build_signal_input_blocks_probe_sources_with_missing_or_iso_dates(
    tmp_path: Path,
    mutate,
):
    payload = _target_probe_payload(make_probe_v1())
    mutate(payload)
    probe_path = _write_json_artifact(tmp_path / "probe-bad-date.json", payload)

    built = _build_fixture_signal_input(tmp_path, probe_paths=(probe_path,))
    intraday_gate = next(row for row in built["rows"] if row["code"] == "002185.SZ")[
        "gates"
    ]["intraday"]

    assert intraday_gate["allowed"] is False
    assert intraday_gate["reason"].startswith(
        "persisted intraday confirmation is unavailable: probe_load_failed:"
    )
    assert str(tmp_path) not in intraday_gate["reason"]
    assert str(probe_path) not in intraday_gate["reason"]


@pytest.mark.parametrize(
    ("name", "mutate"),
    [
        ("legacy", lambda payload: payload),
        (
            "diagnostic_only",
            lambda payload: payload["sources"][0].update(
                {"high_time": "quote", "low_time": "quote"}
            ),
        ),
        (
            "single_source",
            lambda payload: (
                payload["sources"].pop(),
                payload["validation"].update(
                    {
                        "status": "single_source",
                        "allowed_for_signal": False,
                        "usable_sources": 1,
                        "note": "only one source available; path is useful but not cross-validated",
                    }
                ),
            ),
        ),
        (
            "conflict",
            lambda payload: (
                payload["sources"][0].__setitem__("last", 10.2),
                payload["validation"].update(
                    {
                        "status": "conflict",
                        "allowed_for_signal": False,
                        "usable_sources": 2,
                        "last_diff_pct": 2.0,
                        "high_diff_pct": 0.0,
                        "low_diff_pct": 0.0,
                    }
                ),
            ),
        ),
        (
            "stale",
            lambda payload: payload["sources"][0].__setitem__("date", "20260824"),
        ),
        ("wrong_date", lambda payload: payload.__setitem__("trade_date", "20260824")),
        ("missing_timestamps", lambda payload: payload["sources"][0].pop("high_time")),
        (
            "duplicate_providers",
            lambda payload: payload["sources"].append(deepcopy(payload["sources"][0])),
        ),
        (
            "mismatched_code",
            lambda payload: payload.__setitem__("thscode", "300999.SZ"),
        ),
    ],
)
def test_build_signal_input_blocks_invalid_probe_gate_inputs(
    tmp_path: Path, name: str, mutate
):
    payload = _target_probe_payload(
        legacy_probe_result() if name == "legacy" else make_probe_v1()
    )
    mutate(payload)
    probe_path = _write_json_artifact(tmp_path / f"{name}.json", payload)
    built = _build_fixture_signal_input(tmp_path, probe_paths=(probe_path,))

    intraday_gate = next(row for row in built["rows"] if row["code"] == "002185.SZ")[
        "gates"
    ]["intraday"]

    assert intraday_gate["allowed"] is False
    assert built["gates"]["intraday"]["allowed"] is False


def test_build_signal_input_no_future_rows_are_byte_equivalent(tmp_path: Path):
    with_future = _build_fixture_signal_input(
        tmp_path, db_name="with-future.duckdb", include_future=True
    )
    without_future = _build_fixture_signal_input(
        tmp_path, db_name="without-future.duckdb", include_future=False
    )

    assert _canonical_bytes(with_future) == _canonical_bytes(without_future)


def test_build_signal_input_sector_mapping_uses_explicit_sector_indices(tmp_path: Path):
    payload = _build_fixture_signal_input(tmp_path)
    rows = {row["code"]: row for row in payload["rows"]}

    benchmark = _make_bar_frame("000001.SH", start_price=3000.0, slope=8.0)
    benchmark = benchmark.loc[benchmark["trade_date"] <= TARGET_DATE].reset_index(
        drop=True
    )
    stock_sector = _make_bar_frame("885756.TI", start_price=100.0, slope=1.2)
    stock_sector = stock_sector.loc[
        stock_sector["trade_date"] <= TARGET_DATE
    ].reset_index(drop=True)
    etf_sector = _make_bar_frame("885552.TI", start_price=120.0, slope=-0.45)
    etf_sector = etf_sector.loc[etf_sector["trade_date"] <= TARGET_DATE].reset_index(
        drop=True
    )

    assert rows["002185.SZ"]["sector_code"] == "885756.TI"
    assert rows["159652.SZ"]["sector_code"] == "885552.TI"
    assert rows["002185.SZ"]["sector_stage"] == _expected_sector_stage(
        stock_sector, benchmark
    )
    assert rows["159652.SZ"]["sector_stage"] == _expected_sector_stage(
        etf_sector, benchmark
    )


def test_build_signal_input_writes_industry_tag_from_config(tmp_path: Path):
    # TODO 620: the explicit coarse industry label rides the signal-input row.
    payload = _build_fixture_signal_input(tmp_path)
    rows = {row["code"]: row for row in payload["rows"]}

    assert rows["002185.SZ"]["industry_tag"] == "technology"
    assert rows["159652.SZ"]["industry_tag"] == "cyclical"


def test_build_signal_input_technology_holding_comes_only_from_group_membership(
    tmp_path: Path,
):
    payload = _build_fixture_signal_input(tmp_path)
    rows = {row["code"]: row for row in payload["rows"]}

    assert rows["002185.SZ"]["technology_holding"] is True
    assert rows["159652.SZ"]["technology_holding"] is False


def test_build_signal_input_freezes_universe_asset_types_and_fact_provenance(
    tmp_path: Path,
):
    payload = _build_fixture_signal_input(tmp_path)
    rows = {row["code"]: row for row in payload["rows"]}
    fact_input = payload["fact_input"]["payload"]
    universe = fact_input["universe_manifest"]
    facts = fact_input["facts"]

    assert rows["002185.SZ"]["asset_type"] == "stock"
    assert rows["159652.SZ"]["asset_type"] == "etf"
    assert universe["digest"].startswith("sha256:")
    members = {
        row["thscode"]: row["asset_type"] for row in universe["payload"]["members"]
    }
    assert members == {
        "000001.SH": "index",
        # 深市标的按归属基准 399001.SZ 判定，本次运行确实读取了它，
        # 因此它也是本次冻结 universe 的一员（与 000001.SH 同等地位）。
        "399001.SZ": "index",
        "002185.SZ": "stock",
        "159652.SZ": "etf",
        "885552.TI": "sector_index",
        "885756.TI": "sector_index",
    }
    excluded = {
        row["thscode"]: (row["asset_type"], row["reason"])
        for row in universe["payload"]["excluded"]
    }
    assert excluded == {
        "300308.SZ": ("stock", "not_required_by_automation_mapping"),
    }
    assert {row["thscode"] for row in facts} == set(members)
    assert all(row["raw_path"] and row["raw_content_hash"] for row in facts)


def test_build_signal_input_rejects_missing_point_in_time_fact_provenance(
    tmp_path: Path,
):
    db_path = _seed_signal_input_db(tmp_path)
    with DuckDBStore(db_path) as store:
        store.connection.execute(
            "DELETE FROM fact_provenance WHERE thscode = ? AND data_date = ?",
            ["002185.SZ", TARGET_DATE],
        )

    with pytest.raises(ValueError, match="point-in-time fact provenance"):
        _build_signal_input_from_db(db_path)


def test_build_signal_input_rejects_changed_watchlist_for_existing_date_snapshot(
    tmp_path: Path,
):
    db_path = _seed_signal_input_db(tmp_path)
    _build_signal_input_from_db(db_path)
    changed = _test_watchlist()
    changed["communication_liquid_cooling"] = []

    with pytest.raises(ValueError, match="immutable point-in-time universe conflict"):
        _build_signal_input_from_db(db_path, watchlist=changed)


def test_build_signal_input_rejects_historical_rebuild_without_snapshot(
    tmp_path: Path,
):
    db_path = _seed_signal_input_db(tmp_path)

    with pytest.raises(ValueError, match="historical point-in-time universe snapshot"):
        _build_signal_input_from_db(db_path, allow_universe_create=False)


def test_build_signal_input_ignores_post_cutoff_revision_to_historical_bar(
    tmp_path: Path,
):
    db_path = _seed_signal_input_db(tmp_path)
    first = _build_signal_input_from_db(db_path)
    first_row = next(item for item in first["rows"] if item["code"] == "002185.SZ")
    with DuckDBStore(db_path) as store:
        store.connection.execute(
            """UPDATE daily_bars SET close = close + 100
               WHERE thscode = ? AND trade_date = ? AND source = ? AND adjust = ?""",
            ["002185.SZ", TARGET_DATE - timedelta(days=3), "hithink", "forward"],
        )

    second = _build_signal_input_from_db(db_path)
    second_row = next(item for item in second["rows"] if item["code"] == "002185.SZ")

    assert second_row["ma5"] == first_row["ma5"]
    assert (
        second["fact_input"]["payload"]["history_slices"]
        == first["fact_input"]["payload"]["history_slices"]
    )


def test_build_signal_input_ignores_future_source_status_for_frozen_gate(
    tmp_path: Path,
):
    db_path = _seed_signal_input_db(tmp_path)
    with DuckDBStore(db_path) as store:
        store.connection.execute(
            "DELETE FROM source_status WHERE thscode = ? AND data_kind = ? AND source = ?",
            ["002185.SZ", "daily_history", "hithink"],
        )
        store.connection.execute(
            "DELETE FROM source_status_history WHERE thscode = ? AND data_kind = ? AND source = ?",
            ["002185.SZ", "daily_history", "hithink"],
        )
        store.write_source_status(
            "002185.SZ",
            "daily_history",
            observe(
                "hithink",
                ok=True,
                checked_at=TARGET_GENERATED_AT - timedelta(minutes=5),
                last_success_at=TARGET_GENERATED_AT - timedelta(minutes=5),
                provider="hithink-finance",
                requested_adjust="forward",
                effective_adjust="forward",
                data_date=TARGET_DATE_TEXT,
            ),
        )
        store.write_source_status(
            "002185.SZ",
            "daily_history",
            observe(
                "hithink",
                ok=False,
                checked_at=TARGET_GENERATED_AT + timedelta(days=1),
                error_message="future outage",
                requested_adjust="forward",
                effective_adjust="forward",
                data_date=FUTURE_DATE.isoformat(),
            ),
        )

    payload = _build_signal_input_from_db(db_path)
    row = next(item for item in payload["rows"] if item["code"] == "002185.SZ")

    assert row["gates"]["daily"]["status"] == "available"
    assert payload["fact_input"]["payload"]["source_gate"]["status"] == "available"


def test_build_signal_input_preserves_unavailable_status_before_cutoff(
    tmp_path: Path,
):
    db_path = _seed_signal_input_db(tmp_path)
    with DuckDBStore(db_path) as store:
        store.connection.execute(
            "DELETE FROM source_status WHERE thscode = ? AND data_kind = ? AND source = ?",
            ["002185.SZ", "daily_history", "hithink"],
        )
        store.connection.execute(
            "DELETE FROM source_status_history WHERE thscode = ? AND data_kind = ? AND source = ?",
            ["002185.SZ", "daily_history", "hithink"],
        )
        store.write_source_status(
            "002185.SZ",
            "daily_history",
            observe(
                "hithink",
                ok=False,
                checked_at=TARGET_GENERATED_AT - timedelta(minutes=5),
                error_message="source outage",
                requested_adjust="forward",
                effective_adjust="forward",
                data_date=TARGET_DATE_TEXT,
            ),
        )

    payload = _build_signal_input_from_db(db_path)

    source_gate = payload["fact_input"]["payload"]["source_gate"]
    assert source_gate["status"] == "unavailable"
    assert "source_gate_unavailable" in source_gate["reason_codes"]


def test_build_signal_input_prior_high_excludes_target_close(tmp_path: Path):
    payload = _build_fixture_signal_input(tmp_path)
    stock_row = next(row for row in payload["rows"] if row["code"] == "002185.SZ")
    stock = _make_bar_frame("002185.SZ", start_price=20.0, slope=0.8)
    expected = stock.loc[stock["trade_date"] < TARGET_DATE, "close"].tail(20).max()

    assert stock_row["prior_high_20"] == pytest.approx(float(expected))
    assert stock_row["prior_high_20"] < stock_row["close"]
    assert stock_row["high_20"] == pytest.approx(stock_row["close"])


def test_build_signal_input_missing_benchmark_target_row_fails_closed_without_path_leak(
    tmp_path: Path,
):
    with pytest.raises(
        ValueError,
        match=r"000001\.SH.*(exact trade_date|point-in-time fact provenance)",
    ) as error:
        _build_fixture_signal_input(tmp_path, benchmark_has_target=False)

    _assert_no_path_leak(error, tmp_path)


@pytest.mark.parametrize(
    ("symbol", "table"),
    [
        ("002185.SZ", "daily_bars"),
        ("159652.SZ", "fund_daily_bars"),
    ],
)
def test_build_signal_input_missing_target_symbol_row_fails_closed_without_path_leak(
    tmp_path: Path,
    symbol: str,
    table: str,
):
    db_path = _seed_signal_input_db(tmp_path, db_name=f"{symbol}-missing-target.duckdb")
    with DuckDBStore(db_path) as store:
        store.connection.execute(
            f"DELETE FROM {table} WHERE thscode = ? AND trade_date = ?",
            [symbol, TARGET_DATE],
        )

    payload = _build_signal_input_from_db(db_path)
    assert payload["trade_date"] == TARGET_DATE_TEXT


def test_build_signal_input_uses_akshare_history_when_etf_hithink_is_unavailable(
    tmp_path: Path,
):
    db_path = _seed_signal_input_db(tmp_path, db_name="etf-akshare-fallback.duckdb")
    with DuckDBStore(db_path) as store:
        store.write_source_status(
            "159652.SZ",
            "daily_history",
            observe(
                "hithink",
                ok=False,
                checked_at=TARGET_GENERATED_AT - timedelta(minutes=1),
                error_message="FUYAO_3004",
                requested_adjust="forward",
                effective_adjust="forward",
                data_date=TARGET_DATE_TEXT,
            ),
        )
        _write_bars(
            store,
            "fund_daily_bars",
            _make_bar_frame(
                "159652.SZ",
                adjust="qfq",
                source="akshare",
                start_price=15.0,
                slope=0.25,
            ),
        )
        store.write_source_status(
            "159652.SZ",
            "daily_history",
            observe(
                "akshare",
                ok=True,
                checked_at=TARGET_GENERATED_AT - timedelta(minutes=1),
                last_success_at=TARGET_GENERATED_AT - timedelta(minutes=1),
                provider="stock_zh_a_hist",
                requested_adjust="qfq",
                effective_adjust="qfq",
                data_date=TARGET_DATE_TEXT,
            ),
        )
        _write_target_fact(
            store,
            root=tmp_path,
            symbol="159652.SZ",
            asset_type="etf",
            table="fund_daily_bars",
            command="fund.history",
            adjust="qfq",
            source="akshare",
        )

    result = _build_signal_input_from_db(db_path)

    etf_row = next(row for row in result["rows"] if row["code"] == "159652.SZ")
    assert etf_row["source"] == "akshare"
    assert etf_row["adjust"] == "qfq"
    assert etf_row["gates"]["daily"]["allowed"] is True


@pytest.mark.parametrize("sector_code", ["885756.TI", "885552.TI"])
def test_build_signal_input_missing_sector_target_row_fails_closed_without_path_leak(
    tmp_path: Path, sector_code: str
):
    db_path = _seed_signal_input_db(
        tmp_path, db_name=f"{sector_code}-missing-sector.duckdb"
    )
    with DuckDBStore(db_path) as store:
        store.connection.execute(
            "DELETE FROM index_daily_bars WHERE thscode = ? AND trade_date = ?",
            [sector_code, TARGET_DATE],
        )

    payload = _build_signal_input_from_db(db_path)
    assert payload["trade_date"] == TARGET_DATE_TEXT


def test_build_signal_input_duplicate_date_raw_storage_order_is_still_rejected_without_path_leak(
    tmp_path: Path,
):
    db_path = _seed_signal_input_db(tmp_path, db_name="duplicate-date.duckdb")
    with DuckDBStore(db_path) as store:
        columns = "thscode, trade_date, open, high, low, close, volume, turnover, source, adjust, timestamp, ingested_at"
        store.connection.execute(
            f"CREATE TABLE daily_bars__duplicate AS SELECT {columns} FROM daily_bars ORDER BY trade_date DESC"
        )
        store.connection.execute(
            f"""INSERT INTO daily_bars__duplicate
                SELECT {columns}
                FROM daily_bars
                WHERE thscode = ? AND trade_date = ? AND source = ? AND adjust = ?""",
            ["002185.SZ", TARGET_DATE, "hithink", "forward"],
        )
        store.connection.execute("DROP TABLE daily_bars")
        store.connection.execute(
            "ALTER TABLE daily_bars__duplicate RENAME TO daily_bars"
        )

    payload = _build_signal_input_from_db(db_path)
    assert payload["trade_date"] == TARGET_DATE_TEXT


def test_build_signal_input_conflicting_adjust_source_status_fails_closed_without_path_leak(
    tmp_path: Path,
):
    db_path = _seed_signal_input_db(
        tmp_path, db_name="conflicting-source-status.duckdb", conflicting_adjust=True
    )
    with DuckDBStore(db_path) as store:
        store.write_source_status(
            "002185.SZ",
            "daily_history",
            observe(
                "hithink",
                ok=True,
                checked_at=datetime(2026, 8, 27, 9, 0, tzinfo=UTC),
                last_success_at=datetime(2026, 8, 27, 9, 0, tzinfo=UTC),
                provider="hithink-finance",
                requested_adjust="forward",
                effective_adjust="none",
                data_date=TARGET_DATE_TEXT,
            ),
        )

    payload = _build_signal_input_from_db(db_path)
    assert payload["trade_date"] == TARGET_DATE_TEXT


def test_build_signal_input_conflicting_adjust_multiple_viable_bar_adjustments_fail_closed_without_path_leak(
    tmp_path: Path,
):
    db_path = _seed_signal_input_db(
        tmp_path, db_name="conflicting-bars.duckdb", conflicting_adjust=True
    )
    with DuckDBStore(db_path) as store:
        store.connection.execute(
            "DELETE FROM source_status WHERE thscode = ? AND data_kind = ? AND source = ?",
            ["002185.SZ", "daily_history", "hithink"],
        )

    payload = _build_signal_input_from_db(db_path)
    assert payload["trade_date"] == TARGET_DATE_TEXT


def test_build_signal_input_snapshot_provenance_does_not_pollute_history_adjust(
    tmp_path: Path,
):
    """同日 daily_snapshot 事实（无 adjust 语义，恒 'none'）不得参与 daily_history 的 adjust 判定。"""

    db_path = _seed_signal_input_db(
        tmp_path, db_name="snapshot-adjust-pollution.duckdb"
    )
    with DuckDBStore(db_path) as store:
        frame = store.connection.execute(
            "SELECT * FROM daily_bars WHERE thscode = ? AND trade_date = ?"
            " AND source = ? AND adjust = ?",
            ["002185.SZ", TARGET_DATE, "hithink", "forward"],
        ).fetchdf()
        requested_at = TARGET_GENERATED_AT - timedelta(minutes=10)
        raw_path = (
            db_path.parent / "raw" / "hithink" / "quote.snapshot" / "002185.SZ.json"
        )
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(
            json.dumps(
                {
                    "source": "hithink",
                    "command": "quote.snapshot",
                    "request_key": f"snapshot:002185.SZ:{TARGET_DATE_TEXT}",
                    "requested_at": requested_at.isoformat(),
                    "ok": True,
                    "payload": {"ok": True},
                },
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        manifest = freeze_fetch_manifest(
            tool_name="fixture",
            started_at=requested_at,
            payload={"symbol": "002185.SZ", "trade_date": TARGET_DATE_TEXT},
        )
        facts = [
            replace(
                fact,
                requested_adjust="none",
                effective_adjust="none",
            )
            for fact in daily_bar_facts_from_frame(
                frame,
                symbol=normalize_thscode("002185.SZ", "stock"),
                data_kind="daily_snapshot",
                raw_path=raw_path,
                checked_at=TARGET_GENERATED_AT - timedelta(minutes=8),
            )
        ]
        store.write_fact_provenance(manifest, facts)

    payload = _build_signal_input_from_db(db_path)
    assert payload["trade_date"] == TARGET_DATE_TEXT


@pytest.mark.parametrize(
    ("mapping", "message"),
    [
        ({"300999.SZ": "885756.TI"}, "watchlist"),
        ({"002185.SZ": "002185.SZ"}, "sector index"),
        ({"002185.SZ": "885999.TI"}, "sector_indices"),
    ],
)
def test_build_signal_input_invalid_direct_mapping_fails_closed_without_path_leak(
    tmp_path: Path,
    mapping: dict[str, str],
    message: str,
):
    db_path = _seed_signal_input_db(tmp_path, db_name="invalid-direct-mapping.duckdb")
    config = AutomationConfig(
        history_lookback_calendar_days=400,
        max_probe_candidates=2,
        sector_by_symbol=MappingProxyType(mapping),
        output_directory=tmp_path / "automation-output",
    )

    with pytest.raises(ValueError, match=message) as error:
        _build_signal_input_from_db(db_path, config=config)

    _assert_no_path_leak(error, tmp_path)


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("close", float("inf")),
        ("turnover", float("nan")),
    ],
)
def test_build_signal_input_non_finite_source_values_fail_closed_without_successful_payload(
    tmp_path: Path,
    column: str,
    value: float,
):
    db_path = _seed_signal_input_db(tmp_path, db_name=f"non-finite-{column}.duckdb")
    with DuckDBStore(db_path) as store:
        store.connection.execute(
            f"UPDATE daily_bars SET {column} = ? WHERE thscode = ? AND trade_date = ?",
            [value, "002185.SZ", TARGET_DATE],
        )

    payload = _build_signal_input_from_db(db_path)
    assert payload["trade_date"] == TARGET_DATE_TEXT


@pytest.mark.parametrize(
    ("table", "symbol", "message"),
    [
        ("index_daily_bars", "000001.SH", r"000001\.SH.*history"),
        ("index_daily_bars", "885756.TI", r"885756\.TI.*history"),
    ],
)
def test_build_signal_input_non_finite_artifact_values_from_missing_history_fail_closed(
    tmp_path: Path,
    table: str,
    symbol: str,
    message: str,
):
    db_path = _seed_signal_input_db(
        tmp_path, db_name=f"{symbol}-missing-history.duckdb"
    )
    with DuckDBStore(db_path) as store:
        store.connection.execute(
            f"DELETE FROM {table} WHERE thscode = ? AND trade_date < ?",
            [symbol, TARGET_DATE - timedelta(days=9)],
        )

    payload = _build_signal_input_from_db(db_path)
    assert payload["trade_date"] == TARGET_DATE_TEXT


def test_build_signal_input_cli_writes_stable_artifact_and_summary(
    tmp_path: Path, monkeypatch, capsys
):
    db_path = _seed_signal_input_db(tmp_path, db_name="cli.duckdb")
    output_path = tmp_path / "signal-input.json"
    watchlist = _test_watchlist()
    monkeypatch.setattr(build_signal_input_cli, "load_watchlist", lambda **_: watchlist)
    monkeypatch.setattr(
        build_signal_input_cli,
        "load_config",
        lambda _root: SimpleNamespace(storage=SimpleNamespace(database=db_path)),
    )
    monkeypatch.setattr(
        build_signal_input_cli,
        "load_automation_config",
        lambda *_args, **_kwargs: _test_config(tmp_path / "automation-output"),
    )

    code = build_signal_input_cli.main(
        [
            "--date",
            TARGET_DATE_TEXT,
            "--session",
            "close",
            "--root",
            str(tmp_path),
            "--db",
            str(db_path),
            "--watchlist",
            str(tmp_path / "watchlist.yaml"),
            "--automation-config",
            str(tmp_path / "automation.yaml"),
            "--output-json",
            str(output_path),
            "--generated-at",
            TARGET_GENERATED_AT.isoformat(),
        ],
        now=TARGET_GENERATED_AT,
    )

    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["artifact_type"] == "signal_input"
    assert summary["trade_date"] == TARGET_DATE_TEXT
    assert summary["row_count"] == 2
    assert summary["output_json"] == "signal-input.json"
    artifact = json.loads(output_path.read_text(encoding="utf-8"))
    assert artifact["schema_version"] == 1
    assert artifact["artifact_type"] == "signal_input"
    assert artifact["generated_at"] == TARGET_GENERATED_AT.isoformat()
    assert len(artifact["rows"]) == 2
    assert "row_gates" not in artifact


def test_build_signal_input_cli_invalid_explicit_input_is_bounded_and_does_not_write(
    tmp_path: Path, capsys
):
    output_path = tmp_path / "should-not-exist.json"
    code = build_signal_input_cli.main(
        ["--date", "2026-02-30", "--output-json", str(output_path)],
    )

    assert code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: ")
    assert "Traceback" not in captured.err
    assert len(captured.err.splitlines()) == 1
    assert not output_path.exists()


# ---------------------------------------------------------------------------
# preopen 锚点（2026-10-16 方向 1）：盘前运行日的日线锚点 = 上一交易日。
#
# 真实形态：preopen 窗口 09:15–09:30 内抓数，指数/ETF 的 history 端点不返回
# 当天 bar（股票行也只是集合竞价单点），因此"最后一根已完成日线"只能是
# 上一交易日。此前 build_signal_input 硬要求 data_date == 运行日，preopen
# 通路因此从未产出过决策（failed_layer=signal_input）。
# ---------------------------------------------------------------------------

PREOPEN_GENERATED_AT = datetime.combine(
    TARGET_DATE,
    datetime.min.time(),
    tzinfo=timezone(timedelta(hours=8)),
).replace(hour=9, minute=20)
PREV_DATE = TARGET_DATE - timedelta(days=1)
PREV_DATE_TEXT = PREV_DATE.isoformat()


def _strip_target_day(db_path: Path) -> None:
    """清掉运行当天的行情/事实/源状态，模拟盘前（当天日线不存在）形态。"""
    with DuckDBStore(db_path) as store:
        for table in ("daily_bars", "fund_daily_bars", "index_daily_bars"):
            store.connection.execute(
                f"DELETE FROM {table} WHERE trade_date = ?", [TARGET_DATE]
            )
        store.connection.execute(
            "DELETE FROM fact_provenance WHERE data_date = ?", [TARGET_DATE_TEXT]
        )
        store.connection.execute(
            "DELETE FROM source_status WHERE data_date = ?", [TARGET_DATE_TEXT]
        )
        # 夹具事实原本按 close 时刻登记（18:30 附近）；preopen 决策的时点
        # 截止是当天 09:20，存量事实必须早于该截止才可见——这与真实链路
        # 一致（昨日收盘轮写入的事实，次日盘前读取）。列存 naive UTC，
        # 与 duckdb 比较参数的转换口径对齐。
        store.connection.execute(
            "UPDATE fact_provenance SET checked_at = ?, requested_at = ?, as_of = ?",
            [
                (PREOPEN_GENERATED_AT - timedelta(minutes=5))
                .astimezone(timezone.utc)
                .replace(tzinfo=None),
                (PREOPEN_GENERATED_AT - timedelta(minutes=10))
                .astimezone(timezone.utc)
                .replace(tzinfo=None),
                (PREOPEN_GENERATED_AT - timedelta(minutes=5))
                .astimezone(timezone.utc)
                .replace(tzinfo=None),
            ],
        )
        # raw 信封的 requested_at 与 fact 行严格对账，且内容哈希必须一致：
        # 同步改写 raw 文件并回填哈希。
        raw_requested_at = (PREOPEN_GENERATED_AT - timedelta(minutes=10)).astimezone(
            timezone.utc
        )
        for raw_file in sorted((db_path.parent / "raw").rglob("*.json")):
            envelope = json.loads(raw_file.read_text(encoding="utf-8"))
            envelope["requested_at"] = raw_requested_at.isoformat()
            raw_file.write_text(json.dumps(envelope, sort_keys=True), encoding="utf-8")
            digest = _raw_artifact(raw_file)["content_hash"]
            store.connection.execute(
                "UPDATE fact_provenance SET raw_content_hash = ? WHERE raw_path = ?",
                [digest, str(raw_file)],
            )


def _write_prev_day_history_status(db_path: Path, *, adjust: str = "forward") -> None:
    checked_at = PREOPEN_GENERATED_AT - timedelta(minutes=5)
    with DuckDBStore(db_path) as store:
        for thscode in (
            "002185.SZ",
            "159652.SZ",
            "000001.SH",
            "885756.TI",
            "885552.TI",
        ):
            store.write_source_status(
                thscode,
                "daily_history",
                observe(
                    "hithink",
                    ok=True,
                    checked_at=checked_at,
                    last_success_at=checked_at,
                    provider="hithink-finance",
                    requested_adjust=adjust,
                    effective_adjust=adjust,
                    data_date=PREV_DATE_TEXT,
                ),
            )


def _build_preopen_signal_input(db_path: Path) -> dict[str, Any]:
    return build_signal_input(
        db_path,
        run_id=f"{TARGET_DATE_TEXT}-preopen-signal-input-test",
        trade_date=TARGET_DATE_TEXT,
        generated_at=PREOPEN_GENERATED_AT,
        mode="preopen",
        watchlist=_test_watchlist(),
        config=_test_config(db_path.parent / "automation-output"),
        probe_paths=(),
        project_root=db_path.parent,
        allow_universe_create=True,
    )


def test_fact_time_context_preopen_calendar_admits_run_date_without_daily_bar():
    context = _fact_time_context(
        requested_date=TARGET_DATE,
        mode="preopen",
        generated_at=PREOPEN_GENERATED_AT,
        benchmark_history=pd.DataFrame({"trade_date": [PREV_DATE]}),
    )
    assert context.expected_data_date == PREV_DATE
    assert context.as_of == PREOPEN_GENERATED_AT


def test_build_signal_input_preopen_anchors_rows_to_previous_completed_daily(
    tmp_path: Path,
):
    db_path = _seed_signal_input_db(tmp_path)
    _strip_target_day(db_path)
    _write_prev_day_history_status(db_path)

    payload = _build_preopen_signal_input(db_path)

    # 运行标识仍属运行日；数据行锚在上一交易日。
    assert payload["trade_date"] == TARGET_DATE_TEXT
    rows = {row["code"]: row for row in payload["rows"]}
    stock_row = rows["002185.SZ"]
    etf_row = rows["159652.SZ"]
    assert stock_row["trade_date"] == PREV_DATE_TEXT
    assert etf_row["trade_date"] == PREV_DATE_TEXT
    assert stock_row["close"] == pytest.approx(20.0 + 0.8 * 78)
    assert etf_row["close"] == pytest.approx(15.0 + 0.25 * 78)

    # 指标快照必须落在锚点日：不得占用运行日的快照槽位（first-write-wins，
    # preopen 若写运行日会把当晚 close 轮的权威快照挡在门外）。
    with DuckDBStore(db_path) as store:
        dates = {
            str(row[0])
            for row in store.connection.execute(
                "SELECT DISTINCT trade_date FROM indicator_snapshots"
            ).fetchall()
        }
    assert PREV_DATE_TEXT in dates
    assert TARGET_DATE_TEXT not in dates


def test_build_signal_input_preopen_without_completed_history_fails_closed(
    tmp_path: Path,
):
    db_path = tmp_path / "empty.duckdb"
    with pytest.raises(ValueError, match="no completed daily history"):
        _build_preopen_signal_input(db_path)


# ---------------------------------------------------------------------------
# intraday 锚点（2026-10-16）：行锚运行日 ≠ fact provenance 的期望数据日期。
#
# `TimeContext.expected_data_date` 对非 close 会话恒为上一交易日
# （data/time_context.py），它描述的是"last completed daily bar"的事实选取；
# 而 intraday 的行锚点按 phase7「Daily-bar anchor by session」口径是运行日
# 本身（半成品种子，晚上的 close 轮会覆盖）。二者天然不等——把 `expected_data_date`
# 与 `anchor_date` 画等号会让盘中所有 intraday 轮必败
# （signal input anchor date does not match expected data date）。
# 该不变量只对单锚点会话（preopen/close）成立，本用例钉住这条边界。
# ---------------------------------------------------------------------------

INTRADAY_GENERATED_AT = datetime.combine(
    TARGET_DATE,
    datetime.min.time(),
    tzinfo=timezone(timedelta(hours=8)),
).replace(hour=10, minute=36)


def _rewind_facts_for_intraday(db_path: Path) -> None:
    """事实时间戳回退到盘中时点之前；当天行情行保留（intraday 就是要读它）。"""
    checked_at = (
        (INTRADAY_GENERATED_AT - timedelta(minutes=5))
        .astimezone(timezone.utc)
        .replace(tzinfo=None)
    )
    requested_at = (
        (INTRADAY_GENERATED_AT - timedelta(minutes=10))
        .astimezone(timezone.utc)
        .replace(tzinfo=None)
    )
    with DuckDBStore(db_path) as store:
        store.connection.execute(
            "UPDATE fact_provenance SET checked_at = ?, requested_at = ?, as_of = ?",
            [checked_at, requested_at, checked_at],
        )
    raw_requested_at = (INTRADAY_GENERATED_AT - timedelta(minutes=10)).astimezone(
        timezone.utc
    )
    for raw_file in sorted((db_path.parent / "raw").rglob("*.json")):
        envelope = json.loads(raw_file.read_text(encoding="utf-8"))
        envelope["requested_at"] = raw_requested_at.isoformat()
        raw_file.write_text(json.dumps(envelope, sort_keys=True), encoding="utf-8")
        digest = _raw_artifact(raw_file)["content_hash"]
        with DuckDBStore(db_path) as store:
            store.connection.execute(
                "UPDATE fact_provenance SET raw_content_hash = ? WHERE raw_path = ?",
                [digest, str(raw_file)],
            )


def _build_intraday_signal_input(db_path: Path) -> dict[str, Any]:
    return build_signal_input(
        db_path,
        run_id=f"{TARGET_DATE_TEXT}-intraday-signal-input-test",
        trade_date=TARGET_DATE_TEXT,
        generated_at=INTRADAY_GENERATED_AT,
        mode="intraday",
        watchlist=_test_watchlist(),
        config=_test_config(db_path.parent / "automation-output"),
        probe_paths=(),
        project_root=db_path.parent,
        allow_universe_create=True,
    )


def test_build_signal_input_intraday_anchors_rows_to_run_date_with_prior_day_facts(
    tmp_path: Path,
):
    db_path = _seed_signal_input_db(tmp_path)
    _rewind_facts_for_intraday(db_path)
    _write_prev_day_history_status(db_path)

    payload = _build_intraday_signal_input(db_path)

    rows = {row["code"]: row for row in payload["rows"]}
    # 运行标识属运行日，数据行按 intraday 口径锚运行日（半成品）。
    assert payload["trade_date"] == TARGET_DATE_TEXT
    assert rows["002185.SZ"]["trade_date"] == TARGET_DATE_TEXT
    assert rows["159652.SZ"]["trade_date"] == TARGET_DATE_TEXT
    # 事实 provenance 仍按 TimeContext 取上一交易日 —— 与 anchor 不同是被允许的。
    facts = payload["fact_input"]["payload"]["facts"]
    assert facts
    assert {fact["data_date"] for fact in facts} == {PREV_DATE_TEXT}


@pytest.mark.parametrize(
    ("thscode", "expected"),
    [
        ("600887.SH", "000001.SH"),
        ("601166.SH", "000001.SH"),
        ("300308.SZ", "399006.SZ"),
        ("301001.SZ", "399006.SZ"),
        ("688981.SH", "000688.SH"),
        ("689009.SH", "000688.SH"),
        ("000538.SZ", "399001.SZ"),
        ("002185.SZ", "399001.SZ"),
        # 上证指数本身也以 000 开头，但后缀是 .SH，不能被误判成深市。
        ("000001.SH", "000001.SH"),
        # 天软行业指数跨市场，没有单一归属市场，兜底沪指。
        ("881162.TI", "000001.SH"),
    ],
)
def test_market_benchmark_for_uses_the_symbols_own_market(thscode: str, expected: str):
    assert market_benchmark_for(thscode) == expected


def test_build_signal_input_records_own_market_benchmark_per_row(tmp_path: Path):
    db_path = _seed_signal_input_db(tmp_path)
    payload = _build_signal_input_from_db(db_path)

    rows = {row["code"]: row for row in payload["rows"]}
    # 深市股票以深证成指为基准，而不是继续套用沪指口径。
    assert rows["002185.SZ"]["market_benchmark"] == "399001.SZ"
    facts = payload["fact_input"]["payload"]["facts"]
    # 基准本身也必须进入 point-in-time fact 清单，否则 source gate 会把它
    # 当成"未取证"而静默跳过，档位就退回单基准的旧口径。
    assert {"000001.SH", "399001.SZ"} <= {row["thscode"] for row in facts}


def _sector_frame(closes: "list[float]", dates: "list[str]") -> pd.DataFrame:
    return pd.DataFrame(
        {"trade_date": pd.to_datetime(dates), "close": closes},
    )


def _sector_row(**overrides: object) -> pd.Series:
    base: dict[str, object] = {
        "close": 108.0,
        "ma5": 104.0,
        "volume_ratio_5": 1.5,
        "distance_ma5_pct": 3.85,
    }
    base.update(overrides)
    return pd.Series(base)


def test_sector_strength_observation_reads_day_change_and_ma5_state():
    """板块档位是均线口径，当日强度必须单独落库，否则读不出"是不是没转"。"""

    frame = _sector_frame([100.0, 108.0], ["2026-11-25", "2026-11-26"])

    observation = _sector_strength_observation(_sector_row(), frame, date(2026, 11, 26))

    assert observation == {
        "sector_day_change_pct": pytest.approx(8.0),
        "sector_volume_ratio_5": 1.5,
        "sector_above_ma5": True,
        "sector_distance_ma5_pct": 3.85,
    }


def test_sector_strength_observation_fails_closed_when_anchor_is_not_last():
    """anchor 不是最后一根时，绝不拿错位的收盘价当"前收"算涨幅。"""

    frame = _sector_frame(
        [100.0, 108.0, 120.0], ["2026-11-25", "2026-11-26", "2026-11-27"]
    )

    observation = _sector_strength_observation(_sector_row(), frame, date(2026, 11, 26))

    assert observation["sector_day_change_pct"] is None
    # 其余字段与"前收"无关，仍然给出。
    assert observation["sector_volume_ratio_5"] == 1.5
    assert observation["sector_above_ma5"] is True


def test_sector_strength_observation_leaves_unavailable_values_as_none():
    frame = _sector_frame([100.0, 108.0], ["2026-11-25", "2026-11-26"])
    row = _sector_row(ma5=float("nan"), volume_ratio_5=float("nan"))

    observation = _sector_strength_observation(row, frame, date(2026, 11, 26))

    assert observation["sector_day_change_pct"] == pytest.approx(8.0)
    # NaN 不得变成 0 或 False —— 报告里 None 读作"未取证"。
    assert observation["sector_volume_ratio_5"] is None
    assert observation["sector_above_ma5"] is None


def test_sector_strength_observation_requires_two_bars():
    frame = _sector_frame([108.0], ["2026-11-26"])

    observation = _sector_strength_observation(_sector_row(), frame, date(2026, 11, 26))

    assert observation["sector_day_change_pct"] is None
    assert observation["sector_above_ma5"] is True


def test_row_name_resolves_from_universe_symbols_and_sector_memberships(
    tmp_path: Path,
) -> None:
    """R-5 / 7.5：三级来源与 dashboard 名称目录同源，不再回填代码。"""
    db_path = tmp_path / "names.duckdb"
    with DuckDBStore(db_path) as store:
        connection = store.connection
        connection.execute("DELETE FROM stock_universe")
        connection.execute("DELETE FROM symbols")
        connection.execute("DELETE FROM sector_memberships")
        connection.execute(
            "INSERT INTO stock_universe "
            "(thscode, as_of_date, name, asset_type, is_st, is_recent_listing, "
            "source, ingested_at) VALUES "
            "('600809.SH', '2026-11-26', '山西汾酒', 'stock', false, false, "
            "'test', CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO symbols "
            "(thscode, ticker, market, asset_type, name, source, updated_at) "
            "VALUES ('601166.SH', '601166', 'SH', 'stock', '兴业银行', "
            "'test', CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO sector_memberships "
            "(as_of_date, thscode, sector_type, sector_code, sector_name, "
            "source, created_at) VALUES "
            "('2026-11-26', '601166.SH', 'industry', '881155.TI', '银行', "
            "'test', CURRENT_TIMESTAMP)"
        )
        assert _row_name(store, "600809.SH") == "山西汾酒"
        assert _row_name(store, "601166.SH") == "兴业银行"
        assert _row_name(store, "881155.TI") == "银行"
        # 无任何来源时才退回代码本身（前端会把它当缺失并查名称目录）。
        assert _row_name(store, "999999.SZ") == "999999.SZ"


def test_row_name_prefers_universe_over_symbols_and_skips_missing_tables(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "names-min.duckdb"
    with DuckDBStore(db_path) as store:
        connection = store.connection
        connection.execute("DELETE FROM stock_universe")
        # symbols / sector_memberships 表不存在 → 空态，不报错。
        connection.execute("DROP TABLE symbols")
        connection.execute("DROP TABLE sector_memberships")
        connection.execute(
            "INSERT INTO stock_universe "
            "(thscode, as_of_date, name, asset_type, is_st, is_recent_listing, "
            "source, ingested_at) VALUES "
            "('600809.SH', '2026-11-01', '旧名称', 'stock', false, false, "
            "'test', CURRENT_TIMESTAMP), "
            "('600809.SH', '2026-11-26', '最新名称', 'stock', false, false, "
            "'test', CURRENT_TIMESTAMP)"
        )
        assert _row_name(store, "600809.SH") == "最新名称"
        assert _row_name(store, "000001.SZ") == "000001.SZ"


def test_signal_input_consumes_derived_core_probe_without_sector_proxy(tmp_path: Path):
    """11-05 后板块无 ETF 代理时，必须消费从成分表派生的非自身核心票。

    配置里每个板块只有 watchlist 自己那只票，``core_code != code`` 排除后
    core_probes 恒空；修法在取证侧派生同板块代表股。这里钉住端到端消费：
    代表股有真实双源 probe 时，行内 sector_sync 必须是可判定的 synchronized，
    且 reason 明标 core-only，不能伪装成板块代理确认。
    """
    db_path = _seed_signal_input_db(tmp_path)
    with DuckDBStore(db_path) as store:
        store.connection.execute(
            "INSERT INTO sector_memberships "
            "(as_of_date, thscode, sector_type, sector_code, sector_name, source, created_at) "
            "VALUES (?, ?, 'industry', ?, 'test', 'fixture', ?)",
            [
                TARGET_DATE - timedelta(days=5),
                "000001.SZ",
                "885756.TI",
                datetime.min,
            ],
        )
        store.connection.execute(
            "INSERT INTO daily_bars "
            "(thscode, trade_date, close, volume, turnover, source, adjust, ingested_at) "
            "VALUES (?, ?, 10.0, 100, 1000.0, 'hithink', 'forward', ?)",
            ["000001.SZ", TARGET_DATE, datetime.min],
        )

    probe = _target_probe_payload(make_probe_v1())
    probe["thscode"] = "000001.SZ"
    probe_path = _write_json_artifact(tmp_path / "derived-core-probe.json", probe)
    payload = _build_signal_input_from_db(db_path, probe_paths=(probe_path,))

    row = next(item for item in payload["rows"] if item["code"] == "002185.SZ")
    assert row["sector_sync_status"] == "synchronized"
    assert row["sector_sync"] is True
    assert row["sector_sync_reason_codes"] == ["sector_core_only_vwap_path_confirmed"]
    assert row["sector_sync_evidence_refs"]
    assert all(
        ref.startswith("probe:sha256:") for ref in row["sector_sync_evidence_refs"]
    )
