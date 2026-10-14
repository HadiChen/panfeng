"""P2-3 residual: the AKShare ``stock_cyq_em`` chip source adapter.

Pins the traceability contract: raw response persisted immutably (with SHA-256)
*before* standardization, identity fields travel with the record, cross-caliber
comparison is rejected, and nothing in the record can be read as a "main cost".
The fetcher is injected so the tests never touch the network.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from panfeng.data.chip_source_akshare import (
    ChipSourceRecord,
    fetch_chip_source,
    reject_cross_caliber,
)
from panfeng.data.raw_cache import RawCache


def _payload() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "日期": ["2026-10-09", "2026-10-12", "2026-10-13"],
            "获利比例": [0.42, 0.51, 0.55],
            "平均成本": [11.2, 11.1, 11.05],
            "90成本-低": [9.8, 9.9, 10.0],
            "90成本-高": [12.6, 12.5, 12.4],
            "90集中度": [0.12, 0.11, 0.10],
        }
    )


def _record(tmp_path, fetch=None, adjust: str = "qfq") -> ChipSourceRecord:
    return fetch_chip_source(
        "000426.SZ",
        adjust=adjust,
        raw_cache=RawCache(tmp_path / "raw"),
        fetch=fetch or (lambda symbol: _payload()),
    )


def test_raw_response_persisted_before_standardization(tmp_path):
    record = _record(tmp_path)
    assert record.status == "ok"
    # 原始引用与哈希随记录走
    assert record.raw_path is not None
    raw_bytes = (tmp_path / "raw").rglob("*.json")
    envelope_files = list(raw_bytes)
    assert envelope_files
    written = Path(envelope_files[0])
    assert record.raw_sha256 == hashlib.sha256(written.read_bytes()).hexdigest()
    envelope = json.loads(written.read_text(encoding="utf-8"))
    assert envelope["ok"] is True
    # 上游载荷先于标准化存在：envelope 里是上游原始列名的 records，不是标准化结果
    assert isinstance(envelope["payload"], list)
    assert "日期" in envelope["payload"][0]
    assert "获利比例" in envelope["payload"][0]


def test_standardized_record_carries_identity_and_estimates(tmp_path):
    record = _record(tmp_path)
    payload = record.to_dict()
    assert payload["source"] == "akshare"
    assert payload["algorithm_or_endpoint"] == "stock_cyq_em"
    assert payload["algorithm_version"] == "upstream-unversioned"
    assert payload["data_date"] == "2026-10-13"
    assert payload["values"]["avg_cost"] == pytest.approx(11.05)
    assert payload["values"]["profit_ratio"] == pytest.approx(0.55)
    # 明确标注：接口估算，不是持有人成本
    assert payload["interpretation"] == "interface_estimate_not_holder_cost"
    assert "主力成本" not in str(payload)


def test_standardization_failure_keeps_upstream_bytes(tmp_path):
    def broken(_symbol: str) -> pd.DataFrame:
        return pd.DataFrame({"wrong": [1]})

    record = _record(tmp_path, fetch=broken)
    assert record.status == "error"
    assert "standardization failed" in (record.error or "")
    # 上游成功事件的原始字节没有消失
    assert record.raw_path is not None
    assert Path(record.raw_path).is_file()


def test_fetch_failure_is_recorded_not_invented(tmp_path):
    def failing(_symbol: str) -> pd.DataFrame:
        raise RuntimeError("upstream down")

    record = _record(tmp_path, fetch=failing)
    assert record.status == "error"
    assert "upstream down" in (record.error or "")
    assert record.values == {}


def test_cross_caliber_comparison_is_rejected(tmp_path):
    left = _record(tmp_path, adjust="qfq")
    right = _record(tmp_path, adjust="none")
    with pytest.raises(ValueError, match="identity"):
        reject_cross_caliber(left, right)


def test_time_discontinuous_comparison_is_rejected(tmp_path):
    left = ChipSourceRecord(
        symbol="000426.SZ",
        adjustment_mode="qfq",
        data_date="2026-10-13",
        status="ok",
    )
    right = ChipSourceRecord(
        symbol="000426.SZ",
        adjustment_mode="qfq",
        data_date="2026-10-13",
        status="ok",
    )
    with pytest.raises(ValueError, match="strictly earlier"):
        reject_cross_caliber(left, right)
