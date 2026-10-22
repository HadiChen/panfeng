#!/usr/bin/env python3
"""每期研究观察（P2-5 定时生产接线）：情绪快照 + 板块 SectorView 落库。

读取冻结的 ``signal-input-final.json``（事实来源），拉取情绪三池快照，为
watchlist 里每个板块组装一个 SectorView 落库：

- **只落观察，不产结论**：研究层不生成 thesis（假设/证伪条件是策展内容，
  自动生成等于伪造研究）；SectorView 的 ``thesis_id`` 用 ``unattached``
  哨兵表示"未绑定任何 thesis 的市场观察"。
- 板块相对强弱取**成员行 relative_strength 的均值**（行里持久化的事实聚合），
  不重新取数；source_gate 用行内已计算的 daily 闸门（不重新评估）。
- 任一板块缺少闸门或映射：该板块跳过并记 error，不猜、不补。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.automation.signal_input import load_automation_config
from panfeng.config import load_config, load_watchlist
from panfeng.contracts import DecisionStatus, EvidenceStatus, SourceGate
from panfeng.data.hithink import HithinkClient
from panfeng.data.raw_cache import RawCache
from panfeng.data.sentiment import (
    SentimentSnapshot,
    build_sentiment_snapshot,
    sector_breadth_evidence,
)
from panfeng.research import build_sector_view, industry_template
from panfeng.reports.artifacts import atomic_write_immutable
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease

#: 未绑定研究 thesis 的市场观察哨兵 —— 显式"没有 thesis"，不伪造引用。
UNATTACHED_THESIS_ID = "unattached"


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise ValueError(message)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = _ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="frozen signal-input artifact")
    parser.add_argument("--date", required=True, help="ISO trade date")
    parser.add_argument("--root", default=None, help="project root")
    parser.add_argument("--watchlist", default=None, help="watchlist YAML path")
    parser.add_argument(
        "--automation-config", default=None, help="automation YAML path"
    )
    parser.add_argument("--db", default=None, help="DuckDB path")
    parser.add_argument("--output-json", required=True, help="observation output path")
    parser.add_argument("--generated-at", default=None, help="tz-aware ISO timestamp")
    return parser.parse_args(argv)


def _gate_from_row(
    row: Any, *, code: str, sector: str, trade_date: str
) -> SourceGate | None:
    """行内已计算的 daily 闸门投影为 SourceGate DTO。

    行里的闸门是 ``source_gate_to_dict`` 形态（allowed/status/reason/
    observations），不是 DTO 形态；这里只做**同值投影**：gate_id 是板块级
    （同板块成员共享一个闸门身份），证据引用按 (code, trade_date) 确定性
    派生，状态按 EvidenceStatus 校验，无法映射时 None（该板块跳过，不猜）。
    """

    if not isinstance(row, dict):
        return None
    gates = row.get("gates")
    if not isinstance(gates, dict):
        return None
    daily = gates.get("daily")
    if not isinstance(daily, dict):
        return None
    try:
        status = EvidenceStatus(str(daily.get("status")))
    except ValueError:
        return None
    reason = daily.get("reason")
    return SourceGate(
        gate_id=f"daily_history:{sector}:{trade_date}",
        status=status,
        reason=str(reason)
        if isinstance(reason, str) and reason.strip()
        else "daily_history gate",
        evidence_refs=(f"fact:{code}:{trade_date}",),
    )


def _decision_status_from_gate(gate: SourceGate) -> DecisionStatus:
    """闸门状态派生视图状态：证据不全不能自称 ready。"""

    if gate.status is EvidenceStatus.AVAILABLE:
        return DecisionStatus.READY
    if gate.status in {EvidenceStatus.UNAVAILABLE, EvidenceStatus.UNKNOWN}:
        return DecisionStatus.BLOCKED
    return DecisionStatus.PARTIAL


def _industry_research_for_members(
    members: list[dict[str, Any]],
    industry_by_symbol: dict[str, str],
) -> list[dict[str, Any]]:
    """按板块成员的显式行业标注取研究问题/证伪模板（TODO 620）。

    只选择研究问题，绝不进入 setup 评分或硬动作；未标注的标的不产生行业研究。
    未知标签在加载期已被 ``_validate_industry_mapping`` 拒绝。
    """

    symbols_by_tag: dict[str, list[str]] = {}
    for row in members:
        tag = industry_by_symbol.get(str(row.get("code")))
        if isinstance(tag, str) and tag:
            symbols_by_tag.setdefault(tag, []).append(str(row["code"]))
    research: list[dict[str, Any]] = []
    for tag in sorted(symbols_by_tag):
        template = industry_template(tag)
        research.append(
            {
                "industry_tag": tag,
                "symbols": sorted(symbols_by_tag[tag]),
                "research_questions": list(template["research_questions"]),
                "falsification_templates": list(template["falsification_templates"]),
            }
        )
    return research


def build_observation_views(
    *,
    rows: list[dict[str, Any]],
    sentiment: SentimentSnapshot,
    sector_by_symbol: dict[str, str],
    trade_date: str,
    generated_at: datetime,
    industry_by_symbol: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """按板块组装 SectorView；返回 (view payloads, errors)。"""

    members_by_sector: dict[str, list[dict[str, Any]]] = {}
    errors: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = row.get("code")
        sector = row.get("sector_code")
        if not isinstance(code, str) or not code.strip():
            continue  # 无 code 的行无法构成可引用证据，静默跳过由行级校验兜底
        if not isinstance(sector, str) or not sector.strip():
            continue
        members_by_sector.setdefault(sector, []).append(row)

    views: list[dict[str, Any]] = []
    for sector in sorted(members_by_sector):
        members = sorted(
            members_by_sector[sector], key=lambda item: str(item.get("code"))
        )
        # 映射校验：板块里至少要有一个显式映射到本板块的标的，
        # 否则 breadth 全是"0 家"的假宽度。
        if not any(sector_by_symbol.get(str(row["code"])) == sector for row in members):
            errors.append(f"{sector}: no member symbol mapped to this sector")
            continue
        # 闸门一致性：同板块成员的 daily 闸门投影必须一致，否则板块 gate_id
        # 取决于哪只票排序在前，单一成员的源差异被静默吞掉。
        gates = {
            (
                gate.gate_id,
                gate.status,
            )
            for gate in (
                _gate_from_row(
                    row, code=str(row["code"]), sector=sector, trade_date=trade_date
                )
                for row in members
            )
            if gate is not None
        }
        if len(gates) != 1:
            errors.append(f"{sector}: daily source gate unavailable or inconsistent")
            continue
        first_gate = _gate_from_row(
            members[0],
            code=str(members[0]["code"]),
            sector=sector,
            trade_date=trade_date,
        )
        assert first_gate is not None  # gates 非空已保证
        strengths = [
            float(row["relative_strength"])
            for row in members
            if isinstance(row.get("relative_strength"), (int, float))
            and not isinstance(row.get("relative_strength"), bool)
        ]
        view = build_sector_view(
            view_id=f"sector_view:{sector}:{trade_date}",
            thesis_id=UNATTACHED_THESIS_ID,
            sector_id=sector,
            version=1,
            trade_date=trade_date,
            market_regime=members[0].get("market_regime"),
            sector_stage=members[0].get("sector_stage"),
            relative_strength=(sum(strengths) / len(strengths)) if strengths else None,
            breadth_evidence=sector_breadth_evidence(
                sentiment, sector_by_symbol=sector_by_symbol, sector_id=sector
            ),
            core_symbols=tuple(str(row["code"]) for row in members),
            source_gate=first_gate,
            evidence_refs=tuple(f"fact:{row['code']}:{trade_date}" for row in members),
            status=_decision_status_from_gate(first_gate),
            as_of=generated_at,
            generated_at=generated_at,
        )
        views.append(view.to_dict())
        # TODO 620: attach per-sector industry research (questions/falsification
        # from the config-driven coarse industry tag). record_sector_view reads
        # only its explicit columns, so this extra key is inert to persistence
        # but available to consumers of the observation payload.
        industry_research = _industry_research_for_members(
            members, industry_by_symbol or {}
        )
        if industry_research:
            views[-1]["industry_research"] = industry_research
    return views, errors


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        root = (
            Path(args.root).expanduser().resolve()
            if args.root
            else Path(__file__).resolve().parents[1]
        )
        config = load_config(root)
        watchlist_path = (
            Path(args.watchlist).expanduser().resolve()
            if args.watchlist
            else root / "configs" / "watchlist.yaml"
        )
        automation_path = (
            Path(args.automation_config).expanduser().resolve()
            if args.automation_config
            else root / "configs" / "automation.yaml"
        )
        db_path = (
            Path(args.db).expanduser().resolve() if args.db else config.storage.database
        )
        generated_at = (
            datetime.fromisoformat(args.generated_at.replace("Z", "+00:00"))
            if args.generated_at
            else datetime.now(timezone.utc)
        )
        if generated_at.tzinfo is None:
            raise ValueError("generated_at must be timezone-aware")

        watchlist = load_watchlist(path=watchlist_path, root=root)
        automation = load_automation_config(
            automation_path, watchlist=watchlist, project_root=root
        )
        artifact = json.loads(Path(args.input).expanduser().read_text(encoding="utf-8"))
        rows = artifact.get("rows")
        # 身份校验：传错工件或日期不产生"空观察"式静默成功。
        if (
            not isinstance(artifact, dict)
            or artifact.get("artifact_type") != "signal_input"
            or artifact.get("trade_date") != args.date
            or not isinstance(rows, list)
        ):
            raise ValueError(
                "signal input artifact identity mismatch: expected artifact_type="
                f"signal_input and trade_date={args.date}"
            )
        if any(
            not isinstance(row, dict) or row.get("trade_date") != args.date
            for row in rows
        ):
            raise ValueError("signal input rows carry a foreign trade_date")

        raw_cache = RawCache(config.storage.raw_directory)
        client = HithinkClient(
            config.hithink_executable,
            raw_cache,
            config.hithink_timeout_seconds,
            min_interval_seconds=config.hithink_min_interval_seconds,
            max_retries=config.hithink_max_retries,
            backoff_seconds=config.hithink_backoff_seconds,
        )
        trade_date = args.date
        sentiment = build_sentiment_snapshot(
            client.run,
            trade_date=trade_date,
            date_ms=_trade_date_ms(trade_date),
        )
        views, view_errors = build_observation_views(
            rows=rows,
            sentiment=sentiment,
            sector_by_symbol=dict(automation.sector_by_symbol),
            trade_date=trade_date,
            generated_at=generated_at,
            industry_by_symbol=dict(automation.industry_by_symbol),
        )
        with writer_lease(db_path, owner="build_research_observation"):
            with DuckDBStore(db_path) as store:
                store.record_sentiment_snapshot(
                    sentiment.to_dict(), computed_at=generated_at
                )
                for view in views:
                    store.record_sector_view(view)
        summary = {
            "artifact_type": "research_observation",
            "trade_date": trade_date,
            "sentiment_status": sentiment.status,
            "sentiment": {
                key: sentiment.to_dict()[key]
                for key in (
                    "limit_up_count",
                    "limit_down_count",
                    "limit_break_count",
                    "break_rate_pct",
                    "max_ladder_days",
                    "ladder_ge_2",
                    "ladder_ge_3",
                )
            },
            "sector_views": [view["view_id"] for view in views],
            "errors": [*sentiment.errors, *view_errors],
        }
        summary_bytes = (
            json.dumps(summary, ensure_ascii=False, sort_keys=True, allow_nan=False)
            + "\n"
        ).encode("utf-8")
        # summary 必须落盘成 --output-json 指向的工件：心跳把该路径记进
        # artifact_paths，一个"从未写出的工件"是静默谎言。
        output_path = Path(args.output_json).expanduser().resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_immutable(output_path, summary_bytes)
        print(
            json.dumps(
                summary, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            )
        )
        return 0
    except Exception as exc:
        print(f"error: {_bounded_error(exc)}", file=sys.stderr)
        return 2


def _trade_date_ms(trade_date: str) -> int | None:
    """Asia/Shanghai 零点的毫秒时间戳；解析失败返回 None（上游按默认日期）。"""

    try:
        local = datetime.fromisoformat(f"{trade_date}T00:00:00+08:00")
    except ValueError:
        return None
    return int(local.timestamp() * 1000)


def _bounded_error(exc: Exception) -> str:
    message = str(exc).strip() or exc.__class__.__name__
    message = re.sub(r"(?:[A-Za-z]:)?[/\\][^\s:]+", "<path>", message)
    return message[:240]


if __name__ == "__main__":
    raise SystemExit(main())
