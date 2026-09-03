"""Single-writer coordination and read-only research connection helpers."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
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


def _lock_path(database: Path) -> Path:
    return database.resolve().with_name(f"{database.name}.writer.lock.json")


def _lease_payload(database: Path, owner: str, token: str) -> dict[str, str]:
    return {
        "owner": owner,
        "database": str(database.resolve()),
        "started_at": datetime.now(UTC).isoformat(),
        "pid": str(os.getpid()),
        "token": token,
    }


def _read_payload(lock_path: Path) -> dict[str, str] | None:
    try:
        payload = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    return {str(key): str(value) for key, value in payload.items()}


@contextmanager
def writer_lease(
    database: str | Path,
    *,
    owner: str,
    timeout_seconds: float = 1.0,
    poll_interval_seconds: float = 0.05,
):
    path = Path(database).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = _lock_path(path)
    token = uuid.uuid4().hex
    started = time.monotonic()
    while True:
        try:
            descriptor = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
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
            payload = _lease_payload(path, owner, token)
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
    shutil.copy2(source, destination)
    return destination


@contextmanager
def open_read_connection(
    database: str | Path,
    *,
    snapshot: bool = False,
    target_directory: str | Path | None = None,
):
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
