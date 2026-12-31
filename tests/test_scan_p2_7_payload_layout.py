"""P2-7 验收：close 报告 payload 信封布局兼容（2026-11-27 schema 变更）。

新 schema 顶层只剩信封字段（``input_manifest_hash / offline / payload /
report_id / research_only / schema_version / status``），业务数据
（``source_dates`` / ``strategy_candidates`` / ``position_actions`` 等）
全部挪进 ``payload`` 嵌套层；旧布局业务字段在顶层。修复前扫描器按顶层
读，11-27 起所有新布局报告被「无交易日身份」跳过，``scan_p2_7.py`` 每天
exit 1 空转，p2-7-scans 停在 2026-11-26。本文件钉住：

1. ``_unwrap_report``：新布局解包为业务字段在顶的只读视图；
   ``research_only`` 恒以顶层为准，不被 payload 内同名键翻转；
2. 旧布局（无 payload 键）原样返回同一对象，不做任何改写；
3. ``_load_latest_close_reports`` 端到端：新旧布局混存目录里，新布局报告
   能被认出交易日身份，并参与「同一交易日取最后一批」的覆盖语义。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tools.scan_p2_7 import (
    REPORTS_DIR,
    _load_latest_close_reports,
    _report_trade_date,
    _unwrap_report,
)


def _new_layout_report(
    *,
    signal_date: str,
    candidates: int,
    payload_research_only: bool = False,
) -> dict[str, Any]:
    """2026-11-27 起的 payload 信封布局（按真实工件顶层键集合构造）。"""

    return {
        "input_manifest_hash": "a" * 64,
        "offline": True,
        "payload": {
            "source_dates": {"facts": signal_date, "signal": signal_date},
            "strategy_candidates": [
                {
                    "object_type": "signal_candidate",
                    "code": f"600{i:03d}.SH",
                    "classification": "watch_only",
                }
                for i in range(candidates)
            ],
            "position_actions": [],
            "run_id": "run-20261230-001",
            "research_only": payload_research_only,
        },
        "report_id": "close-20261230",
        "research_only": True,
        "schema_version": "2.0",
        "status": "ok",
    }


def test_unwrap_promotes_payload_fields_to_top() -> None:
    report = _new_layout_report(signal_date="2026-12-30", candidates=3)

    view = _unwrap_report(report)

    assert view["source_dates"]["signal"] == "2026-12-30"
    assert len(view["strategy_candidates"]) == 3
    assert view["run_id"] == "run-20261230-001"
    # 顶层信封字段保留在视图上。
    assert view["research_only"] is True
    assert view["schema_version"] == "2.0"
    # 原 dict 不被改写（只读视图）。
    assert "source_dates" not in report


def test_unwrap_research_only_stays_top_level() -> None:
    """payload 内的 research_only 不得翻转顶层的 research_only。"""

    report = _new_layout_report(
        signal_date="2026-12-30",
        candidates=1,
        payload_research_only=False,
    )

    view = _unwrap_report(report)

    assert view["research_only"] is True


def test_unwrap_legacy_layout_returns_same_object() -> None:
    report = {
        "research_only": True,
        "source_dates": {"signal": "2026-11-26"},
        "strategy_candidates": [{"code": "000603.SZ"}],
    }

    assert _unwrap_report(report) is report


def test_unwrapped_new_layout_has_trade_date_identity() -> None:
    """解包视图上 _report_trade_date 能取到交易日（修复的根因断言）。"""

    report = _new_layout_report(signal_date="2026-12-30", candidates=1)

    assert _report_trade_date(_unwrap_report(report)) == "2026-12-30"
    # 不解包时 fail-closed 返回 None（旧代码行为，即停更根因）。
    assert _report_trade_date(report) is None


def test_loader_reads_mixed_layouts_and_last_run_wins(tmp_path: Path) -> None:
    """新旧布局混存：都能认出交易日身份，同日取 run_dir 最大者。"""

    legacy = {
        "research_only": True,
        "source_dates": {"signal": "2026-11-26"},
        "strategy_candidates": [{"code": "000603.SZ"}],
    }
    early = _new_layout_report(signal_date="2026-12-30", candidates=1)
    late = _new_layout_report(signal_date="2026-12-30", candidates=2)

    legacy_dir = tmp_path / "2026-11-26-close-20261126T073000000000Z"
    early_dir = tmp_path / "2026-12-30-close-20261230T073938000000Z"
    late_dir = tmp_path / "2026-12-30-close-20261230T074000000000Z"
    for directory, payload in (
        (legacy_dir, legacy),
        (early_dir, early),
        (late_dir, late),
    ):
        directory.mkdir()
        (directory / "report.json").write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )

    import tools.scan_p2_7 as module

    original_root = REPORTS_DIR
    module.REPORTS_DIR = tmp_path
    try:
        reports = _load_latest_close_reports()
    finally:
        module.REPORTS_DIR = original_root

    dates = [_report_trade_date(report) for report in reports]
    assert dates == ["2026-11-26", "2026-12-30"]
    # 12-30 的两批只留 run_dir 更大的 late_dir（解包视图顶层即业务字段）。
    assert len(reports[-1]["strategy_candidates"]) == 2
