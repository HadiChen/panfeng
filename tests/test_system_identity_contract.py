"""系统同一性契约：唯一决策来源、共享组件唯一实现、无代际并列表述。

口径来源：``docs/system-identity-and-legacy-cleanup.md``。
系统只有一套；现行系统继续使用的旧文件属于共享组件，不得再以 v1/v2 并行表述描述。
"""

from __future__ import annotations

import re
from pathlib import Path

import panfeng.automation.heartbeat as heartbeat
import panfeng.automation.signal_input as signal_input
import panfeng.automation.v2_decision as decision_service
import panfeng.reports.probe_artifact as probe_artifact
import panfeng.reports.review_support as review_support
import panfeng.reports.snapshot as snapshot
import tools.review_signals as review_signals
import tools.review_signals_v2 as review_signals_v2


ROOT = Path(__file__).resolve().parents[1]

ACTIVE_MODULES_WITHOUT_GENERATION_WORDING = (
    "panfeng/strategies/rules.py",
    "panfeng/strategies/setup_evaluator.py",
    "panfeng/automation/heartbeat.py",
    "panfeng/automation/v2_decision.py",
    "panfeng/automation/v2_pipeline.py",
    "panfeng/dashboard/decision_api.py",
    "panfeng/dashboard/api.py",
    "panfeng/execution/orders.py",
    "panfeng/reports/probe_artifact.py",
    "panfeng/reports/review_support.py",
    "panfeng/storage/duckdb_store.py",
    "tools/signal_scan.py",
    "tools/review_signals_v2.py",
    "tools/v2_decision.py",
)


def test_probe_loader_has_single_implementation() -> None:
    assert probe_artifact.load_probe_artifact.__module__ == probe_artifact.__name__
    assert snapshot.load_probe_artifact is probe_artifact.load_probe_artifact
    assert heartbeat.load_probe_artifact is probe_artifact.load_probe_artifact
    assert signal_input.load_probe_artifact is probe_artifact.load_probe_artifact
    assert decision_service is not None


def test_review_helpers_are_shared_not_duplicated() -> None:
    for name in (
        "_coerce_sql_date",
        "_coerce_sql_datetime",
        "_finite_positive_float",
        "_load_trading_dates",
        "_string",
    ):
        helper = getattr(review_support, name)
        assert getattr(review_signals, name) is helper
        assert getattr(review_signals_v2, name) is helper


def test_active_modules_do_not_describe_parallel_generations() -> None:
    # HTTP /api/v1/* and api_version are interface versions, not generation markers.
    allowed = re.compile(r"api_version\s*=\s*[\"']v1[\"']|/api/v1/")
    for relative in ACTIVE_MODULES_WITHOUT_GENERATION_WORDING:
        text = (ROOT / relative).read_text(encoding="utf-8")
        for line_no, line in enumerate(text.splitlines(), start=1):
            if re.search(r"\bv1\b", line, re.IGNORECASE) and not allowed.search(line):
                raise AssertionError(
                    f"{relative}:{line_no} still describes a parallel generation: {line.strip()}"
                )
