"""Rotation family Task 2: ETF metadata / curated map / bars — honesty gates."""

from __future__ import annotations

from datetime import date

import pytest

from panfeng.rotation.etf import (
    EtfIngestBlockedError,
    etf_meta_frame,
    industry_etf_map_frame,
    ingest_etf_daily_bars,
    parse_curated_industry_etf_map,
    parse_fund_profiles,
)


def _profile_payload() -> dict:
    return {
        "ok": True,
        "command": "fund.profile",
        "data": {
            "item": [
                {
                    "thscode": "512880.SH",
                    "ticker": "512880",
                    "fund_name": "证券ETF国泰",
                    "estab_date": 1469462400000,
                    "mgmt_name": "国泰基金管理有限公司",
                    "fund_scale": 56769395221.05,
                    "unit_nav": 0.9987,
                }
            ]
        },
    }


def test_parse_fund_profiles_reads_real_fields():
    profiles = parse_fund_profiles(_profile_payload())
    assert len(profiles) == 1
    profile = profiles[0]
    assert profile.thscode == "512880.SH"
    assert profile.name == "证券ETF国泰"
    assert profile.fund_company == "国泰基金管理有限公司"
    assert profile.list_date == date(2016, 7, 26)  # 1469462400000 = 上海时区零点
    assert profile.fund_scale == pytest.approx(56769395221.05)
    # fund.profile 没有跟踪指数字段：profile 不携带 tracking index
    assert not hasattr(profile, "tracking_index")


def test_fund_profile_missing_keys_blocks():
    with pytest.raises(EtfIngestBlockedError):
        parse_fund_profiles({"data": {"item": [{"thscode": "512880.SH"}]}})
    with pytest.raises(EtfIngestBlockedError):
        parse_fund_profiles({"data": {}})


def test_etf_meta_rejects_unresolved_fund_type():
    frame, rejected = etf_meta_frame(
        parse_fund_profiles(_profile_payload()), fund_types={}
    )
    assert frame.empty
    assert rejected == (("512880.SH", "fund_type_unresolved"),)


def test_etf_meta_accepts_resolved_fund_type():
    frame, rejected = etf_meta_frame(
        parse_fund_profiles(_profile_payload()),
        fund_types={"512880.SH": "industry"},
    )
    assert rejected == ()
    row = frame.iloc[0]
    assert row["fund_type"] == "industry"
    assert bool(row["is_t0"]) is False  # A 股现货 ETF 均 T+1
    assert row["tracking_index"] is None  # 无源，不伪造


def test_curated_map_parsing_rejects_bad_rows():
    rows, rejected = parse_curated_industry_etf_map(
        {
            "mappings": [
                {
                    "industry_thscode": "881157.TI",
                    "etf_thscode": "512880.SH",
                    "confidence": "high",
                    "manually_verified": True,
                    "note": "人工核对",
                },
                {"industry_thscode": "", "etf_thscode": "512000.SH"},
                {
                    "industry_thscode": "881001.TI",
                    "etf_thscode": "512000.SH",
                    "confidence": "maybe",
                },
            ]
        }
    )
    assert len(rows) == 1
    assert rows[0]["manually_verified"] is True
    assert "row:1:missing_codes" in rejected
    assert any(item.startswith("row:2:bad_confidence") for item in rejected)


def test_industry_etf_map_gates_unknown_codes():
    rows, _ = parse_curated_industry_etf_map(
        {
            "mappings": [
                {
                    "industry_thscode": "881157.TI",
                    "etf_thscode": "512880.SH",
                    "confidence": "high",
                }
            ]
        }
    )
    frame, rejected = industry_etf_map_frame(
        rows,
        known_industries={"881157.TI": "证券"},
        known_etfs={"512880.SH": "证券ETF"},
    )
    assert rejected == ()
    assert frame.iloc[0]["manually_verified"] == False  # noqa: E712 未人工核实的映射不得冒充已核实

    frame2, rejected2 = industry_etf_map_frame(
        rows, known_industries={"881001.TI": "x"}, known_etfs={"512880.SH": "y"}
    )
    assert frame2.empty
    assert rejected2 == ("unknown_industry:881157.TI",)


class _FakeResponse:
    def __init__(self, payload):
        self.payload = payload


class _FakeClient:
    def __init__(self, payload):
        self.payload = payload

    def run(self, argv, key):  # noqa: ARG002
        return _FakeResponse(self.payload)


class _FakeStore:
    def __init__(self):
        self.writes: list[tuple[str, object, tuple[str, ...]]] = []

    def write_dataframe(self, table, frame, keys):
        self.writes.append((table, frame, keys))
        return len(frame)


def test_ingest_etf_bars_records_failures_without_fabrication():
    payload = {
        "data": {
            "item": [
                {
                    "thscode": "512880.SH",
                    "date_ms": 1767830400000,  # 2026-01-08 Asia/Shanghai
                    "open": 1.0,
                    "high": 1.01,
                    "low": 0.99,
                    "close": 1.005,
                    "volume": 1000.0,
                    "turnover": 1000.0,
                }
            ]
        }
    }
    store = _FakeStore()
    report = ingest_etf_daily_bars(
        _FakeClient(payload),
        store,
        ["512880.SH"],
        trade_start=date(2026, 1, 1),
        trade_end=date(2026, 1, 31),
        date_ms=lambda day: 0,
    )
    assert report.persisted == 1
    assert report.rejected == ()
    assert store.writes[0][0] == "fund_daily_bars"
