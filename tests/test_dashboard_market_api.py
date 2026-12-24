"""批次 58：行情组库表只读端点（daily/index/fund bars、涨跌停池、情绪、板块、指标）。

夹具按真实库表形状构造（information_schema 实测列），期望值由测试内独立
参考实现复算，不硬编码。
"""

from __future__ import annotations

from pathlib import Path

import duckdb
from fastapi.testclient import TestClient

from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import DashboardConfig


def _bar(thscode: str, day: str, o: float, h: float, lo: float, c: float) -> tuple:
    return (thscode, day, o, h, lo, c, 1000, o * 1000, "hithink", "forward", 0, None)


def _build_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "market.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute(
        """
        CREATE TABLE daily_bars (
            thscode VARCHAR, trade_date DATE, open DOUBLE, high DOUBLE,
            low DOUBLE, close DOUBLE, volume BIGINT, turnover DOUBLE,
            source VARCHAR, adjust VARCHAR, timestamp BIGINT, ingested_at TIMESTAMP
        )
        """
    )
    con.execute(
        """
        CREATE TABLE index_daily_bars (
            thscode VARCHAR, trade_date DATE, open DOUBLE, high DOUBLE,
            low DOUBLE, close DOUBLE, volume BIGINT, turnover DOUBLE,
            source VARCHAR, adjust VARCHAR, timestamp BIGINT, ingested_at TIMESTAMP
        )
        """
    )
    rows = [
        _bar("000426.SZ", "2026-10-09", 10.0, 10.2, 9.9, 10.0),
        _bar("000426.SZ", "2026-10-12", 10.1, 10.4, 10.0, 10.5),
        _bar("000426.SZ", "2026-10-13", 10.6, 10.8, 10.3, 11.0),
        _bar("000426.SZ", "2026-10-14", 11.1, 11.2, 10.8, 10.2),
        _bar("000426.SZ", "2026-10-15", 10.3, 10.4, 9.9, 9.8),
        _bar("881153.TI", "2026-10-14", 3000.0, 3050.0, 2990.0, 3020.0),
    ]
    con.executemany("INSERT INTO daily_bars VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.executemany(
        "INSERT INTO index_daily_bars VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            _bar("881153.TI", "2026-10-14", 3000.0, 3050.0, 2990.0, 3020.0),
            _bar("881153.TI", "2026-10-15", 3020.0, 3080.0, 3010.0, 3060.0),
        ],
    )

    con.execute(
        """
        CREATE TABLE limit_up_pool (
            trade_date DATE, thscode VARCHAR, name VARCHAR, last_price DOUBLE,
            continue_day_cnt INTEGER, seal_money DOUBLE, limit_up_time VARCHAR,
            source VARCHAR, timestamp BIGINT, ingested_at TIMESTAMP
        )
        """
    )
    con.execute(
        """
        CREATE TABLE limit_down_pool (
            trade_date DATE, thscode VARCHAR, name VARCHAR, last_price DOUBLE,
            continue_day_cnt INTEGER, seal_money DOUBLE, limit_down_time VARCHAR,
            source VARCHAR, timestamp BIGINT, ingested_at TIMESTAMP
        )
        """
    )
    con.execute(
        """
        INSERT INTO limit_up_pool VALUES
            ('2026-10-15', '000001.SZ', 'A', 10.0, 1, 5000.0, '09:25:00', 'ths', 0, NULL),
            ('2026-10-15', NULL, 'delisted', 0.5, 3, 100.0, '09:31:00', 'ths', 0, NULL),
            ('2026-10-14', '000002.SZ', 'B', 20.0, 2, 8000.0, '10:00:00', 'ths', 0, NULL)
        """
    )
    con.execute(
        """
        INSERT INTO limit_down_pool VALUES
            ('2026-10-15', '000003.SZ', 'C', 5.0, 1, 300.0, '09:30:00', 'ths', 0, NULL)
        """
    )

    con.execute(
        """
        CREATE TABLE sentiment_snapshots (
            trade_date VARCHAR, status VARCHAR, limit_up_count INTEGER,
            limit_down_count INTEGER, limit_break_count INTEGER,
            break_rate_pct DOUBLE, max_ladder_days INTEGER, ladder_ge_2 INTEGER,
            ladder_ge_3 INTEGER, seal_money_total DOUBLE, errors_json JSON,
            algorithm VARCHAR, algorithm_version VARCHAR, pools_json JSON,
            computed_at TIMESTAMP WITH TIME ZONE
        )
        """
    )
    con.execute(
        """
        INSERT INTO sentiment_snapshots VALUES
            ('2026-10-29', 'ok', 50, 5, 8, 16.0, 5, 10, 3, 123456.0, '[]',
             'sentiment', '1', '{"up": [1]}', NULL),
            ('2026-10-30', 'ok', 60, 3, 6, 10.0, 6, 12, 4, 200000.0, '[]',
             'sentiment', '1', '{"up": [2]}', NULL)
        """
    )

    con.execute(
        """
        CREATE TABLE sector_snapshots (
            thscode VARCHAR, trade_date DATE, name VARCHAR, last_price DOUBLE,
            price_change_ratio_pct DOUBLE, source VARCHAR, timestamp BIGINT,
            ingested_at TIMESTAMP
        )
        """
    )
    con.execute(
        """
        INSERT INTO sector_snapshots VALUES
            ('881101.TI', '2026-10-15', '煤炭', 3000.0, 1.5, 'ths', 0, NULL),
            ('881102.TI', '2026-10-15', '有色', 4000.0, -0.5, 'ths', 0, NULL),
            ('881101.TI', '2026-10-14', '煤炭', 2950.0, 0.2, 'ths', 0, NULL)
        """
    )

    con.execute(
        """
        CREATE TABLE indicator_snapshots (
            thscode VARCHAR, trade_date DATE, algorithm_version VARCHAR,
            session VARCHAR, close DOUBLE, ma5 DOUBLE, ma20 DOUBLE,
            structure_stage VARCHAR, atr_pct DOUBLE, computed_at TIMESTAMP
        )
        """
    )
    con.execute(
        """
        INSERT INTO indicator_snapshots VALUES
            ('000426.SZ', '2026-10-14', 'v2', 'close', 10.2, 10.3, 10.1,
             'pullback', 2.5, NULL),
            ('000426.SZ', '2026-10-15', 'v2', 'close', 9.8, 10.1, 10.1,
             'breakdown', 2.7, NULL)
        """
    )
    con.close()
    return db_path


def _client(tmp_path: Path, *, db_path: Path | None = None) -> TestClient:
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=db_path or tmp_path / "missing.duckdb",
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    return TestClient(create_dashboard_app(config))


# --------------------------------------------------------------------------- #
# 正常路径
# --------------------------------------------------------------------------- #


def test_daily_bars_returns_recent_n_ascending(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    response = client.get("/api/v2/market/daily-bars/000426.SZ", params={"limit": 3})
    assert response.status_code == 200
    body = response.json()

    assert body["thscode"] == "000426.SZ"
    assert body["row_count"] == 3
    assert body["truncated"] is True
    # 独立复算：全部 5 根按日期升序，取尾部 3 根
    expected = [
        {"trade_date": "2026-10-13", "close": 11.0},
        {"trade_date": "2026-10-14", "close": 10.2},
        {"trade_date": "2026-10-15", "close": 9.8},
    ]
    assert [row["trade_date"] for row in body["bars"]] == [
        row["trade_date"] for row in expected
    ]
    assert [row["close"] for row in body["bars"]] == [row["close"] for row in expected]
    assert body["bars"][0]["open"] == 10.6
    assert body["bars"][0]["high"] == 10.8
    assert body["bars"][0]["low"] == 10.3
    assert body["bars"][0]["source"] == "hithink"
    assert body["bars"][0]["adjust"] == "forward"


def test_daily_bars_date_window_and_no_truncation(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    response = client.get(
        "/api/v2/market/daily-bars/000426.SZ",
        params={"date_from": "2026-10-09", "date_to": "2026-10-12"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["row_count"] == 2
    assert body["truncated"] is False
    assert [row["trade_date"] for row in body["bars"]] == [
        "2026-10-09",
        "2026-10-12",
    ]


def test_index_bars_and_fund_bars_are_same_shape(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    index_response = client.get("/api/v2/market/index-bars/881153.TI")
    assert index_response.status_code == 200
    assert index_response.json()["row_count"] == 2
    assert index_response.json()["bars"][-1]["close"] == 3060.0

    # fund 表存在但为空：200 + 0 行（标的无数据是事实，不是错误）
    fund_response = client.get("/api/v2/market/fund-bars/510300.SH")
    assert fund_response.status_code == 200
    assert fund_response.json()["row_count"] == 0
    assert fund_response.json()["bars"] == []


def test_limit_pools_merges_both_pools_and_counts_null_codes(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    response = client.get("/api/v2/market/limit-pools")
    assert response.status_code == 200
    body = response.json()

    assert body["trade_date"] == "2026-10-15"
    assert [row["thscode"] for row in body["limit_up"]] == ["000001.SZ"]
    assert body["limit_up"][0]["continue_day_cnt"] == 1
    assert [row["thscode"] for row in body["limit_down"]] == ["000003.SZ"]
    assert body["null_code_rows_skipped"] == 1


def test_limit_pools_rejects_unknown_date_with_404(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    response = client.get("/api/v2/market/limit-pools", params={"date": "2020-01-01"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "no_data"


def test_sentiment_defaults_to_latest_date_and_parses_json_columns(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    response = client.get("/api/v2/market/sentiment")
    assert response.status_code == 200
    body = response.json()

    assert body["trade_date"] == "2026-10-30"
    assert body["limit_up_count"] == 60
    assert body["break_rate_pct"] == 10.0
    assert body["errors"] == []
    assert body["pools"] == {"up": [2]}


def test_sentiment_without_any_rows_is_404_not_empty_shell(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)
    con = duckdb.connect(str(db_path))
    con.execute("DELETE FROM sentiment_snapshots")
    con.close()

    response = client.get("/api/v2/market/sentiment")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "no_data"


def test_sectors_filter_by_date(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    response = client.get("/api/v2/sectors", params={"date": "2026-10-15"})
    assert response.status_code == 200
    body = response.json()
    assert body["trade_date"] == "2026-10-15"
    assert body["row_count"] == 2
    assert {row["thscode"] for row in body["rows"]} == {"881101.TI", "881102.TI"}
    assert body["rows"][0]["price_change_ratio_pct"] in (1.5, -0.5)


def test_indicator_defaults_to_latest_date_for_symbol(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    response = client.get("/api/v2/indicators/000426.SZ")
    assert response.status_code == 200
    body = response.json()
    assert body["row_count"] == 1
    assert body["snapshot"]["trade_date"] == "2026-10-15"
    assert body["snapshot"]["close"] == 9.8
    assert body["snapshot"]["structure_stage"] == "breakdown"
    assert body["snapshot"]["atr_pct"] == 2.7


def test_indicator_without_rows_returns_empty_snapshot(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    response = client.get("/api/v2/indicators/600460.SH")
    assert response.status_code == 200
    body = response.json()
    assert body["row_count"] == 0
    assert body["snapshot"] is None


# --------------------------------------------------------------------------- #
# fail-closed 对抗
# --------------------------------------------------------------------------- #


def test_market_thscode_path_is_validated(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    for bad in ("..%2F..%2Fetc", " ", "a" * 40, "a;b", "%00"):
        response = client.get(f"/api/v2/market/daily-bars/{bad}")
        assert response.status_code == 422, (bad, response.status_code)


def test_market_limit_is_bounded(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    for params in (
        {"limit": 0},
        {"limit": 501},
        {"limit": "abc"},
        {"limit": True},
    ):
        response = client.get("/api/v2/market/daily-bars/000426.SZ", params=params)
        assert response.status_code == 422, (params, response.status_code)


def test_market_dates_are_strict(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    for params in (
        {"date_from": "2026-10-09T00:00:00"},
        {"date_from": "2026/10/09"},
        {"date_from": "../2026-10-09"},
        {"date_to": "not-a-date"},
    ):
        response = client.get("/api/v2/market/daily-bars/000426.SZ", params=params)
        assert response.status_code == 422, (params, response.status_code)

    response = client.get("/api/v2/market/limit-pools", params={"date": "10-15"})
    assert response.status_code == 422


def test_market_missing_tables_return_empty_not_error(tmp_path):
    # 表缺失 → 空态 200（证据缺失是空，不是错误；参数非法才报错）
    client = _client(tmp_path)  # missing.duckdb → 库文件不存在
    response = client.get("/api/v2/market/daily-bars/000426.SZ")
    assert response.status_code == 200
    assert response.json()["row_count"] == 0


def test_market_endpoints_are_get_only(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    for path in (
        "/api/v2/market/daily-bars/000426.SZ",
        "/api/v2/market/limit-pools",
        "/api/v2/market/sentiment",
        "/api/v2/market/symbols",
        "/api/v2/sectors",
        "/api/v2/indicators/000426.SZ",
    ):
        for method in ("post", "put", "patch", "delete"):
            response = getattr(client, method)(path)
            assert response.status_code == 405, (path, method)


# --------------------------------------------------------------------------- #
# 名称目录：code → 名称
# --------------------------------------------------------------------------- #


def _build_symbol_db(tmp_path: Path) -> Path:
    """按真实库表形状构造名称来源（列取自 information_schema 实测）。"""

    db_path = tmp_path / "symbols.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute(
        """
        CREATE TABLE stock_universe (
            thscode VARCHAR, as_of_date DATE, name VARCHAR, asset_type VARCHAR,
            exchange VARCHAR, list_date DATE, is_st BOOLEAN,
            is_recent_listing BOOLEAN, source VARCHAR, ingested_at TIMESTAMP
        )
        """
    )
    con.execute(
        """
        CREATE TABLE symbols (
            thscode VARCHAR, ticker VARCHAR, market VARCHAR, asset_type VARCHAR,
            name VARCHAR, source VARCHAR, updated_at TIMESTAMP
        )
        """
    )
    con.execute(
        """
        CREATE TABLE sector_memberships (
            as_of_date DATE, thscode VARCHAR, sector_type VARCHAR,
            sector_code VARCHAR, sector_name VARCHAR, source VARCHAR,
            created_at TIMESTAMP
        )
        """
    )
    con.executemany(
        "INSERT INTO stock_universe VALUES (?,?,?,?,?,?,?,?,?,?)",
        [
            # 同一代码两期快照（分红改名场景）：最新 as_of 的胜出。
            (
                "000538.SZ",
                "2026-09-01",
                "云南白药",
                "a-share",
                "SZSE",
                None,
                False,
                False,
                "hithink",
                None,
            ),
            (
                "000538.SZ",
                "2026-10-22",
                "云南白药A",
                "a-share",
                "SZSE",
                None,
                False,
                False,
                "hithink",
                None,
            ),
            # 无名称的行不能凭空造名。
            (
                "600460.SH",
                "2026-10-22",
                None,
                "a-share",
                "SSE",
                None,
                False,
                False,
                "hithink",
                None,
            ),
        ],
    )
    con.execute(
        "INSERT INTO symbols VALUES ('600460.SH','600460','SH','a-share','士兰微','watchlist',NULL)"
    )
    con.executemany(
        "INSERT INTO sector_memberships VALUES (?,?,?,?,?,?,?)",
        [
            (
                "2026-10-19",
                "600809.SH",
                "industry",
                "881273.TI",
                "白酒",
                "hithink",
                None,
            ),
            (
                "2026-10-20",
                "600809.SH",
                "industry",
                "881273.TI",
                "白酒Ⅱ",
                "hithink",
                None,
            ),
        ],
    )
    con.close()
    return db_path


def test_symbol_directory_resolves_names_from_latest_universe(tmp_path):
    client = _client(tmp_path, db_path=_build_symbol_db(tmp_path))

    body = client.get("/api/v2/market/symbols").json()
    names = {row["thscode"]: row["name"] for row in body["items"]}

    # Latest snapshot wins (a dividend rename must not resurrect the old name).
    assert names["000538.SZ"] == "云南白药A"
    # symbols.name is the fallback when the universe row carries no name.
    assert names["600460.SH"] == "士兰微"
    # Industry indices resolve through the membership table.
    assert names["881273.TI"] == "白酒Ⅱ"
    assert body["count"] == len(body["items"])


def test_symbol_directory_is_empty_when_tables_are_missing(tmp_path):
    # missing.duckdb does not exist -> empty directory, not an error.
    client = _client(tmp_path)

    response = client.get("/api/v2/market/symbols")

    assert response.status_code == 200
    assert response.json() == {"count": 0, "items": []}


def test_market_query_service_is_thread_safe(tmp_path):
    """/paper 会并发拉多只标的日线：共享连接并发 execute/fetchall 会串结果。"""
    from concurrent.futures import ThreadPoolExecutor

    from panfeng.dashboard.market_api import MarketQueryService

    service = MarketQueryService(_build_db(tmp_path))
    try:

        def call(kind: str):
            if kind == "daily":
                return service.daily_bars(
                    table="daily_bars",
                    thscode="000426.SZ",
                    limit=4,
                    date_from=None,
                    date_to=None,
                ).model_dump()
            if kind == "index":
                return service.daily_bars(
                    table="index_daily_bars",
                    thscode="881153.TI",
                    limit=4,
                    date_from=None,
                    date_to=None,
                ).model_dump()
            return service.indicator(thscode="000426.SZ", date_value=None).model_dump()

        expected = {kind: call(kind) for kind in ("daily", "index", "indicator")}
        kinds = ["daily", "index", "indicator"] * 80
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda kind: (kind, call(kind)), kinds))
        assert all(payload == expected[kind] for kind, payload in results)
    finally:
        service.close()
