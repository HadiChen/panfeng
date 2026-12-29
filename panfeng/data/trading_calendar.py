"""A 股交易日历：唯一真源。

为什么必须有它
--------------
``tools/fetch_hithink.py`` 不判断交易日历。休市日跑它时 CLI 拿不到当日行情，会退到
**快照兜底** —— 把上一交易日的 OHLCV 原样复制成"当天"的行，以 ``adjust='none'`` 写进
``daily_bars`` / ``index_daily_bars`` / ``fund_daily_bars``，凭空造出一个零波动的假交易日。

2026-09-12（周六）与 2026-09-25（中秋）都实际发生过，合计污染 31 行，直到 2026-10-09
才被发现并清理（证据见 ``docs/v2/implementation-plan/end-to-end/evidence/
holiday-placeholder-cleanup-2026-10-09/``）。假交易日会被指标层当真 bar 消费
（MA / RSI / ATR / 布林全受影响），而且事后极难发现。

所以"某日是不是交易日"只能问日历，**不能本地推断**：周末与法定假日的推断不完整，
而 ``daily_bars`` 自身滞后数日，拿它当日历是循环论证。

纪律
----
拿不到日历就是拿不到，抛 :class:`TradingCalendarUnavailable`，不猜、不默认放行 ——
把脏数据写进不可变的时点证据链，清理成本远高于一次抓取失败。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import date
import threading

CALENDAR_PROVIDER = "akshare.tool_trade_date_hist_sina"


class TradingCalendarUnavailable(RuntimeError):
    """交易日历拿不到。

    fail-closed：调用方必须停下，不许"先干再说"。
    """


class NonTradingDayError(ValueError):
    """目标日期不是交易日。"""


CalendarSource = Callable[[], Iterable[object]]


def _coerce_days(values: Iterable[object]) -> frozenset[date]:
    """把源返回的任意形状统一成 ``date`` 集合。

    akshare 返回的 ``trade_date`` 在不同版本里是 ``datetime.date`` 或字符串，
    这里一律取 ISO 日期前 10 位，避免调用方各自猜测形状。
    """
    days: set[date] = set()
    for value in values:
        text = str(value).strip()
        if not text:
            continue
        try:
            days.add(date.fromisoformat(text[:10]))
        except ValueError as exc:
            raise TradingCalendarUnavailable(
                f"unparseable trade_date {text!r} from {CALENDAR_PROVIDER}"
            ) from exc
    if not days:
        # 空日历说明源坏了。静默当成"全都不是交易日"会让抓取全线停摆且看不出原因，
        # 当成"全是交易日"则直接放行污染 —— 两种都比报错糟糕。
        raise TradingCalendarUnavailable(
            f"{CALENDAR_PROVIDER} returned an empty trading calendar"
        )
    return frozenset(days)


def _load_akshare_calendar() -> frozenset[date]:
    try:
        import akshare
    except Exception as exc:  # pragma: no cover - 依赖缺席是环境问题
        raise TradingCalendarUnavailable(f"akshare is unavailable: {exc}") from exc
    try:
        frame = akshare.tool_trade_date_hist_sina()
    except Exception as exc:
        raise TradingCalendarUnavailable(f"{CALENDAR_PROVIDER} failed: {exc}") from exc
    try:
        values = list(frame["trade_date"])
    except (KeyError, TypeError) as exc:
        raise TradingCalendarUnavailable(
            f"{CALENDAR_PROVIDER} returned no trade_date column"
        ) from exc
    return _coerce_days(values)


_source: CalendarSource = _load_akshare_calendar
_cache: frozenset[date] | None = None
_load_lock = threading.Lock()


def set_calendar_source(source: CalendarSource | None) -> None:
    """替换日历源；传 ``None`` 恢复默认的 akshare 源。

    供离线测试与冒烟使用 —— 生产路径永远走 akshare。
    """
    global _source, _cache
    _source = _load_akshare_calendar if source is None else source
    _cache = None


def reset_calendar() -> None:
    """丢弃进程内缓存，下次调用重新问源。"""
    global _cache
    _cache = None


def trading_days(*, refresh: bool = False) -> frozenset[date]:
    """返回全部已知交易日。

    进程内缓存：一次抓取只需问一次源，不必每标的每步都重拉。
    并发 single-flight：多线程同时首次加载时源只被调用一次，其余等待缓存。
    无锁的并发首次加载会各自 import akshare 并初始化 V8（mini-racer），
    V8 platform 双重初始化触发 address pool 断言，进程 SIGTRAP 秒死
    （2026-12-29 dashboard 被浏览器并发轮询打死），Python 层 fail-closed
    兜底接不住原生崩溃，所以必须在源调用处串行化。
    """
    global _cache
    if _cache is not None and not refresh:
        return _cache
    with _load_lock:
        if _cache is not None and not refresh:
            return _cache
        # 源抛什么都要收敛成同一个 fail-closed 类型：调用方只需要判断
        # "日历有没有拿到"，不该被迫去辨认 akshare 的异常动物园。
        try:
            values = _source()
        except TradingCalendarUnavailable:
            raise
        except Exception as exc:
            raise TradingCalendarUnavailable(
                f"trading calendar source failed: {exc}"
            ) from exc
        _cache = _coerce_days(values)
        return _cache


def is_trading_day(value: date) -> bool:
    return value in trading_days()


def previous_trading_day(value: date) -> date | None:
    earlier = [day for day in trading_days() if day < value]
    return max(earlier) if earlier else None


def next_trading_day(value: date) -> date | None:
    later = [day for day in trading_days() if day > value]
    return min(later) if later else None


def assert_trading_day(value: date, *, context: str = "target date") -> None:
    """不是交易日就抛 :class:`NonTradingDayError`，并把前后交易日写进报错里。

    报错必须直接给出可改的日期：让人再去翻一遍日历才能继续，等于没有报错。
    """
    if value in trading_days():
        return
    before = previous_trading_day(value)
    after = next_trading_day(value)
    raise NonTradingDayError(
        f"{context} {value.isoformat()} is not a trading day "
        f"(previous={before.isoformat() if before else 'none'}, "
        f"next={after.isoformat() if after else 'none'})"
    )
