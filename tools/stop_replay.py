#!/usr/bin/env python3
"""Stop-module replay scaffold (batch 48 / docs/v2.1/position-stop-decision-module.md §15 阶段 4).

当前交付的是**脚手架**：manifest 校验（运行前登记验收阈值）、no-lookahead
数据切割、状态转移留痕出口。真实日线+分钟回放、参数校准与五基线对比属
时间门验收——样本窗到位后用本工具跑，不需要再改代码。

用法（脚手架自检）：

    python tools/stop_replay.py validate-manifest <manifest.json>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.stop.replay import (  # noqa: E402
    BASELINE_STRATEGIES,
    ReplayManifest,
    validate_manifest,
)


def _load_manifest(path: Path) -> ReplayManifest:
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["symbols"] = tuple(payload["symbols"])
    payload["date_range"] = tuple(payload["date_range"])
    payload["data_sources"] = tuple(payload["data_sources"])
    return ReplayManifest(**payload)


def main(argv: list[str]) -> int:
    if len(argv) == 1 and argv[0] == "--list-baselines":
        for name in BASELINE_STRATEGIES:
            print(name)
        return 0
    if len(argv) == 2 and argv[0] == "validate-manifest":
        manifest = _load_manifest(Path(argv[1]))
        validate_manifest(manifest)
        print(f"manifest ok: {manifest.experiment_id}")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
