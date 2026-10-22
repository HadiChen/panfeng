"""P3-2 writer lease guards: target_task + stale-lock recovery (TODO:760, 765)."""

import json
import os
from pathlib import Path

import pytest

from panfeng.storage.write_coordinator import WriterLeaseError, writer_lease


def _write_lock(
    path: Path, *, pid: int, hostname: str = "localhost", owner="ghost"
) -> None:
    path.write_text(
        json.dumps(
            {
                "owner": owner,
                "database": str(path).replace(".writer.lock.json", ""),
                "started_at": "2026-10-18T00:00:00+00:00",
                "pid": str(pid),
                "hostname": hostname,
                "token": "stale-token",
            }
        ),
        encoding="utf-8",
    )


def test_target_task_is_recorded_in_lock_payload(tmp_path):
    db = tmp_path / "proj.duckdb"
    with writer_lease(db, owner="tester", target_task="oos:2026-10-16") as lease:
        payload = json.loads(lease.lock_path.read_text(encoding="utf-8"))
        assert payload["target_task"] == "oos:2026-10-16"
        assert payload["owner"] == "tester"
    assert not lease.lock_path.exists()


def test_lock_released_after_failure_inside_context(tmp_path):
    db = tmp_path / "proj.duckdb"
    with pytest.raises(RuntimeError):
        with writer_lease(db, owner="tester", target_task="task"):
            raise RuntimeError("boom")
    assert not (tmp_path / "proj.duckdb.writer.lock.json").exists()


def test_stale_lock_from_dead_process_is_recovered(tmp_path, monkeypatch):
    db = tmp_path / "proj.duckdb"
    lock_path = tmp_path / "proj.duckdb.writer.lock.json"
    monkeypatch.setattr(
        "panfeng.storage.write_coordinator.socket.gethostname", lambda: "localhost"
    )
    dead_pid = _dead_pid()
    _write_lock(lock_path, pid=dead_pid)
    with writer_lease(db, owner="new-owner", timeout_seconds=0.2) as lease:
        assert lease.recovered_from == "ghost"
        payload = json.loads(lock_path.read_text(encoding="utf-8"))
        assert payload["owner"] == "new-owner"
    assert not lock_path.exists()


def test_live_lock_is_not_stolen(tmp_path, monkeypatch):
    db = tmp_path / "proj.duckdb"
    lock_path = tmp_path / "proj.duckdb.writer.lock.json"
    monkeypatch.setattr(
        "panfeng.storage.write_coordinator.socket.gethostname", lambda: "localhost"
    )
    _write_lock(lock_path, pid=os.getpid())
    with pytest.raises(WriterLeaseError):
        with writer_lease(db, owner="new-owner", timeout_seconds=0.05):
            pass
    payload = json.loads(lock_path.read_text(encoding="utf-8"))
    assert payload["owner"] == "ghost"


def test_remote_host_lock_is_never_stolen(tmp_path, monkeypatch):
    db = tmp_path / "proj.duckdb"
    lock_path = tmp_path / "proj.duckdb.writer.lock.json"
    monkeypatch.setattr(
        "panfeng.storage.write_coordinator.socket.gethostname", lambda: "localhost"
    )
    _write_lock(lock_path, pid=_dead_pid(), hostname="other-host")
    with pytest.raises(WriterLeaseError):
        with writer_lease(db, owner="new-owner", timeout_seconds=0.05):
            pass
    assert lock_path.exists()


def _dead_pid() -> int:
    for candidate in range(400, 100000):
        try:
            os.kill(candidate, 0)
        except ProcessLookupError:
            return candidate
        except PermissionError:
            continue
    raise AssertionError("no dead pid found")
