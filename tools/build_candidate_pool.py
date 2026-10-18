#!/usr/bin/env python3
"""Build the v2.1 candidate pool (batch 36 / docs/v2.1/candidate-pool-construction.md).

Subcommands:
  sector-map  Fetch the standard index catalog + constituents and persist the
              reverse thscode->sector map (DB + frozen artifact).
  build       Run the layered screen (L0 universe -> L1 cross-section -> L2
              sectors -> L3 structure admission) and freeze the pool artifact.

The pool is an additional observation universe: it never emits buy points,
position sizes, stops or account actions.  Layers may hit hithink rate limits;
all requests page deliberately and every layer is fail-closed.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Mapping
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.screening.cross_section import fetch_snapshot_rows
from panfeng.screening.pool import (
    CandidatePoolBlockedError,
    build_candidate_pool,
    pool_artifact_name,
    render_pool_artifact,
    validate_pool_is_observation_only,
)
from panfeng.screening.sector_map import (
    SectorMapBlockedError,
    build_sector_map,
    load_sector_map_artifact,
    sector_map_to_dict,
)
from panfeng.screening.universe import UniverseBlockedError, fetch_universe
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease

HITHINK_SH = "scripts/hithink-finance.sh"
SCREENING_ROOT = Path("data/screening")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    sector = sub.add_parser("sector-map", help="build the thscode->sector map")
    sector.add_argument("--as-of", required=True, type=_iso_date)
    sector.add_argument("--tags", default="industry")
    sector.add_argument("--root", default=None)
    sector.add_argument("--db", default="data/panfeng.duckdb")
    sector.add_argument("--max-indices", type=int, default=None)

    build = sub.add_parser("build", help="build the frozen candidate pool")
    build.add_argument("--as-of", required=True, type=_iso_date)
    build.add_argument("--root", default=None)
    build.add_argument("--db", default="data/panfeng.duckdb")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.command == "sector-map":
            return _sector_map(args)
        return _build(args)
    except (
        UniverseBlockedError,
        SectorMapBlockedError,
        CandidatePoolBlockedError,
        OSError,
        ValueError,
    ) as exc:
        print(f"candidate pool blocked: {exc}", file=sys.stderr)
        return 1


def _hithink_json(*command: str) -> dict[str, Any]:
    """Run one hithink CLI call with --output and parse the JSON file."""

    out_path = Path("/tmp") / f"panfeng-screening-{abs(hash(command))}.json"
    completed = subprocess.run(
        [str(Path(HITHINK_SH).resolve()), *command, "--output", str(out_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise SectorMapBlockedError(
            f"hithink {' '.join(command[:2])} failed: {completed.stderr[-400:]}"
        )
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    out_path.unlink(missing_ok=True)
    return payload


def _page_items(payload: dict[str, Any]) -> list[Any]:
    page = _unwrap_cli_envelope(payload)
    for key in ("items", "item", "data", "list", "result"):
        value = page.get(key)
        if isinstance(value, list):
            return value
    return []


def _page_total(payload: dict[str, Any]) -> int:
    page = _unwrap_cli_envelope(payload)
    for key in ("total", "total_count", "count"):
        value = page.get(key)
        if isinstance(value, int):
            return value
    return -1


def _unwrap_cli_envelope(payload: dict[str, Any]) -> dict[str, Any]:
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


def _sector_map(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve() if args.root else Path.cwd().resolve()
    tags = [tag.strip() for tag in args.tags.split(",") if tag.strip()]
    sector_map = build_sector_map(
        lambda *, tag: _catalog_page(tag),
        lambda *, thscode: _constituents_page(thscode),
        as_of=args.as_of,
        tags=tags,
        max_indices=args.max_indices,
    )
    payload = sector_map_to_dict(
        sector_map, run_id=f"sector-map:{args.as_of.isoformat()}"
    )
    out_dir = root / SCREENING_ROOT
    out_dir.mkdir(parents=True, exist_ok=True)
    artifact = out_dir / f"sector-map-{args.as_of.isoformat().replace('-', '')}.json"
    content = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    if artifact.is_file() and artifact.read_bytes() != content:
        raise SectorMapBlockedError(
            f"immutable sector map conflict: {artifact} differs from current build"
        )
    artifact.write_bytes(content)

    memberships = _memberships(sector_map)
    with writer_lease(root / args.db, owner="build_candidate_pool:sector_map") as lease:
        del lease
        store = DuckDBStore(root / args.db)
        try:
            store.initialize()
            written = store.write_sector_memberships(memberships)
        finally:
            store.close()
    summary = {
        "artifact": str(artifact),
        "indices": len(sector_map.indices),
        "memberships": len(memberships),
        "db_inserted": written,
        "digest": sector_map.digest,
    }
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


def _catalog_page(tag: str) -> dict[str, Any]:
    payload = _hithink_json("index", "catalog", "--tag", tag)
    return {"items": _page_items(payload), "total": _page_total(payload)}


def _constituents_page(thscode: str) -> dict[str, Any]:
    payload = _hithink_json("index", "constituents", "--thscode", thscode)
    return {"items": _page_items(payload), "total": _page_total(payload)}


def _memberships(sector_map) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index in sector_map.indices:
        for thscode in index.constituents:
            rows.append(
                {
                    "as_of_date": sector_map.as_of.isoformat(),
                    "thscode": thscode,
                    "sector_type": index.tag,
                    "sector_code": index.index_code,
                    "sector_name": index.index_name,
                    "source": "hithink",
                }
            )
    return rows


def _build(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve() if args.root else Path.cwd().resolve()
    run_id = f"candidate-pool:{args.as_of.isoformat()}"

    def universe_runner(*, asset_type: str, limit: int, offset: int) -> dict[str, Any]:
        payload = _hithink_json(
            "symbol",
            "list",
            "--asset-type",
            asset_type,
            "--limit",
            str(limit),
            "--offset",
            str(offset),
        )
        return {"items": _page_items(payload), "total": _page_total(payload)}

    def snapshot_runner(*, asset_type: str, limit: int, offset: int) -> dict[str, Any]:
        payload = _hithink_json(
            "market",
            "snapshot",
            "--thscodes",
            "",
            "--limit",
            str(limit),
            "--offset",
            str(offset),
        )
        return {"items": _page_items(payload), "total": _page_total(payload)}

    universe = fetch_universe(universe_runner, as_of=args.as_of)
    rows = fetch_snapshot_rows(snapshot_runner)
    sector_artifact = (
        root
        / SCREENING_ROOT
        / f"sector-map-{args.as_of.isoformat().replace('-', '')}.json"
    )
    sector_map = (
        load_sector_map_artifact(sector_artifact) if sector_artifact.is_file() else None
    )
    pool = build_candidate_pool(
        universe=universe,
        snapshot_rows=rows,
        sector_map=sector_map,
        history_provider=lambda thscode: _history_features(
            root, args.db, thscode, args.as_of
        ),
        run_id=run_id,
        as_of=args.as_of,
        generated_at=datetime.now(timezone.utc),
    )
    payload = render_pool_artifact(pool)
    validate_pool_is_observation_only(json.loads(payload.decode("utf-8")))
    out_dir = root / SCREENING_ROOT
    out_dir.mkdir(parents=True, exist_ok=True)
    artifact = out_dir / pool_artifact_name(args.as_of)
    if artifact.is_file():
        existing = json.loads(artifact.read_text(encoding="utf-8"))
        fresh = json.loads(payload.decode("utf-8"))
        if existing != fresh:
            raise CandidatePoolBlockedError(
                f"immutable pool conflict: {artifact} differs from current build"
            )
    artifact.write_bytes(payload)
    print(
        json.dumps(
            {
                "artifact": str(artifact),
                "status": pool.status,
                "members": len(pool.members),
                "rejected_counts": pool.rejected_counts,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


def _history_features(
    root: Path, db: str, thscode: str, as_of: date
) -> list[dict[str, Any]]:
    """Frozen daily bars -> structure feature row (L3 admission input).

    Uses ``build_structure_feature_snapshot`` so admission reads exactly the
    same feature semantics as the decision chain; FeatureFact values are
    flattened for ``classify_structure``.
    """

    from panfeng.indicators.structure_features import build_structure_feature_snapshot

    with writer_lease(root / db, owner="build_candidate_pool:features") as lease:
        del lease
        store = DuckDBStore(root / db)
        try:
            store.initialize()
            rows = store.connection.execute(
                """SELECT trade_date, close, volume
                   FROM daily_bars
                   WHERE thscode = ? AND trade_date <= ?
                   ORDER BY trade_date""",
                [thscode, as_of.isoformat()],
            ).fetchall()
        finally:
            store.close()
    if len(rows) < 60:
        # MA60 需要至少 60 个样本；不足即 insufficient_history，不得当通过。
        return []
    import pandas as pd

    frame = pd.DataFrame(rows, columns=["trade_date", "close", "volume"])
    snapshot = build_structure_feature_snapshot(frame)
    row: dict[str, Any] = {"trade_date": as_of.isoformat()}
    for key, fact in snapshot.items():
        if hasattr(fact, "value"):
            row[key] = fact.value
    return [row]


def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid ISO date: {value}") from exc


if __name__ == "__main__":
    raise SystemExit(main())
