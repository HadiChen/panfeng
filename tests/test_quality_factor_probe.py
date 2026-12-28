"""质量因子横截面 probe（族 4a）测试。

fixture 用内存 DuckDB 建 daily_bars / fundamentals_snapshots 最小结构，
重点钉死预注册判据里最贵的两条：
1. PIT 无前视——``as_of_date <= t`` 才可见；最新 report_period 优先；重述取最新 as_of。
2. 前瞻无效行（T+N 缺失/断档）不得参与分档（族 3 NTILE 教训）。

注意：NTILE(5) 要产出 tile5 至少需要 5 只票——fixture 统一用 5 票工厂。
"""

from __future__ import annotations

import datetime as dt

import duckdb
import pytest

from tools.quality_factor_probe import ROUND_TRIP_COST, _judge, probe

START = "2022-01-01"
END = "2022-06-30"
CODES = ("600001.SH", "600002.SH", "600003.SH", "600004.SH", "600005.SH")
BASE_ROES = {
    "600001.SH": 5.0,
    "600002.SH": 20.0,
    "600003.SH": 35.0,
    "600004.SH": 50.0,
    "600005.SH": 65.0,
}


def _con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE daily_bars (
            thscode VARCHAR, trade_date DATE, close DOUBLE,
            adjust VARCHAR, source VARCHAR
        )
        """
    )
    con.execute(
        """
        CREATE TABLE fundamentals_snapshots (
            thscode VARCHAR, report_period VARCHAR, as_of_date DATE,
            roe_weighted DOUBLE, net_profit_yoy DOUBLE, revenue_yoy DOUBLE,
            source VARCHAR
        )
        """
    )
    return con


def _bars(
    con: duckdb.DuckDBPyConnection, code: str, days: list[str], closes: list[float]
) -> None:
    assert len(closes) >= len(days), "zip 截断坑：closes 必须 >= days 数量"
    con.executemany(
        "INSERT INTO daily_bars VALUES (?, ?, ?, 'forward', 'hithink')",
        [(code, d, c) for d, c in zip(days, closes)],
    )


def _fin(
    con: duckdb.DuckDBPyConnection,
    code: str,
    period: str,
    as_of: str,
    roe: float | None,
) -> None:
    con.execute(
        "INSERT INTO fundamentals_snapshots VALUES (?, ?, ?, ?, 0.0, 0.0, 'hithink')",
        (code, period, as_of, roe),
    )


def _month_days(count: int) -> list[str]:
    """2022-01-03 起连续 N 个工作日的 ISO 日期串。"""
    d = dt.date(2022, 1, 3)
    out: list[str] = []
    while len(out) < count:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def _flat(closes: list[float] | None = None) -> dict[str, list[float]]:
    """5 票默认价格：横盘（毛收益 0）；或指定 600001 的序列、其余横盘。"""
    out = {}
    for i, code in enumerate(CODES):
        out[code] = (
            closes if (closes is not None and code == "600001.SH") else [10.0 + i] * 85
        )
    return out


def _fill_bars(
    con: duckdb.DuckDBPyConnection, closes_by_code: dict[str, list[float]]
) -> None:
    days = _month_days(85)
    for code in CODES:
        _bars(con, code, days, closes_by_code[code])


def _fill_base_roes(con: duckdb.DuckDBPyConnection, as_of: str = "2022-01-01") -> None:
    for code, roe in BASE_ROES.items():
        _fin(con, code, "2021-4", as_of, roe)


def test_ranks_high_roe_into_tile5() -> None:
    con = _con()
    days = _month_days(85)
    # ROE 与后续 20 日收益同向：ROE 越高涨越多 → tile5 最赚
    for i, code in enumerate(CODES):
        drift = 0.001 * i
        _bars(
            con, code, days, [10.0 * (1 + drift * 100 * 0.0002 * j) for j in range(85)]
        )
    _fill_base_roes(con)
    try:
        result = probe(con, START, END, holdings=(20,))
        w = result["holdings"]["20"]["roe_weighted"]
        assert w["all_period"]["5"]["gross_mean"] > w["all_period"]["1"]["gross_mean"]
        assert w["verdict"]["tile_monotonic_correlation"] > 0.5
    finally:
        con.close()


def test_no_lookahead_before_as_of_date() -> None:
    con = _con()
    _fill_bars(con, _flat())
    # 600001 的 ROE 2022-02-15 才披露：1/2 月再平衡不可见，3 月起可见
    _fin(con, "600001.SH", "2021-4", "2022-02-15", BASE_ROES["600001.SH"])
    for code, roe in BASE_ROES.items():
        if code != "600001.SH":
            _fin(con, code, "2021-4", "2022-01-01", roe)
    try:
        result = probe(con, START, END, holdings=(20,), include_debug=True)
        dbg = result["holdings"]["20"]["roe_weighted"]["_debug"]
        codes_by_month = dbg["codes_by_month"]
        assert "600001.SH" not in codes_by_month["2022-01"]  # 未披露不参与
        assert "600001.SH" not in codes_by_month["2022-02"]  # 2-01 仍未披露
        assert "600001.SH" in codes_by_month["2022-03"]  # 3-01 已披露（2-15 <= 3-01）
        assert len(codes_by_month["2022-02"]) == 4
        assert len(codes_by_month["2022-03"]) == 5
    finally:
        con.close()


def test_prefers_latest_report_period() -> None:
    con = _con()
    _fill_bars(con, _flat())
    # 600001 两个 period：旧季报 ROE=5，新中报 ROE=100（同日披露）
    _fin(con, "600001.SH", "2022-1", "2022-03-01", 5.0)
    _fin(con, "600001.SH", "2022-2", "2022-03-01", 100.0)
    for code, roe in BASE_ROES.items():
        if code != "600001.SH":
            _fin(con, code, "2021-4", "2022-01-01", roe)
    try:
        result = probe(con, START, END, holdings=(20,), include_debug=True)
        tile_of = result["holdings"]["20"]["roe_weighted"]["_debug"]["tile_of"][
            "2022-03"
        ]
        # 用新 period（100 = 全场最高）→ tile5；误用旧值（5 = 最低）会掉到 tile1
        assert tile_of["600001.SH"] == 5
    finally:
        con.close()


def test_dedupes_restatement_by_latest_as_of() -> None:
    con = _con()
    _fill_bars(con, _flat())
    # 同 period 重述：as_of 03-01 ROE=5，as_of 03-05 ROE=100 → 取后者
    _fin(con, "600001.SH", "2022-1", "2022-03-01", 5.0)
    _fin(con, "600001.SH", "2022-1", "2022-03-05", 100.0)
    for code, roe in BASE_ROES.items():
        if code != "600001.SH":
            _fin(con, code, "2021-4", "2022-01-01", roe)
    try:
        result = probe(con, "2022-03-06", END, holdings=(20,), include_debug=True)
        tile_of = result["holdings"]["20"]["roe_weighted"]["_debug"]["tile_of"][
            "2022-03"
        ]
        assert tile_of["600001.SH"] == 5
    finally:
        con.close()


def test_null_factor_rows_excluded_from_tiling() -> None:
    con = _con()
    _fill_bars(con, _flat())
    # 600001 ROE 缺失：不参与分档（否则被 NULLS LAST 挤进尾档）
    for code, roe in BASE_ROES.items():
        _fin(con, code, "2021-4", "2022-01-01", None if code == "600001.SH" else roe)
    try:
        result = probe(con, START, END, holdings=(20,), include_debug=True)
        tile_of = result["holdings"]["20"]["roe_weighted"]["_debug"]["tile_of"][
            "2022-01"
        ]
        assert "600001.SH" not in tile_of
        assert len(tile_of) == 4
    finally:
        con.close()


def test_forward_missing_rows_not_tiled() -> None:
    """样本末端 T+20 缺失的行不得参与分档（族 3 NTILE 教训）。"""
    con = _con()
    days = _month_days(15)  # 不足 20 个交易日：T+20 全缺失 → 0 信号行
    for code in CODES:
        _bars(con, code, days, [10.0] * 15)
    _fill_base_roes(con)
    try:
        result = probe(con, START, END, holdings=(20,))
        for tile in range(1, 6):
            assert (
                result["holdings"]["20"]["roe_weighted"]["all_period"][str(tile)][
                    "count"
                ]
                == 0
            )
    finally:
        con.close()


def test_monthly_rebalance_only_first_trading_day() -> None:
    con = _con()
    _fill_bars(con, _flat())
    _fill_base_roes(con)
    try:
        result = probe(con, START, END, holdings=(20,), include_debug=True)
        dbg = result["holdings"]["20"]["roe_weighted"]["_debug"]
        signal_dates = dbg["signal_dates"]
        # 每月只出现一个信号日（月内首个交易日）
        months = [d[:7] for d in signal_dates]
        assert len(months) == len(set(months))
        assert set(signal_dates) == {
            "2022-01-03",
            "2022-02-01",
            "2022-03-01",
            "2022-04-01",
        }
    finally:
        con.close()


def test_net_mean_subtracts_round_trip_cost() -> None:
    con = _con()
    _fill_bars(con, _flat())  # 全部横盘：毛收益 0
    _fill_base_roes(con)
    try:
        result = probe(con, START, END, holdings=(20,))
        w = result["holdings"]["20"]["roe_weighted"]["all_period"]["5"]
        assert w["count"] > 0
        assert w["gross_mean"] == pytest.approx(0.0)
        assert w["net_mean"] == pytest.approx(-ROUND_TRIP_COST)
    finally:
        con.close()


def test_judge_thresholds() -> None:
    def stats(
        net: float, gross: float, count: int = 100
    ) -> dict[str, dict[str, float]]:
        return {
            str(t): {
                "count": count,
                "gross_mean": gross * t / 5,
                "net_mean": net * t / 5,
                "win_rate": 0.5,
            }
            for t in range(1, 6)
        }

    # 好：q5 净 ≥1%、spread ≥1%、单调相关高、逐年非负
    yearly = {str(y): stats(0.012, 0.014, 100) for y in range(2022, 2027)}
    verdict = _judge(stats(0.012, 0.014), yearly)
    assert verdict["passed"] is True

    # q5 净不足
    verdict = _judge(stats(0.005, 0.008), yearly)
    assert verdict["passed"] is False

    # 两年为负 → years_nonnegative=3 < 4
    yearly_bad = {
        str(y): stats(0.012 if y % 2 else -0.01, 0.014 if y % 2 else -0.008)
        for y in range(2022, 2027)
    }
    verdict = _judge(stats(0.012, 0.014), yearly_bad)
    assert verdict["passed"] is False

    # 单调性差（倒挂）→ 相关 <0.5
    inverted = {
        str(t): {
            "count": 100,
            "gross_mean": 0.02 - 0.004 * t,
            "net_mean": 0.017 - 0.004 * t,
            "win_rate": 0.5,
        }
        for t in range(1, 6)
    }
    verdict = _judge(inverted, yearly)
    assert verdict["passed"] is False
