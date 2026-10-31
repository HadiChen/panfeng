"""批次 58：单根 fail-closed 工件读取器（paper-round、p2-7 扫描）。

与批次 57 ``ResearchArtifactStore`` 同款纪律：root 约束、sidecar 摘要、
research_only/offline 标志校验、NaN/Infinity 拒绝。单独成类是因为这批工件
的根是 ``data/reports/v2``，与批次 57 的三个研究根互不重叠。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DATE_DIR_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATE_PREFIX_DIR_PATTERN = re.compile(r"^(\d{4}-\d{2}-\d{2})-paper$")


class ArtifactMissingError(Exception):
    """工件缺失（404）。"""


class ArtifactInvalidError(Exception):
    """工件非法/被篡改（422）。"""


def _reject_non_finite_constant(_: str) -> None:
    raise ValueError("artifact contains non-finite values")


@dataclass(frozen=True)
class FlaggedArtifactStore:
    """Root-confined JSON artifact reader with digest and flag checks."""

    root: Path

    def __post_init__(self) -> None:
        object.__setattr__(self, "root", Path(self.root).resolve())

    def load(self, relative_path: str) -> tuple[Path, Any]:
        candidate = Path(relative_path)
        if (
            not isinstance(relative_path, str)
            or not relative_path
            or relative_path != relative_path.strip()
            or candidate.is_absolute()
            or "\\" in relative_path
            or any(part in {"..", "."} for part in candidate.parts)
        ):
            raise ArtifactInvalidError("artifact path is invalid")
        resolved = (self.root / candidate).resolve()
        if not resolved.is_relative_to(self.root):
            raise ArtifactInvalidError("artifact path is invalid")
        try:
            raw = resolved.read_bytes()
        except FileNotFoundError as exc:
            raise ArtifactMissingError("artifact not found") from exc
        except OSError as exc:
            raise ArtifactInvalidError("artifact cannot be read") from exc
        self._verify_sidecar_digest(resolved, hashlib.sha256(raw).hexdigest())
        try:
            value = json.loads(
                raw.decode("utf-8"), parse_constant=_reject_non_finite_constant
            )
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise ArtifactInvalidError("artifact is invalid") from exc
        if not isinstance(value, dict):
            raise ArtifactInvalidError("artifact is invalid")
        self._require_research_flags(value)
        return resolved, value

    @staticmethod
    def _verify_sidecar_digest(artifact_path: Path, content_sha256: str) -> None:
        sidecar = artifact_path.with_name(f"{artifact_path.name}.sha256")
        if not sidecar.exists():
            return
        try:
            recorded = sidecar.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise ArtifactInvalidError("artifact digest is unreadable") from exc
        recorded_hash = recorded.split()[0] if recorded else ""
        if recorded_hash != content_sha256:
            raise ArtifactInvalidError("artifact digest mismatch")

    @staticmethod
    def _require_research_flags(payload: dict[str, Any]) -> None:
        for flag in ("research_only", "offline"):
            if flag in payload and payload[flag] is not True:
                raise ArtifactInvalidError(f"artifact {flag} must be true")

    def paper_dates(self) -> tuple[str, ...]:
        """``<date>-paper`` 目录名，旧到新（时间轴顺序）。"""

        try:
            entries = tuple(self.root.iterdir())
        except (FileNotFoundError, NotADirectoryError):
            return ()
        dates = [
            match.group(1)
            for entry in entries
            if entry.is_dir() and (match := DATE_PREFIX_DIR_PATTERN.match(entry.name))
        ]
        return tuple(sorted(dates))
