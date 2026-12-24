"""P2-5 timed research observation: sector-view assembly, persistence, and the
heartbeat wiring that produces them each run.

The sentiment pools are injected (no network); the rows come from the frozen
signal-input artifact shape; the persistence layer is the real DuckDB store.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from panfeng.automation.heartbeat import (
    RESEARCH_OBSERVATION_SESSIONS,
    SESSIONS,
    build_command_plan,
)
from panfeng.contracts import DecisionStatus, EvidenceStatus
from panfeng.data.sentiment import SentimentSnapshot, build_sentiment_snapshot
from panfeng.research import industry_template
from panfeng.storage.duckdb_store import DuckDBStore
from tools.build_research_observation import (
    UNATTACHED_THESIS_ID,
    _industry_research_for_members,
    _trade_date_ms,
    build_observation_views,
)

_TRADE_DATE = "2026-10-14"
_GENERATED_AT = datetime(2026, 10, 14, 7, 30, tzinfo=timezone.utc)


class _Response:
    def __init__(self, payload: dict):
        self.payload = payload


def _pool_payload(items: list[dict], total: int | None = None) -> dict:
    data: dict = {"item": items}
    if total is not None:
        data["pagination"] = {"total": total}
    return {"ok": True, "data": data}


class _FakeClient:
    def __init__(self, responses: dict[str, object]):
        self.responses = responses

    def run(self, argv: list[str], request_key: str) -> object:
        response = self.responses[argv[1]]
        if isinstance(response, Exception):
            raise response
        return response


def _snapshot() -> SentimentSnapshot:
    client = _FakeClient(
        {
            "limit-up-pool": _Response(
                _pool_payload(
                    [
                        {
                            "thscode": "000001.SZ",
                            "continue_day_cnt": 3,
                            "seal_money": 5_000_000,
                        },
                        {
                            "thscode": "600000.SH",
                            "continue_day_cnt": 1,
                            "seal_money": 1_000_000,
                        },
                    ],
                    total=2,
                )
            ),
            "limit-down-pool": _Response(_pool_payload([], total=0)),
            "limit-break-pool": _Response(_pool_payload([], total=0)),
        }
    )
    return build_sentiment_snapshot(client.run, trade_date=_TRADE_DATE)


def _row(
    code: str,
    sector: str,
    *,
    relative_strength: float | None,
    with_gate: bool = True,
    gate_status: str = "available",
) -> dict:
    row: dict = {
        "code": code,
        "sector_code": sector,
        "market_regime": "trend",
        "sector_stage": "pre_launch",
        "relative_strength": relative_strength,
    }
    if with_gate:
        # 行内闸门是 source_gate_to_dict 形态（allowed/status/reason/observations），
        # 不是 SourceGate DTO 形态。
        row["gates"] = {
            "daily": {
                "allowed": gate_status == "available",
                "status": gate_status,
                "reason": "daily source is available",
                "observations": [
                    {
                        "source": "hithink",
                        "provider": "hithink-finance",
                        "status": gate_status,
                        "data_date": _TRADE_DATE,
                    }
                ],
            }
        }
    return row


def test_sector_views_are_built_from_frozen_rows_and_sentiment():
    rows = [
        _row("000001.SZ", "sector:tech", relative_strength=1.5),
        _row("000002.SZ", "sector:tech", relative_strength=2.5),
        _row("600000.SH", "sector:finance", relative_strength=None),
    ]
    views, errors = build_observation_views(
        rows=rows,
        sentiment=_snapshot(),
        sector_by_symbol={
            "000001.SZ": "sector:tech",
            "000002.SZ": "sector:tech",
            "600000.SH": "sector:finance",
        },
        trade_date=_TRADE_DATE,
        generated_at=_GENERATED_AT,
    )

    assert errors == []
    assert [view["sector_id"] for view in views] == [
        "sector:finance",
        "sector:tech",
    ]
    tech = views[1]
    assert tech["thesis_id"] == UNATTACHED_THESIS_ID
    assert tech["status"] == DecisionStatus.READY.value
    assert tech["market_regime"] == "trend"
    assert tech["sector_stage"] == "pre_launch"
    # 成员 relative_strength 的均值（行内持久化的事实聚合）
    assert tech["relative_strength"] == pytest.approx(2.0)
    assert tech["core_symbols"] == ["000001.SZ", "000002.SZ"]
    # 闸门是行内值的同值投影：板块级 id 与确定性证据引用
    assert tech["source_gate"]["status"] == EvidenceStatus.AVAILABLE.value
    assert tech["source_gate"]["gate_id"] == "daily_history:sector:tech:2026-10-14"
    assert tech["source_gate"]["evidence_refs"] == ["fact:000001.SZ:2026-10-14"]
    # 板块宽度证据来自情绪快照：池里 tech 成员只有 000001.SZ（3 连板）；
    # finance 成员 600000.SH 在池里（首板）。
    assert "limit_up:sector:tech:1" in tech["breadth_evidence"]
    assert "max_ladder:sector:tech:3" in tech["breadth_evidence"]
    assert "limit_up:sector:finance:1" in views[0]["breadth_evidence"]
    assert "max_ladder:sector:finance:1" in views[0]["breadth_evidence"]


def test_industry_research_selects_questions_from_config_tags():
    # TODO 620: the explicit coarse industry tag drives industry_template; an
    # unmapped symbol simply contributes no industry research.
    members = [
        {"code": "002185.SZ"},
        {"code": "600183.SH"},
        {"code": "000001.SZ"},
    ]
    research = _industry_research_for_members(
        members,
        {"002185.SZ": "technology", "600183.SH": "technology"},
    )

    assert [entry["industry_tag"] for entry in research] == ["technology"]
    entry = research[0]
    assert entry["symbols"] == ["002185.SZ", "600183.SH"]
    template = industry_template("technology")
    assert entry["research_questions"] == list(template["research_questions"])
    assert entry["falsification_templates"] == list(template["falsification_templates"])


def test_industry_research_is_empty_without_any_mapping():
    assert _industry_research_for_members([{"code": "000001.SZ"}], {}) == []


def test_sector_views_carry_industry_research_from_config():
    rows = [
        _row("000001.SZ", "sector:tech", relative_strength=1.5),
        _row("000002.SZ", "sector:tech", relative_strength=2.5),
    ]
    views, errors = build_observation_views(
        rows=rows,
        sentiment=_snapshot(),
        sector_by_symbol={"000001.SZ": "sector:tech", "000002.SZ": "sector:tech"},
        trade_date=_TRADE_DATE,
        generated_at=_GENERATED_AT,
        industry_by_symbol={"000001.SZ": "technology"},
    )

    assert errors == []
    tech = views[0]
    research = tech["industry_research"]
    assert [entry["industry_tag"] for entry in research] == ["technology"]
    # Only the mapped member contributes; the tag selects research questions.
    assert research[0]["symbols"] == ["000001.SZ"]
    assert set(research[0]) == {
        "industry_tag",
        "symbols",
        "research_questions",
        "falsification_templates",
    }


def test_sector_without_gate_is_skipped_not_guessed():
    rows = [_row("000001.SZ", "sector:tech", relative_strength=1.0, with_gate=False)]
    views, errors = build_observation_views(
        rows=rows,
        sentiment=_snapshot(),
        sector_by_symbol={"000001.SZ": "sector:tech"},
        trade_date=_TRADE_DATE,
        generated_at=_GENERATED_AT,
    )
    assert views == []
    assert errors == ["sector:tech: daily source gate unavailable or inconsistent"]


def test_sector_with_invalid_gate_status_is_skipped_not_guessed():
    # 闸门状态不在 EvidenceStatus 闭集内：无法映射 -> 跳过，不猜成 available。
    rows = [
        _row(
            "000001.SZ",
            "sector:tech",
            relative_strength=1.0,
            gate_status="partially_weird",
        )
    ]
    views, errors = build_observation_views(
        rows=rows,
        sentiment=_snapshot(),
        sector_by_symbol={"000001.SZ": "sector:tech"},
        trade_date=_TRADE_DATE,
        generated_at=_GENERATED_AT,
    )
    assert views == []
    assert errors == ["sector:tech: daily source gate unavailable or inconsistent"]


def test_sector_with_inconsistent_member_gates_is_skipped():
    # 同板块成员闸门状态不一致：板块 gate_id 不能取决于谁排序在前。
    rows = [
        _row(
            "000001.SZ", "sector:tech", relative_strength=1.0, gate_status="available"
        ),
        _row(
            "000002.SZ",
            "sector:tech",
            relative_strength=2.0,
            gate_status="single_source",
        ),
    ]
    views, errors = build_observation_views(
        rows=rows,
        sentiment=_snapshot(),
        sector_by_symbol={"000001.SZ": "sector:tech", "000002.SZ": "sector:tech"},
        trade_date=_TRADE_DATE,
        generated_at=_GENERATED_AT,
    )
    assert views == []
    assert errors == ["sector:tech: daily source gate unavailable or inconsistent"]


def test_sector_without_mapped_members_is_skipped():
    # 没有任何成员显式映射到本板块：breadth 会是全 0 的假宽度，跳过。
    rows = [_row("000001.SZ", "sector:tech", relative_strength=1.0)]
    views, errors = build_observation_views(
        rows=rows,
        sentiment=_snapshot(),
        sector_by_symbol={"000009.SZ": "sector:other"},
        trade_date=_TRADE_DATE,
        generated_at=_GENERATED_AT,
    )
    assert views == []
    assert errors == ["sector:tech: no member symbol mapped to this sector"]


def test_view_status_derives_from_gate_status():
    rows = [
        _row(
            "000001.SZ",
            "sector:tech",
            relative_strength=1.0,
            gate_status="single_source",
        )
    ]
    views, errors = build_observation_views(
        rows=rows,
        sentiment=_snapshot(),
        sector_by_symbol={"000001.SZ": "sector:tech"},
        trade_date=_TRADE_DATE,
        generated_at=_GENERATED_AT,
    )
    assert errors == []
    # 证据不齐全不得自称 ready：single_source -> PARTIAL。
    assert views[0]["status"] == DecisionStatus.PARTIAL.value


def test_snapshot_and_views_persist_and_round_trip(tmp_path):
    sentiment = _snapshot()
    views, _ = build_observation_views(
        rows=[_row("000001.SZ", "sector:tech", relative_strength=1.0)],
        sentiment=sentiment,
        sector_by_symbol={"000001.SZ": "sector:tech"},
        trade_date=_TRADE_DATE,
        generated_at=_GENERATED_AT,
    )
    with DuckDBStore(tmp_path / "panfeng.duckdb") as store:
        store.record_sentiment_snapshot(sentiment.to_dict(), computed_at=_GENERATED_AT)
        for view in views:
            store.record_sector_view(view)

        loaded = store.read_latest_sentiment_snapshot(trade_date=_TRADE_DATE)
        assert loaded is not None
        assert loaded["status"] == "ok"
        assert loaded["limit_up_count"] == 2
        assert loaded["max_ladder_days"] == 3
        assert loaded["pools"]["limit_up"]["items"][0]["thscode"] == "000001.SZ"
        # 同一 computed_at 重复写入 = 重写冲突，显式拒绝
        with pytest.raises(ValueError, match="rewrite conflict"):
            store.record_sentiment_snapshot(
                sentiment.to_dict(), computed_at=_GENERATED_AT
            )

        sector_view = store.read_sector_view(view_id=views[0]["view_id"])
        assert sector_view is not None
        assert sector_view["sector_id"] == "sector:tech"
        assert sector_view["relative_strength"] == pytest.approx(1.0)
        assert "limit_up:sector:tech:1" in sector_view["breadth_evidence"]


def test_snapshot_latest_by_computed_at_and_field_round_trip(tmp_path):
    sentiment = _snapshot()
    with DuckDBStore(tmp_path / "panfeng.duckdb") as store:
        first_at = datetime(2026, 10, 14, 7, 0, tzinfo=timezone.utc)
        second_at = datetime(2026, 10, 14, 15, 0, tzinfo=timezone.utc)
        store.record_sentiment_snapshot(sentiment.to_dict(), computed_at=first_at)
        store.record_sentiment_snapshot(sentiment.to_dict(), computed_at=second_at)

        latest = store.read_latest_sentiment_snapshot(trade_date=_TRADE_DATE)
        assert latest is not None
        # 按 computed_at 取最新：close 观察覆盖 preopen 观察
        assert latest["computed_at"] == second_at.isoformat()
        # 写入 -> 读回形状一致（str trade_date、UTC 偏移的 computed_at）
        assert latest["trade_date"] == _TRADE_DATE
        assert latest["break_rate_pct"] == pytest.approx(0.0)
        assert latest["algorithm"] == "hithink_special_pool_breadth"
        assert latest["algorithm_version"] == "1.0.0"
        assert latest["seal_money_total"] == pytest.approx(6_000_000.0)
        assert latest["errors"] == []
        assert latest["pools"]["limit_up"]["items"][1]["thscode"] == "600000.SH"


def test_trade_date_ms_is_shanghai_midnight():
    # 2026-10-14 00:00 Asia/Shanghai = 2026-10-13 16:00 UTC
    expected = int(
        datetime(2026, 10, 13, 16, 0, tzinfo=timezone.utc).timestamp() * 1000
    )
    assert _trade_date_ms("2026-10-14") == expected
    assert _trade_date_ms("not-a-date") is None


def test_heartbeat_plan_includes_research_observation_for_live_sessions(tmp_path):
    plan = build_command_plan(
        trade_date=_TRADE_DATE,
        session="close",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        run_dir=tmp_path / "run",
        generated_at=_GENERATED_AT,
    )
    commands = [" ".join(item) for item in plan]
    research = [item for item in commands if "build_research_observation.py" in item]
    assert len(research) == 1
    # 研究观察排在 final signal input 之后（读冻结工件）
    signal_input_positions = [
        index for index, item in enumerate(commands) if "build_signal_input.py" in item
    ]
    assert commands.index(research[0]) > max(signal_input_positions)
    assert "signal-input-final.json" in research[0]


def test_heartbeat_plan_skips_research_observation_for_replays(tmp_path):
    for session in ("offline", "review"):
        plan = build_command_plan(
            trade_date=_TRADE_DATE,
            session=session,
            refresh="none",
            root=tmp_path,
            db=tmp_path / "db.duckdb",
            watchlist=tmp_path / "watchlist.yaml",
            automation_config=tmp_path / "automation.yaml",
            run_dir=tmp_path / "run",
            generated_at=_GENERATED_AT,
        )
        commands = [" ".join(item) for item in plan]
        assert not any("build_research_observation.py" in item for item in commands)


def test_heartbeat_plan_skips_research_observation_for_intraday_sessions(tmp_path):
    """盘中轮（preopen/intraday）不写研究工件。

    ``duckdb_store.record_sector_view`` 是纯 INSERT，唯一键 ``view_id`` 由
    ``sector_view:<板块>:<交易日>`` 组成、不含 session，即每个交易日只写一次。
    盘中轮启用后它们会先占位，权威 close 轮便永远写不进去
    （2026-10-15 实测 research_observation_failed）。研究观察改由 close 独占，
    盘中半成品不产生冻结研究工件。
    """
    for session in ("preopen", "intraday"):
        plan = build_command_plan(
            trade_date=_TRADE_DATE,
            session=session,
            refresh="none",
            root=tmp_path,
            db=tmp_path / "db.duckdb",
            watchlist=tmp_path / "watchlist.yaml",
            automation_config=tmp_path / "automation.yaml",
            run_dir=tmp_path / "run",
            generated_at=_GENERATED_AT,
        )
        commands = [" ".join(item) for item in plan]
        assert not any("build_research_observation.py" in item for item in commands)
        # 决策链本身一条不少：盘中轮仍要跑 signal_input
        assert any("build_signal_input.py" in item for item in commands)


def test_research_observation_sessions_is_close_only():
    """研究观察的写入 session 集合钉死为 close，防止扩容时静默改宽。

    更远期方向是把 sector_views 版本化（version 列已预留），需要多日/多时点
    数据累计后才能定口径；在版本化落地前，这里保持 fail-closed 的单一写入者。
    """
    assert RESEARCH_OBSERVATION_SESSIONS == frozenset({"close"})
    assert RESEARCH_OBSERVATION_SESSIONS <= SESSIONS


def test_main_rejects_artifact_identity_mismatch(tmp_path: Path):
    from tools.build_research_observation import main

    root = Path(__file__).resolve().parents[1]
    wrong_date = tmp_path / "artifact.json"
    wrong_date.write_text(
        json.dumps(
            {
                "artifact_type": "signal_input",
                "trade_date": "2026-10-12",
                "rows": [
                    {
                        "code": "000001.SZ",
                        "trade_date": "2026-10-12",
                        "sector_code": "sector:tech",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    exit_code = main(
        [
            "--input",
            str(wrong_date),
            "--date",
            _TRADE_DATE,
            "--root",
            str(root),
            "--output-json",
            str(tmp_path / "out.json"),
        ]
    )
    # 日期不匹配：exit 2，且不写任何工件
    assert exit_code == 2
    assert not (tmp_path / "out.json").exists()


def test_research_observation_failure_does_not_fail_the_heartbeat(tmp_path):
    """辅助观察层失败只记账降级：status/decision_status/actions 不被污染。"""
    from test_heartbeat_automation import _HeartbeatRunner
    from test_v2_production_chain import (
        _GENERATED_AT,
        _RUN_ID,
        _TRADE_DATE,
        _with_action_binding,
        _with_action_row,
    )
    from panfeng.automation.heartbeat import run_heartbeat

    class _FailingResearchRunner(_HeartbeatRunner):
        def run(self, argv, *, cwd):
            if any("build_research_observation.py" in item for item in argv):
                from test_heartbeat_automation import CommandResult

                return CommandResult(3, b"", b"research boom")
            return super().run(argv, cwd=cwd)

    run_dir = tmp_path / "automation" / _TRADE_DATE / _RUN_ID
    runner = _FailingResearchRunner(run_dir, signal_input_rows=[_with_action_row()])
    result = run_heartbeat(
        trade_date=_TRADE_DATE,
        session="close",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        run_dir=run_dir,
        generated_at=_GENERATED_AT,
        max_probe_candidates=0,
        runner=runner,
        portfolio_binding=_with_action_binding(tmp_path),
    )
    # 决策链不受观察层污染：仍 completed 语义下的 v2 ready 与动作
    assert result["status"] == "completed"
    assert result["decision_status"] == "ready"
    assert result["final_actions"]
    assert "research_observation_failed" in result["errors"]
    assert result["failed_layer"] is None
