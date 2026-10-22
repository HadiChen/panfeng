"""Batch 42 (P3-4) final independent review: spec/code review + verdict.

Produces two research-only artifacts:

- ``spec-code-review-YYYYMMDD.json`` (:807): per-chain-segment review
  (implementation module / spec document / real evidence artefact / deviation)
  plus **actually executed** static checks (ruff, mypy).
- ``final-verdict-YYYYMMDD.json`` (:815-:820): chain evidence inventory,
  time-gated items, the seven-question check against a real report artefact,
  and an honest verdict that never claims ``v2 Full Ready`` while P2/P3 work
  is unfinished.

The heartbeat system integration (:808) is executed separately through the
real ``tools/heartbeat.py`` entry (``--session offline`` replays frozen
inputs and is legal on a closed day) and recorded with SHA-256 digests.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_ROOT = PROJECT_ROOT / "docs" / "v2" / "implementation-plan" / "evidence"
CHAIN_EVIDENCE_ROOT = (
    PROJECT_ROOT / "docs" / "v2" / "implementation-plan" / "end-to-end" / "evidence"
)

#: The production chain (TODO:815) and where each segment lives.
CHAIN_SEGMENTS: tuple[tuple[str, str, str, str], ...] = (
    (
        "data_source",
        "panfeng/data",
        "docs/v2/implementation-plan/end-to-end",
        "batch-36-candidate-pool-2026-10-18",
    ),
    (
        "raw_response",
        "panfeng/data",
        "docs/v2/implementation-plan/end-to-end",
        "batch-36-candidate-pool-2026-10-18",
    ),
    (
        "normalisation",
        "panfeng/storage/duckdb_store.py",
        "docs/v2/implementation-plan/end-to-end",
        "batch-36-candidate-pool-2026-10-18",
    ),
    (
        "source_gate",
        "panfeng/contracts.py",
        "docs/v2/implementation-plan/end-to-end",
        "batch-36-candidate-pool-2026-10-18",
    ),
    (
        "market_sector",
        "panfeng/screening",
        "docs/v2/implementation-plan/end-to-end",
        "batch-38-sector-strength-2026-10-18",
    ),
    (
        "indicator_structure",
        "panfeng/indicators",
        "docs/v2/implementation-plan/end-to-end",
        "batch-40-event-intraday-2026-10-18",
    ),
    (
        "strategy_setup",
        "panfeng/strategies",
        "docs/v2/implementation-plan/end-to-end",
        "batch-39-mean-reversion-2026-10-18",
    ),
    (
        "risk_overlay",
        "panfeng/risk",
        "docs/v2/implementation-plan/end-to-end",
        "batch-1-acceptance.md",
    ),
    (
        "conflict_resolution",
        "panfeng/risk/conflicts.py",
        "docs/v2/implementation-plan/end-to-end",
        "batch-2-acceptance.md",
    ),
    (
        "account_batch",
        "panfeng/portfolio",
        "docs/v2/implementation-plan/end-to-end",
        "batch-2-acceptance.md",
    ),
    (
        "budget_t1",
        "panfeng/portfolio/budget.py",
        "docs/v2/implementation-plan/end-to-end",
        "batch-2-acceptance.md",
    ),
    (
        "execution",
        "panfeng/execution",
        "docs/v2/implementation-plan/end-to-end",
        "batch-2-acceptance.md",
    ),
    (
        "decision_bundle_report",
        "panfeng/reports/decision_bundle.py",
        "docs/v2/implementation-plan/end-to-end",
        "batch-34-ops-2026-10-18",
    ),
    (
        "review_lifecycle",
        "panfeng/automation/review_lifecycle.py",
        "docs/v2/implementation-plan/end-to-end",
        "batch-34-ops-2026-10-18",
    ),
    (
        "paper_trading_settlement",
        "panfeng/execution/settlement.py",
        "docs/v2/implementation-plan/paper-trading-landing-plan.md",
        "batch-39-mean-reversion-2026-10-18",
    ),
    (
        "oos_validation_lifecycle",
        "panfeng/ml",
        "docs/v2/implementation-plan/end-to-end",
        "batch-41-ml-2026-10-18",
    ),
)

#: P2/P3 items that are explicitly NOT finished (TODO:819) — never "Full Ready".
UNFINISHED_P2_P3: tuple[dict[str, str], ...] = (
    {
        "item": "universe history ingestion for full-market factor width",
        "state": "research_only",
        "note": "cross-section covers in-DB forward-adjusted symbols only (21)",
    },
    # Closed (2026-10-19, batch 45): full reverse-build landed in the
    # production DB (sector_memberships 0 -> 10282 across 320 industry
    # indices; the batch 36 smoke had used a temp root + --max-indices 2,
    # so the production table had never been populated) and the 320 daily
    # histories were backfilled into index_daily_bars via the derived
    # watchlist (tools/fetch_sector_indices.py).  Evidence:
    # batch-45-sector-index-expansion-2026-10-19/.
    {
        "item": "ETF universe ingestion + fund_daily_bars backtest tradability",
        "state": "not_implemented",
        "note": "batch 38 declared; ETF is a research note only",
    },
    {
        "item": "fundamentals source (quality/growth/value factors)",
        "state": "not_implemented",
        "note": "data-gated in batch 37",
    },
    {
        "item": "auction snapshot ingestion",
        "state": "not_implemented",
        "note": "data-gated in batch 40",
    },
    # Closed (2026-10-19, batch 44): offset diagnosis shows the two sources'
    # timestamps are direction-aligned (best_offset=0 every day, off=0 agree
    # 0.93-0.95 vs ~0.47 at ±1min); close diffs are tick-level snapshot noise
    # (true-anomaly rate 0.085%, all <=46bps) -- nothing "alignment" could fix.
    # Evidence: batch-44-minute-alignment-2026-10-19/.
    {
        "item": "ML family enablement",
        "state": "candidate",
        "note": "readiness gate failed on volatility-feature drift",
    },
    # Correction (2026-10-19, batch 43): TODO:425/:426/:448 are now closed
    # (batch 43, docs 17-batch-43-v2-residuals.md). The remaining VWAP item is
    # the 20-session agreement gate -- time-gated, not code work.
    {
        "item": "intraday VWAP single-source decision participation",
        "state": "time_gated",
        "note": "wiring complete; participation awaits the 20-session "
        "cross-source agreement criterion (tools/measure_minute_vwap_agreement.py)",
    },
    {
        "item": "cross-source minute alignment, real tradable-candidate sample",
        "state": "time_gated",
        "note": "needs real trading days (PT-1 context: market regime, not plumbing)",
    },
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _evidence_path(evidence: str) -> Path:
    """Dual-root lookup: late batches under ``evidence/``; early batches
    (batch-1/batch-2 acceptance) under ``end-to-end/evidence/``."""

    primary = EVIDENCE_ROOT / evidence
    if primary.exists():
        return primary
    return CHAIN_EVIDENCE_ROOT / evidence


def chain_evidence_inventory() -> dict[str, dict[str, object]]:
    """TODO:815 per-segment evidence presence, shared by both artifacts."""

    return {
        name: {
            "implementation": module,
            "implementation_present": (PROJECT_ROOT / module).exists(),
            "evidence": evidence,
            "evidence_present": _evidence_path(evidence).exists(),
        }
        for name, module, _doc, evidence in CHAIN_SEGMENTS
    }


def _newest(root: Path) -> Path | None:
    if not root.exists():
        return None
    if root.is_file():
        return root
    candidates = [path for path in root.rglob("*") if path.is_file()]
    return (
        max(candidates, key=lambda path: path.stat().st_mtime) if candidates else None
    )


def _run(command: list[str]) -> dict[str, object]:
    try:
        completed = subprocess.run(
            command,
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=900,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:  # pragma: no cover
        return {"command": command, "executed": False, "error": str(exc)}
    tail = [line for line in completed.stdout.strip().splitlines()[-3:]]
    return {
        "command": command,
        "executed": True,
        "exit_code": completed.returncode,
        "output_tail": tail,
    }


def _git_head() -> str:
    result = _run(["git", "rev-parse", "HEAD"])
    tail = result.get("output_tail")
    lines = tail if isinstance(tail, list) else []
    return str(lines[-1]).strip() if lines else ""


def spec_code_review(as_of: date, run_id: str, generated_at: datetime) -> dict:
    segments = []
    for name, module, doc, evidence in CHAIN_SEGMENTS:
        module_path = PROJECT_ROOT / module
        doc_path = PROJECT_ROOT / doc
        evidence_dir = _evidence_path(evidence)
        newest = _newest(evidence_dir)
        segments.append(
            {
                "segment": name,
                "implementation": module,
                "implementation_present": module_path.exists(),
                "spec_document": doc,
                "spec_present": doc_path.exists(),
                "evidence": evidence,
                "evidence_present": bool(newest),
                "evidence_newest": str(newest.relative_to(PROJECT_ROOT))
                if newest
                else None,
                "evidence_sha256": _sha256(newest) if newest else None,
                "deviation": None
                if module_path.exists() and doc_path.exists() and newest
                else "missing implementation, spec or evidence artefact",
            }
        )
    return {
        "schema_version": 1,
        "kind": "spec_code_review",
        "run_id": run_id,
        "as_of_date": as_of.isoformat(),
        "generated_at": generated_at.isoformat(),
        "git_head": _git_head(),
        "segments": segments,
        "static_checks": {
            "ruff": _run(["ruff", "check", "panfeng", "tools"]),
            "mypy_core": _run(
                [
                    sys.executable,
                    "-m",
                    "mypy",
                    "panfeng/contracts.py",
                    "panfeng/portfolio",
                    "panfeng/risk",
                    "panfeng/ml",
                    "panfeng/screening",
                ]
            ),
        },
        "research_only": True,
        "offline": True,
    }


def _seven_questions(report: dict) -> dict[str, bool]:
    """TODO:817 — every final action must answer seven questions."""

    keys = {
        "why_this_direction": ("structure_stage", "setup_type", "classification"),
        "which_strategy_and_stage": ("strategy_id", "structure_stage"),
        "why_this_action_not_another": ("action_type", "reason_codes"),
        "how_size_and_cash_decided": ("budget", "position", "execution_plan"),
        "what_invalidates": ("invalidation", "invalidation_price"),
        "how_to_handle_next_day": ("t1_plan",),
        "what_data_missing_or_conflicting": ("data_integrity", "evidence_status"),
    }
    blob = json.dumps(report, ensure_ascii=False)
    return {
        question: any(token in blob for token in tokens)
        for question, tokens in keys.items()
    }


def final_verdict(
    as_of: date,
    run_id: str,
    generated_at: datetime,
    *,
    pytest_summary: str | None,
    heartbeat_record: dict | None,
) -> dict:
    reports = sorted((PROJECT_ROOT / "data" / "reports" / "v2").glob("*/report.json"))
    newest_report = reports[-1] if reports else None
    payload = (
        json.loads(newest_report.read_text(encoding="utf-8")) if newest_report else {}
    )

    chain_evidence = chain_evidence_inventory()

    return {
        "schema_version": 1,
        "kind": "final_verdict",
        "run_id": run_id,
        "as_of_date": as_of.isoformat(),
        "generated_at": generated_at.isoformat(),
        "git_head": _git_head(),
        "todo_815_chain_evidence": chain_evidence,
        "todo_816_real_samples": {
            "status": "time_gated",
            "note": (
                "one real executable candidate + real no-action/blocked samples "
                "require real trading days; the latest real sample is the PT-1 "
                "record (8 candidates all watch_only, pre_scan actionable=0)"
            ),
        },
        "todo_817_seven_questions": {
            "report": str(newest_report.relative_to(PROJECT_ROOT))
            if newest_report
            else None,
            "answers_present": _seven_questions(payload) if payload else {},
        },
        "todo_818_gates": {
            "pytest": pytest_summary or "not supplied to this tool run",
            "ruff": _run(["ruff", "check", "panfeng", "tools"]),
            "frontend_build": {
                "status": "recorded_in_batch_35",
                "note": "rspack splitChunks build verified in batch 35 (362e8f0)",
            },
        },
        "todo_819_unfinished_p2_p3": list(UNFINISHED_P2_P3),
        "todo_819_full_ready_claim": False,
        "todo_820_conclusion": {
            "implemented_as_documented": (
                "P0/P1 core chain implemented and pinned by 25 minimal "
                "reproductions (TODO:809) plus the full suite; P2/P3 families "
                "are implemented as research-only/candidate where finished"
            ),
            "usable_for_local_monitoring_and_position_decisions": (
                "yes for research-only monitoring with the current artefacts; "
                "no for claiming automated position decisions until the "
                "time-gated real samples (TODO:816) exist"
            ),
        },
        "heartbeat_integration": heartbeat_record or {"status": "not run"},
        "research_only": True,
        "offline": True,
    }


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--pytest-summary", default=None)
    parser.add_argument(
        "--heartbeat-record", default=None, help="path to a JSON record"
    )
    parser.add_argument("--generated-at", default=None)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    as_of = date.fromisoformat(args.date)
    generated_at = (
        datetime.fromisoformat(args.generated_at)
        if args.generated_at
        else datetime.now(timezone.utc)
    )
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = as_of.isoformat().replace("-", "")

    heartbeat_record = None
    if args.heartbeat_record:
        heartbeat_record = json.loads(
            Path(args.heartbeat_record).read_text(encoding="utf-8")
        )

    review = spec_code_review(as_of, f"spec-review-{stamp}", generated_at)
    (out_dir / f"spec-code-review-{stamp}.json").write_text(
        json.dumps(review, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    verdict = final_verdict(
        as_of,
        f"final-verdict-{stamp}",
        generated_at,
        pytest_summary=args.pytest_summary,
        heartbeat_record=heartbeat_record,
    )
    (out_dir / f"final-verdict-{stamp}.json").write_text(
        json.dumps(verdict, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        f"spec-code-review: segments={len(review['segments'])} "
        f"ruff_exit={review['static_checks']['ruff'].get('exit_code')} "
        f"mypy_exit={review['static_checks']['mypy_core'].get('exit_code')}"
    )
    print(f"final-verdict: full_ready_claim={verdict['todo_819_full_ready_claim']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
