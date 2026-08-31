"""Durable raw response cache shared by data-source adapters."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any
import uuid


class RawCache:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def write(
        self,
        source: str,
        command: str,
        request_key: str,
        payload: Any,
        *,
        ok: bool,
        error_message: str | None = None,
    ) -> Path:
        digest = hashlib.sha256(request_key.encode("utf-8")).hexdigest()[:16]
        safe_source = self._safe_component(source)
        safe_command = self._safe_component(command)
        directory = self.root / safe_source / safe_command
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        path = directory / f"{digest}-{stamp}-{uuid.uuid4().hex}.json"
        envelope = {
            "source": source,
            "command": command,
            "request_key": request_key,
            "requested_at": datetime.now(timezone.utc).isoformat(),
            "ok": ok,
            "error_message": error_message,
            "payload": payload,
        }
        temporary = path.with_suffix(".json.tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(envelope, handle, ensure_ascii=False, indent=2, default=str)
        temporary.replace(path)
        return path

    def read_success(
        self,
        source: str,
        command: str,
        request_key: str,
        *,
        max_age_seconds: float | None = None,
        now: datetime | None = None,
    ) -> tuple[Path, dict[str, Any]] | None:
        """Return the newest fresh successful envelope for an exact request."""
        digest = hashlib.sha256(request_key.encode("utf-8")).hexdigest()[:16]
        directory = (
            self.root / self._safe_component(source) / self._safe_component(command)
        )
        if not directory.is_dir():
            return None
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None or current.utcoffset() is None:
            raise ValueError("cache lookup time must be timezone-aware")
        candidates = sorted(
            directory.glob(f"{digest}*.json"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
        for path in candidates:
            try:
                envelope = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                continue
            if (
                not isinstance(envelope, dict)
                or envelope.get("request_key") != request_key
                or envelope.get("ok") is not True
            ):
                continue
            if max_age_seconds is not None:
                age = (
                    current.astimezone(timezone.utc).timestamp() - path.stat().st_mtime
                )
                if age < 0 or age > max_age_seconds:
                    continue
            return path, envelope
        return None

    @staticmethod
    def _safe_component(value: str) -> str:
        component = re.sub(r"[^A-Za-z0-9_.-]", "_", str(value)).strip(".")
        return component or "unknown"
