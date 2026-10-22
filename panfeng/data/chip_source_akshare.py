"""可追溯的 AKShare 筹码来源适配器（``stock_cyq_em``，P2-3）。

纪律与 ``panfeng.data.chip_distribution`` 一致，但来源不同：

- **原始响应先于任何标准化落盘**。接口返回的字节先经 :class:`RawCache` 不可变
  写入并计算 SHA-256，之后才允许解析 —— 标准化中途失败也不能让原始字节消失
  （上游成功与本地失败是两种可追溯性不同的事件，分开缓存）。
- **接口估算不是持有人成本**。``stock_cyq_em`` 返回的"平均成本/获利比例/90 成本
  区间"是上游算法的估算输出，本模块唯一允许的措辞是接口估算；任何把它解释成
  "真实持有人成本"或"主力成本"的下游用法都是伪造事实。
- **身份随记录走**。``source``/``endpoint``/``algorithm``/``algorithm_version``/
  ``adjustment_mode`` 是必填身份字段：与本库三角分布筹码（``hithink/forward``
  等）口径不同，跨口径比较由 :func:`reject_cross_caliber` 直接拒绝，不拼接趋势。
- 上游接口没有版本号，``algorithm_version`` 如实记为 ``upstream-unversioned``，
  不编造一个版本号冒充可复现性。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

import pandas as pd

from panfeng.data.raw_cache import RawCache

CHIP_SOURCE = "akshare"
CHIP_ENDPOINT = "stock_cyq_em"
CHIP_ALGORITHM = CHIP_ENDPOINT
CHIP_ALGORITHM_VERSION = "upstream-unversioned"

Fetcher = Callable[[str], "object"]


@dataclass(frozen=True)
class ChipSourceRecord:
    """一次 ``stock_cyq_em`` 观测：原始引用 + 接口估算 + 完整身份。"""

    symbol: str
    adjustment_mode: str
    data_date: str
    status: str  # "ok" | "error"
    values: Mapping[str, float | None] = field(default_factory=dict)
    raw_path: str | None = None
    raw_sha256: str | None = None
    fetched_at: datetime | None = None
    error: str | None = None

    @property
    def identity(self) -> tuple[str, str, str, str, str]:
        """口径身份：任一不同的两条记录不可比较。"""

        return (
            self.symbol,
            CHIP_SOURCE,
            CHIP_ENDPOINT,
            CHIP_ALGORITHM_VERSION,
            self.adjustment_mode,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "source": CHIP_SOURCE,
            "algorithm_or_endpoint": CHIP_ENDPOINT,
            "algorithm_version": CHIP_ALGORITHM_VERSION,
            "adjustment_mode": self.adjustment_mode,
            "data_date": self.data_date,
            "status": self.status,
            "values": dict(self.values),
            "raw_path": self.raw_path,
            "raw_sha256": self.raw_sha256,
            "fetched_at": (self.fetched_at.isoformat() if self.fetched_at else None),
            "error": self.error,
            "interpretation": "interface_estimate_not_holder_cost",
        }


def reject_cross_caliber(left: ChipSourceRecord, right: ChipSourceRecord) -> None:
    """口径不一致直接拒绝 —— 跨口径差异无法归因，不拼趋势。"""

    if left.identity != right.identity:
        raise ValueError(
            "chip source comparison requires identical identity: "
            f"{left.identity} != {right.identity}"
        )
    if left.data_date >= right.data_date:
        raise ValueError(
            "chip source comparison requires strictly earlier observation: "
            f"{left.data_date} is not before {right.data_date}"
        )


def _default_fetch(symbol: str) -> Any:
    try:
        import akshare as ak
    except ImportError as exc:  # pragma: no cover - environment-dependent
        raise RuntimeError(
            "AKShare is not installed in the active panfeng environment"
        ) from exc
    # stock_cyq_em 接受 6 位代码；thscode 形如 000426.SZ，归一化后传入。
    code = symbol.split(".", 1)[0]
    return ak.stock_cyq_em(symbol=code)


def _sha256_of(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def to_observation_row(record: ChipSourceRecord) -> dict[str, Any]:
    """把 record 摊平成 ``chip_source_observations`` 的一行。

    ``values`` 摊平成列、``raw_sha256`` 归位为 ``content_hash``——持久化层的
    列名与 record 的展示形态解耦。
    """

    row = record.to_dict()
    values = dict(row.pop("values") or {})
    row["content_hash"] = row.pop("raw_sha256")
    row["thscode"] = row.pop("symbol")
    row.update(values)
    return row


def fetch_chip_source(
    symbol: str,
    *,
    adjust: str,
    raw_cache: RawCache,
    fetch: Fetcher | None = None,
    store: Any = None,
    fetched_at: datetime | None = None,
) -> ChipSourceRecord:
    """抓取并不可变保存 ``stock_cyq_em`` 原始响应，再标准化最新一行。

    ``store``（可选）用于把原始引用连同 content hash 记入 ``raw_ingestions``，
    使证据链可从哈希反查原始路径。
    """

    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol must be a non-empty string")
    if not isinstance(adjust, str) or not adjust.strip():
        raise ValueError("adjust must be a non-empty string")
    runner = fetch or _default_fetch
    stamp = fetched_at or datetime.now(timezone.utc)
    request_key = f"{CHIP_SOURCE}:{CHIP_ENDPOINT}:{symbol}:{adjust}"

    raw_path: str | None = None
    try:
        payload = runner(symbol)
    except Exception as exc:
        failure_path = raw_cache.write(
            CHIP_SOURCE,
            CHIP_ENDPOINT,
            request_key,
            None,
            ok=False,
            error_message=str(exc),
        )
        failure_digest = _sha256_of(failure_path)
        if store is not None:
            store.record_raw_ingestion(
                str(failure_path),
                CHIP_SOURCE,
                CHIP_ENDPOINT,
                False,
                str(exc),
                content_hash=failure_digest,
            )
        return ChipSourceRecord(
            symbol=symbol,
            adjustment_mode=adjust,
            data_date="",
            status="error",
            raw_path=str(failure_path),
            raw_sha256=failure_digest,
            fetched_at=stamp,
            error=f"stock_cyq_em fetch failed: {exc}",
        )

    # 原始字节先落盘（上游成功事件），标准化失败时它仍然存在。
    # DataFrame 以 records 形式不可变记录（保持上游列名与原始数值，不做任何标准化）。
    # 持久化自身失败时返回语义化 error record，绝不让调用方两手空空。
    try:
        serialized = (
            payload.to_dict(orient="records")
            if isinstance(payload, pd.DataFrame)
            else payload
        )
        upstream_path = raw_cache.write(
            CHIP_SOURCE,
            CHIP_ENDPOINT,
            request_key,
            serialized,
            ok=True,
        )
        raw_path = str(upstream_path)
        raw_digest = _sha256_of(upstream_path)
        if store is not None:
            store.record_raw_ingestion(
                raw_path,
                CHIP_SOURCE,
                CHIP_ENDPOINT,
                True,
                content_hash=raw_digest,
            )
    except Exception as exc:
        return ChipSourceRecord(
            symbol=symbol,
            adjustment_mode=adjust,
            data_date="",
            status="error",
            raw_path=raw_path,
            raw_sha256=None,
            fetched_at=stamp,
            error=f"stock_cyq_em raw persistence failed: {exc}",
        )

    try:
        frame = _standardize(payload)
    except Exception as exc:
        raw_cache.write(
            CHIP_SOURCE,
            CHIP_ENDPOINT,
            f"{request_key}:postprocess-error",
            None,
            ok=False,
            error_message=str(exc),
        )
        return ChipSourceRecord(
            symbol=symbol,
            adjustment_mode=adjust,
            data_date="",
            status="error",
            raw_path=raw_path,
            raw_sha256=raw_digest,
            fetched_at=stamp,
            error=f"stock_cyq_em standardization failed: {exc}",
        )

    return ChipSourceRecord(
        symbol=symbol,
        adjustment_mode=adjust,
        data_date=frame["data_date"],
        status="ok",
        values=frame["values"],
        raw_path=raw_path,
        raw_sha256=raw_digest,
        fetched_at=stamp,
    )


def _standardize(payload: Any) -> dict[str, Any]:
    """把接口返回的 DataFrame 规格化为最新一行估算值（不发明缺失数据）。"""

    import pandas as pd

    if not isinstance(payload, pd.DataFrame) or payload.empty:
        raise ValueError("stock_cyq_em returned no rows")
    if "日期" not in payload.columns:
        raise ValueError("stock_cyq_em response missing columns: ['日期']")
    # 接口列名 -> 标准化字段名
    column_map = {
        "获利比例": "profit_ratio",
        "平均成本": "avg_cost",
        "90成本-低": "cost_90_low",
        "90成本-高": "cost_90_high",
        "90集中度": "concentration_90",
    }
    missing = sorted(set(column_map) - set(payload.columns))
    if missing:
        raise ValueError(f"stock_cyq_em response missing columns: {missing}")
    latest = payload.sort_values("日期").iloc[-1]
    values: dict[str, float | None] = {}
    for upstream_name, standard_name in column_map.items():
        raw_value = latest[upstream_name]
        value = float(raw_value) if pd.notna(raw_value) else None
        values[standard_name] = value
    data_date = pd.Timestamp(latest["日期"]).date().isoformat()
    return {"data_date": data_date, "values": values}


__all__ = [
    "CHIP_ALGORITHM",
    "CHIP_ALGORITHM_VERSION",
    "CHIP_ENDPOINT",
    "CHIP_SOURCE",
    "ChipSourceRecord",
    "fetch_chip_source",
    "reject_cross_caliber",
    "to_observation_row",
]
