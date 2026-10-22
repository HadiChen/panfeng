"""P0-1 验收 #86：离线模式完成断网验证；报告阶段不得临时联网。

离线（``session="offline"``）是生产主链在断网/冻结回放下的唯一形态。本文件钉死：
心跳在 offline + ``refresh="none"`` 下**不得有任何网络抓取**——即底层执行器
（``runner.run``，所有数据源抓取子进程都经它下发）调用次数为 0，且仍能在本地产
出 ``report.json``。报告层不联网已由 ``tests/test_research_only_invariants.py`` 钉住，
这里补的是「离线入口确实不触发任何抓取」这一断网验证。

为隔离不污染仓库，冻结输入用 ``freeze_v2_fact_input`` 合成（受控 ``run_id``、原始信封
落在 ``tmp_path``），候选行给一条最小可解析行。
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from panfeng.automation.heartbeat import CommandResult, run_heartbeat
from panfeng.automation.v2_pipeline import freeze_v2_fact_input
from panfeng.data.facts import (
    DailyBarFact,
    FrozenRunInputManifest,
)
from panfeng.data.time_context import TimeContext, TradingCalendar

TZ = ZoneInfo("Asia/Shanghai")
TRADE_DATE = "2026-09-07"
RUN_ID = "2026-09-07-p0-1-offline-no-network"
GENERATED_AT = datetime(2026, 9, 7, 7, 30, tzinfo=timezone.utc)


class _SpyRunner:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def run(self, argv: list[str], cwd: object = None) -> CommandResult:  # noqa: ANN001
        self.calls.append(list(argv))
        return CommandResult(0)


def _time_context() -> TimeContext:
    return TimeContext(
        trade_date=date(2026, 9, 7),
        session="close",
        as_of=datetime(2026, 9, 7, 15, 5, tzinfo=TZ),
        checked_at=datetime(2026, 9, 7, 18, 30, tzinfo=TZ),
        calendar=TradingCalendar({TRADE_DATE: ("close",)}),
    )


def _universe_manifest() -> FrozenRunInputManifest:
    return FrozenRunInputManifest.freeze(
        run_id="universe:2026-09-07",
        payload={
            "schema_version": 1,
            "artifact_type": "point_in_time_universe",
            "as_of": "2026-09-07",
            "watchlist": {
                "version": "sha256:" + "a" * 64,
                "path": "configs/watchlist.yaml",
            },
            "members": [
                {
                    "thscode": "000603.SZ",
                    "asset_type": "stock",
                    "valid_from": "2026-09-07",
                    "valid_to": None,
                    "listed": True,
                    "groups": ["metals"],
                }
            ],
            "excluded": [],
        },
    )


def _raw_file(root: Path) -> tuple[Path, str]:
    path = root / "data" / "raw" / "hithink" / "market.history" / "sample.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "source": "hithink",
                "command": "market.history",
                "request_key": "history:000603.SZ:2026-09-07:2026-09-07",
                "requested_at": "2026-09-07T10:00:00+00:00",
                "ok": True,
                "payload": {"ok": True},
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    return path, "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _fact(root: Path) -> DailyBarFact:
    raw_path, raw_hash = _raw_file(root)
    return DailyBarFact(
        fact_key="000603.SZ:hithink:daily_history:2026-09-07:forward",
        thscode="000603.SZ",
        asset_type="stock",
        data_kind="daily_history",
        source="hithink",
        requested_at=datetime(2026, 9, 7, 18, 0, tzinfo=TZ),
        checked_at=datetime(2026, 9, 7, 18, 1, tzinfo=TZ),
        as_of=datetime(2026, 9, 7, 18, 1, tzinfo=TZ),
        data_date="2026-09-07",
        timezone="Asia/Shanghai",
        requested_adjust="forward",
        effective_adjust="forward",
        raw_path=str(raw_path),
        raw_content_hash=raw_hash,
        close=12.5,
        volume=1000,
    )


@pytest.fixture
def offline_run_dir(tmp_path: Path) -> Path:
    frozen = freeze_v2_fact_input(
        run_id=RUN_ID,
        trade_date=TRADE_DATE,
        time_context=_time_context(),
        universe_manifest=_universe_manifest(),
        facts=(_fact(tmp_path),),
        project_root=tmp_path,
        mode="close",
    )
    signal_input = {
        "schema_version": 1,
        "artifact_type": "signal_input",
        "trade_date": TRADE_DATE,
        "mode": "close",
        "rows": [
            {
                "code": "000603.SZ",
                "name": "测试",
                "structure_stage": "base",
                "setup_type": "pullback",
                "classification": "tomorrow_confirm",
                "current_price": 12.5,
                "invalidation_price": 11.8,
                "atr": 0.5,
                "ma5_slope_pct_5d": 1.0,
                "ma_convergence_score": 0.6,
                "market_regime": "trend_up",
                "sector_stage": "leading",
                "gate_daily": {"status": "available", "allowed": True},
                "gate_intraday": {"status": "unavailable", "allowed": False},
            }
        ],
        "fact_input": frozen.to_payload(),
    }
    run_dir = tmp_path / "data" / "reports" / "v2" / RUN_ID
    run_dir.mkdir(parents=True)
    (run_dir / "signal-input-final.json").write_text(
        json.dumps(signal_input), encoding="utf-8"
    )
    return run_dir


def test_offline_heartbeat_fetches_nothing_and_still_produces_report(
    offline_run_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """钉住 #86：offline + refresh=none 下心跳零网络抓取，但仍能在本地产出报告。"""
    monkeypatch.setattr(
        "panfeng.automation.heartbeat._load_tradability", lambda *a, **k: None
    )
    runner = _SpyRunner()

    run_heartbeat(
        trade_date=TRADE_DATE,
        session="offline",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "data" / "panfeng.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        run_dir=offline_run_dir,
        generated_at=GENERATED_AT,
        runner=runner,
    )

    # 断网验证：离线回放不得下发任何抓取子进程
    assert runner.calls == [], f"offline run must not fetch, got {runner.calls}"
    # 但仍能在本地完成决策并写出工件
    assert (offline_run_dir / "report.json").exists()
