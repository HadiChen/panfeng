"""批次 47：候选池 Step 7 —— pre_scan 附加观察池接线（红灯先行）。

不变量（权威设计 `docs/v2.1/candidate-pool-construction.md` §七 Step 7、§九-1）：

1. 开关默认关闭；关闭时 signal_input 不携带任何候选池字段，主链决策语义零变化。
2. 开启时从 `data/screening/` 读取**最近交易日**的冻结池工件，
   以附加观察字段 `candidate_pool_observation` 出现在 signal_input payload。
3. 工件缺失 / blocked / 过期（as_of 不是该交易日前的最近交易日）→
   显式降级状态字段，主链不阻断、不伪造。
4. 附加观察只读：不生成 action、不进 watchlist、不碰风险预算；
   携带 action 类字段的工件即使其他校验通过也必须被拒绝
   （load_pool_artifact + validate_pool_is_observation_only 已钉，本层不得绕过）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from panfeng.screening.pool import (
    CandidatePoolBlockedError,
    load_pool_artifact,
    pool_artifact_name,
    validate_pool_is_observation_only,
)
from panfeng.automation.signal_input import load_automation_config


def _write_pool(
    root: Path, as_of: str, *, status: str = "complete", tamper: bool = False
) -> Path:
    out = root / "data" / "screening"
    out.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "run_id": "test-run",
        "as_of_date": as_of,
        "generated_at": "2026-10-20T09:00:00+00:00",
        "universe_manifest_digest": "sha256:abc",
        "members": [
            {
                "thscode": "300001.SZ",
                "sectors": ["881101.TI"],
                "screen_reason_codes": ["momentum_strong"],
                "structure_stage": "trend_extension",
                "relative_strength": None,
                "evidence_refs": ["screen:momentum_strong"],
            }
        ],
        "rejected_counts": {},
        "source_status": [],
        "status": status,
        "research_only": True,
        "offline": True,
    }
    if tamper:
        members = payload["members"]
        assert isinstance(members, list)
        first = members[0]
        assert isinstance(first, dict)
        first["buy"] = {"price": 10.0}
    import datetime as _dt

    path = out / pool_artifact_name(_dt.date.fromisoformat(as_of))
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


class TestPrescanSwitchConfig:
    def test_candidate_pool_key_accepted_and_defaults_off(self, tmp_path: Path) -> None:
        """开关段必须是合法配置键；缺省 = 关闭。"""
        config = tmp_path / "automation.yaml"
        config.write_text(
            """
history_lookback_calendar_days: 400
max_probe_candidates: 8
output_directory: data/reports
sector_by_symbol:
  "300001.SZ": "884001.TI"
candidate_pool:
  enabled: true
""",
            encoding="utf-8",
        )
        loaded = load_automation_config(
            config,
            watchlist={"stocks": ["300001.SZ"], "sector_indices": ["884001.TI"]},
            project_root=tmp_path,
        )
        assert loaded.candidate_pool.enabled is True

    def test_candidate_pool_absent_means_off(self, tmp_path: Path) -> None:
        config = tmp_path / "automation.yaml"
        config.write_text(
            """
history_lookback_calendar_days: 400
max_probe_candidates: 8
output_directory: data/reports
sector_by_symbol:
  "300001.SZ": "884001.TI"
""",
            encoding="utf-8",
        )
        loaded = load_automation_config(
            config,
            watchlist={"stocks": ["300001.SZ"], "sector_indices": ["884001.TI"]},
            project_root=tmp_path,
        )
        assert loaded.candidate_pool.enabled is False


class TestPoolArtifactLoading:
    def test_tampered_action_field_rejected(self, tmp_path: Path) -> None:
        path = _write_pool(tmp_path, "2026-10-20", tamper=True)
        with pytest.raises(CandidatePoolBlockedError):
            validate_pool_is_observation_only(load_pool_artifact(path))

    def test_clean_artifact_loads(self, tmp_path: Path) -> None:
        path = _write_pool(tmp_path, "2026-10-20")
        payload = load_pool_artifact(path)
        validate_pool_is_observation_only(payload)
        assert payload["status"] == "complete"


def _config(*, enabled: bool):
    from panfeng.automation.signal_input import (
        AutomationConfig,
        CandidatePoolConfig,
    )
    from pathlib import Path as _P

    return AutomationConfig(
        history_lookback_calendar_days=400,
        max_probe_candidates=8,
        sector_by_symbol={},
        output_directory=_P("data/reports"),
        candidate_pool=CandidatePoolConfig(enabled=enabled),
    )


class TestCandidatePoolObservation:
    def test_switch_off_returns_none(self, tmp_path: Path) -> None:
        from datetime import date

        from panfeng.automation.signal_input import _candidate_pool_observation

        assert (
            _candidate_pool_observation(
                config=_config(enabled=False),
                root=tmp_path,
                requested_date=date(2026, 10, 21),
            )
            is None
        )

    def test_missing_artifact_degrades_without_blocking(self, tmp_path: Path) -> None:
        from datetime import date

        from panfeng.automation.signal_input import _candidate_pool_observation

        obs = _candidate_pool_observation(
            config=_config(enabled=True),
            root=tmp_path,
            requested_date=date(2026, 10, 21),
        )
        assert obs is not None
        assert obs["status"] == "unavailable"
        assert obs["reason"] == "pool_artifact_missing"
        assert obs["expected_as_of"] == "2026-10-20"  # 前一交易日

    def test_attached_pool_carries_members(self, tmp_path: Path) -> None:
        from datetime import date

        from panfeng.automation.signal_input import _candidate_pool_observation

        _write_pool(tmp_path, "2026-10-20")
        obs = _candidate_pool_observation(
            config=_config(enabled=True),
            root=tmp_path,
            requested_date=date(2026, 10, 21),
        )
        assert obs is not None
        assert obs["status"] == "attached"
        assert obs["as_of"] == "2026-10-20"
        assert obs["member_count"] == 1
        assert obs["members"][0]["thscode"] == "300001.SZ"
        # 对抗：观察字段不得携带动作语义键
        for forbidden in ("buy", "sell", "final_actions", "position", "stop_loss"):
            assert forbidden not in obs["members"][0]

    def test_stale_artifact_is_not_consumed(self, tmp_path: Path) -> None:
        """早于最近交易日的工件 = 过期，不得当作附加池（防拿旧池冒充）。"""
        from datetime import date

        from panfeng.automation.signal_input import _candidate_pool_observation

        _write_pool(tmp_path, "2026-10-16")  # 2026-10-21 的最近交易日是 10-20
        obs = _candidate_pool_observation(
            config=_config(enabled=True),
            root=tmp_path,
            requested_date=date(2026, 10, 21),
        )
        assert obs is not None
        assert obs["status"] == "unavailable"
        assert obs["reason"] == "pool_artifact_missing"

    def test_tampered_artifact_degrades_not_crashes(self, tmp_path: Path) -> None:
        from datetime import date

        from panfeng.automation.signal_input import _candidate_pool_observation

        _write_pool(tmp_path, "2026-10-20", tamper=True)
        obs = _candidate_pool_observation(
            config=_config(enabled=True),
            root=tmp_path,
            requested_date=date(2026, 10, 21),
        )
        assert obs is not None
        assert obs["status"] == "unavailable"
        assert str(obs["reason"]).startswith("pool_artifact_rejected")

    def test_blocked_pool_propagates_as_blocked(self, tmp_path: Path) -> None:
        from datetime import date

        from panfeng.automation.signal_input import _candidate_pool_observation

        _write_pool(tmp_path, "2026-10-20", status="blocked")
        obs = _candidate_pool_observation(
            config=_config(enabled=True),
            root=tmp_path,
            requested_date=date(2026, 10, 21),
        )
        assert obs is not None
        assert obs["status"] == "blocked"
