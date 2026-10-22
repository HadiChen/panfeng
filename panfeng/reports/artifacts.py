"""Immutable daily report artifact helpers."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import threading
import time
from typing import Any, Literal, NamedTuple
import uuid


REPORT_SESSIONS = {"preopen", "intraday", "close", "offline", "review"}
REPORT_SESSION_ORDER = {
    "offline": 0,
    "preopen": 1,
    "intraday": 2,
    "close": 3,
    "review": 4,
}
_REPORT_ID_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}-(?:preopen|intraday|close|offline|review)-\d{8}T\d{6}\d{6}Z$"
)
_TIMESTAMP_RE = re.compile(r"^\d{8}T\d{6}\d{6}Z$")
_REVIEW_ID_RE = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}-(?:preopen|intraday|close|offline|review)"
    r"-[0-9]{8}T[0-9]{12}Z"
    r"-review-[0-9]{4}-[0-9]{2}-[0-9]{2}-h[1-9][0-9]*-[0-9]{8}T[0-9]{12}Z$"
)
LOCK_TIMEOUT_SECONDS = 1.0
LOCK_POLL_SECONDS = 0.01
INVALID_LOCK_STALE_SECONDS = 30.0


def make_report_id(trade_date: date, session: str, now: datetime) -> str:
    trade_date = _require_trade_date(trade_date)
    session = _require_session(session)
    generated_at = _require_aware_datetime(now, field="now").astimezone(timezone.utc)
    return f"{trade_date.isoformat()}-{session}-{generated_at.strftime('%Y%m%dT%H%M%S%fZ')}"


class ReportIdentity(NamedTuple):
    """Identity carried by one canonical report id."""

    trade_date: date
    session: str
    generated_at: datetime


def parse_report_id(value: object) -> ReportIdentity | None:
    """Split one report id into its identity parts.

    Returns ``None`` for anything that was not produced by
    :func:`make_report_id` — hand-made validation directories, legacy names,
    renamed copies. Those artifacts stay readable by id, but their ordering is
    unknown, so callers must not let them compete for "latest".
    """
    if not isinstance(value, str) or _REPORT_ID_RE.fullmatch(value) is None:
        return None
    date_text, session, stamp = value.rsplit("-", 2)
    try:
        trade_date = date.fromisoformat(date_text)
        generated_at = datetime.strptime(stamp, "%Y%m%dT%H%M%S%fZ").replace(
            tzinfo=timezone.utc
        )
    except ValueError:
        return None
    return ReportIdentity(
        trade_date=trade_date, session=session, generated_at=generated_at
    )


def validate_report_id(value: str, *, trade_date: date, session: str) -> str:
    trade_date = _require_trade_date(trade_date)
    session = _require_session(session)
    if not isinstance(value, str):
        raise ValueError("report_id must be a non-empty string")
    stripped = value.strip()
    if not stripped or stripped != value:
        raise ValueError("report_id must be a non-empty string")
    prefix = f"{trade_date.isoformat()}-{session}-"
    if not stripped.startswith(prefix):
        raise ValueError("report_id must match trade_date and session")
    suffix = stripped[len(prefix) :]
    if not _TIMESTAMP_RE.fullmatch(suffix):
        raise ValueError("report_id must end with a UTC timestamp")
    return stripped


def project_relative_path(path: str | Path, *, project_root: str | Path) -> str:
    root = Path(project_root).resolve()
    candidate = Path(path)
    if any(part in {"..", "."} for part in candidate.parts):
        raise ValueError("path must be inside project root")
    resolved = (
        candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
    )
    try:
        relative = resolved.relative_to(root)
    except ValueError:
        digest = hashlib.sha256(str(resolved).encode("utf-8")).hexdigest()[:12]
        return f"external/{digest}"
    return relative.as_posix()


def sha256_descriptor(path: str | Path, *, project_root: str | Path) -> dict[str, str]:
    raw_path = Path(path)
    digest = _sha256_bytes(raw_path.read_bytes())
    return {
        "path": project_relative_path(raw_path, project_root=project_root),
        "sha256": digest,
    }


def resolve_report_run_dir(
    output_root: str | Path,
    *,
    trade_date: date,
    session: str,
    report_id: str,
) -> Path:
    trade_date = _require_trade_date(trade_date)
    session = _require_session(session)
    validated = validate_report_id(report_id, trade_date=trade_date, session=session)
    root = Path(output_root).resolve()
    return root / trade_date.isoformat() / validated


def make_review_id(
    report_id: str,
    review_date: date,
    evaluation_horizon_trading_days: int,
    now: datetime,
) -> str:
    report_id_value = _require_report_identifier(report_id)
    review_date_value = _require_trade_date(review_date)
    horizon = _require_positive_int(
        evaluation_horizon_trading_days, field="evaluation_horizon_trading_days"
    )
    generated_at = _require_aware_datetime(now, field="now").astimezone(timezone.utc)
    return (
        f"{report_id_value}-review-{review_date_value.isoformat()}-h{horizon}-"
        f"{generated_at.strftime('%Y%m%dT%H%M%S%fZ')}"
    )


def validate_review_id(
    value: str,
    *,
    report_id: str,
    review_date: date,
    evaluation_horizon_trading_days: int,
) -> str:
    report_id_value = _require_report_identifier(report_id)
    review_date_value = _require_trade_date(review_date)
    horizon = _require_positive_int(
        evaluation_horizon_trading_days, field="evaluation_horizon_trading_days"
    )
    candidate = _require_report_identifier(value, field="review_id")
    if _REVIEW_ID_RE.fullmatch(candidate) is None:
        raise ValueError(
            "review_id must include report_id, review_date, horizon, and UTC timestamp"
        )
    prefix = f"{report_id_value}-review-{review_date_value.isoformat()}-h{horizon}-"
    if not candidate.startswith(prefix):
        raise ValueError(
            "review_id must match report_id, review_date, and evaluation_horizon_trading_days"
        )
    suffix = candidate[len(prefix) :]
    if _TIMESTAMP_RE.fullmatch(suffix) is None:
        raise ValueError("review_id must end with a UTC timestamp")
    return candidate


def atomic_write_immutable(path: str | Path, content: bytes) -> None:
    _atomic_write_bytes(Path(path), content)


def write_daily_bundle(
    run_dir: str | Path,
    snapshot: Mapping[str, Any],
    report: Mapping[str, Any],
    markdown: str,
) -> dict[str, Any]:
    run_dir = Path(run_dir)
    snapshot_bytes = _dump_json_bytes(snapshot)
    report_bytes = _dump_json_bytes(report)
    markdown_bytes = _dump_text_bytes(markdown)

    files = {
        "snapshot_path": run_dir / "snapshot.json",
        "report_path": run_dir / "report.json",
        "markdown_path": run_dir / "report.md",
    }
    payloads = {
        files["snapshot_path"]: snapshot_bytes,
        files["report_path"]: report_bytes,
        files["markdown_path"]: markdown_bytes,
    }
    _cleanup_legacy_bundle_temps(run_dir)
    _write_bundle_locked(payloads, lock_path=run_dir / ".bundle.lock")

    return {
        "run_dir": run_dir,
        **files,
        "input_digest": f"sha256:{_sha256_bytes(snapshot_bytes)}",
        "snapshot_digest": _sha256_bytes(snapshot_bytes),
        "report_digest": _sha256_bytes(report_bytes),
        "markdown_digest": _sha256_bytes(markdown_bytes),
    }


def write_review_bundle(
    run_dir: str | Path,
    review: Mapping[str, Any],
    markdown: str,
) -> dict[str, Any]:
    if not isinstance(review, Mapping):
        raise ValueError("review must be a mapping")
    review_id = _require_report_identifier(review.get("review_id"), field="review_id")
    review_dir = Path(run_dir) / "reviews"
    json_bytes = _dump_json_bytes(review)
    markdown_bytes = _dump_text_bytes(markdown)
    files = {
        "json_path": review_dir / f"{review_id}.json",
        "markdown_path": review_dir / f"{review_id}.md",
    }
    payloads = {
        files["json_path"]: json_bytes,
        files["markdown_path"]: markdown_bytes,
    }
    _write_bundle_locked(payloads, lock_path=review_dir / f".{review_id}.lock")
    return {
        "review_dir": review_dir,
        **files,
        "json_digest": _sha256_bytes(json_bytes),
        "markdown_digest": _sha256_bytes(markdown_bytes),
    }


def _dump_json_bytes(value: Mapping[str, Any]) -> bytes:
    text = json.dumps(
        value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False
    )
    return f"{text}\n".encode("utf-8")


def _dump_text_bytes(value: str) -> bytes:
    if not isinstance(value, str):
        raise ValueError("markdown must be a string")
    return value.encode("utf-8")


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _require_trade_date(value: date) -> date:
    if not isinstance(value, date) or isinstance(value, datetime):
        raise ValueError("trade_date must be a date")
    return value


def _require_session(value: str) -> str:
    if not isinstance(value, str) or value not in REPORT_SESSIONS:
        raise ValueError("session must be one of preopen, intraday, or close")
    return value


def _require_report_identifier(value: Any, *, field: str = "report_id") -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a non-empty string")
    stripped = value.strip()
    if (
        not stripped
        or stripped != value
        or "/" in stripped
        or "\\" in stripped
        or any(ch.isspace() for ch in stripped)
    ):
        raise ValueError(f"{field} must be a non-empty string")
    return stripped


def _require_aware_datetime(value: datetime, *, field: str) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError(f"{field} must be timezone-aware")
    return value


def _require_positive_int(value: Any, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field} must be a positive integer")
    return value


def _fsync_directory(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _atomic_write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = _temporary_path(path)
    try:
        with temporary.open("wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
        _fsync_directory(path.parent)
    finally:
        if temporary.exists():
            temporary.unlink()


def _rollback_bundle(
    payloads: dict[Path, bytes],
    existing_bytes: dict[Path, bytes],
    written: list[Path],
) -> None:
    for path in reversed(written):
        if path in existing_bytes:
            _atomic_write_bytes(path, existing_bytes[path])
        elif path.exists():
            path.unlink()


def _cleanup_legacy_bundle_temps(run_dir: Path) -> None:
    for name in ("snapshot.json.tmp", "report.json.tmp", "report.md.tmp"):
        candidate = run_dir / name
        if candidate.exists():
            candidate.unlink()


def _write_bundle_locked(payloads: Mapping[Path, bytes], *, lock_path: Path) -> None:
    with _bundle_lock(lock_path):
        existing_bytes = _existing_bundle_bytes(payloads)
        written: list[Path] = []
        try:
            for path, content in payloads.items():
                if path.exists():
                    continue
                atomic_write_immutable(path, content)
                written.append(path)
        except Exception:
            _rollback_bundle(dict(payloads), existing_bytes, written)
            raise


def _existing_bundle_bytes(payloads: Mapping[Path, bytes]) -> dict[Path, bytes]:
    existing_bytes: dict[Path, bytes] = {}
    for path, content in payloads.items():
        if not path.exists():
            continue
        existing = path.read_bytes()
        existing_bytes[path] = existing
        if existing != content:
            raise ValueError("immutable bundle conflict")
    return existing_bytes


class _BundleBusyError(ValueError):
    pass


class _BundleLock:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.owner = _lock_owner_payload()
        self.fd: int | None = None

    def __enter__(self) -> "_BundleLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
        while True:
            try:
                self.fd = os.open(
                    self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644
                )
                break
            except FileExistsError:
                if _clear_stale_lock(self.path):
                    continue
                # Wait first, then consult the deadline.  Checking the deadline
                # before waiting meant that whenever the budget was smaller
                # than the cost of a single attempt (slow filesystems make one
                # attempt cost tens of milliseconds) the retry never ran at all
                # and the caller failed on its first try.  A caller that asks
                # for a timeout is asking to retry until it expires, so the
                # wait must happen before the budget can abort the loop.
                _lock_wait(self.path)
                if time.monotonic() >= deadline:
                    raise _BundleBusyError("bundle lock busy")
        if self.fd is None:
            raise AssertionError("bundle fd is None")
        with os.fdopen(self.fd, "w", encoding="utf-8") as handle:
            json.dump(self.owner, handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        self.fd = None
        _fsync_directory(self.path.parent)
        return self

    def __exit__(self, exc_type, exc, tb) -> Literal[False]:
        _release_lock(self.path, self.owner)
        return False


def _bundle_lock(path: Path) -> _BundleLock:
    return _BundleLock(path)


def _lock_owner_payload() -> dict[str, Any]:
    return {
        "hostname": socket.gethostname(),
        "pid": os.getpid(),
        "thread_id": threading.get_ident(),
        "token": uuid.uuid4().hex,
    }


def _read_lock_owner(path: Path) -> dict[str, Any] | None:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError:
        return None
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    return payload


def _clear_stale_lock(path: Path) -> bool:
    owner = _read_lock_owner(path)
    if owner is not None:
        hostname = owner.get("hostname")
        pid = owner.get("pid")
        if (
            hostname == socket.gethostname()
            and isinstance(pid, int)
            and not _pid_is_alive(pid)
        ):
            return _unlink_if_present(path)
        return False
    try:
        age_seconds = time.time() - path.stat().st_mtime
    except FileNotFoundError:
        return True
    if age_seconds >= INVALID_LOCK_STALE_SECONDS:
        return _unlink_if_present(path)
    return False


def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _release_lock(path: Path, owner: Mapping[str, Any]) -> None:
    current = _read_lock_owner(path)
    if current == dict(owner):
        _unlink_if_present(path)


def _unlink_if_present(path: Path) -> bool:
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True


def _lock_wait(path: Path) -> None:
    del path
    time.sleep(LOCK_POLL_SECONDS)


def _temporary_path(path: Path) -> Path:
    suffix = f".{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex}.tmp"
    return path.with_name(f"{path.name}{suffix}")


def _cleanup_paths_temps(payloads: Mapping[Path, bytes]) -> None:
    for path in payloads:
        temporary = path.with_name(f"{path.name}.tmp")
        if temporary.exists():
            temporary.unlink()
