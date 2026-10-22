"""P0-1 ④ 跟进的回放路径校验（review 发现 offline/review 回放实际走不通）。

``run_v2_decision`` 与 ``frozen_v2_fact_input_from_payload`` 原先强制
``run_id == run_dir.name`` 且 ``payload_mode == runtime_mode``。但 offline/review 本就是
**回放别的会话冻结的输入**，其 run_id 与 mode 必然与当前 offline 运行不同，于是被判定
"identity mismatch" / "mode does not match" —— 整个离线回放会 DEGRADE，拿不到决策。这与
"复用冻结输入"的目的相悖。

本文件钉死修复后的语义：
- offline/review：接受跨会话冻结输入，按**原始** mode 回放（faithful replay）。
- online（preopen/intraday/close）：仍强制 run_id 与 mode 匹配（防错目录/错会话回放）。
"""

from __future__ import annotations

from datetime import date, datetime
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from typing import cast

import pytest

from panfeng.automation.v2_decision import run_v2_decision
from panfeng.automation.v2_pipeline import (
    freeze_v2_fact_input,
    frozen_v2_fact_input_from_payload,
)
from panfeng.data.facts import (
    DailyBarFact,
    FrozenRunInputManifest,
    FrozenV2FactInput,
)
from panfeng.data.time_context import TimeContext, TradingCalendar


TZ = ZoneInfo("Asia/Shanghai")
TRADE_DATE = date(2026, 9, 10)
MARKET_AS_OF = datetime(2026, 9, 10, 15, 5, tzinfo=TZ)
AUDIT_AT = datetime(2026, 9, 10, 18, 30, tzinfo=TZ)


def _time_context() -> TimeContext:
    return TimeContext(
        trade_date=TRADE_DATE,
        session="close",
        as_of=MARKET_AS_OF,
        checked_at=AUDIT_AT,
        calendar=TradingCalendar({TRADE_DATE.isoformat(): ("close",)}),
    )


def _raw_file(root: Path) -> tuple[Path, str]:
    path = root / "data" / "raw" / "hithink" / "market.history" / "sample.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "source": "hithink",
                "command": "market.history",
                "request_key": "history:000603.SZ:2026-09-10:2026-09-10",
                "requested_at": "2026-09-10T10:00:00+00:00",
                "ok": True,
                "payload": {"ok": True},
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    return path, digest


def _fact(root: Path) -> DailyBarFact:
    raw_path, raw_hash = _raw_file(root)
    return DailyBarFact(
        fact_key="000603.SZ:hithink:daily_history:2026-09-10:forward",
        thscode="000603.SZ",
        asset_type="stock",
        data_kind="daily_history",
        source="hithink",
        requested_at=datetime(2026, 9, 10, 18, 0, tzinfo=TZ),
        checked_at=datetime(2026, 9, 10, 18, 1, tzinfo=TZ),
        as_of=datetime(2026, 9, 10, 18, 1, tzinfo=TZ),
        data_date="2026-09-10",
        timezone="Asia/Shanghai",
        requested_adjust="forward",
        effective_adjust="forward",
        raw_path=str(raw_path),
        raw_content_hash=raw_hash,
        close=12.5,
        volume=1000,
    )


def _universe_manifest() -> FrozenRunInputManifest:
    return FrozenRunInputManifest.freeze(
        run_id="universe:2026-09-10",
        payload={
            "schema_version": 1,
            "artifact_type": "point_in_time_universe",
            "as_of": "2026-09-10",
            "watchlist": {
                "version": "sha256:" + "a" * 64,
                "path": "configs/watchlist.yaml",
            },
            "members": [
                {
                    "thscode": "000603.SZ",
                    "asset_type": "stock",
                    "valid_from": "2026-09-10",
                    "valid_to": None,
                    "listed": True,
                    "groups": ["metals"],
                }
            ],
            "excluded": [],
        },
    )


def _freeze(
    root: Path, *, run_id: str = "2026-09-10-close-orig", mode: str = "close"
) -> FrozenV2FactInput:
    return freeze_v2_fact_input(
        run_id=run_id,
        trade_date="2026-09-10",
        time_context=_time_context(),
        universe_manifest=_universe_manifest(),
        facts=(_fact(root),),
        project_root=root,
        mode=mode,
    )


class _FakeBundle:
    status = "ready"

    def to_dict(self) -> dict[str, object]:
        return {"status": "ready", "payload": {}}


class _FakePipelineResult:
    def __init__(self, root: Path) -> None:
        self.bundle = _FakeBundle()
        self.json_path = root / "report.json"
        self.evidence_refs: tuple[str, ...] = ()


def test_frozen_input_replays_under_original_mode_for_offline(tmp_path: Path) -> None:
    frozen = _freeze(tmp_path, run_id="2026-09-10-close-orig", mode="close")
    rebuilt = frozen_v2_fact_input_from_payload(
        frozen.to_payload(), project_root=tmp_path, mode="offline"
    )
    assert rebuilt.mode == "close"
    assert rebuilt.run_id == "2026-09-10-close-orig"


def test_frozen_input_replays_under_original_mode_for_review(tmp_path: Path) -> None:
    frozen = _freeze(tmp_path, run_id="2026-09-10-close-orig", mode="close")
    rebuilt = frozen_v2_fact_input_from_payload(
        frozen.to_payload(), project_root=tmp_path, mode="review"
    )
    assert rebuilt.mode == "close"


def test_frozen_input_still_rejects_mode_mismatch_for_online(tmp_path: Path) -> None:
    frozen = _freeze(tmp_path, run_id="2026-09-10-close-orig", mode="close")
    with pytest.raises(ValueError, match="mode does not match"):
        frozen_v2_fact_input_from_payload(
            frozen.to_payload(), project_root=tmp_path, mode="intraday"
        )


def test_run_v2_decision_offline_replays_cross_session_frozen_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    frozen = _freeze(tmp_path, run_id="2026-09-10-close-orig", mode="close")
    signal_input = {"trade_date": "2026-09-10", "fact_input": frozen.to_payload()}
    final_input_path = tmp_path / "signal-input-final.json"
    final_input_path.write_text(json.dumps(signal_input), encoding="utf-8")

    captured: dict[str, object] = {}

    def fake_pipeline(**kwargs: object) -> _FakePipelineResult:
        captured.update(kwargs)
        return _FakePipelineResult(tmp_path)

    monkeypatch.setattr(
        "panfeng.automation.v2_decision.run_frozen_v2_pipeline", fake_pipeline
    )

    result = run_v2_decision(
        final_input_path=final_input_path,
        root=tmp_path,
        trade_date="2026-09-10",
        session="offline",
        run_dir=tmp_path / "2026-09-10-offline-replay",  # differs from frozen run_id
        generated_at=datetime(2026, 9, 10, 18, 30, tzinfo=TZ),
    )
    assert result.available is True
    assert result.decision_status == "ready"
    # Replayed under the original (close) mode, original run_id preserved.
    frozen_input = cast(FrozenV2FactInput, captured["frozen_input"])
    assert frozen_input.mode == "close"
    assert frozen_input.run_id == "2026-09-10-close-orig"


def test_run_v2_decision_online_still_requires_matching_run_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    frozen = _freeze(tmp_path, run_id="2026-09-10-close-orig", mode="close")
    signal_input = {"trade_date": "2026-09-10", "fact_input": frozen.to_payload()}
    final_input_path = tmp_path / "signal-input-final.json"
    final_input_path.write_text(json.dumps(signal_input), encoding="utf-8")

    monkeypatch.setattr(
        "panfeng.automation.v2_decision.run_frozen_v2_pipeline",
        lambda **k: _FakePipelineResult(tmp_path),
    )

    result = run_v2_decision(
        final_input_path=final_input_path,
        root=tmp_path,
        trade_date="2026-09-10",
        session="close",
        run_dir=tmp_path / "2026-09-10-different",  # mismatched run_id
        generated_at=datetime(2026, 9, 10, 18, 30, tzinfo=TZ),
    )
    # Online runs must still enforce run_id == run_dir.name; a mismatch degrades.
    assert result.available is False
    assert result.decision_status == "blocked"
