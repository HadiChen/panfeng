"""Subprocess adapter for the installed hithink-finance CLI."""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
import time
from dataclasses import dataclass
from typing import Any, Sequence

from .raw_cache import RawCache


class DataSourceError(RuntimeError):
    """A source failed; callers must not synthesize replacement market data."""


@dataclass(frozen=True)
class HithinkResponse:
    command: str
    payload: dict[str, Any]
    raw_path: str


class HithinkClient:
    def __init__(
        self,
        executable: str,
        raw_cache: RawCache,
        timeout_seconds: float = 60,
        *,
        min_interval_seconds: float = 0.25,
        max_retries: int = 2,
        backoff_seconds: float = 1.0,
        index_history_cache_ttl_seconds: float = 86400,
        sleep=time.sleep,
        wall_time=time.time,
    ):
        if (
            min_interval_seconds < 0
            or max_retries < 0
            or backoff_seconds < 0
            or index_history_cache_ttl_seconds < 0
        ):
            raise ValueError("Hithink retry and cache settings must be non-negative")
        self.executable = executable
        self.raw_cache = raw_cache
        self.timeout_seconds = timeout_seconds
        self.min_interval_seconds = min_interval_seconds
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self.index_history_cache_ttl_seconds = index_history_cache_ttl_seconds
        self._sleep = sleep
        self._wall_time = wall_time

    def run(self, command: Sequence[str], request_key: str) -> HithinkResponse:
        command_name = ".".join(command[:2]) if len(command) >= 2 else " ".join(command)
        if command_name == "index.history":
            cached = self.raw_cache.read_success(
                "hithink",
                command_name,
                request_key,
                max_age_seconds=self.index_history_cache_ttl_seconds,
            )
            if cached is not None:
                path, envelope = cached
                payload = envelope.get("payload")
                if isinstance(payload, dict):
                    return HithinkResponse(command_name, payload, str(path))
        args = [self.executable, "--format", "json", "--no-input", *command]
        last_error: DataSourceError | None = None
        for attempt in range(self.max_retries + 1):
            try:
                self._wait_for_slot()
            except OSError as exc:
                try:
                    path = self.raw_cache.write(
                        "hithink",
                        "request_limiter",
                        request_key,
                        {"error": str(exc)},
                        ok=False,
                        error_message=str(exc),
                    )
                except OSError:
                    raise DataSourceError(
                        f"hithink request limiter failed: {exc}; raw unavailable"
                    ) from exc
                raise DataSourceError(
                    f"hithink request limiter failed: {exc}; raw={path}"
                ) from exc
            try:
                return self._run_once(args, command_name, request_key)
            except DataSourceError as exc:
                last_error = exc
                if attempt >= self.max_retries or not self._retryable(exc):
                    raise
                self._sleep(self.backoff_seconds * (2**attempt))
        assert last_error is not None
        raise last_error

    def _run_once(
        self, args: list[str], command_name: str, request_key: str
    ) -> HithinkResponse:
        try:
            completed = subprocess.run(
                args,
                check=False,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            path = self.raw_cache.write(
                "hithink",
                command_name,
                request_key,
                {"stdout": "", "stderr": str(exc)},
                ok=False,
                error_message=str(exc),
            )
            raise DataSourceError(
                f"hithink command failed to start or timed out: {exc}; raw={path}"
            ) from exc

        stdout = completed.stdout.strip()
        stderr = completed.stderr.strip()
        response_text = stdout or stderr
        try:
            payload = (
                json.loads(response_text)
                if response_text
                else {"ok": False, "error": {"message": "empty response"}}
            )
        except json.JSONDecodeError as exc:
            path = self.raw_cache.write(
                "hithink",
                command_name,
                request_key,
                {"stdout": stdout, "stderr": stderr},
                ok=False,
                error_message="invalid JSON response",
            )
            raise DataSourceError(f"hithink returned invalid JSON; raw={path}") from exc

        payload_ok = bool(payload.get("ok"))
        error = payload.get("error") or {}
        error_message = error.get("message") if isinstance(error, dict) else str(error)
        process_ok = completed.returncode == 0
        ok = payload_ok and process_ok
        if not process_ok:
            exit_detail = f"process exited with code {completed.returncode}"
            error_message = (
                f"{error_message}; {exit_detail}" if error_message else exit_detail
            )
        path = self.raw_cache.write(
            "hithink",
            command_name,
            request_key,
            payload,
            ok=ok,
            error_message=error_message,
        )
        if not ok:
            code = error.get("code") if isinstance(error, dict) else None
            detail = (
                f"{code}: {error_message}"
                if code
                else (error_message or "unknown source error")
            )
            raise DataSourceError(
                f"hithink {command_name} failed: {detail}; raw={path}"
            )
        return HithinkResponse(command_name, payload, str(path))

    def _wait_for_slot(self) -> None:
        if self.min_interval_seconds == 0:
            return
        directory = self.raw_cache.root / "hithink"
        directory.mkdir(parents=True, exist_ok=True)
        lock_path = directory / ".request-rate"
        with lock_path.open("a+", encoding="ascii") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                now = self._wall_time()
                handle.seek(0)
                raw = handle.read().strip()
                try:
                    previous = float(raw) if raw else None
                except ValueError:
                    previous = None
                reserved = (
                    max(now, previous + self.min_interval_seconds)
                    if previous is not None
                    else now
                )
                handle.seek(0)
                handle.truncate()
                handle.write(f"{reserved:.9f}\n")
                handle.flush()
                os.fsync(handle.fileno())
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        remaining = reserved - now
        if remaining > 0:
            self._sleep(remaining)

    @staticmethod
    def _retryable(error: DataSourceError) -> bool:
        text = str(error).lower()
        return any(
            token in text for token in ("429", "rate limit", "timed out", "timeout")
        )
