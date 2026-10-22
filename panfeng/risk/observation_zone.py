"""Materialise MA-touch observation zones from frozen signal-input rows.

TODO.md:426 — 触及 MA5 / MA20 只能形成显式观察区条目，不能自动生成买单。
本模块只做呈现层物化：每条目自带 ``no_auto_buy: true``，决策链上没有任何
消费方读取该区块；观察区永远不是触发器。

「触及」是定义性判据而非调参阈值：当日最低价到达或跌破均线水平
（``low <= ma``）。行内没有 ``high`` 字段（真实冻结样本核实），因此不使用
日内区间穿越口径，也不臆造阈值。「平台」概念在当前管线中不存在，本模块
从不产出 platform 观察区——这是如实划出的限制，不是静默省略。

fail-closed：缺 code / low / 均线、值非有限或均线非正的行，按均线逐条跳过，
不补值、不猜测。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
from typing import Any

_BASIS_FIELDS: tuple[tuple[str, str], ...] = (("ma5", "ma5"), ("ma20", "ma20"))


def materialise_observation_zones(
    rows: Sequence[object] | None,
    *,
    trade_date: str,
) -> tuple[dict[str, Any], ...]:
    """Return explicit observation-zone entries for every touched MA level."""

    zones: list[dict[str, Any]] = []
    if not isinstance(rows, list):
        return tuple(zones)
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        code = row.get("code")
        low = _finite(row.get("low"))
        close = _finite(row.get("close"))
        if not isinstance(code, str) or not code.strip() or low is None:
            continue
        for field, basis in _BASIS_FIELDS:
            ma = _finite(row.get(field))
            if ma is None or ma <= 0:
                continue
            if low > ma:
                # 当日最低价没有到达均线水平：未触及，不出条目。
                continue
            zones.append(
                {
                    "symbol": code,
                    "trade_date": trade_date,
                    "zone_basis": basis,
                    "ma_value": ma,
                    "day_low": low,
                    "close": close,
                    "close_above_ma": None if close is None else close >= ma,
                    "no_auto_buy": True,
                    "note": "algorithmic observation zone, not a buy trigger",
                }
            )
    return tuple(zones)


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None
