#!/usr/bin/env python3
"""On-demand single-symbol analysis through the project's own chain.

Research-only bypass channel for symbols outside the trading watchlist
(``configs/watchlist.yaml``). The tool reuses the production components —
indicators, ``scan_symbol`` rules, benchmark regime classifier, and the
dual-source intraday probe — and hard-refuses to touch anything that could
alter a run: it opens DuckDB read-only, never writes ``universe_snapshots``,
and never emits actions.

Layer semantics differ from the production heartbeat on purpose:

* market layer — identical to production (Shanghai composite benchmark);
* sector layer — ``not_applicable`` for unmapped symbols. Absence of sector
  identity is *not* ``retreat``: the report says so explicitly and lets the
  symbol layer and intraday layer speak for themselves;
* symbol layer — ``scan_symbol`` verdict on the symbol's own daily features;
* intraday layer — dual-source probe (``a_share_intraday_probe`` machinery).

Artifacts land in ``data/reports/ondemand/<date>/<code>/``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
from pathlib import Path
import sys
from collections.abc import Mapping
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import duckdb
import pandas as pd

from panfeng.data.source_status import (
    SourceGateVerdict,
    SourceObservation,
    SourceStatus,
)
from panfeng.indicators.ma import distance_from_moving_averages, moving_averages
from panfeng.indicators.rsi import rsi
from panfeng.indicators.volume import volume_features
from panfeng.regime import classify_market_regime
from panfeng.strategies.rules import scan_symbol

from tools.a_share_intraday_probe import (
    _raw_provenance_entry,
    _summarize_aligned_sources,
    build_probe_artifact,
    cross_validate,
    fetch_akshare,
    fetch_tencent,
    normalize_code,
)

TZ = dt.timezone(dt.timedelta(hours=8), name="Asia/Shanghai")
UTC = dt.timezone.utc
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = PROJECT_ROOT / "data" / "panfeng.duckdb"
REPORT_ROOT = PROJECT_ROOT / "data" / "reports" / "ondemand"

BENCHMARK = "000001.SH"
CLOSE_READY_HOUR = 15
CLOSE_READY_MINUTE = 5
MA_WINDOWS = (5, 20, 60)
DISTANCE_WINDOWS = (5, 20)
SECTOR_STAGE_OPTIONS = (
    "pre_launch",
    "right_side_confirmed",
    "acceleration_climax",
    "retreat",
)
MARKET_REGIME_OPTIONS = ("trend", "range", "weak")
REQUIRED_INTRADAY_SOURCES = frozenset({"tencent", "akshare"})

#: Gate permission is driven by the fields downstream actually consumes, not
#: by the strict cross_validate conjunction. `last` anchors last_above_vwap;
#: the other four mirror the decision chain's
#: panfeng.automation.signal_input._INTRADAY_CONSUMED_FIELDS exactly — extreme
#: values (high/low) are vendor-granularity noise and only reported, never a
#: veto. test_gate_consumed_fields_cover_decision_chain_fields pins the
#: alignment so this tuple cannot drift from production.
GATE_CONSUMED_FIELDS = (
    "last",
    "vwap",
    "last_above_vwap",
    "new_low_15m",
    "new_low_30m",
)


# ---------------------------------------------------------------------------
# data layer
# ---------------------------------------------------------------------------


def load_daily_bars(db_path: Path, thscode: str) -> pd.DataFrame:
    """Read one symbol's daily bars, oldest first. Read-only by construction."""

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return con.execute(
            "SELECT trade_date, open, high, low, close, volume, turnover, source, "
            "ingested_at FROM daily_bars WHERE thscode = ? ORDER BY trade_date",
            [thscode],
        ).fetchdf()
    finally:
        con.close()


def lookup_name(db_path: Path, thscode: str) -> str | None:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        row = con.execute(
            "SELECT name FROM symbols WHERE thscode = ?", [thscode]
        ).fetchone()
    except duckdb.Error:
        return None
    finally:
        con.close()
    if row is None or row[0] is None:
        return None
    name = str(row[0]).strip()
    return name or None


def bar_freshness(bars: pd.DataFrame, today: dt.date) -> dict[str, Any]:
    """Honesty about today's bar: only ingested_at >= 15:05 is a final bar."""

    if bars.empty:
        return {
            "status": "no_history",
            "trade_date": None,
            "ingested_at": None,
            "note": "no daily bars in store for this symbol",
        }
    last = bars.iloc[-1]
    last_date = last["trade_date"]
    last_day = last_date.date() if isinstance(last_date, dt.datetime) else last_date
    ingested = last["ingested_at"]
    ingested_text = ingested.isoformat() if ingested is not None else None
    if last_day != today:
        return {
            "status": "missing_today",
            "trade_date": str(last_day),
            "ingested_at": ingested_text,
            "note": "store has no bar for the requested trade date",
        }
    if ingested is None:
        return {
            "status": "intraday_partial",
            "trade_date": str(last_day),
            "ingested_at": None,
            "note": "today's bar has no ingested_at; treated as partial",
        }
    cutoff = dt.datetime.combine(today, dt.time(CLOSE_READY_HOUR, CLOSE_READY_MINUTE))
    if ingested < cutoff:
        return {
            "status": "intraday_partial",
            "trade_date": str(last_day),
            "ingested_at": ingested_text,
            "note": (
                "today's bar was ingested before the close window "
                f"({CLOSE_READY_HOUR:02d}:{CLOSE_READY_MINUTE:02d}); "
                "it is a half-finished bar and excluded from features"
            ),
        }
    return {
        "status": "final",
        "trade_date": str(last_day),
        "ingested_at": ingested_text,
    }


def analysis_frame(bars: pd.DataFrame, freshness: dict[str, Any]) -> pd.DataFrame:
    """Feature input: a partial today row is dropped, never mixed in."""

    if freshness["status"] == "intraday_partial" and not bars.empty:
        return bars.iloc[:-1].copy()
    return bars.copy()


# ---------------------------------------------------------------------------
# feature layer (project indicator口径, no re-implementation)
# ---------------------------------------------------------------------------


def compute_features(bars: pd.DataFrame) -> pd.DataFrame:
    if bars.empty:
        return bars.copy()
    out = bars.copy()
    out = out.join(moving_averages(bars["close"], MA_WINDOWS))
    out = out.join(distance_from_moving_averages(bars["close"], DISTANCE_WINDOWS))
    out["rsi6"] = rsi(bars["close"], 6).to_numpy()
    out["rsi14"] = rsi(bars["close"], 14).to_numpy()
    out = out.join(volume_features(bars["volume"]))
    out["high_20"] = bars["high"].rolling(20, min_periods=20).max()
    out["low_20"] = bars["low"].rolling(20, min_periods=20).min()
    out["prior_high_20"] = bars["high"].shift(1).rolling(20, min_periods=20).max()
    return out


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def build_feature_row(
    features: pd.DataFrame,
    *,
    code: str,
    name: str,
    market_regime: str,
    sector_stage: str,
    source: str,
) -> dict[str, Any]:
    """Assemble the ``scan_symbol`` feature row. NaN (warm-up) becomes None."""

    if features.empty:
        raise ValueError("cannot build a feature row from an empty frame")
    last = features.iloc[-1]
    trade_date = last["trade_date"]
    last_day = trade_date.date() if isinstance(trade_date, dt.datetime) else trade_date
    return {
        "code": code,
        "name": name,
        "trade_date": str(last_day),
        "close": _finite(last["close"]),
        "low": _finite(last["low"]),
        "ma5": _finite(last["ma5"]),
        "ma20": _finite(last["ma20"]),
        "ma60": _finite(last["ma60"]),
        "rsi6": _finite(last["rsi6"]),
        "rsi14": _finite(last["rsi14"]),
        "volume_ratio_5": _finite(last["volume_ratio_5"]),
        "volume_5_vs_prev5_ratio": _finite(last["volume_5_vs_prev5_ratio"]),
        "distance_ma5_pct": _finite(last["distance_ma5_pct"]),
        "distance_ma20_pct": _finite(last["distance_ma20_pct"]),
        "high_20": _finite(last["high_20"]),
        "low_20": _finite(last["low_20"]),
        "prior_high_20": _finite(last["prior_high_20"]),
        "relative_strength": 0.0,
        "market_regime": market_regime,
        "sector_stage": sector_stage,
        "technology_holding": False,
        "source": source,
    }


def build_daily_gate(
    *, source: str, trade_date: str, checked_at: dt.datetime
) -> SourceGateVerdict:
    """A gate that states facts only: the bar is in store, from this source.

    ``checked_at`` and ``last_success_at`` share one timestamp on purpose —
    two separate ``now()`` calls make last_success_at land after checked_at
    and ``observation_issue`` rejects the gate.
    """

    observation = SourceObservation(
        source=source,
        status="available",
        checked_at=checked_at,
        last_success_at=checked_at,
        provider=source,
        data_date=trade_date,
    )
    return SourceGateVerdict(
        status="available",
        allowed=True,
        reason="ondemand-research-factual",
        observations=(observation,),
    )


# ---------------------------------------------------------------------------
# market / sector layers
# ---------------------------------------------------------------------------


def market_regime_snapshot(db_path: Path, today: dt.date) -> dict[str, Any]:
    """Production regime口径 on the Shanghai composite, final bars only."""

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        frame = con.execute(
            "SELECT trade_date, close, ingested_at FROM index_daily_bars "
            "WHERE thscode = ? ORDER BY trade_date",
            [BENCHMARK],
        ).fetchdf()
    except duckdb.Error:
        frame = pd.DataFrame(columns=["trade_date", "close", "ingested_at"])
    finally:
        con.close()

    if frame.empty:
        return {
            "regime": "unavailable",
            "benchmark": BENCHMARK,
            "evidence": {},
            "note": "benchmark history missing from store",
        }

    frame = frame.set_index("trade_date")
    last_day = frame.index[-1]
    if hasattr(last_day, "date"):
        last_day = last_day.date()
    ingested = frame["ingested_at"].iloc[-1]
    cutoff = dt.datetime.combine(today, dt.time(CLOSE_READY_HOUR, CLOSE_READY_MINUTE))
    partial_today = last_day == today and (
        ingested is None or pd.isna(ingested) or ingested < cutoff
    )
    usable = frame.iloc[:-1] if partial_today and len(frame) > 1 else frame
    if usable.empty:
        return {
            "regime": "unavailable",
            "benchmark": BENCHMARK,
            "evidence": {},
            "note": "benchmark has no final bar",
        }
    with_ma = usable.join(moving_averages(usable["close"], (20, 60)))
    last = with_ma.iloc[-1]
    regime = classify_market_regime(last)
    return {
        "regime": regime,
        "benchmark": BENCHMARK,
        "evidence": {
            "trade_date": str(last.name),
            "close": _finite(last["close"]),
            "ma20": _finite(last["ma20"]),
            "ma60": _finite(last["ma60"]),
        },
        "freshness": {
            "status": "intraday_partial" if partial_today else "final",
            "trade_date": str(last_day),
        },
    }


def sector_stage_snapshot() -> dict[str, Any]:
    """On-demand symbols carry no sector mapping; say so, never fake retreat."""

    return {
        "stage": "not_applicable",
        "reason": (
            "on-demand analysis: symbol is not in the trading watchlist's "
            "sector_by_symbol mapping. Absence of sector identity is not a "
            "retreat verdict; the symbol and intraday layers are reported "
            "independently."
        ),
    }


# ---------------------------------------------------------------------------
# intraday probe layer (reuses the production probe machinery)
# ---------------------------------------------------------------------------


def run_intraday_probe(
    code: str,
    trade_date_compact: str,
    *,
    period: str = "1",
    raw_dir: Path | None = None,
) -> dict[str, Any]:
    """Dual-source minute probe; network failure degrades to unavailable."""

    thscode, tencent_code, eastmoney_code = normalize_code(code)
    collected_at = dt.datetime.now(UTC)
    source_results: list[Any] = []
    raw_provenance: dict[str, Any] | None = {} if raw_dir else None
    if raw_dir is not None:
        raw_dir.mkdir(parents=True, exist_ok=True)

    def raw_path_for(source: str) -> Path | None:
        return raw_dir / f"{source}.response.json" if raw_dir else None

    if raw_provenance is not None:
        try:
            source = fetch_tencent(tencent_code, raw_path=raw_path_for("tencent"))
            source_results.append((source, True))
            raw_provenance["tencent"] = _raw_provenance_entry(
                source="tencent",
                raw_path=raw_path_for("tencent"),
                endpoint=str(source["endpoint"]),
                request=dict(source["request"]),
                collected_at=collected_at,
            )
        except Exception as exc:  # noqa: BLE001 - probe degrades, never crashes
            source_results.append({"source": "tencent", "error": str(exc)})
            raw_provenance["tencent"] = _raw_provenance_entry(
                source="tencent",
                raw_path=raw_path_for("tencent"),
                endpoint=(
                    "https://web.ifzq.gtimg.cn/appstock/app/minute/query"
                    f"?code={tencent_code}"
                ),
                request={"code": tencent_code},
                collected_at=collected_at,
                error=str(exc),
            )
        try:
            source = fetch_akshare(
                tencent_code,
                trade_date_compact,
                period,
                raw_path=raw_path_for("akshare"),
            )
            source_results.append((source, False))
            raw_provenance["akshare"] = _raw_provenance_entry(
                source="akshare",
                raw_path=raw_path_for("akshare"),
                endpoint=str(source["endpoint"]),
                request=dict(source["request"]),
                collected_at=collected_at,
            )
        except Exception as exc:  # noqa: BLE001 - probe degrades, never crashes
            source_results.append({"source": "akshare", "error": str(exc)})
            raw_provenance["akshare"] = _raw_provenance_entry(
                source="akshare",
                raw_path=raw_path_for("akshare"),
                endpoint="akshare.stock_zh_a_minute",
                request={
                    "symbol": tencent_code,
                    "period": period,
                    "trade_date": trade_date_compact,
                },
                collected_at=collected_at,
                error=str(exc),
            )
    else:
        # No provenance requested: keep the raw response bytes out of disk.
        for label, fetcher in (
            ("tencent", lambda: fetch_tencent(tencent_code)),
            (
                "akshare",
                lambda: fetch_akshare(tencent_code, trade_date_compact, period),
            ),
        ):
            try:
                source = fetcher()
                source_results.append((source, label == "tencent"))
            except Exception as exc:  # noqa: BLE001 - probe degrades, never crashes
                source_results.append({"source": label, "error": str(exc)})

    aligned = iter(
        _summarize_aligned_sources(
            [item for item in source_results if isinstance(item, tuple)]
        )
    )
    summaries = [
        next(aligned) if isinstance(item, tuple) else item for item in source_results
    ]
    validation = cross_validate(
        [s for s in summaries if "error" not in s], expected_date=trade_date_compact
    )
    result: dict[str, Any] = {
        "ok": any("error" not in s for s in summaries),
        "thscode": thscode,
        "tencent_code": tencent_code,
        "eastmoney_code": eastmoney_code,
        "trade_date": trade_date_compact,
        "validation": validation,
        "sources": summaries,
    }
    result["signal_ready"] = bool(validation.get("allowed_for_signal"))
    return build_probe_artifact(
        result, generated_at=dt.datetime.now(UTC), raw_provenance=raw_provenance
    )


def probe_to_gate(artifact: dict[str, Any], trade_date: str) -> SourceGateVerdict:
    """Map a probe artifact onto a rule-layer source gate.

    Gate permission is driven by the *consumed* fields (GATE_CONSUMED_FIELDS),
    mirroring the decision chain's ``_intraday_confirmation_allowed``
    semantics: the strict cross_validate conjunction stays pinned on the
    artifact, but an extreme-value (high/low) disagreement — vendor
    granularity noise, never consumed downstream — no longer vetoes by
    association. A conflicted *consumed* field still blocks, and artifacts
    without field_status (old shape, or statuses that never had per-field
    comparability) fall back to the strict conjunction, fail-closed.
    """

    validation = artifact.get("validation") or {}
    status = str(validation.get("status", "unavailable"))
    field_status = validation.get("field_status")

    if isinstance(field_status, Mapping):
        allowed = status in {"available", "conflict"} and all(
            field_status.get(field) == "available" for field in GATE_CONSUMED_FIELDS
        )
        conflicted_consumed = [
            field
            for field in GATE_CONSUMED_FIELDS
            if field_status.get(field) != "available"
        ]
        reason = (
            f"intraday probe validation={status}; consumed fields "
            f"{GATE_CONSUMED_FIELDS} all available (extreme-value noise "
            "reported, not vetoed)"
            if allowed
            else (
                f"intraday probe validation={status}; conflicted consumed "
                f"fields={conflicted_consumed or 'n/a'}"
            )
        )
    else:
        # 老工件没有字段级报告：按严格合取回退，fail-closed。
        allowed = status == "available" and bool(validation.get("allowed_for_signal"))
        reason = f"intraday probe validation={status} (strict fallback)"
    checked_at = dt.datetime.now(UTC)

    if allowed:
        gate_status: SourceStatus = "available"
        observations = tuple(
            SourceObservation(
                source=source,
                status="available",
                checked_at=checked_at,
                last_success_at=checked_at,
                provider=source,
                data_date=trade_date,
            )
            for source in sorted(REQUIRED_INTRADAY_SOURCES)
        )
    else:
        gate_status = cast(SourceStatus, status)
        observations = tuple(
            SourceObservation(
                source=source,
                status=cast(SourceStatus, status),
                checked_at=checked_at,
                provider=source,
                data_date=trade_date,
            )
            for source in sorted(REQUIRED_INTRADAY_SOURCES)
        )

    return SourceGateVerdict(
        status=gate_status,
        allowed=allowed,
        reason=reason,
        observations=observations,
    )


# ---------------------------------------------------------------------------
# orchestration
# ---------------------------------------------------------------------------


def _scan_with(
    row: dict[str, Any],
    daily_gate: SourceGateVerdict,
    intraday_gate: SourceGateVerdict | None,
) -> dict[str, Any]:
    return scan_symbol(
        row, daily_gate=daily_gate, intraday_gate=intraday_gate
    ).to_dict()


def analyze_symbol(
    code: str,
    *,
    trade_date: dt.date | None = None,
    db_path: Path | None = None,
    out_dir: Path | None = None,
    run_probe: bool = True,
    period: str = "1",
    probe_raw_dir: Path | None = None,
) -> dict[str, Any]:
    """Full chain for one symbol. Returns the artifact payload (also written)."""

    today = trade_date or dt.datetime.now(TZ).date()
    db = Path(db_path) if db_path else DEFAULT_DB
    thscode, _, _ = normalize_code(code)
    iso_date = today.isoformat()
    compact_date = today.strftime("%Y%m%d")

    bars = load_daily_bars(db, thscode)
    if bars.empty:
        raise ValueError(
            f"no daily bars for {thscode} in {db}; fetch history first "
            "(fetch_hithink.py with a pool containing the symbol)"
        )
    name = lookup_name(db, thscode) or thscode

    freshness = bar_freshness(bars, today)
    frame = analysis_frame(bars, freshness)
    if frame.empty:
        raise ValueError(
            f"{thscode}: no final daily bar available for features "
            f"(freshness={freshness['status']})"
        )
    features = compute_features(frame)
    sources = sorted({str(v) for v in frame["source"].dropna().tolist()})
    source = sources[-1] if sources else "hithink"

    market = market_regime_snapshot(db, today)
    sector = sector_stage_snapshot()

    checked_at = dt.datetime.now(UTC)
    daily_gate = build_daily_gate(
        source=source, trade_date=iso_date, checked_at=checked_at
    )

    intraday: dict[str, Any] = {"status": "skipped"}
    intraday_gate: SourceGateVerdict | None = None
    if run_probe:
        probe_artifact = run_intraday_probe(
            thscode,
            compact_date,
            period=period,
            raw_dir=probe_raw_dir,
        )
        validation = probe_artifact["validation"]
        intraday_gate = probe_to_gate(probe_artifact, trade_date=iso_date)
        intraday = {
            "status": validation.get("status", "unavailable"),
            "signal_ready": bool(validation.get("allowed_for_signal")),
            "gate_allowed": intraday_gate.allowed,
            "gate_reason": intraday_gate.reason,
            "validation": validation,
            "probe": probe_artifact,
        }

    row = build_feature_row(
        features,
        code=thscode,
        name=name,
        market_regime=market["regime"],
        sector_stage=sector["stage"],
        source=source,
    )
    candidate = _scan_with(row, daily_gate, intraday_gate)

    sensitivity = []
    for market_option in MARKET_REGIME_OPTIONS:
        for sector_option in SECTOR_STAGE_OPTIONS:
            scenario = build_feature_row(
                features,
                code=thscode,
                name=name,
                market_regime=market_option,
                sector_stage=sector_option,
                source=source,
            )
            scanned = _scan_with(scenario, daily_gate, None)
            sensitivity.append(
                {
                    "market": market_option,
                    "sector": sector_option,
                    "classification": scanned["classification"],
                    "signal_stage": scanned["signal_stage"],
                    "reason_codes": scanned["reason_codes"],
                }
            )

    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "ondemand_symbol_analysis",
        "generated_at": checked_at.isoformat(),
        "research_only": True,
        "thscode": thscode,
        "name": name,
        "trade_date": iso_date,
        "bar_freshness": freshness,
        "layers": {
            "market": market,
            "sector": sector,
            "symbol": {
                "candidate": candidate,
                "indicators": candidate["indicators"],
            },
            "intraday": intraday,
        },
        "verdict": {
            "rule_layer": candidate,
            "buy_point_today": candidate["classification"] == "today_actionable",
            "reason_codes": candidate["reason_codes"],
        },
        "sensitivity": sensitivity,
    }

    target = out_dir or (REPORT_ROOT / iso_date / thscode)
    json_path, md_path = write_artifacts(target, payload)
    return payload


def write_artifacts(out_dir: Path, payload: dict[str, Any]) -> tuple[Path, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "analysis.json"
    md_path = out_dir / "report.md"
    payload["artifacts"] = {"json": str(json_path), "markdown": str(md_path)}
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1, allow_nan=False),
        encoding="utf-8",
    )
    md_path.write_text(render_markdown(payload), encoding="utf-8")
    return json_path, md_path


REASON_HINTS = {
    "invalid_state": (
        "板块层 not_applicable：该票无板块映射，规则层在匹配任何买点规则之前即拒绝"
        "裁决（≠ retreat，≠ 数据损坏；补户后判定见敏感性矩阵）"
    ),
    "no_rule_match": "形态不满足任何已注册买点规则",
    "retreat": "板块 retreat，一票否决",
    "daily_source_blocked": "日线数据门禁未过",
    "intraday_confirmation_missing": "盘中双源校验未过（conflict/single_source/unavailable）",
    "overextended": "乖离过大（no_chase）",
    "missing_indicators": "指标缺失（warm-up 不足）",
    "invalid_prices": "价格字段非法",
}


def _beijing(iso_text: str) -> str:
    try:
        moment = dt.datetime.fromisoformat(iso_text)
    except ValueError:
        return iso_text
    return moment.astimezone(TZ).strftime("%Y-%m-%d %H:%M:%S %z")


def _reason_text(codes: list[str]) -> str:
    parts = [f"{code}：{REASON_HINTS[code]}" for code in codes if code in REASON_HINTS]
    parts.extend(code for code in codes if code not in REASON_HINTS)
    return "；".join(parts)


def render_markdown(payload: dict[str, Any]) -> str:
    market = payload["layers"]["market"]
    sector = payload["layers"]["sector"]
    candidate = payload["verdict"]["rule_layer"]
    intraday = payload["layers"]["intraday"]
    freshness = payload["bar_freshness"]
    indicators = candidate["indicators"]

    title = (
        f"{payload['name']}（{payload['thscode']}）"
        if payload["name"] != payload["thscode"]
        else payload["thscode"]
    )
    lines = [
        f"# {title} 单票分析",
        "",
        f"- 交易日：{payload['trade_date']}",
        f"- 生成时间：{_beijing(payload['generated_at'])}",
        "- 性质：research_only（旁路研究，不写 universe、不发动作）",
        f"- 日线状态：{freshness['status']}"
        + (
            f"（ingested_at {freshness['ingested_at']}）"
            if freshness.get("ingested_at")
            else ""
        ),
        "",
        "## 市场环境",
        "",
        f"- 基准：{market['benchmark']}；regime = **{market['regime']}**",
    ]
    evidence = market.get("evidence") or {}
    if evidence:
        evidence_date = str(evidence.get("trade_date", "")).split(" ", 1)[0]
        lines.append(
            f"- 证据（{evidence_date}）：close={evidence.get('close')} "
            f"ma20={evidence.get('ma20')} ma60={evidence.get('ma60')}"
        )
    lines += [
        "",
        "## 板块层",
        "",
        f"- stage = **{sector['stage']}**（无板块户口 ≠ retreat；规则层因此不裁决，"
        "由个股层与盘中层独立报告）",
        "",
        "## 个股形态（规则层）",
        "",
        f"- classification = **{candidate['classification']}** / "
        f"signal_stage = {candidate['signal_stage']}",
        f"- reason_codes = {candidate['reason_codes']}",
    ]
    if indicators:
        lines.append(
            f"- close={indicators.get('close')} ma5={indicators.get('ma5')} "
            f"ma20={indicators.get('ma20')} ma60={indicators.get('ma60')}"
        )
        lines.append(
            f"- distance_ma5={indicators.get('distance_ma5_pct')}% "
            f"distance_ma20={indicators.get('distance_ma20_pct')}% "
            f"rsi6={indicators.get('rsi6')} rsi14={indicators.get('rsi14')}"
        )
        lines.append(
            f"- volume_ratio_5={indicators.get('volume_ratio_5')} "
            f"high_20={indicators.get('high_20')} low_20={indicators.get('low_20')} "
            f"prior_high_20={indicators.get('prior_high_20')}"
        )
    lines += [
        "",
        "## 盘中门禁（双源探针）",
        "",
        f"- status = **{intraday['status']}**",
    ]
    if intraday["status"] != "skipped":
        validation = intraday.get("validation") or {}
        lines.append(
            f"- 可用源={validation.get('usable_sources')} "
            f"last_diff={validation.get('last_diff_pct')}% "
            f"high_diff={validation.get('high_diff_pct')}% "
            f"low_diff={validation.get('low_diff_pct')}%"
        )
        field_status = validation.get("field_status") or {}
        consumed = {
            field: field_status.get(field)
            for field in GATE_CONSUMED_FIELDS
            if field in field_status
        }
        if consumed:
            lines.append(f"- 决策字段（{', '.join(consumed)}）= {consumed}")
        extremes = {
            field: field_status.get(field)
            for field in ("high", "low")
            if field in field_status
        }
        if extremes:
            lines.append(
                f"- 极值字段（{', '.join(extremes)}）= {extremes}"
                "（供应商口径噪声，只报告不否决）"
            )
        lines.append(
            f"- gate 判定 = **{'放行' if intraday.get('gate_allowed') else '拦截'}**"
        )
        gate_reason = intraday.get("gate_reason")
        if gate_reason:
            lines.append(f"- gate 依据：{gate_reason}")
    else:
        lines.append("- 本轮未跑探针（--skip-probe 或离线模式）")

    lines += [
        "",
        "## 结论",
        "",
        f"- 今日买点：**{'是' if payload['verdict']['buy_point_today'] else '否'}**"
        f"（{candidate['classification']}）",
        f"- 归因：{_reason_text(candidate['reason_codes'])}",
        "",
        "## 敏感性（假设市场/板块状态下的规则判定）",
        "",
        "| market | sector | classification | signal_stage |",
        "|---|---|---|---|",
    ]
    for item in payload["sensitivity"]:
        lines.append(
            f"| {item['market']} | {item['sector']} | {item['classification']} "
            f"| {item['signal_stage']} |"
        )
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _parse_trade_date(raw: str) -> dt.date:
    token = raw.strip().replace("-", "")
    if len(token) != 8 or not token.isdigit():
        raise argparse.ArgumentTypeError("trade date must be YYYYMMDD or YYYY-MM-DD")
    try:
        return dt.datetime.strptime(token, "%Y%m%d").date()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid trade date: {raw}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="On-demand single-symbol analysis (research only)"
    )
    parser.add_argument("code", help="A-share code, e.g. 300418 or 300418.SZ")
    parser.add_argument("--date", type=_parse_trade_date, default=None)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--period", default="1", choices=["1", "5", "15", "30", "60"])
    parser.add_argument("--skip-probe", action="store_true")
    args = parser.parse_args(argv)

    try:
        payload = analyze_symbol(
            args.code,
            trade_date=args.date,
            db_path=args.db,
            out_dir=args.out,
            run_probe=not args.skip_probe,
            period=args.period,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    verdict = payload["verdict"]
    print(
        f"{payload['thscode']} {payload['trade_date']}: "
        f"buy_point_today={verdict['buy_point_today']} "
        f"({verdict['rule_layer']['classification']}) "
        f"reasons={verdict['reason_codes']}"
    )
    print(f"artifacts: {payload['artifacts']['markdown']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
