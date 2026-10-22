"""Single-writer coordination and read-only research connection helpers."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
import tempfile
import time
import uuid

import duckdb


UTC = timezone.utc


class WriterLeaseError(RuntimeError):
    """Raised when another writer already holds the project-local lease."""


@dataclass(frozen=True)
class WriterLease:
    owner: str
    database: Path
    lock_path: Path
    started_at: datetime
    token: str
    target_task: str = ""
    recovered_from: str | None = None
    """非 None 表示本次获取接管了一个已死亡持有者的陈旧锁（值为原持有者 owner）。"""


def _lock_path(database: Path) -> Path:
    return database.resolve().with_name(f"{database.name}.writer.lock.json")


def _lease_payload(
    database: Path, owner: str, token: str, *, target_task: str
) -> dict[str, str]:
    payload = {
        "owner": owner,
        "database": str(database.resolve()),
        "started_at": datetime.now(UTC).isoformat(),
        "pid": str(os.getpid()),
        "token": token,
    }
    if target_task:
        payload["target_task"] = target_task
    return payload


def _read_payload(lock_path: Path) -> dict[str, str] | None:
    try:
        payload = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    return {str(key): str(value) for key, value in payload.items()}


def _stale_holder(lock_path: Path) -> str | None:
    """Return the dead holder's owner name, or None if lock looks alive."""
    payload = _read_payload(lock_path)
    if payload is None:
        return None
    if payload.get("hostname") and payload.get("hostname") != socket.gethostname():
        return None
    try:
        pid = int(payload.get("pid", ""))
    except ValueError:
        return None
    if pid <= 0 or _pid_is_alive(pid):
        return None
    return payload.get("owner") or "unknown"


def _pid_is_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


@contextmanager
def writer_lease(
    database: str | Path,
    *,
    owner: str,
    target_task: str = "",
    timeout_seconds: float = 1.0,
    poll_interval_seconds: float = 0.05,
):
    path = Path(database).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = _lock_path(path)
    token = uuid.uuid4().hex
    started = time.monotonic()
    recovered_from: str | None = None
    while True:
        try:
            descriptor = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            # 陈旧锁恢复（P3-2 / TODO:765「失败后锁可恢复」）：持有者进程已死
            # （同主机）时安全接管，避免崩溃残留锁把后续任务永久堵死。
            if recovered_from is None:
                stale_owner = _stale_holder(lock_path)
                if stale_owner is not None:
                    try:
                        lock_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                    else:
                        recovered_from = stale_owner
                        continue
            if time.monotonic() - started >= timeout_seconds:
                payload = _read_payload(lock_path) or {}
                holder = payload.get("owner", "unknown")
                since = payload.get("started_at", "unknown")
                raise WriterLeaseError(
                    f"writer lease is already held for {path} by {holder} since {since}"
                ) from None
            time.sleep(poll_interval_seconds)
            continue
        try:
            payload = _lease_payload(path, owner, token, target_task=target_task)
            os.write(
                descriptor,
                json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
            )
        finally:
            os.close(descriptor)
        break
    lease = WriterLease(
        owner=owner,
        database=path,
        lock_path=lock_path,
        started_at=datetime.fromisoformat(payload["started_at"]),
        token=token,
        target_task=payload.get("target_task", ""),
        recovered_from=recovered_from,
    )
    try:
        yield lease
    finally:
        current = _read_payload(lock_path)
        if current is not None and current.get("token") == token:
            lock_path.unlink(missing_ok=True)


def snapshot_database(
    database: str | Path,
    *,
    connection: duckdb.DuckDBPyConnection | None = None,
    target_directory: str | Path | None = None,
) -> Path:
    source = Path(database).resolve()
    destination_root = (
        Path(target_directory)
        if target_directory is not None
        else Path(tempfile.mkdtemp(prefix="panfeng-duckdb-snapshot-"))
    )
    destination_root.mkdir(parents=True, exist_ok=True)
    destination = destination_root / f"{source.stem}-{uuid.uuid4().hex}{source.suffix}"
    if connection is None:
        snapshot_connection = duckdb.connect(str(source))
        try:
            _copy_database(snapshot_connection, source=source, destination=destination)
        finally:
            snapshot_connection.close()
    else:
        _copy_database(connection, source=source, destination=destination)
    return destination


@contextmanager
def open_snapshot_store(database: str | Path, *, owner: str):
    from panfeng.storage.duckdb_store import DuckDBStore

    path = Path(database).resolve()
    with tempfile.TemporaryDirectory(prefix="panfeng-duckdb-snapshot-") as snapshot_dir:
        with writer_lease(path, owner=owner):
            store = DuckDBStore(path)
            try:
                initialize = getattr(store, "initialize", None)
                if callable(initialize):
                    initialize()
                snapshot_path = snapshot_database(
                    path,
                    connection=store.connection,
                    target_directory=snapshot_dir,
                )
            finally:
                store.close()
        snapshot_store = DuckDBStore(snapshot_path, read_only=True)
        try:
            yield snapshot_store
        finally:
            snapshot_store.close()


@contextmanager
def open_read_connection(
    database: str | Path,
    *,
    snapshot: bool = False,
    target_directory: str | Path | None = None,
):
    temporary_directory: tempfile.TemporaryDirectory[str] | None = None
    try:
        if snapshot and target_directory is None:
            temporary_directory = tempfile.TemporaryDirectory(
                prefix="panfeng-duckdb-snapshot-"
            )
            target_directory = temporary_directory.name
        path = (
            snapshot_database(database, target_directory=target_directory)
            if snapshot
            else Path(database).resolve()
        )
        connection = duckdb.connect(str(path), read_only=True)
        try:
            yield connection
        finally:
            connection.close()
    finally:
        if temporary_directory is not None:
            temporary_directory.cleanup()


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _sql_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _copy_database(
    connection: duckdb.DuckDBPyConnection, *, source: Path, destination: Path
) -> None:
    catalog_name = _connected_catalog_name(connection, source=source)
    connection.execute("CHECKPOINT")
    connection.execute(f"ATTACH {_sql_literal(str(destination))} AS snapshot_target")
    try:
        connection.execute(
            f"COPY FROM DATABASE {_sql_identifier(catalog_name)} TO snapshot_target"
        )
    finally:
        connection.execute("DETACH snapshot_target")


def _connected_catalog_name(
    connection: duckdb.DuckDBPyConnection, *, source: Path
) -> str:
    normalized_source = source.resolve()
    rows = connection.execute("PRAGMA database_list").fetchall()
    for row in rows:
        if len(row) < 3:
            continue
        try:
            candidate = Path(str(row[2])).resolve()
        except OSError:
            continue
        if candidate == normalized_source:
            return str(row[1])
    raise ValueError(f"cannot resolve connected DuckDB catalog for {normalized_source}")
