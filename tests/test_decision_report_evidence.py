"""The decision bundle renders in the documented order, and the CLI tool
re-verifies the evidence it is about to freeze.

Section order comes from the portfolio-execution document: review horizon
first, then market, sector, structure, conditions, risk, conflicts, account,
lots, budget, actions, levels, T+1, next-day plan.  The old renderer listed
review hooks near the *end*, omitted conflicts entirely, and never rendered
the per-symbol execution plans that batch 24 added to the payload.

The tool used to trust whatever refs the input manifest carried.  Freezing a
bundle whose evidence refs point nowhere - or whose raw digest no longer
matches the file on disk - is how a report outlives its own provenance.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, "tests")

from panfeng.storage.duckdb_store import DuckDBStore

from test_decision_bundle import bundle_payload


def _rendered_sections(markdown: str) -> list[str]:
    return [
        line.removeprefix("## ")
        for line in markdown.split("\n")
        if line.startswith("## ")
    ]


def test_markdown_sections_follow_the_documented_order() -> None:
    from panfeng.reports.decision_bundle import render_decision_markdown

    markdown = render_decision_markdown(bundle_payload())
    sections = _rendered_sections(markdown)

    # The documented reading order, as far as payload sections exist:
    # review horizon first; market and sector next; conflicts, account and
    # budget before the actions; levels and T+1 last of the decision blocks.
    assert sections.index("Review Hooks") < sections.index("Market State")
    assert sections.index("Market State") < sections.index("Sector State")
    assert sections.index("Sector State") < sections.index("Strategy Candidates")
    assert sections.index("Strategy Candidates") < sections.index(
        "Conflict Resolutions"
    )
    assert sections.index("Conflict Resolutions") < sections.index(
        "Account Constraints"
    )
    assert sections.index("Account Constraints") < sections.index("Position Actions")
    assert sections.index("Position Actions") < sections.index("Execution Plan")
    assert sections.index("Execution Plan") < sections.index("Execution Plans")
    assert sections.index("Execution Plans") < sections.index("T1 Plan")


def test_markdown_renders_the_sections_the_payload_actually_has() -> None:
    """Conflicts and per-symbol plans were invisible in the old renderer."""
    from panfeng.reports.decision_bundle import render_decision_markdown

    markdown = render_decision_markdown(bundle_payload())
    assert "## Conflict Resolutions" in markdown
    assert "## Execution Plans" in markdown


def test_internal_pointer_ref_must_resolve_in_the_payload(
    tmp_path: Path, capsys
) -> None:
    """A ref that points nowhere must not freeze as provenance."""
    module = __import__("tools.decision_report", fromlist=["main"])
    payload = bundle_payload()
    payload["evidence_refs"] = ("#/strategy_candidates/99",)
    manifest = {
        "report_id": "bundle-broken-pointer",
        "status": "ready",
        "payload": payload,
    }
    input_path = tmp_path / "manifest.json"
    input_path.write_text(json.dumps(manifest), encoding="utf-8")

    exit_code = module.main(
        [
            "--input",
            str(input_path),
            "--output",
            str(tmp_path / "out"),
            "--refresh",
            "none",
        ],
        project_root=tmp_path,
    )

    assert exit_code == 1
    assert "does not resolve in payload" in capsys.readouterr().err
    assert not (tmp_path / "out" / "report.json").exists()


def test_raw_digest_must_resolve_and_rehash(tmp_path: Path, capsys) -> None:
    """Citing a raw artifact means the file exists and still hashes to it."""
    module = __import__("tools.decision_report", fromlist=["main"])
    root = tmp_path / "project"
    raw_dir = root / "data" / "raw" / "hithink"
    raw_dir.mkdir(parents=True)
    raw_file = raw_dir / "response.json"
    raw_file.write_bytes(b'{"close": 10.0}')
    digest = hashlib.sha256(raw_file.read_bytes()).hexdigest()

    store = DuckDBStore(root / "data" / "panfeng.duckdb")
    store.initialize()
    store.record_raw_ingestion(
        str(raw_file),
        source="hithink",
        command="index.history",
        ok=True,
        content_hash=digest,
    )
    store.close()

    payload = bundle_payload()
    payload["evidence_refs"] = (f"raw:sha256:{digest}",)
    manifest = {
        "report_id": "bundle-verified-raw",
        "status": "ready",
        "payload": payload,
    }
    input_path = root / "manifest.json"
    input_path.write_text(json.dumps(manifest), encoding="utf-8")

    exit_code = module.main(
        [
            "--input",
            str(input_path),
            "--output",
            str(root / "out"),
            "--refresh",
            "none",
        ],
        project_root=root,
    )

    assert exit_code == 0, capsys.readouterr().err
    assert (root / "out" / "report.json").exists()

    # The same ref against a tampered file must be refused: the digest cites
    # bytes, and the bytes changed.
    raw_file.write_bytes(b'{"close": 999.0}')
    tampered_out = root / "out-tampered"
    exit_code = module.main(
        [
            "--input",
            str(input_path),
            "--output",
            str(tampered_out),
            "--refresh",
            "none",
        ],
        project_root=root,
    )
    assert exit_code == 1
    assert "hash mismatch" in capsys.readouterr().err
    assert not (tampered_out / "report.json").exists()


def test_raw_digest_unknown_to_the_index_is_refused(tmp_path: Path, capsys) -> None:
    module = __import__("tools.decision_report", fromlist=["main"])
    root = tmp_path / "project"
    (root / "data").mkdir(parents=True)
    store = DuckDBStore(root / "data" / "panfeng.duckdb")
    store.initialize()
    store.close()

    payload = bundle_payload()
    payload["evidence_refs"] = ("raw:sha256:" + "0" * 64,)
    manifest = {
        "report_id": "bundle-unknown-raw",
        "status": "ready",
        "payload": payload,
    }
    input_path = root / "manifest.json"
    input_path.write_text(json.dumps(manifest), encoding="utf-8")

    exit_code = module.main(
        [
            "--input",
            str(input_path),
            "--output",
            str(root / "out"),
            "--refresh",
            "none",
        ],
        project_root=root,
    )

    assert exit_code == 1
    assert "not found in index" in capsys.readouterr().err
