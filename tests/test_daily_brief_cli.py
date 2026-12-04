"""CLI smoke test: daily_brief must import cleanly as a standalone script.

Regression guard for 7c5c765, which added ``from panfeng.reports...`` before
the script's ``sys.path.insert``.  That import chain pulls in
``tools.a_share_intraday_probe`` via ``panfeng.reports.snapshot`` and fails with
``ModuleNotFoundError: No module named 'tools'`` when the script is launched
directly (as the automation does).  Importing the module from pytest hides the
bug because pytest already put the project root on sys.path, so this test
launches a real subprocess with a scrubbed PYTHONPATH instead.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_daily_brief_script_imports_without_pythonpath() -> None:
    """Standalone launch must not depend on an ambient PYTHONPATH."""
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    result = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "tools" / "daily_brief.py"),
            "--date",
            "2026-11-30",
        ],
        cwd=str(PROJECT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert "ModuleNotFoundError: No module named 'tools'" not in result.stderr
    assert result.returncode == 0, result.stderr


def test_classify_gaps_excludes_downstream_result_codes() -> None:
    """预算腿缺失是 no_action 的结果，不是拦路原因（12-03 诊断）。

    12-03 简报把它列成 335 次的头号拦路条件，按它排查只会一直查预算腿；
    真正的拦截在 setup / gate 层。结果码不该参与拦路排序。
    """

    from tools.daily_brief import _classify_gaps

    report = {
        "position_actions": [
            {
                "reason_codes": [
                    "budget_action_has_no_budget_leg",
                    "candidate_not_today_actionable",
                ]
            },
            {"reason_codes": ["budget_action_has_no_budget_leg"]},
            {"reason_codes": ["missing_core_evidence"]},
        ]
    }

    gaps = _classify_gaps(report)
    codes = [code for code, _, _ in gaps]

    assert "budget_action_has_no_budget_leg" not in codes
    assert codes[0] == "candidate_not_today_actionable"
    assert dict((code, n) for code, n, _ in gaps)["missing_core_evidence"] == 1
