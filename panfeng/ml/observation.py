"""ML 观察模式：前向影子账本（研究探针 / 风控过滤器的样本收集）。

定位（详见 ``docs/v2/implementation-plan/end-to-end/15-batch-41-machine-learning.md``
「八、观察模式」）：

- ML 不是收益引擎，**永不进入决策链**（``v2_decision`` / ``v2_pipeline`` 不 import
  本模块，合同测试钉死）。决策链的输入、结构门、风险帽、预算与执行口径不因它改变。
- 每个 close 交易日随决策一起执行（不新增定时任务）：用冻结的观察模型给当日
  v2 策略候选打分（概率 / 当日横截面排名 / 分位），把候选元数据（是否可执行、
  被什么原因拦下、市场 regime）连同打分写入 ``ml_shadow_ledger``；随后逐日回填
  T+1/3/5/10 的原始前向收益（口径同 ``features.make_labels``，close-to-close，
  非净收益）。
- 目的只有一个：攒样本、看变化。先回答「被拦下的候选与放行候选在前向收益上
  是否有分化」，将来够样本了才谈元标签训练与拦截接线；在那之前模型没有否决权。
- fail-closed：缺日线、横截面过薄（``min_cross_section``）或特征缺失时，打分列
  写 NULL，绝不猜、不补。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import duckdb
import pandas as pd

from panfeng.ml.baseline import predict_proba
from panfeng.ml.features import (
    FEATURE_NAMES,
    build_feature_panel,
    rank_features_by_day,
)
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease

#: 冻结观察模型快照（随仓库版本化；版本号 = 文件内容 sha256 前 16 位）。
SHADOW_MODEL_PATH = Path(__file__).with_name("shadow_model.json")

#: 打分时加载的日线回看窗口（自然日）：覆盖 MA60 + 20 日波动/ATR 窗口并留余量。
LOOKBACK_CALENDAR_DAYS = 140

#: 当日横截面有效标的少于此数视为不可打分（半截数据不产生误导性分位）。
MIN_CROSS_SECTION = 200

#: 回填的前向收益周期（交易日），键为列名。
OUTCOME_HORIZONS: tuple[tuple[int, str], ...] = (
    (1, "forward_return_1d"),
    (3, "forward_return_3d"),
    (5, "forward_return_5d"),
    (10, "forward_return_10d"),
)

_BARS_COLUMNS = (
    "thscode",
    "trade_date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "turnover",
)


def _parse_date(value: date | str, *, field: str = "trade_date") -> date:
    if isinstance(value, datetime):
        raise ValueError(f"{field} must be an ISO date")
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO date")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError(f"{field} must be an ISO date")
    return parsed


def load_shadow_model(path: Path | None = None) -> dict[str, Any]:
    """Load the frozen observation model snapshot and derive its version tag."""

    model_path = Path(path) if path is not None else SHADOW_MODEL_PATH
    raw = model_path.read_bytes()
    document = json.loads(raw.decode("utf-8"))
    if (
        not isinstance(document, dict)
        or document.get("artifact_type") != "ml_shadow_model"
    ):
        raise ValueError("shadow model artifact_type mismatch")
    if document.get("feature_mode") != "rank":
        raise ValueError("shadow model must use rank features")
    names = document.get("feature_names")
    if not isinstance(names, list) or tuple(names) != FEATURE_NAMES:
        raise ValueError("shadow model feature names do not match FEATURE_NAMES")
    model = document.get("model")
    if not isinstance(model, dict):
        raise ValueError("shadow model parameters missing")
    weights = model.get("weights")
    mean = model.get("mean")
    std = model.get("std")
    if not (
        isinstance(weights, dict) and isinstance(mean, dict) and isinstance(std, dict)
    ):
        raise ValueError("shadow model parameters incomplete")
    if any(
        name not in weights or name not in mean or name not in std for name in names
    ):
        raise ValueError("shadow model parameters miss a feature")
    bias = model.get("bias")
    if isinstance(bias, bool) or not isinstance(bias, (int, float)):
        raise ValueError("shadow model bias missing")
    for name in names:
        for part in (weights, mean, std):
            value = part[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError("shadow model parameter must be numeric")
            if value != value or value in (float("inf"), float("-inf")):
                raise ValueError("shadow model parameter must be finite")
    return {
        "version": hashlib.sha256(raw).hexdigest()[:16],
        "feature_names": list(names),
        "model": {
            "weights": weights,
            "bias": float(bias),
            "mean": mean,
            "std": std,
        },
        "trained_through": document.get("trained_through"),
    }


def score_universe(
    bars: pd.DataFrame,
    *,
    as_of: date,
    snapshot: Mapping[str, Any],
    min_cross_section: int = MIN_CROSS_SECTION,
) -> pd.DataFrame:
    """Score the ``as_of`` cross-section with the frozen rank model.

    Returns columns ``thscode, probability, rank, percentile, risk`` sorted by
    probability descending (rank 1 = highest).  An empty frame means the day is
    unscorable (no bars, missing features, or cross-section too thin).
    """

    empty = pd.DataFrame(
        columns=["thscode", "probability", "rank", "percentile", "risk"]
    )
    if bars is None or bars.empty:
        return empty
    frame = bars.copy()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"]).dt.date
    frame = frame[frame["trade_date"] <= as_of]
    if frame.empty:
        return empty
    panel = rank_features_by_day(build_feature_panel(frame))
    panel["trade_date"] = pd.to_datetime(panel["trade_date"]).dt.date
    names = list(snapshot["feature_names"])
    day = panel[panel["trade_date"] == as_of].dropna(subset=names)
    if len(day) < min_cross_section:
        return empty
    probabilities = predict_proba(snapshot["model"], day[names])
    scored = pd.DataFrame(
        {
            "thscode": day["thscode"].astype(str).to_numpy(),
            "probability": probabilities.astype(float).to_numpy(),
        }
    )
    scored = scored.sort_values(
        ["probability", "thscode"], ascending=[False, True]
    ).reset_index(drop=True)
    scored["rank"] = range(1, len(scored) + 1)
    scored["percentile"] = scored["rank"] / float(len(scored))
    scored["risk"] = 1.0 - scored["probability"]
    return scored


def build_ledger_rows(
    report_payload: Mapping[str, Any],
    scores: pd.DataFrame,
    *,
    trade_date: date,
    model_version: str,
    created_at: datetime,
) -> tuple[list[dict[str, Any]], int]:
    """Project today's decision candidates onto shadow-ledger rows.

    Returns ``(rows, skipped)``.  Candidates with a foreign trade date, missing
    id/symbol, or a duplicate id are skipped (counted, never guessed).
    """

    candidates = report_payload.get("strategy_candidates")
    if not isinstance(candidates, Sequence) or isinstance(candidates, (str, bytes)):
        raise ValueError("report payload has no strategy_candidates list")
    actions = report_payload.get("position_actions")
    action_by_candidate: dict[str, Mapping[str, Any]] = {}
    if isinstance(actions, Sequence) and not isinstance(actions, (str, bytes)):
        for action in actions:
            if isinstance(action, Mapping):
                cid = action.get("candidate_id")
                if isinstance(cid, str) and cid:
                    action_by_candidate[cid] = action
    score_by_symbol: dict[str, Mapping[str, Any]] = {}
    if scores is not None and not scores.empty:
        for record in scores.to_dict("records"):
            score_by_symbol[str(record["thscode"])] = record

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    skipped = 0
    for candidate in candidates:
        if not isinstance(candidate, Mapping):
            skipped += 1
            continue
        candidate_id = candidate.get("candidate_id")
        symbol = candidate.get("symbol") or candidate.get("code")
        if not isinstance(candidate_id, str) or not candidate_id.strip():
            skipped += 1
            continue
        if not isinstance(symbol, str) or not symbol.strip():
            skipped += 1
            continue
        if candidate_id in seen:
            skipped += 1
            continue
        candidate_date = candidate.get("trade_date")
        if isinstance(candidate_date, str) and candidate_date != trade_date.isoformat():
            skipped += 1
            continue
        action = action_by_candidate.get(candidate_id, {})
        score = score_by_symbol.get(symbol.strip())
        reason_codes = candidate.get("reason_codes")
        blocked = (
            [str(item) for item in reason_codes]
            if isinstance(reason_codes, Sequence)
            and not isinstance(reason_codes, (str, bytes))
            else []
        )
        executable = action.get("executable") if action else None
        rows.append(
            {
                "trade_date": trade_date,
                "candidate_id": candidate_id.strip(),
                "symbol": symbol.strip(),
                "strategy_id": candidate.get("strategy_id"),
                "setup_type": candidate.get("setup_type"),
                "classification": candidate.get("classification"),
                "action_type": (
                    action.get("action_type")
                    if action
                    else candidate.get("resolved_action_type")
                ),
                "executable": executable if isinstance(executable, bool) else None,
                "blocked_reason_codes": blocked,
                "market_regime": candidate.get("market_regime"),
                "model_version": model_version,
                "model_probability": (
                    None if score is None else float(score["probability"])
                ),
                "model_rank": None if score is None else int(score["rank"]),
                "model_percentile": (
                    None if score is None else float(score["percentile"])
                ),
                "model_risk": None if score is None else float(score["risk"]),
                "created_at": created_at,
            }
        )
        seen.add(candidate_id.strip())
    return rows, skipped


def compute_outcome_updates(
    pending: Sequence[Mapping[str, Any]],
    bars: pd.DataFrame,
    *,
    now: datetime,
) -> list[dict[str, Any]]:
    """Compute not-yet-realised forward returns for pending ledger rows.

    Horizon semantics match ``features.make_labels``: the N-th next bar *of the
    same symbol* (suspension gaps are skipped, never carried across symbols),
    close-to-close return, gross of costs.
    """

    if not pending or bars is None or bars.empty:
        return []
    frame = bars.copy()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"]).dt.date
    frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
    by_symbol: dict[str, tuple[list[date], list[float]]] = {}
    for symbol, group in frame.sort_values(["thscode", "trade_date"]).groupby(
        "thscode", sort=False
    ):
        by_symbol[str(symbol)] = (
            list(group["trade_date"]),
            [float(value) for value in group["close"]],
        )

    updates: list[dict[str, Any]] = []
    for row in pending:
        symbol = str(row.get("symbol") or "")
        raw_trade_date = row.get("trade_date")
        if isinstance(raw_trade_date, datetime):
            trade_date = raw_trade_date.date()
        elif isinstance(raw_trade_date, date):
            trade_date = raw_trade_date
        elif isinstance(raw_trade_date, str):
            trade_date = _parse_date(raw_trade_date)
        else:
            continue
        existing = {
            column: row.get(column)
            for _, column in OUTCOME_HORIZONS
            if row.get(column) is not None
        }
        if len(existing) == len(OUTCOME_HORIZONS):
            continue
        series = by_symbol.get(symbol)
        if series is None:
            continue
        dates, closes = series
        try:
            position = dates.index(trade_date)
        except ValueError:
            continue
        base = closes[position]
        if base != base or base <= 0:
            continue
        update: dict[str, Any] = {
            "trade_date": trade_date,
            "candidate_id": str(row.get("candidate_id") or ""),
            "outcome_updated_at": now,
        }
        changed = False
        for horizon, column in OUTCOME_HORIZONS:
            if row.get(column) is not None:
                continue
            target_index = position + horizon
            if target_index >= len(closes):
                continue
            target = closes[target_index]
            if target != target:
                continue
            update[column] = target / base - 1.0
            changed = True
        if changed:
            updates.append(update)
    return updates


def _query_bars(
    connection: duckdb.DuckDBPyConnection,
    *,
    as_of: date,
    lookback_days: int,
    symbols: Sequence[str] | None = None,
    start_date: date | None = None,
) -> pd.DataFrame:
    conditions = ["adjust = 'forward'", "trade_date <= ?"]
    params: list[Any] = [as_of]
    if start_date is not None:
        conditions.append("trade_date >= ?")
        params.append(start_date)
    if symbols is not None:
        if not symbols:
            return pd.DataFrame(columns=list(_BARS_COLUMNS))
        placeholders = ",".join("?" for _ in symbols)
        conditions.append(f"thscode IN ({placeholders})")
        params.extend(symbols)
    if start_date is None and symbols is None:
        conditions.append("trade_date >= ?")
        params.append(as_of - timedelta(days=lookback_days))
    rows = connection.execute(
        f"""
        SELECT thscode, trade_date, open, high, low, close, volume, turnover
        FROM daily_bars
        WHERE {" AND ".join(conditions)}
        ORDER BY thscode, trade_date
        """,
        params,
    ).fetchall()
    return pd.DataFrame(rows, columns=list(_BARS_COLUMNS))


def _load_bars(
    db_path: Path,
    *,
    as_of: date,
    lookback_days: int,
    symbols: Sequence[str] | None = None,
    start_date: date | None = None,
) -> pd.DataFrame:
    connection = duckdb.connect(str(db_path), read_only=True)
    try:
        return _query_bars(
            connection,
            as_of=as_of,
            lookback_days=lookback_days,
            symbols=symbols,
            start_date=start_date,
        )
    finally:
        connection.close()


def record_ml_observation(
    *,
    db_path: Path,
    trade_date: date | str,
    report_path: Path,
    generated_at: datetime,
    model_path: Path | None = None,
    lookback_days: int = LOOKBACK_CALENDAR_DAYS,
    min_cross_section: int = MIN_CROSS_SECTION,
) -> dict[str, Any]:
    """Run one close-session ML observation pass and persist it.

    Reads the v2 decision bundle and forward-adjusted daily bars, appends one
    row per strategy candidate to ``ml_shadow_ledger`` and back-fills pending
    forward returns.  Returns a JSON-serialisable summary.
    """

    if generated_at.tzinfo is None or generated_at.utcoffset() is None:
        raise ValueError("generated_at must be timezone-aware")
    as_of = _parse_date(trade_date)
    db_path = Path(db_path)
    report = json.loads(Path(report_path).read_text(encoding="utf-8"))
    payload = report.get("payload", report) if isinstance(report, dict) else None
    if not isinstance(payload, Mapping):
        raise ValueError("v2 decision bundle has no payload object")

    snapshot = load_shadow_model(model_path)
    bars = _load_bars(db_path, as_of=as_of, lookback_days=lookback_days)
    scores = score_universe(
        bars,
        as_of=as_of,
        snapshot=snapshot,
        min_cross_section=min_cross_section,
    )
    rows, skipped = build_ledger_rows(
        payload,
        scores,
        trade_date=as_of,
        model_version=str(snapshot["version"]),
        created_at=generated_at,
    )

    with writer_lease(db_path, owner="ml_observation"):
        with DuckDBStore(db_path) as store:
            recorded = store.record_ml_shadow_rows(rows)
            pending = store.read_pending_ml_shadow_rows()
            pending_symbols = sorted({str(row["symbol"]) for row in pending})
            pending_bars = (
                _query_bars(
                    store.connection,
                    as_of=as_of,
                    lookback_days=lookback_days,
                    symbols=pending_symbols,
                    start_date=min(row["trade_date"] for row in pending),
                )
                if pending
                else pd.DataFrame(columns=list(_BARS_COLUMNS))
            )
            updates = compute_outcome_updates(pending, pending_bars, now=generated_at)
            updated = store.update_ml_shadow_outcomes(updates)

    scored_rows = sum(1 for row in rows if row["model_probability"] is not None)
    return {
        "artifact_type": "ml_observation",
        "trade_date": as_of.isoformat(),
        "model_version": snapshot["version"],
        "trained_through": snapshot.get("trained_through"),
        "candidate_rows": recorded,
        "scored_rows": scored_rows,
        "unscored_rows": recorded - scored_rows,
        "cross_section": int(len(scores)),
        "skipped_candidates": skipped,
        "pending_rows": len(pending),
        "outcomes_updated": updated,
    }
