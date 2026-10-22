"""L0 universe: full A-share symbol list with pagination integrity (v2.1 Step 3).

Fail-closed: the reported ``total`` must equal the number of received rows and
``thscode`` must be unique — any drift is ``blocked``, never a truncated
universe presented as complete.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import json
from typing import Any

UNIVERSE_SCHEMA_VERSION = 1
DEFAULT_PAGE_SIZE = 1000


class UniverseBlockedError(RuntimeError):
    """Raised when the universe fetch is incomplete or inconsistent."""


@dataclass(frozen=True)
class UniverseSymbol:
    thscode: str
    name: str
    asset_type: str
    list_date: date | None
    is_st: bool
    is_recent_listing: bool


@dataclass(frozen=True)
class UniverseSnapshot:
    as_of: date
    symbols: tuple[UniverseSymbol, ...]
    manifest_digest: str
    source_status: str  # "available" | "blocked"
    blocked_reason: str | None = None


Runner = Callable[..., Mapping[str, Any]]


def fetch_universe(
    runner: Runner,
    *,
    as_of: date,
    page_size: int = DEFAULT_PAGE_SIZE,
    recent_listing_days: int = 60,
    today: date | None = None,
) -> UniverseSnapshot:
    """Fetch the full A-share universe via the injected hithink ``symbol list`` runner.

    ``runner(asset_type=..., limit=..., offset=...)`` returns one parsed page
    (``{"total": int, "items": [...]}``).  Pagination continues until the
    received count reaches ``total``; a short page before that is a blocked
    error, not a silent truncation.
    """

    received: list[Mapping[str, Any]] = []
    total: int | None = None
    offset = 0
    while total is None or len(received) < total:
        page = runner(asset_type="a-share", limit=page_size, offset=offset)
        if not isinstance(page, Mapping):
            raise UniverseBlockedError("universe page must be an object")
        page_total = page.get("total")
        items = page.get("items")
        if not isinstance(page_total, int) or isinstance(page_total, bool):
            raise UniverseBlockedError("universe page total must be an integer")
        if not isinstance(items, list):
            raise UniverseBlockedError("universe page items must be a list")
        if total is None:
            total = page_total
        elif page_total != total:
            raise UniverseBlockedError(
                f"universe total drifted between pages: {total} -> {page_total}"
            )
        if not items and len(received) < total:
            raise UniverseBlockedError(
                f"universe pagination stopped early: received {len(received)} of {total}"
            )
        if len(items) < page_size and len(received) + len(items) < total:
            raise UniverseBlockedError(
                f"universe short page: got {len(items)} rows (limit {page_size}), "
                f"received {len(received) + len(items)} of {total}"
            )
        received.extend(item for item in items if isinstance(item, Mapping))
        offset += page_size
        if len(received) > total:
            raise UniverseBlockedError(
                f"universe pagination overshot: received {len(received)} of {total}"
            )
    if total is None:
        raise AssertionError("universe total is None")
    symbols: list[UniverseSymbol] = []
    seen: set[str] = set()
    for item in received:
        thscode = str(item.get("thscode", "")).strip()
        if not thscode:
            raise UniverseBlockedError("universe row missing thscode")
        if thscode in seen:
            raise UniverseBlockedError(f"universe duplicate thscode: {thscode}")
        seen.add(thscode)
        name = str(item.get("name", "")).strip()
        asset_type = str(item.get("asset_type", "stock")).strip() or "stock"
        list_date = _parse_date(item.get("list_date"))
        symbols.append(
            UniverseSymbol(
                thscode=thscode,
                name=name,
                asset_type=asset_type,
                list_date=list_date,
                is_st=_is_st(name),
                is_recent_listing=_is_recent_listing(
                    list_date, recent_listing_days, today
                ),
            )
        )
    if len(symbols) != total:
        raise UniverseBlockedError(
            f"universe total mismatch: reported {total}, received {len(symbols)}"
        )
    digest = _manifest_digest(as_of, symbols)
    return UniverseSnapshot(
        as_of=as_of,
        symbols=tuple(symbols),
        manifest_digest=digest,
        source_status="available",
    )


def _is_st(name: str) -> bool:
    return "ST" in name.upper() or "退" in name


def _is_recent_listing(list_date: date | None, days: int, today: date | None) -> bool:
    if list_date is None:
        return False
    reference = today or date.today()
    return (reference - list_date).days < days


def _parse_date(value: object) -> date | None:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


def _manifest_digest(as_of: date, symbols: Sequence[UniverseSymbol]) -> str:
    payload = {
        "as_of": as_of.isoformat(),
        "symbols": [
            {
                "thscode": symbol.thscode,
                "name": symbol.name,
                "asset_type": symbol.asset_type,
                "list_date": symbol.list_date.isoformat() if symbol.list_date else None,
            }
            for symbol in symbols
        ],
    }
    raw = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
