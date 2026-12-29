"""钉住什么：trading_days() 首次加载必须单飞（single-flight），并发安全。

背景（2026-12-29 真实事故，不是假想风险）：

dashboard 的月历 / 今日运行端点会并发请求 ``trading_days()``。无锁时两个
线程同时看到 ``_cache is None``，各自调用一次源；akshare 源内部初始化 V8
（mini-racer 0.14），并发首次初始化触发 V8 ``address_pool_manager``
断言，进程直接 SIGTRAP（exit 133）——dashboard 后端被浏览器并发轮询
打死的完整链路。Python 层的 ``TradingCalendarUnavailable`` 兜底接不住
原生崩溃，所以必须在源调用处串行化。

single-flight 语义：并发首次加载时源只被调用一次，所有等待者拿到同一份
缓存；行为与单线程路径完全一致（同一源、同一异常语义、同一缓存）。
"""

import threading
import time

from panfeng.data.trading_calendar import (
    reset_calendar,
    set_calendar_source,
    trading_days,
)

_FIXED_DAYS = ["2026-12-26", "2026-12-28", "2026-12-29"]


def test_concurrent_trading_days_loads_source_exactly_once():
    reset_calendar()
    calls: list[int] = []
    calls_lock = threading.Lock()

    def slow_source() -> list[str]:
        with calls_lock:
            calls.append(1)
        # 放大竞态窗口：无锁实现下并发线程必然都走进源。
        time.sleep(0.05)
        return list(_FIXED_DAYS)

    set_calendar_source(slow_source)
    try:
        results: list[frozenset] = []
        results_lock = threading.Lock()
        barrier = threading.Barrier(8)

        def worker() -> None:
            barrier.wait()
            days = trading_days()
            with results_lock:
                results.append(days)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        reset_calendar()
        set_calendar_source(None)

    assert len(results) == 8
    assert all(days == results[0] for days in results)
    assert len(calls) == 1, (
        f"source was called {len(calls)} times under concurrency; "
        "trading_days() first load must be single-flight"
    )


def test_concurrent_trading_days_share_same_cache_object():
    reset_calendar()
    set_calendar_source(lambda: list(_FIXED_DAYS))
    try:
        barrier = threading.Barrier(8)
        results: list[frozenset] = []
        results_lock = threading.Lock()

        def worker() -> None:
            barrier.wait()
            days = trading_days()
            with results_lock:
                results.append(days)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        reset_calendar()
        set_calendar_source(None)

    # 同一份缓存对象（不是每线程各抓一份再拼起来）。
    assert all(days is results[0] for days in results)
