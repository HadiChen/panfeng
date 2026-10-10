"""P0-2 验收（TODO:107 批次 3）：候选分区消费方走规范 DTO。

主链候选 dict 已是规范 `StrategyCandidate` 超集（批次 1/2），本文件钉住
消费侧迁移：

1. `validation/paper_evidence` 的身份/范围回退：规范候选经
   `StrategyCandidate.from_dict` 读取（含 setup mapping → scope 取
   setup_type）；批次 2 之前的旧产物仍走扁平键回退；
2. `web/e2e/server.py` fixture 产出规范形状候选（可被
   `deserialize_decision_bundle_payload` 严格解析），且 `classification`
   装账户动作值、`candidate_classification` 装时效值（TODO.md:95 禁止混装）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from panfeng.reports.decision_bundle import (
    deserialize_decision_bundle_payload,
    extract_signal_evidence,
)
from panfeng.validation.paper_evidence import (
    _decision_strategy_identity,
    _strategy_scope_from_mapping,
)


def _canonical_candidate() -> dict[str, object]:
    return {
        "object_type": "strategy_candidate",
        "candidate_id": "600460.SH:2026-09-04:trend_breakout_pullback",
        "symbol": "600460.SH",
        "code": "600460.SH",
        "strategy_id": "trend_breakout_pullback",
        "strategy_version": "1.0.0",
        "signal_stage": "prelaunch_turn",
        "candidate_classification": "tomorrow_confirm",
        "classification": "watch_only",
        "setup": {"setup_type": "trend_breakout_pullback"},
        "evidence_refs": ["fact:1"],
        "trade_date": "2026-09-04",
        "generated_at": "2026-09-04T07:30:00+00:00",
        "asset_type": "stock",
        "market_regime": "trend",
        "sector_stage": "leading",
        "position": "flat",
    }


def _payload_with_candidate(candidate: dict[str, object]) -> dict[str, object]:
    return {
        "strategy_candidates": [candidate],
        "evidence_refs": ["#/strategy_candidates/0"],
    }


def test_identity_uses_canonical_dto_for_canonical_candidate() -> None:
    payload = _payload_with_candidate(_canonical_candidate())
    identity = _decision_strategy_identity(payload)
    assert identity == {
        "strategy_id": "trend_breakout_pullback",
        "strategy_version": "1.0.0",
    }


def test_identity_falls_back_to_flat_keys_for_legacy_candidate() -> None:
    legacy: dict[str, object] = {
        "candidate_id": "c1",
        "code": "600460.SH",
        "strategy_id": "legacy_strategy",
        "strategy_version": "0.9.0",
    }
    identity = _decision_strategy_identity(_payload_with_candidate(legacy))
    assert identity == {"strategy_id": "legacy_strategy", "strategy_version": "0.9.0"}


def test_scope_reads_setup_type_out_of_canonical_setup_mapping() -> None:
    scope = _strategy_scope_from_mapping(_canonical_candidate())
    assert scope is not None
    assert scope["setup"] == "trend_breakout_pullback"
    assert scope["market_regime"] == "trend"
    assert scope["position"] == "flat"


def test_scope_still_accepts_plain_string_setup() -> None:
    scope = _strategy_scope_from_mapping(
        {
            "market_regime": "trend",
            "sector_stage": "leading",
            "setup": "trend_breakout_pullback",
            "position": "flat",
        }
    )
    assert scope is not None
    assert scope["setup"] == "trend_breakout_pullback"


def test_e2e_fixture_candidates_are_canonical() -> None:
    pytest.importorskip("fastapi")  # web/e2e/server 经 dashboard api 依赖 fastapi
    from web.e2e.server import build_decision_artifacts

    with __import__("tempfile").TemporaryDirectory() as tmp:
        root = Path(tmp)
        build_decision_artifacts(root)
        report_path = root / "data" / "reports" / "v2" / "e2e" / "report.json"
        if not report_path.exists():
            # fixture 布局变化时定位 report.json
            matches = sorted(root.rglob("report.json"))
            assert matches, "e2e fixture produced no report.json"
            report_path = matches[0]
        report = json.loads(report_path.read_text(encoding="utf-8"))
    payload: dict[str, Any] = report.get("payload", report)
    candidates = payload["strategy_candidates"]
    assert candidates, "e2e fixture must carry at least one candidate"
    parsed = deserialize_decision_bundle_payload({"strategy_candidates": candidates})
    dto = parsed["strategy_candidates"][0]
    assert dto.object_type == "strategy_candidate"
    assert dto.symbol == "600460.SH"
    assert dto.setup["setup_type"] == "trend_breakout_pullback"
    # TODO.md:95：账户动作分类与时效分类不得混装
    assert candidates[0]["classification"] == "watch_only"
    assert candidates[0]["candidate_classification"] == "tomorrow_confirm"
    # P0-3：fixture 证据可经聚合入口严格解析
    evidence = extract_signal_evidence({"strategy_candidates": candidates})
    assert len(evidence) == 1
    assert evidence[0].evidence_id == "ev:600460.SH:2026-09-04:structure"
