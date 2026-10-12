"""钉住什么：休市日跑抓取必须被拒，绝不能写占位行。

为什么必须有这道闸门（都是真实发生过的事故，不是假想风险）：

`tools/fetch_hithink.py` 不判断交易日历。休市日跑它时，CLI 拿不到当日行情，会退到
**快照兜底** —— 把上一交易日的 OHLCV 原样复制成"当天"的行，以 ``adjust='none'`` 写进
``daily_bars`` / ``index_daily_bars`` / ``fund_daily_bars``，凭空造出一个零波动的假交易日。

- 2026-09-12（周六）：daily 8 行 + index 4 行 + fund 2 行；
- 2026-09-25（中秋）：daily 9 行 + index 4 行 + fund 4 行。

合计 31 行脏数据，2026-10-09 才被发现并清理（证据见
``docs/v2/implementation-plan/end-to-end/evidence/holiday-placeholder-cleanup-2026-10-09/``）。
假交易日会被指标层当真 bar 消费（MA / RSI / ATR / 布林全受影响），且事后极难发现。

所以"某日是不是交易日"只能问日历，**不能本地推断**：周末/法定假日的推断不完整，
而 ``daily_bars`` 自身滞后数日（MEMORY.md 有记载），拿它当日历会循环论证。

为什么 fail-closed：拿不到日历时，报错退出比"先抓了再说"安全得多 —— 后者的代价是
把脏数据写进不可变的时点证据链，清理成本远高于一次抓取失败。
"""

from datetime import date
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from panfeng.data.trading_calendar import (
    NonTradingDayError,
    TradingCalendarUnavailable,
    assert_trading_day,
    is_trading_day,
    reset_calendar,
    set_calendar_source,
    trading_days,
)
import tools.fetch_hithink as fetch_hithink

# 与真实 A 股日历一致的切片：09-11(五) 与 09-14(一) 是交易日，中间的 09-12(六) 不是；
# 09-24(四) 与 09-28(一) 是交易日，中间的 09-25(五, 中秋) 不是。
CALENDAR = frozenset(
    {
        date(2026, 8, 28),
        date(2026, 8, 31),
        date(2026, 9, 1),
        date(2026, 9, 11),
        date(2026, 9, 14),
        date(2026, 9, 24),
        date(2026, 9, 28),
        date(2026, 10, 9),
    }
)


@pytest.fixture(autouse=True)
def _isolated_calendar():
    """每个用例都从干净的日历缓存开始，避免进程内缓存互相污染。"""
    reset_calendar()
    set_calendar_source(lambda: CALENDAR)
    yield
    reset_calendar()


# ---------------------------------------------------------------------------
# 日历本身
# ---------------------------------------------------------------------------


def test_known_trading_days_are_recognised():
    assert is_trading_day(date(2026, 9, 11)) is True
    assert is_trading_day(date(2026, 10, 9)) is True


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(date(2026, 9, 12), id="2026-09-12-saturday"),
        pytest.param(date(2026, 9, 25), id="2026-09-25-mid-autumn"),
    ],
)
def test_the_two_days_that_actually_polluted_the_database_are_not_trading_days(value):
    """09-12 与 09-25 是真实污染过库的两天，必须永久钉住。"""

    assert is_trading_day(value) is False


def test_calendar_is_cached_instead_of_re_asking_the_source():
    calls = []

    def source():
        calls.append(1)
        return CALENDAR

    set_calendar_source(source)
    trading_days()
    trading_days()
    trading_days()

    assert len(calls) == 1


def test_missing_calendar_fails_closed_instead_of_guessing():
    def source():
        raise RuntimeError("network is down")

    set_calendar_source(source)

    with pytest.raises(TradingCalendarUnavailable):
        trading_days()


def test_empty_calendar_fails_closed_instead_of_rejecting_everything():
    """空日历说明源坏了，不能静默当成"全都不是交易日"放行或全拒。"""

    set_calendar_source(lambda: ())

    with pytest.raises(TradingCalendarUnavailable):
        trading_days()


def test_assert_trading_day_accepts_a_trading_day():
    assert_trading_day(date(2026, 10, 9))


def test_assert_trading_day_rejects_a_holiday():
    with pytest.raises(NonTradingDayError, match="2026-09-25"):
        assert_trading_day(date(2026, 9, 25))


def test_real_calendar_covers_the_polluted_days_when_the_source_is_reachable():
    """联网冒烟：真日历里 09-12 / 09-25 必须不在表内（离线时跳过）。"""

    set_calendar_source(None)
    try:
        days = trading_days()
    except TradingCalendarUnavailable as exc:  # pragma: no cover - 离线环境
        pytest.skip(f"交易日历源不可用: {exc}")

    assert len(days) > 1000
    assert date(2026, 9, 12) not in days
    assert date(2026, 9, 25) not in days
    assert date(2026, 9, 11) in days


# ---------------------------------------------------------------------------
# 抓取入口守卫
# ---------------------------------------------------------------------------


def _fake_config(tmp_path):
    class Storage:
        database = tmp_path / "panfeng.duckdb"
        raw_directory = tmp_path / "raw"

        @staticmethod
        def ensure():
            return None

    return SimpleNamespace(
        root=tmp_path,
        storage=Storage(),
        hithink_executable="hithink-finance",
        hithink_timeout_seconds=1,
        hithink_min_interval_seconds=0,
        hithink_max_retries=0,
        hithink_backoff_seconds=0,
        hithink_index_history_cache_ttl_seconds=60,
    )


class _NeverFetchedClient:
    """入口守卫若失效，这里会炸 —— 明确表达"休市日不该发起任何请求"。"""

    def run(self, _command, _request_key):
        raise AssertionError("休市日不应该发起任何抓取请求")


class _CountingClient:
    """记录调用，用来证明交易日确实发起了抓取；抓取本身按数据源失败处理。"""

    def __init__(self):
        self.calls: list[list[str]] = []

    def run(self, command, _request_key):
        self.calls.append(list(command))
        raise fetch_hithink.DataSourceError("fake client always fails")


class _RecordingStore:
    def __init__(self):
        self.dataframes = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def upsert_symbols(self, *_args, **_kwargs):
        return None

    def write_dataframe(self, table, frame, *_args, **_kwargs):
        self.dataframes.append((table, frame.copy()))

    def record_raw_ingestion(self, *_args, **_kwargs):
        return None

    def write_fact_provenance(self, *_args, **_kwargs):
        return None

    def write_source_status(self, *_args, **_kwargs):
        return None


def json_or_empty(capsys):
    out = capsys.readouterr().out.strip()
    return json.loads(out) if out else {}


def _run_fetch(
    tmp_path, monkeypatch, capsys, *, date_value, extra_args=(), client=None
):
    store = _RecordingStore()
    client = client or _NeverFetchedClient()
    monkeypatch.setattr(
        fetch_hithink, "load_config", lambda _root: _fake_config(tmp_path)
    )
    monkeypatch.setattr(
        fetch_hithink, "load_watchlist", lambda *_a, **_k: {"metals": ["002185.SZ"]}
    )
    monkeypatch.setattr(fetch_hithink, "HithinkClient", lambda *_a, **_k: client)
    monkeypatch.setattr(fetch_hithink, "DuckDBStore", lambda _path: store)
    monkeypatch.setattr(
        "sys.argv",
        [
            "fetch_hithink.py",
            "--date",
            date_value,
            "--root",
            str(tmp_path),
            "--no-limit-up-pool",
            "--no-limit-down-pool",
            *extra_args,
        ],
    )
    returncode = fetch_hithink.main()
    return returncode, json_or_empty(capsys), store, client


def test_fetch_refuses_a_holiday_before_touching_the_network(
    tmp_path, monkeypatch, capsys
):
    returncode, payload, store, _client = _run_fetch(
        tmp_path, monkeypatch, capsys, date_value="2026-09-25"
    )

    assert returncode == 1
    assert any("not a trading day" in item for item in payload["errors"])
    assert payload["non_trading_day"] is True
    # 关键：既没发起抓取，也没写任何行情行。
    assert store.dataframes == []


def test_fetch_refuses_a_weekend(tmp_path, monkeypatch, capsys):
    returncode, payload, _store, _client = _run_fetch(
        tmp_path, monkeypatch, capsys, date_value="2026-09-12"
    )

    assert returncode == 1
    assert any("not a trading day" in item for item in payload["errors"])


def test_fetch_error_names_the_nearest_trading_days(tmp_path, monkeypatch, capsys):
    """报错要直接给出可改的日期，而不是让人自己去翻日历。"""

    _rc, payload, _store, _client = _run_fetch(
        tmp_path, monkeypatch, capsys, date_value="2026-09-25"
    )
    message = payload["errors"][0]

    assert "2026-09-24" in message
    assert "2026-09-28" in message


def test_fetch_still_runs_on_a_real_trading_day(tmp_path, monkeypatch, capsys):
    """闸门不能把正常交易日也拦掉 —— 必须真的发起抓取。"""

    _rc, payload, _store, client = _run_fetch(
        tmp_path,
        monkeypatch,
        capsys,
        date_value="2026-10-09",
        extra_args=("--no-snapshots",),
        client=_CountingClient(),
    )

    assert "non_trading_day" not in payload
    assert not any("not a trading day" in item for item in payload["errors"])
    assert [command[1] for command in client.calls] == ["history"]


def test_unreachable_calendar_blocks_the_fetch(tmp_path, monkeypatch, capsys):
    """拿不到日历 = 拿不到答案，必须停下来，不能"先抓再说"。"""

    def broken():
        raise RuntimeError("network is down")

    set_calendar_source(broken)
    returncode, payload, store, _client = _run_fetch(
        tmp_path, monkeypatch, capsys, date_value="2026-10-09"
    )

    assert returncode == 1
    assert any("trading calendar unavailable" in item for item in payload["errors"])
    assert store.dataframes == []


# ---------------------------------------------------------------------------
# 第二道闸门：即使入口被显式放行，非交易日行也不许落库
# ---------------------------------------------------------------------------


class _FakeClient:
    """返回一个"休市日也有 bar"的响应 —— 正是 2026-09-25 事故的形状。"""

    def __init__(self, trade_dates, raw_path):
        self.trade_dates = trade_dates
        self.raw_path = raw_path

    def run(self, command, _request_key):
        if command[1] != "history":
            raise AssertionError(command)
        return SimpleNamespace(
            command="market.history",
            payload={
                "data": {
                    "adjust": "forward",
                    "item": [
                        {
                            "date_ms": fetch_hithink.date_ms(value),
                            "open_price": 10.0,
                            "high_price": 11.0,
                            "low_price": 9.5,
                            "close_price": 10.5,
                            "volume": 100,
                            "turnover": 1000.0,
                        }
                        for value in self.trade_dates
                    ],
                }
            },
            raw_path=self.raw_path,
        )


def test_non_trading_day_bars_are_dropped_before_they_reach_the_database(
    tmp_path, monkeypatch, capsys
):
    """即使 CLI 返回了休市日行，也不能写库 —— 这是占位行的真正入口。"""

    raw_path = tmp_path / "raw" / "hithink" / "market.history" / "history.json"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_text(
        json.dumps(
            {
                "source": "hithink",
                "command": "market.history",
                "request_key": "history:002185.SZ:2026-09-24:2026-09-24",
                "requested_at": "2026-09-24T09:00:00+00:00",
                "ok": True,
                "payload": {},
            }
        ),
        encoding="utf-8",
    )

    store = _RecordingStore()
    monkeypatch.setattr(
        fetch_hithink, "load_config", lambda _root: _fake_config(tmp_path)
    )
    monkeypatch.setattr(
        fetch_hithink, "load_watchlist", lambda *_a, **_k: {"metals": ["002185.SZ"]}
    )
    monkeypatch.setattr(
        fetch_hithink,
        "HithinkClient",
        lambda *_a, **_k: _FakeClient(
            [date(2026, 9, 24), date(2026, 9, 25)], str(raw_path)
        ),
    )
    monkeypatch.setattr(fetch_hithink, "DuckDBStore", lambda _path: store)
    monkeypatch.setattr(
        "sys.argv",
        [
            "fetch_hithink.py",
            "--date",
            "2026-09-24",
            "--start-date",
            "2026-09-24",
            "--root",
            str(tmp_path),
            "--no-snapshots",
            "--no-limit-up-pool",
            "--no-limit-down-pool",
        ],
    )

    returncode = fetch_hithink.main()
    payload = json_or_empty(capsys)

    assert returncode == 1  # 有行被拒，必须暴露而不是静默吞掉
    assert any("2026-09-25" in item for item in payload["errors"])
    written = [frame for _table, frame in store.dataframes]
    assert len(written) == 1
    assert written[0]["trade_date"].tolist() == [date(2026, 9, 24)]


def test_drop_guard_keeps_every_row_when_all_dates_are_trading_days():
    """过滤器不能误伤正常数据。"""

    frame = pd.DataFrame(
        {
            "trade_date": [date(2026, 9, 24), date(2026, 9, 28)],
            "thscode": ["002185.SZ", "002185.SZ"],
        }
    )
    errors: list[str] = []

    kept, dropped = fetch_hithink._drop_non_trading_days(
        frame, "daily_bars", date(2026, 9, 28), errors
    )

    assert dropped == 0
    assert kept["trade_date"].tolist() == [date(2026, 9, 24), date(2026, 9, 28)]
    assert errors == []
