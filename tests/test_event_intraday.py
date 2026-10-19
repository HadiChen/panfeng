"""Batch 40 (P3-1d) event/auction/intraday plan tests — red first."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from panfeng.screening.event_intraday import (
    AUCTION_DATA_GAP,
    EventPlanBlockedError,
    build_event_intraday_plan,
    event_plan_artifact_name,
    load_event_plan_artifact,
    render_event_plan_artifact,
)

GENERATED_AT = datetime(2026, 10, 16, 19, 30, tzinfo=timezone.utc)


def _event(thscode: str, **overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "thscode": thscode,
        "name": f"事件{thscode[:4]}",
        "last_price": 11.0,
        "continue_day_cnt": 2,
        "seal_money": 3.2e8,
        "limit_up_time": "09:31",
        "ingested_at": datetime(2026, 10, 16, 15, 10, tzinfo=timezone.utc),
    }
    row.update(overrides)
    return row


def _minute_frame() -> pd.DataFrame:
    stamps = pd.date_range("2026-10-16 09:31", periods=6, freq="1min")
    return pd.DataFrame(
        {
            "thscode": "000001.SZ",
            "timestamp": stamps,
            "open": 10.5,
            "high": 11.0,
            "low": 10.4,
            "close": 10.8,
            "volume": [1000 + 10 * i for i in range(6)],
            "turnover": [10_800.0 + 50 * i for i in range(6)],
            "source": "tencent",
        }
    )


def test_future_event_row_rejected_fail_closed():
    payload = build_event_intraday_plan(
        trade_date=date(2026, 10, 16),
        events=[
            _event("000001.SZ"),
            _event(
                "000002.SZ",
                ingested_at=datetime(2026, 10, 16, 20, 0, tzinfo=timezone.utc),
            ),
        ],
        generated_at=GENERATED_AT,
        run_id="run-x",
    )
    assert [row["thscode"] for row in payload["rows"]] == ["000001.SZ"]
    assert payload["rejected_counts"] == {"future_event_row": 1}


def test_plan_three_piece_complete_and_no_chase():
    payload = build_event_intraday_plan(
        trade_date=date(2026, 10, 16),
        events=[_event("000001.SZ")],
        generated_at=GENERATED_AT,
        run_id="run-x",
        close_by_symbol={"000001.SZ": 10.8},
    )
    row = payload["rows"][0]
    assert row["event_evidence"]["limit_up_price"] == 11.0
    assert row["event_evidence"]["continue_day_cnt"] == 2
    windows = row["execution_window"]
    assert {"auction", "observation", "reclaim"} <= set(windows)
    assert windows["auction"]["note"].startswith("outcome confirmed")
    assert len(row["intraday_conditions"]) == 3
    fill = row["fill_plan"]
    assert fill["fill_basis"] == "next_open"
    # 价格带上限 = 涨停价，不许追。
    assert fill["price_ceiling"] == 11.0
    assert "forbidden" in fill["price_ceiling_note"]
    assert fill["reference_price"] == 10.8
    assert fill["untradable_policy"] == "refuse_untradable"


def test_fill_plan_reference_missing_is_explicit():
    payload = build_event_intraday_plan(
        trade_date=date(2026, 10, 16),
        events=[_event("000001.SZ")],
        generated_at=GENERATED_AT,
        run_id="run-x",
    )
    fill = payload["rows"][0]["fill_plan"]
    assert fill["reference_price"] is None
    assert fill["status"] == "reference_missing"


def test_auction_data_gap_declared_never_fabricated():
    payload = build_event_intraday_plan(
        trade_date=date(2026, 10, 16),
        events=[_event("000001.SZ")],
        generated_at=GENERATED_AT,
        run_id="run-x",
    )
    assert payload["auction_data_gap"] == AUCTION_DATA_GAP
    text = json.dumps(payload, ensure_ascii=False)
    # 不伪造竞价输入：没有竞价预测/竞价分数之类字段。
    for forbidden in ("auction_score", "auction_estimate", "predicted_auction"):
        assert forbidden not in text


def test_minute_validation_unavailable_without_data():
    payload = build_event_intraday_plan(
        trade_date=date(2026, 10, 16),
        events=[_event("000001.SZ")],
        generated_at=GENERATED_AT,
        run_id="run-x",
    )
    assert payload["rows"][0]["minute_validation"] == "unavailable"


def test_predicate_rehearsal_on_real_minute_bars():
    payload = build_event_intraday_plan(
        trade_date=date(2026, 10, 16),
        events=[_event("000001.SZ")],
        generated_at=GENERATED_AT,
        run_id="run-x",
        minute_bars=_minute_frame(),
    )
    assert payload["rows"][0]["minute_validation"] == "rehearsed"


def test_predicate_rehearsal_fails_closed_on_zero_volume():
    frame = _minute_frame()
    frame["volume"] = 0
    frame["turnover"] = 0.0
    payload = build_event_intraday_plan(
        trade_date=date(2026, 10, 16),
        events=[_event("000001.SZ")],
        generated_at=GENERATED_AT,
        run_id="run-x",
        minute_bars=frame,
    )
    assert payload["rows"][0]["minute_validation"] == "failed:volume_all_zero"


def test_artifact_observation_only_and_byte_idempotent(tmp_path: Path):
    payload = build_event_intraday_plan(
        trade_date=date(2026, 10, 16),
        events=[_event("000001.SZ"), _event("000002.SZ")],
        generated_at=GENERATED_AT,
        run_id="run-x",
    )
    first = render_event_plan_artifact(payload)
    second = render_event_plan_artifact(
        build_event_intraday_plan(
            trade_date=date(2026, 10, 16),
            events=[_event("000002.SZ"), _event("000001.SZ")],
            generated_at=GENERATED_AT,
            run_id="run-x",
        )
    )
    assert first == second  # 输入顺序不影响逐字节输出

    path = tmp_path / event_plan_artifact_name(date(2026, 10, 16))
    path.write_bytes(first)
    loaded = load_event_plan_artifact(str(path))
    assert loaded["research_only"] is True

    # 注入账户动作字段 → 守卫拒绝。
    poisoned = json.loads(first.decode("utf-8"))
    poisoned["rows"][0]["fill_plan"]["position_size"] = "POISON"
    bad = tmp_path / "poisoned.json"
    bad.write_text(json.dumps(poisoned, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(EventPlanBlockedError):
        load_event_plan_artifact(str(bad))


def test_load_fail_closed_on_missing_research_only(tmp_path: Path):
    payload = build_event_intraday_plan(
        trade_date=date(2026, 10, 16),
        events=[_event("000001.SZ")],
        generated_at=GENERATED_AT,
        run_id="run-x",
    )
    payload["research_only"] = False
    path = tmp_path / "tampered.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(EventPlanBlockedError):
        load_event_plan_artifact(str(path))


def test_rehearsal_fails_on_non_finite_vwap():
    """某分钟 volume=0 但 turnover>0 → 累计 VWAP = inf → 必须 failed，不得 rehearsed。"""

    frame = _minute_frame()
    frame.loc[0, "volume"] = 0  # 首分钟零成交量：cumsum volume=0 → vwap=inf
    payload = build_event_intraday_plan(
        trade_date=date(2026, 10, 16),
        events=[_event("000001.SZ")],
        generated_at=GENERATED_AT,
        run_id="run-x",
        minute_bars=frame,
    )
    assert payload["rows"][0]["minute_validation"] == "failed:vwap_not_finite"


def test_registry_event_plan_candidate_never_eligible():
    from panfeng.strategies.definitions import default_registry

    registry = default_registry()
    definition = registry.latest("event_intraday_plan")
    assert definition is not None
    assert definition.lifecycle_status == "candidate"
    assert definition.output_contract.research_only is True
    assert definition.family == "event_intraday"
