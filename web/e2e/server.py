"""Serve the production dashboard against disposable E2E artifacts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from typing import Any

import duckdb


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from panfeng.dashboard.api import create_dashboard_app  # noqa: E402
from panfeng.dashboard.config import DashboardConfig  # noqa: E402
from panfeng.dashboard.decision_api import (  # noqa: E402
    DecisionBundleStore,
    DecisionProjectionService,
)
from panfeng.reports.decision_bundle import build_decision_bundle  # noqa: E402
from tests.dashboard_fixtures import (  # noqa: E402
    build_dashboard_artifacts,
    build_dashboard_index,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=18765)
    return parser.parse_args()


def build_decision_artifacts(root: Path) -> None:
    payload: dict[str, Any] = {
        "data_integrity": {
            "status": "partial",
            "source_gates": {"intraday": {"status": "single_source", "allowed": False}},
            "reason_codes": ["intraday_confirmation_missing"],
        },
        "market_state": {"regime": "risk_on"},
        "sector_state": {"stage": "rotation"},
        "strategy_candidates": [
            {
                "candidate_id": "candidate-600460",
                "code": "600460.SH",
                "strategy_id": "trend_breakout_pullback",
                "classification": "tomorrow_confirm",
                "evidence_refs": ["#/canonical_objects/0"],
                "risk_overlay": {
                    "status": "downgrade",
                    "reason_codes": ["divergence_warning"],
                },
            }
        ],
        "position_actions": [
            {
                "action_type": "hold",
                "code": "600460.SH",
                "executable": False,
                "reason_codes": ["intraday_confirmation_missing"],
            }
        ],
        "execution_plan": {
            "action_type": "no_action",
            "entry_band": None,
            "no_chase": True,
            "pressure": None,
            "invalidation": None,
            "size": 0,
            "sellable_quantity": 500,
            "locked_quantity": 100,
            "intraday_evidence_status": "single_source",
            "next_day_plan": "flat_open",
            "next_day_paths": {
                "high_open": "追踪压力位，不追高",
                "flat_open": "等待确认",
                "low_open": "跌破失效位则减仓",
            },
            "canonical_action": "no_action",
            "executable": False,
            "reason_codes": ["intraday_confirmation_missing"],
        },
        "t1_plan": {
            "buy_day": "tomorrow",
            "sell_earliest": "not_applicable",
            "note": "等待次日确认",
        },
        "review_hooks": {"review_due": "2026-09-08", "horizon": 3},
        "canonical_objects": [
            {"object_type": "action_plan", "object_id": "action-600460"}
        ],
        "source_dates": {"daily": "2026-09-04", "intraday": "2026-09-04"},
        "evidence_refs": ["#/strategy_candidates/0"],
        "transition_history": [
            {"from": "candidate", "to": "setup_confirmed", "at": "2026-09-04"}
        ],
        "account_constraints": {
            "cash_available": 100000,
            "sellable_quantity": 500,
            "locked_quantity": 100,
        },
    }
    for report_id, status, reason in (
        ("decision-2026-09-04-close", "partial", "intraday_confirmation_missing"),
        ("decision-2026-09-03-close", "blocked", "source_conflict"),
    ):
        artifact_payload = payload
        if status == "blocked":
            artifact_payload = {
                **payload,
                "data_integrity": {
                    **payload["data_integrity"],
                    "status": "blocked",
                    "reason_codes": [reason],
                },
                "execution_plan": {
                    **payload["execution_plan"],
                    "reason_codes": [reason],
                },
            }
        bundle = build_decision_bundle(
            report_id=report_id,
            input_manifest_hash=f"sha256:{report_id}",
            status=status,
            payload=artifact_payload,
        )
        report_dir = root / report_id
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(
            json.dumps(bundle.to_dict(), ensure_ascii=False, sort_keys=True, indent=2)
            + "\n",
            encoding="utf-8",
        )


def main() -> int:
    import uvicorn

    args = parse_args()
    if not 1 <= args.port <= 65535:
        raise SystemExit("port must be between 1 and 65535")

    static_root = REPOSITORY_ROOT / "web" / "dist"
    if not (static_root / "index.html").is_file():
        raise SystemExit("production dashboard is not built; run pnpm run build")

    with TemporaryDirectory(prefix="panfeng-dashboard-e2e-") as temporary:
        fixture_root = Path(temporary)
        index = build_dashboard_index(
            fixture_root / "index.duckdb", include_artifact_cases=True
        )
        reports_root = fixture_root / "reports" / "daily"
        build_dashboard_artifacts(reports_root, index=index)
        decision_root = fixture_root / "reports" / "v2"
        build_decision_artifacts(decision_root)
        with duckdb.connect(str(index["path"])) as connection:
            connection.execute(
                "UPDATE report_runs SET generated_at = TIMESTAMP '2099-01-01 00:00:00' "
                "WHERE report_id = ?",
                ["2026-08-29-close-20260829T070000000000Z"],
            )
        config = DashboardConfig(
            project_root=REPOSITORY_ROOT,
            database_path=index["path"],
            daily_reports_root=reports_root,
            static_root=static_root,
            host="127.0.0.1",
            port=args.port,
        )
        uvicorn.run(
            create_dashboard_app(
                config,
                decision_service=DecisionProjectionService(
                    DecisionBundleStore(decision_root)
                ),
            ),
            host=config.host,
            port=config.port,
            access_log=False,
            log_level="warning",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
