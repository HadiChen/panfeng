"""Factor family Task 2: valuation/fundamentals parsing and as-of visibility."""

from __future__ import annotations

from datetime import date

import pytest

from panfeng.factors.fundamentals import (
    build_factor_inputs,
    fundamentals_frame,
    parse_financial_indicator_payload,
    parse_valuation_items,
    valuation_frame,
)
from panfeng.storage.duckdb_store import DuckDBStore


def _valuation_payload() -> dict:
    return {
        "data": {
            "item": [
                {
                    "thscode": "600000.SH",
                    "pe_ttm": 5.2,
                    "pe_mrq": 5.5,
                    "pb_mrq": 0.55,
                    "ps_ttm": 1.1,
                    "pcf_ttm": 4.0,
                },
                {"thscode": "000001.SZ", "pe_ttm": None, "pb_mrq": 0.8},
                {"name": "no-code-row", "pe_ttm": 3.0},  # skipped: no thscode
            ]
        }
    }


def test_parse_valuation_items_normal_and_missing():
    parsed = parse_valuation_items(_valuation_payload())
    assert parsed["600000.SH"]["pe_ttm"] == pytest.approx(5.2)
    assert parsed["600000.SH"]["pb_mrq"] == pytest.approx(0.55)
    # missing keys / nulls stay None — never fabricated
    assert parsed["000001.SZ"]["pe_ttm"] is None
    assert parsed["000001.SZ"]["ps_ttm"] is None
    assert "no-code-row" not in parsed
    # inf / NaN are rejected
    weird = parse_valuation_items(
        {"data": {"item": [{"thscode": "X", "pe_ttm": float("inf")}]}}
    )
    assert weird["X"]["pe_ttm"] is None


def test_parse_valuation_payload_not_object():
    with pytest.raises(ValueError):
        parse_valuation_items({"data": ["not", "a", "mapping"]})


def test_parse_financial_indicator_payload():
    payload = {
        "data": {
            "abilities": [
                {
                    "indicators": [
                        {"index_id": "index_weighted_avg_roe", "value": 8.21},
                        {
                            "index_id": "calculate_parent_holder_net_profit_yoy_growth_ratio",
                            "value": -3.5,
                        },
                        {"index_id": "unknown_index", "value": 99.0},
                    ]
                },
                {
                    "indicators": [
                        {
                            "index_id": "calculate_operating_income_yoy_growth_ratio",
                            "value": "12.3",
                        }
                    ]
                },
            ]
        }
    }
    values = parse_financial_indicator_payload(payload)
    assert values["roe_weighted"] == pytest.approx(8.21)
    assert values["net_profit_yoy"] == pytest.approx(-3.5)
    assert values["revenue_yoy"] == pytest.approx(12.3)
    # unknown index ids are ignored, never guessed


def test_parse_financial_indicator_payload_empty():
    values = parse_financial_indicator_payload({"data": {"abilities": []}})
    assert values == {
        "roe_weighted": None,
        "net_profit_yoy": None,
        "revenue_yoy": None,
    }
    with pytest.raises(ValueError):
        parse_financial_indicator_payload({"nope": {}})


@pytest.fixture()
def store(tmp_path):
    with DuckDBStore(tmp_path / "test.duckdb") as store:
        store.initialize()
        yield store


def test_valuation_and_fundamentals_frames_persist_roundtrip(store):
    vframe = valuation_frame(
        parse_valuation_items(_valuation_payload()), as_of=date(2026, 10, 22)
    )
    written = store.write_dataframe(
        "valuation_snapshots", vframe, ["thscode", "as_of_date", "source"]
    )
    assert written == 2

    fframe = fundamentals_frame(
        [
            {
                "thscode": "600000.SH",
                "report_period": "2026-Q2",
                "roe_weighted": 8.21,
                "net_profit_yoy": -3.5,
                "revenue_yoy": 12.3,
            },
            {"thscode": "", "report_period": "2026-Q2"},  # dropped
        ],
        as_of=date(2026, 10, 22),
    )
    assert len(fframe) == 1
    store.write_dataframe(
        "fundamentals_snapshots",
        fframe,
        ["thscode", "report_period", "as_of_date", "source"],
    )

    inputs = build_factor_inputs(store, as_of=date(2026, 10, 22))
    assert inputs.valuations["600000.SH"]["pe_ttm"] == pytest.approx(5.2)
    assert inputs.fundamentals["600000.SH"]["roe_weighted"] == pytest.approx(8.21)
    assert "000001.SZ" in inputs.valuations


def test_as_of_visibility_adversarial_future_query(store):
    """查询未来日期之前的可见性：快照晚于查询日时绝不可见（对抗测试）。"""

    visible_from = date(2026, 10, 20)
    store.write_dataframe(
        "valuation_snapshots",
        valuation_frame(
            parse_valuation_items(_valuation_payload()), as_of=visible_from
        ),
        ["thscode", "as_of_date", "source"],
    )
    store.write_dataframe(
        "fundamentals_snapshots",
        fundamentals_frame(
            [
                {
                    "thscode": "600000.SH",
                    "report_period": "2026-Q2",
                    "roe_weighted": 8.21,
                },
                {
                    "thscode": "600000.SH",
                    "report_period": "2026-Q3",
                    "roe_weighted": 9.9,
                },
            ],
            as_of=visible_from,
        ),
        ["thscode", "report_period", "as_of_date", "source"],
    )
    # Query the day BEFORE the snapshot became visible: nothing may leak.
    past = build_factor_inputs(store, as_of=date(2026, 10, 19))
    assert past.valuations == {}
    assert past.fundamentals == {}

    # Query on/after the visible day: latest report period wins.
    now = build_factor_inputs(store, as_of=date(2026, 10, 22))
    assert now.fundamentals["600000.SH"]["report_period"] == "2026-Q3"
    assert now.fundamentals["600000.SH"]["roe_weighted"] == pytest.approx(9.9)

    # A future-dated row must be filtered by the store query, not returned.
    future = fundamentals_frame(
        [{"thscode": "600000.SH", "report_period": "2027-Q1", "roe_weighted": 1.0}],
        as_of=date(2027, 1, 1),
    )
    store.write_dataframe(
        "fundamentals_snapshots",
        future,
        ["thscode", "report_period", "as_of_date", "source"],
    )
    assert (
        store.read_latest_fundamentals(date(2026, 10, 22))["600000.SH"]["report_period"]
        == "2026-Q3"
    )


def test_build_factor_inputs_fundamentals_source_override(store):
    """选项 B：估值走 hithink 首见源，财报显式选 PIT 重述源，绝不混源。"""
    from panfeng.factors.pit_calendar import PIT_SOURCE, disclosure_date

    store.write_dataframe(
        "valuation_snapshots",
        valuation_frame(
            parse_valuation_items(_valuation_payload()), as_of=date(2026, 10, 22)
        ),
        ["thscode", "as_of_date", "source"],
    )
    # PIT 行：2025 年报，法定最晚披露日为次年 04-30。
    store.write_dataframe(
        "fundamentals_snapshots",
        fundamentals_frame(
            [
                {
                    "thscode": "600000.SH",
                    "report_period": "2025-4",
                    "roe_weighted": 9.1,
                }
            ],
            as_of=disclosure_date("2025-4"),
            source=PIT_SOURCE,
        ),
        ["thscode", "report_period", "as_of_date", "source"],
    )

    # 默认（hithink 首见源）：财报查不到 PIT 行，估值不受影响。
    default_inputs = build_factor_inputs(store, as_of=date(2026, 10, 22))
    assert default_inputs.fundamentals == {}
    assert "600000.SH" in default_inputs.valuations

    # 法定披露日之前：显式选 PIT 源也不可见（无未来函数）。
    before = build_factor_inputs(
        store,
        as_of=date(2026, 4, 29),
        fundamentals_source=PIT_SOURCE,
    )
    assert before.fundamentals == {}

    # 法定披露日当天起：显式选 PIT 源可见，且估值仍走首见源。
    after = build_factor_inputs(
        store, as_of=date(2026, 10, 22), fundamentals_source=PIT_SOURCE
    )
    assert after.fundamentals["600000.SH"]["roe_weighted"] == pytest.approx(9.1)
    assert "600000.SH" in after.valuations


def test_build_factor_inputs_rejects_future_rows_from_broken_store():
    """Defense in depth: if a buggy store leaks a future row, refuse to use it."""

    class LeakyStore:
        def read_latest_valuations(self, as_of, *, source="hithink"):
            return {"600000.SH": {"as_of_date": date(2027, 1, 1), "pe_ttm": 1.0}}

        def read_latest_fundamentals(self, as_of, *, source="hithink"):
            return {}

    with pytest.raises(ValueError, match="as-of visibility"):
        build_factor_inputs(LeakyStore(), as_of=date(2026, 10, 22))

    class LeakyFundamentalsStore:
        def read_latest_valuations(self, as_of, *, source="hithink"):
            return {}

        def read_latest_fundamentals(self, as_of, *, source="hithink"):
            return {
                "600000.SH": {
                    "as_of_date": date(2027, 1, 1),
                    "report_period": "2027-Q1",
                    "roe_weighted": 1.0,
                }
            }

    with pytest.raises(ValueError, match="as-of visibility"):
        build_factor_inputs(LeakyFundamentalsStore(), as_of=date(2026, 10, 22))
