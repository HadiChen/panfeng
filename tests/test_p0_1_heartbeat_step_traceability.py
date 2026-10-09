"""P0-1 验收 #83：真实心跳工件逐层可追踪（run_id / candidate_id / action_plan_id / report_id）。

钉死 TODO.md:83 的真缺口：v2 决策层在 ``heartbeat.json`` 的 ``steps`` 里原来**没有 step**，
工件不能逐层证明每层生产函数被调用。本测试验证 ``run_heartbeat`` 现在为 v2 决策层写出
显式 step，并通过同一组 ID 串联：``report_id == run_id``（run -> report），且 step 携带
``candidate_ids`` / ``action_plan_ids``（report -> candidate -> action），从而实现四层可追踪。

离线（``session="offline"``）回放即可稳定构造工件，不依赖联网。冻结输入用
``freeze_v2_fact_input`` 合成（受控 ``run_id``、原始信封落在 ``tmp_path``）。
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
RUN_ID = "2026-09-07-p0-1-step-traceability"
GENERATED_AT = datetime(2026, 9, 7, 7, 30, tzinfo=timezone.utc)


class _OkRunner:
    def run(self, argv: list[str], cwd: object = None) -> CommandResult:  # noqa: ANN001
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
def traceable_run_dir(tmp_path: Path) -> Path:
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
                "candidate_id": "cand:000603.SZ:1",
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


def test_heartbeat_records_v2_decision_step_with_traceable_ids(
    traceable_run_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """钉住 #83：heartbeat.json 含 v2_decision step，且四 ID 可串联追踪。"""
    monkeypatch.setattr(
        "panfeng.automation.heartbeat._load_tradability", lambda *a, **k: None
    )

    result = run_heartbeat(
        trade_date=TRADE_DATE,
        session="offline",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "data" / "panfeng.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        run_dir=traceable_run_dir,
        generated_at=GENERATED_AT,
        runner=_OkRunner(),
    )

    steps = result["steps"]
    decision_steps = [s for s in steps if s.get("layer") == "v2_decision"]
    assert decision_steps, "heartbeat must record a v2_decision step"
    step = decision_steps[0]

    # 决策层确实跑了，且本地产出报告
    assert step["status"] == "succeeded"
    assert step["report_id"] == RUN_ID  # run_id -> report_id 可追踪
    # report -> candidate -> action 可追踪
    assert step["candidate_ids"], "candidate_ids must be traceable from the step"
    assert step["action_plan_ids"], "action_plan_ids must be traceable from the step"
    # 四 ID 在产物内自洽：report_id == run_id，candidate/action 出现在 bundle 中
    bundle = json.loads((traceable_run_dir / "report.json").read_text(encoding="utf-8"))
    assert bundle["report_id"] == RUN_ID
    payload = bundle["payload"]
    bundle_candidate_ids = {
        c.get("candidate_id") for c in payload["strategy_candidates"]
    }
    assert set(step["candidate_ids"]) == bundle_candidate_ids
    bundle_action_plan_ids = {
        a.get("action_plan_id") for a in payload["position_actions"]
    }
    assert set(step["action_plan_ids"]) == bundle_action_plan_ids
