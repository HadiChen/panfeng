"""L2 sector map: index catalog + constituents reverse lookup (v2.1 Step 2).

Builds the thscode -> sectors mapping from the standard industry/concept
indices — the single authoritative sector attribution source (涨停池自由文本
只作题材标签，永不进主分类).  This closes the P2-5 residual: watchlist/config
symbols gain a queryable industry annotation.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import json
from typing import Any

SECTOR_MAP_SCHEMA_VERSION = 1


class SectorMapBlockedError(RuntimeError):
    """Raised when the catalog/constituents data is incomplete."""


@dataclass(frozen=True)
class SectorIndex:
    index_code: str
    index_name: str
    tag: str  # "industry" | "cn_concept" | "region" | "tszs"
    constituents: tuple[str, ...]


@dataclass(frozen=True)
class SectorMap:
    as_of: date
    indices: tuple[SectorIndex, ...]
    digest: str

    def sectors_for(self, thscode: str) -> tuple[str, ...]:
        codes = tuple(
            index.index_code for index in self.indices if thscode in index.constituents
        )
        return codes


Runner = Callable[..., Mapping[str, Any]]


def build_sector_map(
    catalog_runner: Runner,
    constituents_runner: Runner,
    *,
    as_of: date,
    tags: Sequence[str] = ("industry",),
    max_indices: int | None = None,
) -> SectorMap:
    """Fetch the index catalog per tag, then constituents per index.

    ``catalog_runner(tag=...)`` returns ``{"items": [{index_code, index_name}]}``;
    ``constituents_runner(thscode=...)`` returns ``{"items": [{thscode}]}`` or
    ``{"items": ["thscode", ...]}``.  Any non-object page is blocked.
    ``max_indices`` bounds the constituents fetches (smoke throttle); the
    digest always covers exactly the returned indices.
    """

    indices: list[SectorIndex] = []
    for tag in tags:
        catalog = catalog_runner(tag=tag)
        if not isinstance(catalog, Mapping):
            raise SectorMapBlockedError("index catalog must be an object")
        items = catalog.get("items")
        if not isinstance(items, list):
            raise SectorMapBlockedError("index catalog items must be a list")
        for item in items:
            if max_indices is not None and len(indices) >= max_indices:
                break
            if not isinstance(item, Mapping):
                raise SectorMapBlockedError("index catalog row must be an object")
            index_code = str(item.get("index_code") or item.get("thscode", "")).strip()
            if not index_code:
                raise SectorMapBlockedError("index catalog row missing index_code")
            members = constituents_runner(thscode=index_code)
            if not isinstance(members, Mapping):
                raise SectorMapBlockedError(
                    f"constituents for {index_code} must be an object"
                )
            member_items = members.get("items")
            if not isinstance(member_items, list):
                raise SectorMapBlockedError(
                    f"constituents items for {index_code} must be a list"
                )
            codes: list[str] = []
            for member in member_items:
                code = (
                    str(member.get("thscode", "")).strip()
                    if isinstance(member, Mapping)
                    else str(member).strip()
                )
                if code:
                    codes.append(code)
            indices.append(
                SectorIndex(
                    index_code=index_code,
                    index_name=str(item.get("index_name") or item.get("name", "")),
                    tag=tag,
                    constituents=tuple(codes),
                )
            )
    if not indices:
        raise SectorMapBlockedError("index catalog produced zero indices")
    payload = {
        "as_of": as_of.isoformat(),
        "indices": [
            {
                "index_code": index.index_code,
                "index_name": index.index_name,
                "tag": index.tag,
                "constituents": list(index.constituents),
            }
            for index in indices
        ],
    }
    raw = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return SectorMap(
        as_of=as_of,
        indices=tuple(indices),
        digest="sha256:" + hashlib.sha256(raw).hexdigest(),
    )


def sector_map_to_dict(sector_map: SectorMap, *, run_id: str) -> dict[str, Any]:
    return {
        "schema_version": SECTOR_MAP_SCHEMA_VERSION,
        "run_id": run_id,
        "as_of_date": sector_map.as_of.isoformat(),
        "digest": sector_map.digest,
        "indices": [
            {
                "index_code": index.index_code,
                "index_name": index.index_name,
                "tag": index.tag,
                "constituents": list(index.constituents),
            }
            for index in sector_map.indices
        ],
        "research_only": True,
        "offline": True,
    }


def load_sector_map_artifact(path: str | Any) -> SectorMap:
    """Fail-closed load of one frozen sector-map artifact (reverse to to_dict)."""

    from pathlib import Path

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    required = {
        "schema_version",
        "run_id",
        "as_of_date",
        "digest",
        "indices",
        "research_only",
        "offline",
    }
    if not isinstance(payload, dict) or set(payload) < required:
        raise SectorMapBlockedError("sector map artifact is missing required fields")
    if payload.get("research_only") is not True or payload.get("offline") is not True:
        raise SectorMapBlockedError("sector map artifact must be research-only offline")
    if not isinstance(payload.get("indices"), list) or not payload["indices"]:
        raise SectorMapBlockedError(
            "sector map artifact indices must be a non-empty list"
        )
    indices: list[SectorIndex] = []
    for item in payload["indices"]:
        if not isinstance(item, Mapping):
            raise SectorMapBlockedError("sector map index row must be an object")
        code = str(item.get("index_code", "")).strip()
        if not code:
            raise SectorMapBlockedError("sector map index row missing index_code")
        constituents = item.get("constituents")
        if not isinstance(constituents, list):
            raise SectorMapBlockedError(f"constituents for {code} must be a list")
        indices.append(
            SectorIndex(
                index_code=code,
                index_name=str(item.get("index_name", "")),
                tag=str(item.get("tag", "industry")),
                constituents=tuple(str(c) for c in constituents),
            )
        )
    try:
        as_of = date.fromisoformat(str(payload.get("as_of_date", "")))
    except ValueError as exc:
        raise SectorMapBlockedError("sector map as_of_date is invalid") from exc
    return SectorMap(
        as_of=as_of, indices=tuple(indices), digest=str(payload.get("digest", ""))
    )


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
