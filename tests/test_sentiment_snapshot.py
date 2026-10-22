"""P2-5 sentiment snapshot: pool fetch, breadth metrics, sector evidence.

The pools come from the hithink CLI (``special limit-up-pool`` etc.); the
runner is injected so these tests never touch the network.  The raw responses
are persisted by ``HithinkClient`` before this layer sees them; this module
only aggregates deterministic facts (counts, ladder distribution, break rate).
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import pytest

from panfeng.data.sentiment import (
    build_sentiment_snapshot,
    sector_breadth_evidence,
)


@dataclass
class _Response:
    payload: dict


def _pool_payload(items: list[dict], total: int | None = None) -> dict:
    data: dict = {"item": items}
    if total is not None:
        data["pagination"] = {"total": total, "pages": 1, "size": 200, "page": 1}
    return {"ok": True, "data": data}


def _limit_up(n: int = 3, *, ladder: int = 1, seal: float = 1_000_000.0) -> dict:
    return {
        "thscode": f"00000{n}.SZ",
        "name": f"股票{n}",
        "continue_day_cnt": ladder,
        "continue_day_text": "首板" if ladder == 1 else f"{ladder}连板",
        "seal_money": seal,
    }


class _FakeClient:
    """记录调用并按池名回放 canned payload / 异常。"""

    def __init__(self, responses: dict[str, object]):
        self.responses = responses
        self.calls: list[list[str]] = []

    def run(self, argv: list[str], request_key: str) -> object:
        self.calls.append(argv)
        pool = argv[1]
        response = self.responses[pool]
        if isinstance(response, Exception):
            raise response
        if callable(response):
            return response()
        return response


def test_snapshot_counts_ladder_and_break_rate():
    client = _FakeClient(
        {
            "limit-up-pool": _Response(
                _pool_payload(
                    [
                        _limit_up(1, ladder=1),
                        _limit_up(2, ladder=2),
                        _limit_up(3, ladder=3),
                    ],
                    total=3,
                )
            ),
            "limit-down-pool": _Response(_pool_payload([_limit_up(1)], total=1)),
            "limit-break-pool": _Response(_pool_payload([_limit_up(1)], total=1)),
        }
    )
    snapshot = build_sentiment_snapshot(client.run, trade_date="2026-10-14")

    assert snapshot.status == "ok"
    assert snapshot.limit_up_count == 3
    assert snapshot.limit_down_count == 1
    assert snapshot.limit_break_count == 1
    # 炸板率 = 1 / (1 + 3)
    assert snapshot.break_rate_pct == pytest.approx(25.0)
    assert snapshot.max_ladder_days == 3
    assert snapshot.ladder_ge_2 == 2
    assert snapshot.ladder_ge_3 == 1
    assert snapshot.seal_money_total == pytest.approx(3_000_000.0)
    json.dumps(snapshot.to_dict(), allow_nan=False)


def test_pagination_is_followed_until_total():
    page1 = _pool_payload([_limit_up(1)], total=2)
    page2 = _pool_payload([_limit_up(2)], total=2)
    client = _FakeClient(
        {
            "limit-up-pool": _Paged([page1, page2]),
            "limit-down-pool": _Response(_pool_payload([], total=0)),
            "limit-break-pool": _Response(_pool_payload([], total=0)),
        }
    )
    snapshot = build_sentiment_snapshot(client.run, trade_date="2026-10-14")
    assert snapshot.limit_up_count == 2
    up_pages = [argv for argv in client.calls if argv[1] == "limit-up-pool"]
    assert len(up_pages) == 2


class _Paged:
    """按调用次序回放分页 payload（最后一页之后重复最后一页）。"""

    def __init__(self, payloads: list[dict]):
        self.payloads = payloads
        self._calls = 0

    def __call__(self, *args, **kwargs):
        result = _Response(self.payloads[min(self._calls, len(self.payloads) - 1)])
        self._calls += 1
        return result


def test_pool_failure_degrades_only_itself():
    client = _FakeClient(
        {
            "limit-up-pool": _Response(_pool_payload([_limit_up(1)], total=1)),
            "limit-down-pool": RuntimeError("upstream down"),
            "limit-break-pool": _Response({"ok": False, "data": {}}),
        }
    )
    snapshot = build_sentiment_snapshot(client.run, trade_date="2026-10-14")

    assert snapshot.status == "ok"  # 涨停池可用即可产出事实
    assert snapshot.limit_up_count == 1
    assert snapshot.limit_down_count is None
    assert snapshot.limit_break_count is None
    # 分母不可测 -> 炸板率 None，不是 0%
    assert snapshot.break_rate_pct is None
    assert any("limit-down-pool" in error for error in snapshot.errors)


def test_empty_break_and_up_pool_yields_none_break_rate():
    client = _FakeClient(
        {
            "limit-up-pool": _Response(_pool_payload([], total=0)),
            "limit-down-pool": _Response(_pool_payload([], total=0)),
            "limit-break-pool": _Response(_pool_payload([], total=0)),
        }
    )
    snapshot = build_sentiment_snapshot(client.run, trade_date="2026-10-14")
    assert snapshot.limit_up_count == 0
    # 分母为零：炸板率不是 0%，是 None
    assert snapshot.break_rate_pct is None
    assert snapshot.max_ladder_days == 0


def test_incomplete_pagination_fails_closed():
    # 上游 total=5 但翻页空了：差 4 家没拿到 -> fail-closed，不用 1 家冒充全量。
    client = _FakeClient(
        {
            "limit-up-pool": _Paged(
                [
                    _pool_payload([_limit_up(1)], total=5),
                    _pool_payload([], total=5),
                ]
            ),
            "limit-down-pool": _Response(_pool_payload([], total=0)),
            "limit-break-pool": _Response(_pool_payload([], total=0)),
        }
    )
    snapshot = build_sentiment_snapshot(client.run, trade_date="2026-10-14")
    assert snapshot.limit_up.status == "unknown"
    assert "incomplete pagination" in (snapshot.limit_up.error or "")
    assert snapshot.status == "unknown"


def test_sector_breadth_only_counts_mapped_symbols():
    client = _FakeClient(
        {
            "limit-up-pool": _Response(
                _pool_payload(
                    [
                        {**_limit_up(1), "thscode": "000001.SZ", "continue_day_cnt": 3},
                        {**_limit_up(2), "thscode": "600000.SH", "continue_day_cnt": 1},
                    ],
                    total=2,
                )
            ),
            "limit-down-pool": _Response(
                _pool_payload([{**_limit_up(1), "thscode": "000002.SZ"}], total=1)
            ),
            "limit-break-pool": _Response(
                _pool_payload([{**_limit_up(1), "thscode": "000001.SZ"}], total=1)
            ),
        }
    )
    snapshot = build_sentiment_snapshot(client.run, trade_date="2026-10-14")
    mapping = {"000001.SZ": "sector:tech", "600000.SH": "sector:finance"}

    tech = sector_breadth_evidence(
        snapshot, sector_by_symbol=mapping, sector_id="sector:tech"
    )
    assert "limit_up:sector:tech:1" in tech
    assert "limit_up:sector:tech:000001.SZ" in tech
    assert "max_ladder:sector:tech:3" in tech
    assert "limit_break:sector:tech:1" in tech
    # 未映射标的（000002.SZ 属于未知板块）不进 tech 的证据
    assert not any("000002.SZ" in item for item in tech)

    # 板块没有标的：池可用时"0 家"是真实事实，不是缺席
    empty = sector_breadth_evidence(
        snapshot, sector_by_symbol=mapping, sector_id="sector:empty"
    )
    assert "break_rate_pct:33.33" in empty
    assert "limit_up:sector:empty:0" in empty
    assert "max_ladder:sector:empty" not in empty
