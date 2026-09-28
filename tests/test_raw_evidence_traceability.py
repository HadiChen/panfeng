"""P0-8: a report's raw citations resolve back to real bytes.

Every fact already carried ``raw_content_hash``, and every report already cited
it as ``raw:sha256:<digest>``.  What was missing was the way back:
``raw_ingestions`` knew a file's path but not its digest, so resolving a
citation meant re-hashing every artifact on disk — which meant the citation was
a claim, not a trace.

Migration ``008_raw_ingestion_digest.sql`` adds the column, and
``backfill_raw_ingestion_digests`` fills the historical rows.

The test does not trust the index.  It resolves each citation to a path and then
**re-hashes the file and compares**.  A row that survived a file being replaced
would still resolve, so resolving is not enough — matching is what makes it a
trace.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from panfeng.storage.duckdb_store import DuckDBStore

ROOT = Path(__file__).resolve().parents[1]
REPORTS = sorted(ROOT.glob("data/reports/v2/*/report.json"))


def _raw_refs(payload: dict[str, Any]) -> list[str]:
    return [
        ref
        for ref in payload.get("evidence_refs", [])
        if isinstance(ref, str) and ref.startswith("raw:")
    ]


def test_shipped_reports_exist() -> None:
    assert REPORTS, "no v2 reports to trace"


# Reports produced before the raw citation existed.  Naming them exactly, so
# the list cannot grow: a *new* report without raw references fails this test
# instead of quietly joining a tolerated majority.
LEGACY_WITHOUT_RAW_REFS = frozenset(
    {
        "2026-09-09-close-20260909T084000000000Z",
        "2026-09-09-close-20260909T084100000000Z",
        "2026-09-09-close-20260909T084200000000Z",
        "2026-09-10-close-20260910T100526274237Z",
        "2026-09-10-close-20260910T102820526025Z",
    }
)


def test_only_the_known_legacy_reports_lack_raw_citations() -> None:
    """A report with no raw citation is not traceable at all.

    Five shipped artifacts predate the citation and are named one by one.  The
    point of listing them rather than asserting "none" is that the honest
    current state is *most, not all* — and what must not happen is a new report
    quietly adding itself to the exceptions.
    """
    missing: set[str] = set()
    for path in REPORTS:
        payload = json.loads(path.read_text(encoding="utf-8"))
        run_id = payload.get("run_id") or path.parent.name
        inner = payload.get("payload", {})
        if not _raw_refs(inner):
            missing.add(str(run_id))

    assert missing == LEGACY_WITHOUT_RAW_REFS


def test_every_raw_citation_resolves_to_a_real_file(tmp_path: Path) -> None:
    database = ROOT / "data" / "panfeng.duckdb"
    if not database.is_file():
        pytest.skip("the shipped database is not present")

    with DuckDBStore(database, read_only=True) as store:
        unresolvable: list[str] = []
        mismatched: list[str] = []
        checked = 0

        for path in REPORTS:
            payload = json.loads(path.read_text(encoding="utf-8")).get("payload", {})
            for ref in _raw_refs(payload):
                digest = ref[len("raw:") :]
                raw_path = store.resolve_raw_path(digest)
                if raw_path is None:
                    unresolvable.append(f"{path.name}:{digest[:16]}")
                    continue
                checked += 1
                # Resolve, then verify: the index could be stale.
                try:
                    actual = (
                        "sha256:"
                        + hashlib.sha256(Path(raw_path).read_bytes()).hexdigest()
                    )
                except (OSError, ValueError):
                    mismatched.append(f"{path.name}:unreadable:{raw_path[-32:]}")
                    continue
                if actual != digest:
                    mismatched.append(f"{path.name}:{digest[:16]}")

        assert checked > 0, "nothing was traced"
        assert unresolvable == []
        assert mismatched == []


def test_a_digest_that_was_never_ingested_resolves_to_nothing(tmp_path: Path) -> None:
    """Resolution fails closed: an unknown digest is not a path."""
    with DuckDBStore(tmp_path / "trace.duckdb") as store:
        assert store.resolve_raw_path("sha256:" + "0" * 64) is None


def test_backfill_leaves_a_vanished_file_unknown(tmp_path: Path) -> None:
    """A file that no longer exists stays NULL rather than being guessed."""
    with DuckDBStore(tmp_path / "trace.duckdb") as store:
        store.record_raw_ingestion(
            "/nonexistent/raw.json", "hithink", "market.history", True
        )
        assert store.backfill_raw_ingestion_digests() == 0
        row = store.connection.execute(
            "SELECT content_hash FROM raw_ingestions"
        ).fetchone()
        assert row is not None and row[0] is None


def test_recorded_ingestions_keep_the_digest(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    raw.write_text('{"ok":true}', encoding="utf-8")
    digest = "sha256:" + hashlib.sha256(raw.read_bytes()).hexdigest()

    with DuckDBStore(tmp_path / "trace.duckdb") as store:
        store.record_raw_ingestion(
            str(raw), "hithink", "market.history", True, content_hash=digest
        )
        assert store.resolve_raw_path(digest) == str(raw)
