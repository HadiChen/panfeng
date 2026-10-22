"""重放批次 5 的真实输入冲突裁决证据。"""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[6]
sys.path.insert(0, str(ROOT))

from panfeng.automation.v2_pipeline import (  # noqa: E402
    build_v2_candidates_from_signal_input,
    frozen_v2_fact_input_from_payload,
    run_frozen_v2_pipeline,
)


OUTPUT_DIR = Path(__file__).resolve().parent
SIGNAL_PATH = (
    ROOT
    / "data/reports/automation/2026-09-15"
    / "2026-09-15-intraday-20260915T043656488840Z"
    / "signal-input-final.json"
)
SCAN_PATH = SIGNAL_PATH.with_name("signal-scan.json")
EXPECTED_SOURCE_HASHES = {
    SIGNAL_PATH: "cf996b6a52dbf4e4ff8bc4f2c805a5a104b0d077ad00c707be4fa8df8d6ec816",
    SCAN_PATH: "bbf85257f0a33bc489141f7bb9f46d488441ac5e44fdf3ce2a62d78af401ee35",
}


def main() -> None:
    source_bytes = {path: path.read_bytes() for path in EXPECTED_SOURCE_HASHES}
    for path, expected in EXPECTED_SOURCE_HASHES.items():
        actual = sha256(source_bytes[path]).hexdigest()
        if actual != expected:
            raise ValueError(f"真实来源工件摘要变化：{path.relative_to(ROOT)}")

    signal_payload = json.loads(source_bytes[SIGNAL_PATH])
    scan_payload = json.loads(source_bytes[SCAN_PATH])
    frozen = frozen_v2_fact_input_from_payload(
        signal_payload,
        project_root=ROOT,
        mode="intraday",
    )
    base = dict(
        next(
            candidate
            for candidate in build_v2_candidates_from_signal_input(signal_payload)
            if candidate["code"] == "600183.SH"
        )
    )
    base["strategy_id"] = "v2_trend_reclaim_vwap"
    base["strategy_version"] = "batch4"
    legacy = next(
        candidate
        for candidate in scan_payload["candidates"]
        if candidate["code"] == "600183.SH"
    )
    diagnostic = {
        "candidate_id": ("600183.SH:2026-09-15:acceleration_climax_diagnostic"),
        "code": "600183.SH",
        "name": "600183.SH",
        "strategy_id": "acceleration_climax_diagnostic",
        "strategy_version": "legacy-observation-adapter-v1",
        "structure_stage": "trend_reclaim",
        "setup_type": "watch_or_reject",
        "setup_status": "watch",
        "classification": "watch_only",
        "action_type": "no_action",
        "sector_retreat": legacy["sector_stage"] == "retreat",
        "high_position": legacy["signal_stage"] == "acceleration_climax",
        "reason_codes": legacy["reason_codes"],
        "evidence_refs": [
            "fact:600183.SH:2026-09-15",
            f"artifact:signal-scan:sha256:{EXPECTED_SOURCE_HASHES[SCAN_PATH]}",
        ],
    }
    candidates = (base, diagnostic)
    replay_input = {
        "schema_version": 1,
        "artifact_type": "batch_5_conflict_replay_input",
        "trade_date": "2026-09-15",
        "generated_at": frozen.time_context.checked_at.isoformat(),
        "source_artifacts": [
            {
                "path": path.relative_to(ROOT).as_posix(),
                "sha256": EXPECTED_SOURCE_HASHES[path],
            }
            for path in EXPECTED_SOURCE_HASHES
        ],
        "candidates": list(candidates),
        "limitations": [
            (
                "第二个候选将已持久化的旧扫描观察单向适配为规范冲突输入，"
                "不代表旧链重新进入生产决策。"
            ),
            ("两个真实观察都不可执行；本证据不声明 setup 正例或真实交易动作。"),
        ],
    }
    _write_json(OUTPUT_DIR / "replay-input.json", replay_input)

    first = run_frozen_v2_pipeline(
        frozen_input=frozen,
        generated_at=frozen.time_context.checked_at,
        output_dir=OUTPUT_DIR,
        candidate_provider=lambda: candidates,
    )
    first_bytes = first.json_path.read_bytes(), first.markdown_path.read_bytes()
    second = run_frozen_v2_pipeline(
        frozen_input=frozen,
        generated_at=frozen.time_context.checked_at,
        output_dir=OUTPUT_DIR,
        candidate_provider=lambda: candidates,
    )
    second_bytes = second.json_path.read_bytes(), second.markdown_path.read_bytes()
    if first_bytes != second_bytes:
        raise ValueError("批次 5 真实重放未达到逐字幂等")

    report = first.bundle.to_dict()
    _write_json(
        OUTPUT_DIR / "replay-result.json",
        {
            "schema_version": 1,
            "artifact_type": "batch_5_conflict_replay_result",
            "pipeline_stage": first.stage,
            "decision_status": first.bundle.status,
            "byte_idempotent": True,
            "report_sha256": first.report_sha256,
            "markdown_sha256": first.markdown_sha256,
            "conflict_resolutions": report["conflict_resolutions"],
            "risk_overlays": [
                {
                    "candidate_id": candidate["candidate_id"],
                    "risk_overlay": candidate["risk_overlay"],
                }
                for candidate in report["strategy_candidates"]
            ],
            "position_actions": report["position_actions"],
        },
    )
    _write_inventory()


def _write_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _write_inventory() -> None:
    files = sorted(
        path
        for path in OUTPUT_DIR.iterdir()
        if path.is_file() and path.name != "SHA256SUMS"
    )
    lines = [f"{sha256(path.read_bytes()).hexdigest()}  {path.name}" for path in files]
    (OUTPUT_DIR / "SHA256SUMS").write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
