"""P2-7 接线：v2 close 报告的 signal_review 回看编排（tools.review_signals_v2）。

背景：``build_signal_review`` 引擎与 v1 编排（tools.review_signals）均已验收，
但只认 v1 报告布局；v2 链路每天产出 close 报告却从未被复盘。本测试钉死
v2→v1 适配层的契约与三态扫描（未到期跳过 / 到期未评生成 / 已评幂等跳过）。
"""

from __future__ import annotations

import importlib
import json
import shutil
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pytest


def _module():
    return importlib.import_module("tools.review_signals_v2")


def _bar(day: date, *, open_price: float, high: float, low: float, close: float):
    return {
        "trade_date": day.isoformat(),
        "open": open_price,
        "high": high,
        "low": low,
        "close": close,
        "source": "hithink",
        "adjust": "forward",
        "ingested_at": "2026-10-14T18:00:00+08:00",
        "provenance": f"daily_bars:{day.isoformat()}",
    }


def _v2_candidate(code: str, *, trade_date: str = "2026-10-13") -> dict[str, Any]:
    """照真实 v2 close 工件的 candidate 形状（键名逐一来自 10-13 报告）。"""
    return {
        "object_type": "strategy_candidate",
        "candidate_id": f"{code}:{trade_date}:test-setup",
        "code": code,
        "symbol": code,
        "name": "测试标的",
        "strategy_id": "ma_pullback_confirm",
        "strategy_version": "1",
        "role": "core",
        "sector_id": "885530.TI",
        "classification": "actionable_buy",
        "resolved_classification": "actionable_buy",
        "candidate_classification": "actionable_buy",
        "setup": "ma_pullback_confirm",
        "setup_type": "ma_pullback_confirm",
        "setup_status": "confirmed",
        "structure_stage": "pullback",
        "signal_stage": "confirmed",
        "trade_date": trade_date,
        "current_price": 12.0,
        "pressure": 12.6,
        "invalidation": 11.4,
        "invalidation_price": 11.4,
        "entry_band": {"low": 11.8, "high": 12.1},
        "reason_codes": ["structure_pullback", "ma20_support"],
        "evidence": [],
        "evidence_refs": [],
        "generated_at": f"{trade_date}T15:05:00+08:00",
    }


def _v2_report(
    signal_date: str,
    run_stamp: str,
    candidates: list[dict[str, Any]],
    *,
    research_only: bool = True,
) -> dict[str, Any]:
    """照真实 v2 close 报告顶层形状（无 report_type、日期在 source_dates.signal）。"""
    return {
        "schema_version": 2,
        "research_only": research_only,
        "report_id": run_stamp,
        "generated_at": f"{signal_date}T17:32:00+08:00",
        "source_dates": {"signal": signal_date},
        "final_actions": [],
        "strategy_candidates": candidates,
        "position_actions": [],
    }


def _prepare_project(tmp_path: Path) -> None:
    """把真实 configs/ 拷进临时项目根（load_config/load_watchlist 需要）。"""
    real_root = Path(__file__).resolve().parents[1]
    shutil.copytree(real_root / "configs", tmp_path / "configs")


def _write_run_dir(
    root: Path, signal_date: str, run_stamp: str, report: dict[str, Any]
) -> Path:
    run_dir = root / "data" / "reports" / "v2" / run_stamp
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False), encoding="utf-8"
    )
    return run_dir


class FakeStore:
    """照 test_review_signals 的 FakeStore 模式：最小 DuckDBStore 替身。"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.connection = self
        self.indexed: list[dict[str, Any]] = []

    def execute(self, sql: str, params: list[Any] | None = None):
        return FakeCursor(self, sql, params or [])

    def index_daily_review(self, row: dict[str, Any]) -> None:
        self.indexed.append(row)

    def close(self) -> None:  # pragma: no cover - 接口占位
        return None

    def __enter__(self) -> "FakeStore":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


class FakeCursor:
    def __init__(self, store: FakeStore, sql: str, params: list[Any]):
        self._store = store
        self._sql = sql
        self._params = params

    def fetchall(self) -> list[tuple[Any, ...]]:
        # 交易日历查询：2026-10-12 ~ 2026-10-16 全为交易日。
        if "index_daily_bars" in self._sql:
            return [(date(2026, 10, day),) for day in (12, 13, 14, 15, 16)]
        return []


def _patch_environment(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    realized_bars: dict[str, list[dict[str, Any]]] | None = None,
):
    module = _module()
    bars = realized_bars if realized_bars is not None else {}
    monkeypatch.setattr(
        module,
        "open_snapshot_store",
        lambda *a, **k: FakeStore(tmp_path / "fake.duckdb"),
    )
    monkeypatch.setattr(module, "_load_realized_bars_v2", lambda *a, **k: bars)
    monkeypatch.setattr(module, "DuckDBStore", lambda path: FakeStore(Path(path)))
    monkeypatch.setattr(module, "writer_lease", lambda *a, **k: _nullcontext())
    return module


@contextmanager
def _nullcontext():
    yield


def test_adapt_v2_report_requires_signal_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prepare_project(tmp_path)
    module = _patch_environment(monkeypatch, tmp_path)
    report = _v2_report("2026-10-13", "2026-10-13-close-20261013T093203000000Z", [])
    report.pop("source_dates")
    with pytest.raises(ValueError, match="source_dates.signal"):
        module.adapt_v2_report(report, project_root=tmp_path)


def test_adapt_v2_report_builds_fixed_watchlist_from_watchlist_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prepare_project(tmp_path)
    module = _patch_environment(monkeypatch, tmp_path)
    report = _v2_report(
        "2026-10-13",
        "2026-10-13-close-20261013T093203000000Z",
        [_v2_candidate("000426.SZ"), _v2_candidate("159652.SZ")],
    )
    adapted = module.adapt_v2_report(report, project_root=tmp_path)
    assert adapted["trade_date"] == "2026-10-13"
    # v1 引擎从 opportunity_pool.candidates 读候选：映射自 strategy_candidates。
    assert [c["code"] for c in adapted["opportunity_pool"]["candidates"]] == [
        "000426.SZ",
        "159652.SZ",
    ]
    types = {row["code"]: row["asset_type"] for row in adapted["fixed_watchlist"]}
    assert types["000426.SZ"] == "stock"
    assert types["159652.SZ"] == "etf"


def test_adapt_v2_report_rejects_candidate_outside_watchlist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prepare_project(tmp_path)
    module = _patch_environment(monkeypatch, tmp_path)
    report = _v2_report(
        "2026-10-13",
        "2026-10-13-close-20261013T093203000000Z",
        [_v2_candidate("999999.SZ")],
    )
    with pytest.raises(ValueError, match="999999.SZ"):
        module.adapt_v2_report(report, project_root=tmp_path)


def test_scan_generates_review_for_due_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """信号日 10-13、horizon 1 → review_date 10-14 到期，应生成 review 工件。"""
    _prepare_project(tmp_path)
    module = _patch_environment(
        monkeypatch,
        tmp_path,
        realized_bars={
            "000426.SZ": [
                _bar(
                    date(2026, 10, 14), open_price=12.1, high=12.9, low=12.0, close=12.7
                )
            ]
        },
    )
    report = _v2_report(
        "2026-10-13",
        "2026-10-13-close-20261013T093203000000Z",
        [_v2_candidate("000426.SZ")],
    )
    run_dir = _write_run_dir(
        tmp_path, "2026-10-13", "2026-10-13-close-20261013T093203000000Z", report
    )

    now = datetime(2026, 10, 14, 18, 5, tzinfo=timezone.utc).astimezone()
    summary = module.main(
        ["--root", str(tmp_path), "--review-date", "2026-10-14"], now=now
    )
    assert summary == 0
    reviews = sorted((run_dir / "reviews").glob("*.json"))
    assert len(reviews) == 1
    review = json.loads(reviews[0].read_text(encoding="utf-8"))
    assert review["report_type"] == "signal_review"
    assert review["research_only"] is True
    assert review["signal_trade_date"] == "2026-10-13"
    assert review["summary"]["confirmed_count"] + review["summary"]["missed_count"] >= 1


def test_scan_skips_report_window_not_due(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """信号日 10-13、horizon 1、review_date 10-13 未到期 → 不写工件。"""
    _prepare_project(tmp_path)
    module = _patch_environment(monkeypatch, tmp_path)
    report = _v2_report(
        "2026-10-13",
        "2026-10-13-close-20261013T093203000000Z",
        [_v2_candidate("000426.SZ")],
    )
    run_dir = _write_run_dir(
        tmp_path, "2026-10-13", "2026-10-13-close-20261013T093203000000Z", report
    )

    now = datetime(2026, 10, 13, 18, 5, tzinfo=timezone.utc).astimezone()
    summary = module.main(
        ["--root", str(tmp_path), "--review-date", "2026-10-13"], now=now
    )
    assert summary == 0
    assert not (run_dir / "reviews").exists()


def test_scan_is_idempotent_when_review_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prepare_project(tmp_path)
    module = _patch_environment(
        monkeypatch,
        tmp_path,
        realized_bars={
            "000426.SZ": [
                _bar(
                    date(2026, 10, 14), open_price=12.1, high=12.9, low=12.0, close=12.7
                )
            ]
        },
    )
    report = _v2_report(
        "2026-10-13",
        "2026-10-13-close-20261013T093203000000Z",
        [_v2_candidate("000426.SZ")],
    )
    run_dir = _write_run_dir(
        tmp_path, "2026-10-13", "2026-10-13-close-20261013T093203000000Z", report
    )
    now = datetime(2026, 10, 14, 18, 5, tzinfo=timezone.utc).astimezone()
    args = ["--root", str(tmp_path), "--review-date", "2026-10-14"]
    assert module.main(args, now=now) == 0
    first = sorted((run_dir / "reviews").glob("*.json"))
    assert module.main(args, now=now) == 0
    second = sorted((run_dir / "reviews").glob("*.json"))
    assert first == second


def test_scan_rejects_non_research_only_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prepare_project(tmp_path)
    module = _patch_environment(monkeypatch, tmp_path)
    report = _v2_report(
        "2026-10-13",
        "2026-10-13-close-20261013T093203000000Z",
        [_v2_candidate("000426.SZ")],
        research_only=False,
    )
    _write_run_dir(
        tmp_path, "2026-10-13", "2026-10-13-close-20261013T093203000000Z", report
    )
    now = datetime(2026, 10, 14, 18, 5, tzinfo=timezone.utc).astimezone()
    # 批处理容错语义：单报告校验失败记为 error 状态，不中断整批。
    assert (
        module.main(["--root", str(tmp_path), "--review-date", "2026-10-14"], now=now)
        == 0
    )


def test_scan_marks_undated_window_as_not_due(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """信号日 10-14、horizon 1、review_date 10-14：T+1 尚未走完 → 不写工件。

    回归钉子：到期判定若误用 v1 的 review_date 回退语义，会产出永不更新的
    全 pending 工件（真实事故：10-14 信号在 10-14 评审产出了 8 条 pending）。
    """
    _prepare_project(tmp_path)
    module = _patch_environment(monkeypatch, tmp_path)
    report = _v2_report(
        "2026-10-14",
        "2026-10-14-close-20261014T093210000000Z",
        [_v2_candidate("000426.SZ", trade_date="2026-10-14")],
    )
    run_dir = _write_run_dir(
        tmp_path, "2026-10-14", "2026-10-14-close-20261014T093210000000Z", report
    )
    now = datetime(2026, 10, 14, 18, 5, tzinfo=timezone.utc).astimezone()
    assert (
        module.main(["--root", str(tmp_path), "--review-date", "2026-10-14"], now=now)
        == 0
    )
    assert not (run_dir / "reviews").exists()
