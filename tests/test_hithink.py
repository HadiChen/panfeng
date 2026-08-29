import json
from datetime import datetime, timezone

import pytest

from panfeng.data.hithink import DataSourceError, HithinkClient
from panfeng.data.raw_cache import RawCache


def test_hithink_client_preserves_success_raw_response(tmp_path, monkeypatch):
    class Completed:
        returncode = 0
        stdout = json.dumps({"ok": True, "command": "market.history", "data": {"item": []}})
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
        stderr = json.dumps({"ok": False, "command": "fund", "error": {"code": "UPSTREAM", "message": "not available"}})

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
        HithinkClient("hithink-finance", RawCache(tmp_path), 1).run(["market", "history"], "timeout-request")
    assert list((tmp_path / "hithink").rglob("*.json"))


def test_hithink_client_rejects_non_json_output_and_keeps_raw(tmp_path, monkeypatch):
    class Completed:
        returncode = 0
        stdout = "not-json"
        stderr = ""

    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: Completed())
    with pytest.raises(DataSourceError, match="invalid JSON"):
        HithinkClient("hithink-finance", RawCache(tmp_path), 1).run(["market", "history"], "invalid-request")
    assert list((tmp_path / "hithink").rglob("*.json"))


def test_hithink_nonzero_exit_marks_raw_response_failed_even_if_payload_says_ok(tmp_path, monkeypatch):
    class Completed:
        returncode = 7
        stdout = json.dumps({"ok": True, "data": {"item": []}})
        stderr = "upstream warning"

    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: Completed())
    with pytest.raises(DataSourceError, match="process exited with code 7"):
        HithinkClient("hithink-finance", RawCache(tmp_path), 1).run(["market", "history"], "exit-request")
    raw = next((tmp_path / "hithink").rglob("*.json"))
    envelope = json.loads(raw.read_text(encoding="utf-8"))
    assert envelope["ok"] is False
    assert "process exited with code 7" in envelope["error_message"]


def test_hithink_client_retries_rate_limit_with_backoff(tmp_path, monkeypatch):
    attempts = []
    sleeps = []

    class Completed:
        def __init__(self, returncode, payload):
            self.returncode = returncode
            self.stdout = json.dumps(payload)
            self.stderr = ""

    def run(*_args, **_kwargs):
        attempts.append(1)
        if len(attempts) == 1:
            return Completed(1, {"ok": False, "error": {"code": "FUYAO_429", "message": "request limit exceeded"}})
        return Completed(0, {"ok": True, "data": {"item": []}})

    monkeypatch.setattr("subprocess.run", run)
    response = HithinkClient(
        "hithink-finance",
        RawCache(tmp_path),
        1,
        max_retries=1,
        backoff_seconds=2,
        sleep=sleeps.append,
        min_interval_seconds=0,
    ).run(["index", "history"], "retry-request")

    assert response.payload["ok"] is True
    assert len(attempts) == 2
    assert sleeps == [2]


def test_hithink_client_enforces_minimum_interval_between_requests(tmp_path, monkeypatch):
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
        monotonic=lambda: clock[0],
    )

    client.run(["market", "history"], "interval-1")
    client.run(["market", "history"], "interval-2")

    assert sleeps == [1.5]


def test_hithink_client_uses_index_history_cache_without_subprocess(tmp_path, monkeypatch):
    cache = RawCache(tmp_path)
    cache.write(
        "hithink",
        "index.history",
        "cached-request",
        {"ok": True, "data": {"item": [{"close_price": 1}]}},
        ok=True,
    )
    monkeypatch.setattr("subprocess.run", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("uncached request")))

    response = HithinkClient(
        "hithink-finance",
        cache,
        1,
        index_history_cache_ttl_seconds=60,
        min_interval_seconds=0,
    ).run(["index", "history"], "cached-request")

    assert response.payload["data"]["item"] == [{"close_price": 1}]


def test_raw_cache_preserves_retries_for_the_same_request_key(tmp_path):
    cache = RawCache(tmp_path)
    first = cache.write("hithink", "market.history", "same-request", {"attempt": 1}, ok=True)
    second = cache.write("hithink", "market.history", "same-request", {"attempt": 2}, ok=False, error_message="timeout")

    assert first != second
    assert json.loads(first.read_text(encoding="utf-8"))["payload"] == {"attempt": 1}
    assert json.loads(second.read_text(encoding="utf-8"))["payload"] == {"attempt": 2}


def test_raw_cache_sanitizes_path_components(tmp_path):
    path = RawCache(tmp_path).write("../outside", "../../command", "safe-key", {}, ok=True)
    assert tmp_path in path.parents
    relative_parts = path.relative_to(tmp_path).parts
    assert relative_parts[0] == "_outside"
    assert ".." not in relative_parts


def test_raw_cache_reads_fresh_success_for_same_request_key(tmp_path):
    cache = RawCache(tmp_path)
    path = cache.write("hithink", "index.history", "same-request", {"ok": True}, ok=True)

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
    path = cache.write("hithink", "index.history", "expired-request", {"ok": True}, ok=True)
    old = path.stat().st_mtime
    import os
    os.utime(path, (old - 120, old - 120))

    assert cache.read_success(
        "hithink",
        "index.history",
        "expired-request",
        max_age_seconds=60,
        now=datetime.now(timezone.utc),
    ) is None
