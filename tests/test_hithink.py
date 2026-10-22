import json
from datetime import datetime, timezone
from pathlib import Path
import threading

import pytest

import panfeng.data.raw_cache as raw_cache_module
from panfeng.data.hithink import DataSourceError, HithinkClient
from panfeng.data.raw_cache import RawCache


def test_hithink_client_preserves_success_raw_response(tmp_path, monkeypatch):
    class Completed:
        returncode = 0
        stdout = json.dumps(
            {"ok": True, "command": "market.history", "data": {"item": []}}
        )
        stderr = ""

    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: Completed())
    response = HithinkClient("hithink-finance", RawCache(tmp_path), 1).run(
        ["market", "history", "--thscode", "002185.SZ"], "test-request"
    )
    assert response.payload["ok"] is True
    assert (tmp_path / "hithink").exists()


def test_hithink_client_parses_stderr_error_and_keeps_raw(tmp_path, monkeypatch):
    class Completed:
        returncode = 1
        stdout = ""
        stderr = json.dumps(
            {
                "ok": False,
                "command": "fund",
                "error": {"code": "UPSTREAM", "message": "not available"},
            }
        )

    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: Completed())
    with pytest.raises(DataSourceError, match="UPSTREAM: not available") as error:
        HithinkClient("hithink-finance", RawCache(tmp_path), 1).run(
            ["fund", "history", "--thscode", "159516.SZ"], "error-request"
        )
    assert "raw=" in str(error.value)
    assert list((tmp_path / "hithink").rglob("*.json"))


def test_hithink_client_keeps_raw_for_timeout(tmp_path, monkeypatch):
    def timeout(*_args, **_kwargs):
        raise __import__("subprocess").TimeoutExpired("hithink-finance", 1)

    monkeypatch.setattr("subprocess.run", timeout)
    with pytest.raises(DataSourceError, match="timed out"):
        HithinkClient("hithink-finance", RawCache(tmp_path), 1).run(
            ["market", "history"], "timeout-request"
        )
    assert list((tmp_path / "hithink").rglob("*.json"))


def test_hithink_client_rejects_non_json_output_and_keeps_raw(tmp_path, monkeypatch):
    class Completed:
        returncode = 0
        stdout = "not-json"
        stderr = ""

    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: Completed())
    with pytest.raises(DataSourceError, match="invalid JSON"):
        HithinkClient("hithink-finance", RawCache(tmp_path), 1).run(
            ["market", "history"], "invalid-request"
        )
    assert list((tmp_path / "hithink").rglob("*.json"))


def test_hithink_nonzero_exit_marks_raw_response_failed_even_if_payload_says_ok(
    tmp_path, monkeypatch
):
    class Completed:
        returncode = 7
        stdout = json.dumps({"ok": True, "data": {"item": []}})
        stderr = "upstream warning"

    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: Completed())
    with pytest.raises(DataSourceError, match="process exited with code 7"):
        HithinkClient("hithink-finance", RawCache(tmp_path), 1).run(
            ["market", "history"], "exit-request"
        )
    raw = next((tmp_path / "hithink").rglob("*.json"))
    envelope = json.loads(raw.read_text(encoding="utf-8"))
    assert envelope["ok"] is False
    assert "process exited with code 7" in envelope["error_message"]


def test_hithink_client_retries_rate_limit_with_exponential_backoff(
    tmp_path, monkeypatch
):
    attempts = []
    sleeps: list[float] = []

    class Completed:
        def __init__(self, returncode, payload):
            self.returncode = returncode
            self.stdout = json.dumps(payload)
            self.stderr = ""

    def run(*_args, **_kwargs):
        attempts.append(1)
        if len(attempts) <= 2:
            return Completed(
                1,
                {
                    "ok": False,
                    "error": {"code": "FUYAO_429", "message": "request limit exceeded"},
                },
            )
        return Completed(0, {"ok": True, "data": {"item": []}})

    monkeypatch.setattr("subprocess.run", run)
    response = HithinkClient(
        "hithink-finance",
        RawCache(tmp_path),
        1,
        max_retries=2,
        backoff_seconds=2,
        sleep=sleeps.append,
        min_interval_seconds=0,
    ).run(["index", "history"], "retry-request")

    assert response.payload["ok"] is True
    assert len(attempts) == 3
    assert sleeps == [2, 4]


def test_hithink_client_enforces_minimum_interval_between_requests(
    tmp_path, monkeypatch
):
    clock = [0.0]
    sleeps = []

    class Completed:
        returncode = 0
        stdout = json.dumps({"ok": True, "data": {"item": []}})
        stderr = ""

    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: Completed())
    client = HithinkClient(
        "hithink-finance",
        RawCache(tmp_path),
        1,
        min_interval_seconds=1.5,
        sleep=sleep,
        wall_time=lambda: clock[0],
    )

    client.run(["market", "history"], "interval-1")
    client.run(["market", "history"], "interval-2")

    assert sleeps == [1.5]


def test_hithink_clients_share_request_spacing_through_raw_cache(tmp_path, monkeypatch):
    clock = [100.0]
    sleeps = []

    class Completed:
        returncode = 0
        stdout = json.dumps({"ok": True, "data": {"item": []}})
        stderr = ""

    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: Completed())
    cache = RawCache(tmp_path)
    first = HithinkClient(
        "hithink-finance",
        cache,
        1,
        min_interval_seconds=1.5,
        sleep=sleep,
        wall_time=lambda: clock[0],
    )
    second = HithinkClient(
        "hithink-finance",
        RawCache(tmp_path),
        1,
        min_interval_seconds=1.5,
        sleep=sleep,
        wall_time=lambda: clock[0],
    )

    first.run(["market", "history"], "shared-interval-1")
    second.run(["market", "history"], "shared-interval-2")

    assert sleeps == [1.5]


def test_hithink_request_slot_does_not_oversleep_when_wall_clock_moves_backward(
    tmp_path, monkeypatch
):
    wall_times = iter((100.0, 50.0))
    sleeps: list[float] = []

    class Completed:
        returncode = 0
        stdout = json.dumps({"ok": True, "data": {"item": []}})
        stderr = ""

    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: Completed())
    HithinkClient(
        "hithink-finance",
        RawCache(tmp_path),
        1,
        min_interval_seconds=1.5,
        sleep=sleeps.append,
        wall_time=lambda: next(wall_times),
    ).run(["market", "history"], "clock-rollback")

    assert sleeps == []


def test_hithink_request_slot_failure_is_audited_as_data_source_error(
    tmp_path, monkeypatch
):
    limiter_path = tmp_path / "hithink" / ".request-rate"
    limiter_path.mkdir(parents=True)
    monkeypatch.setattr(
        "subprocess.run",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("limiter failure must stop subprocess")
        ),
    )

    with pytest.raises(DataSourceError, match="request limiter failed") as error:
        HithinkClient(
            "hithink-finance",
            RawCache(tmp_path),
            1,
            min_interval_seconds=1.5,
        ).run(["market", "history"], "broken-request-slot")

    assert "raw=" in str(error.value)
    envelope_path = next((tmp_path / "hithink" / "request_limiter").glob("*.json"))
    envelope = json.loads(envelope_path.read_text(encoding="utf-8"))
    assert envelope["ok"] is False
    assert envelope["request_key"] == "broken-request-slot"


def test_hithink_client_uses_index_history_cache_without_subprocess(
    tmp_path, monkeypatch
):
    cache = RawCache(tmp_path)
    cache.write(
        "hithink",
        "index.history",
        "cached-request",
        {"ok": True, "data": {"item": [{"close_price": 1}]}},
        ok=True,
    )
    monkeypatch.setattr(
        "subprocess.run",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("uncached request")
        ),
    )

    response = HithinkClient(
        "hithink-finance",
        cache,
        1,
        index_history_cache_ttl_seconds=60,
        min_interval_seconds=0,
    ).run(["index", "history"], "cached-request")

    assert response.payload["data"]["item"] == [{"close_price": 1}]


def test_hithink_client_ignores_index_history_cache_for_same_day_requests(
    tmp_path, monkeypatch
):
    """当天 bar 在收盘前会一直变化，盘前缓存的残缺 payload 不得被全天复用。

    回归背景：2026-10-16 preopen 轮 09:28（开盘前）抓的 index.history 没有当天 bar，
    被 24h TTL 缓存后，当天所有 intraday 轮都拿不到当天 daily_history 事实行，
    signal_input 以 "point-in-time fact provenance is missing" 失败。
    """

    cache = RawCache(tmp_path)
    stale_key = "history:000001.SH:2026-10-09:2026-10-16"
    cache.write(
        "hithink",
        "index.history",
        stale_key,
        {"ok": True, "data": {"item": [{"close_price": 1}]}},
        ok=True,
    )
    # 固定时钟为北京时间 2026-10-16 09:35（= 01:35 UTC），即 end_date 的当天。
    fixed_ts = datetime(2026, 10, 16, 1, 35, tzinfo=timezone.utc).timestamp()
    calls = []

    class Completed:
        returncode = 0
        stdout = json.dumps({"ok": True, "data": {"item": [{"close_price": 2}]}})
        stderr = ""

    def run(*_args, **_kwargs):
        calls.append(1)
        return Completed()

    monkeypatch.setattr("subprocess.run", run)
    response = HithinkClient(
        "hithink-finance",
        cache,
        1,
        index_history_cache_ttl_seconds=86400,
        min_interval_seconds=0,
        wall_time=lambda: fixed_ts,
    ).run(["index", "history"], stale_key)

    assert calls == [1]
    assert response.payload["data"]["item"] == [{"close_price": 2}]


def test_hithink_client_still_uses_index_history_cache_for_past_dates(
    tmp_path, monkeypatch
):
    """历史日期的 index.history 请求不变：bar 已定型，长 TTL 缓存仍然有效。"""

    cache = RawCache(tmp_path)
    past_key = "history:000001.SH:2026-10-09:2026-10-15"
    cache.write(
        "hithink",
        "index.history",
        past_key,
        {"ok": True, "data": {"item": [{"close_price": 1}]}},
        ok=True,
    )
    fixed_ts = datetime(2026, 10, 16, 1, 35, tzinfo=timezone.utc).timestamp()
    monkeypatch.setattr(
        "subprocess.run",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("past-date request must be served from cache")
        ),
    )

    response = HithinkClient(
        "hithink-finance",
        cache,
        1,
        index_history_cache_ttl_seconds=86400,
        min_interval_seconds=0,
        wall_time=lambda: fixed_ts,
    ).run(["index", "history"], past_key)

    assert response.payload["data"]["item"] == [{"close_price": 1}]


def test_hithink_client_honors_explicit_same_day_cache_ttl(tmp_path, monkeypatch):
    """当天请求的缓存窗口由独立参数控制；窗口内仍允许命中。"""

    cache = RawCache(tmp_path)
    same_day_key = "history:000001.SH:2026-10-09:2026-10-16"
    cache.write(
        "hithink",
        "index.history",
        same_day_key,
        {"ok": True, "data": {"item": [{"close_price": 1}]}},
        ok=True,
    )
    fixed_ts = datetime(2026, 10, 16, 1, 35, tzinfo=timezone.utc).timestamp()
    monkeypatch.setattr(
        "subprocess.run",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("request inside same-day TTL window must hit cache")
        ),
    )

    response = HithinkClient(
        "hithink-finance",
        cache,
        1,
        index_history_cache_ttl_seconds=86400,
        index_history_same_day_cache_ttl_seconds=300,
        min_interval_seconds=0,
        wall_time=lambda: fixed_ts,
    ).run(["index", "history"], same_day_key)

    assert response.payload["data"]["item"] == [{"close_price": 1}]


def test_hithink_client_rejects_negative_same_day_cache_ttl(tmp_path):
    with pytest.raises(ValueError, match="must be non-negative"):
        HithinkClient(
            "hithink-finance",
            RawCache(tmp_path),
            1,
            index_history_same_day_cache_ttl_seconds=-1,
        )


def test_hithink_client_refreshes_expired_index_history_cache(tmp_path, monkeypatch):
    import os

    cache = RawCache(tmp_path)
    stale_path = cache.write(
        "hithink",
        "index.history",
        "expired-client-request",
        {"ok": True, "data": {"item": [{"close_price": 1}]}},
        ok=True,
    )
    old = stale_path.stat().st_mtime - 120
    os.utime(stale_path, (old, old))
    calls = []

    class Completed:
        returncode = 0
        stdout = json.dumps({"ok": True, "data": {"item": [{"close_price": 2}]}})
        stderr = ""

    def run(*_args, **_kwargs):
        calls.append(1)
        return Completed()

    monkeypatch.setattr("subprocess.run", run)
    response = HithinkClient(
        "hithink-finance",
        cache,
        1,
        index_history_cache_ttl_seconds=60,
        min_interval_seconds=0,
    ).run(["index", "history"], "expired-client-request")

    assert calls == [1]
    assert response.payload["data"]["item"] == [{"close_price": 2}]


def test_hithink_client_never_uses_failed_index_history_cache(tmp_path, monkeypatch):
    cache = RawCache(tmp_path)
    cache.write(
        "hithink",
        "index.history",
        "failed-client-request",
        {"ok": False, "error": {"code": "FUYAO_429"}},
        ok=False,
        error_message="rate limited",
    )
    calls = []

    class Completed:
        returncode = 0
        stdout = json.dumps({"ok": True, "data": {"item": [{"close_price": 3}]}})
        stderr = ""

    def run(*_args, **_kwargs):
        calls.append(1)
        return Completed()

    monkeypatch.setattr("subprocess.run", run)
    response = HithinkClient(
        "hithink-finance",
        cache,
        1,
        index_history_cache_ttl_seconds=60,
        min_interval_seconds=0,
    ).run(["index", "history"], "failed-client-request")

    assert calls == [1]
    assert response.payload["data"]["item"] == [{"close_price": 3}]


def test_raw_cache_preserves_retries_for_the_same_request_key(tmp_path):
    cache = RawCache(tmp_path)
    first = cache.write(
        "hithink", "market.history", "same-request", {"attempt": 1}, ok=True
    )
    second = cache.write(
        "hithink",
        "market.history",
        "same-request",
        {"attempt": 2},
        ok=False,
        error_message="timeout",
    )

    assert first != second
    assert json.loads(first.read_text(encoding="utf-8"))["payload"] == {"attempt": 1}
    assert json.loads(second.read_text(encoding="utf-8"))["payload"] == {"attempt": 2}


def test_raw_cache_concurrent_same_key_writes_use_unique_atomic_targets(
    tmp_path, monkeypatch
):
    cache = RawCache(tmp_path)
    cache.write("hithink", "market.history", "same-request", {"attempt": -1}, ok=True)
    barrier = threading.Barrier(8, timeout=5)
    original_dump = json.dump
    fixed_now = datetime(2026, 8, 31, 3, 0, tzinfo=timezone.utc)

    class FrozenDateTime:
        @classmethod
        def now(cls, _timezone):
            return fixed_now

    def synchronized_dump(*args, **kwargs):
        barrier.wait()
        return original_dump(*args, **kwargs)

    monkeypatch.setattr(raw_cache_module, "datetime", FrozenDateTime)
    monkeypatch.setattr(raw_cache_module.json, "dump", synchronized_dump)
    outcomes: list[Path] = []
    errors: list[Exception] = []

    def writer(attempt):
        try:
            outcomes.append(
                cache.write(
                    "hithink",
                    "market.history",
                    "same-request",
                    {"attempt": attempt},
                    ok=True,
                )
            )
        except Exception as exc:  # noqa: BLE001 - the regression asserts no writer fails
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(attempt,)) for attempt in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not errors
    assert all(isinstance(outcome, type(tmp_path)) for outcome in outcomes)
    assert len(set(outcomes)) == 8
    assert sorted(
        json.loads(path.read_text(encoding="utf-8"))["payload"]["attempt"]
        for path in outcomes
    ) == list(range(8))


def test_raw_cache_sanitizes_path_components(tmp_path):
    path = RawCache(tmp_path).write(
        "../outside", "../../command", "safe-key", {}, ok=True
    )
    assert tmp_path in path.parents
    relative_parts = path.relative_to(tmp_path).parts
    assert relative_parts[0] == "_outside"
    assert ".." not in relative_parts


def test_raw_cache_reads_fresh_success_for_same_request_key(tmp_path):
    cache = RawCache(tmp_path)
    path = cache.write(
        "hithink", "index.history", "same-request", {"ok": True}, ok=True
    )

    result = cache.read_success(
        "hithink",
        "index.history",
        "same-request",
        max_age_seconds=60,
        now=datetime.now(timezone.utc),
    )

    assert result is not None
    assert result[0] == path
    assert result[1]["payload"] == {"ok": True}


def test_raw_cache_does_not_read_expired_success(tmp_path):
    cache = RawCache(tmp_path)
    path = cache.write(
        "hithink", "index.history", "expired-request", {"ok": True}, ok=True
    )
    old = path.stat().st_mtime
    import os

    os.utime(path, (old - 120, old - 120))

    assert (
        cache.read_success(
            "hithink",
            "index.history",
            "expired-request",
            max_age_seconds=60,
            now=datetime.now(timezone.utc),
        )
        is None
    )
