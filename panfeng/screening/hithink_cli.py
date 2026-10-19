"""Shared hithink-finance CLI invocation helpers (batch 45).

Extracted from ``tools/build_candidate_pool.py`` so the sector-index expansion
tool (``tools/fetch_sector_indices.py``) reuses the exact same envelope
handling instead of growing a second divergent copy.  Behaviour is identical
to the batch 36 implementation:

* one CLI call per invocation, JSON envelope written to a temp file;
* the published envelope shape is
  ``{"ok": bool, "data": {"item": [...]}, "meta": {"count": N}}``
  (list key singular ``item``, count under ``meta.count``), verified against
  real output on 2026-10-18; non-envelope payloads pass through unchanged.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Mapping

HITHINK_SH = "scripts/hithink-finance.sh"


class HithinkCliError(RuntimeError):
    """Raised when the hithink CLI call fails or returns unparsable output."""


def run_hithink_json(*command: str) -> dict[str, Any]:
    """Run one hithink CLI call with ``--output`` and parse the JSON file."""

    out_path = Path("/tmp") / f"panfeng-screening-{abs(hash(command))}.json"
    completed = subprocess.run(
        [str(Path(HITHINK_SH).resolve()), *command, "--output", str(out_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise HithinkCliError(
            f"hithink {' '.join(command[:2])} failed: {completed.stderr[-400:]}"
        )
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    out_path.unlink(missing_ok=True)
    return payload


def unwrap_cli_envelope(payload: dict[str, Any]) -> dict[str, Any]:
    """hithink CLI 信封：``{"ok":bool,"data":{"item":[...]},"meta":{"count":N}}``.

    实测形状（2026-10-18 冒烟，index catalog 320 条 / constituents 29 条）：
    列表键是 ``data.item``（单数），count 在 ``meta.count``。非信封 payload 原样返回。
    """

    data = payload.get("data")
    if payload.get("ok") is not True or not isinstance(data, Mapping):
        return payload
    page: dict[str, Any] = dict(payload)
    for key in ("item", "items", "list", "rows"):
        if isinstance(data.get(key), list):
            page["items"] = data[key]
            break
    meta = payload.get("meta")
    if isinstance(meta, Mapping) and isinstance(meta.get("count"), int):
        page.setdefault("total", meta["count"])
    return page


def page_items(payload: dict[str, Any]) -> list[Any]:
    page = unwrap_cli_envelope(payload)
    for key in ("items", "item", "data", "list", "result"):
        value = page.get(key)
        if isinstance(value, list):
            return value
    return []


def page_total(payload: dict[str, Any]) -> int:
    page = unwrap_cli_envelope(payload)
    for key in ("total", "total_count", "count"):
        value = page.get(key)
        if isinstance(value, int):
            return value
    return -1
