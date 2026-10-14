"""情绪面快照（P2-5）：涨停池/跌停池/炸板池 → 宽度、梯队、炸板率。

纪律：

- **原始响应由 :class:`~panfeng.data.hithink.HithinkClient` 不可变落盘**，本模块
  只做确定性聚合；任何一池失败只让该池的读数变 ``None``（unknown），绝不让
  其余两池"补位"出数字。
- 指标全部是**事实计数**（家数、连板分布、封单合计、炸板率），不是结论：
  "梯队断层"、"情绪冰点"这类判断由研究层/下游做，这里只供数。
- 炸板率 = 炸板家数 / (炸板 + 涨停)。分母为零或任一池不可用时是 ``None``
  —— "没测过" 不是 0%。
- 板块级 breadth（:func:`sector_breadth_evidence`）只统计**显式映射**到该板块
  的标的：单票上涨在板块宽度里只是 1 家，永远升格不成主线。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

SENTIMENT_ALGORITHM = "hithink_special_pool_breadth"
SENTIMENT_ALGORITHM_VERSION = "1.0.0"

POOL_COMMANDS = {
    "limit_up": "limit-up-pool",
    "limit_down": "limit-down-pool",
    "limit_break": "limit-break-pool",
}

#: 单池最大翻页数：超过说明上游分页异常，fail-closed 而不是死循环。
MAX_PAGES = 20
PAGE_SIZE = 200

PoolRunner = Callable[[list[str], str], Any]  # HithinkClient.run 兼容签名


@dataclass(frozen=True)
class PoolResult:
    pool: str
    status: str  # "ok" | "unknown"
    items: tuple[dict[str, Any], ...] = ()
    total: int | None = None
    error: str | None = None


@dataclass(frozen=True)
class SentimentSnapshot:
    trade_date: str
    limit_up: PoolResult
    limit_down: PoolResult
    limit_break: PoolResult
    limit_up_count: int | None = None
    limit_down_count: int | None = None
    limit_break_count: int | None = None
    break_rate_pct: float | None = None
    max_ladder_days: int | None = None
    ladder_ge_2: int | None = None
    ladder_ge_3: int | None = None
    seal_money_total: float | None = None
    status: str = "unknown"
    algorithm: str = SENTIMENT_ALGORITHM
    algorithm_version: str = SENTIMENT_ALGORITHM_VERSION
    errors: tuple[str, ...] = field(default=())

    def to_dict(self) -> dict[str, Any]:
        return {
            "algorithm": self.algorithm,
            "algorithm_version": self.algorithm_version,
            "trade_date": self.trade_date,
            "status": self.status,
            "limit_up_count": self.limit_up_count,
            "limit_down_count": self.limit_down_count,
            "limit_break_count": self.limit_break_count,
            "break_rate_pct": self.break_rate_pct,
            "max_ladder_days": self.max_ladder_days,
            "ladder_ge_2": self.ladder_ge_2,
            "ladder_ge_3": self.ladder_ge_3,
            "seal_money_total": self.seal_money_total,
            "errors": list(self.errors),
            "pools": {
                name: {
                    "status": pool.status,
                    "total": pool.total,
                    "error": pool.error,
                    "items": list(pool.items),
                }
                for name, pool in (
                    ("limit_up", self.limit_up),
                    ("limit_down", self.limit_down),
                    ("limit_break", self.limit_break),
                )
            },
        }


def _fetch_pool(
    run: PoolRunner, *, command: str, pool: str, date_ms: int | None
) -> PoolResult:
    items: list[dict[str, Any]] = []
    total: int | None = None
    page = 1
    while page <= MAX_PAGES:
        argv = ["special", command, "--size", str(PAGE_SIZE), "--page", str(page)]
        if date_ms is not None:
            argv.extend(["--date-ms", str(date_ms)])
        request_key = f"hithink:{command}:{date_ms}:{page}"
        try:
            response = run(argv, request_key)
        except Exception as exc:
            return PoolResult(
                pool=pool, status="unknown", error=f"{command} failed: {exc}"
            )
        payload = getattr(response, "payload", None)
        if not isinstance(payload, Mapping):
            return PoolResult(
                pool=pool, status="unknown", error=f"{command} bad payload"
            )
        if payload.get("ok") is not True:
            return PoolResult(
                pool=pool, status="unknown", error=f"{command} not ok upstream"
            )
        data = payload.get("data")
        if not isinstance(data, Mapping):
            return PoolResult(pool=pool, status="unknown", error=f"{command} no data")
        page_items = data.get("item")
        if not isinstance(page_items, list):
            page_items = []
        items.extend(dict(item) for item in page_items if isinstance(item, Mapping))
        pagination = data.get("pagination")
        if isinstance(pagination, Mapping):
            raw_total = pagination.get("total")
            if isinstance(raw_total, bool) or not isinstance(
                raw_total, (int, float, str)
            ):
                total = None
            else:
                try:
                    total = int(raw_total)
                except (TypeError, ValueError):
                    total = None
        if total is None or len(items) >= total or not page_items:
            break
        page += 1
    if total is not None and len(items) < total:
        return PoolResult(
            pool=pool,
            status="unknown",
            items=tuple(items),
            total=total,
            error=f"{command} incomplete pagination: {len(items)} of {total}",
        )
    return PoolResult(pool=pool, status="ok", items=tuple(items), total=len(items))


def _ladder(item: Mapping[str, Any]) -> int:
    value = item.get("continue_day_cnt")
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return 1
    return value


def build_sentiment_snapshot(
    run: PoolRunner,
    *,
    trade_date: str,
    date_ms: int | None = None,
) -> SentimentSnapshot:
    """拉三池并聚合宽度/梯队/炸板率；任一池失败只降级自身读数。"""

    if not isinstance(trade_date, str) or not trade_date.strip():
        raise ValueError("trade_date must be a non-empty string")
    pools = {
        name: _fetch_pool(run, command=command, pool=name, date_ms=date_ms)
        for name, command in POOL_COMMANDS.items()
    }
    errors = tuple(
        f"{name}: {pool.error}" for name, pool in pools.items() if pool.error
    )

    def count(pool: PoolResult) -> int | None:
        return pool.total if pool.status == "ok" else None

    limit_up, limit_down, limit_break = (
        pools["limit_up"],
        pools["limit_down"],
        pools["limit_break"],
    )
    up_count, down_count, break_count = (
        count(limit_up),
        count(limit_down),
        count(limit_break),
    )
    break_rate: float | None = None
    if up_count is not None and break_count is not None and up_count + break_count > 0:
        break_rate = break_count / (up_count + break_count) * 100.0

    if limit_up.status == "ok":
        ladders = [_ladder(item) for item in limit_up.items]
        max_ladder = max(ladders) if ladders else 0
        seal_total = sum(
            float(item["seal_money"])
            for item in limit_up.items
            if isinstance(item.get("seal_money"), (int, float))
        )
    else:
        max_ladder = None
        seal_total = None
    ladder_ge_2 = (
        sum(1 for value in ladders if value >= 2) if limit_up.status == "ok" else None
    )
    ladder_ge_3 = (
        sum(1 for value in ladders if value >= 3) if limit_up.status == "ok" else None
    )

    status = "ok" if limit_up.status == "ok" else "unknown"
    return SentimentSnapshot(
        trade_date=trade_date,
        limit_up=limit_up,
        limit_down=limit_down,
        limit_break=limit_break,
        limit_up_count=up_count,
        limit_down_count=down_count,
        limit_break_count=break_count,
        break_rate_pct=break_rate,
        max_ladder_days=max_ladder,
        ladder_ge_2=ladder_ge_2,
        ladder_ge_3=ladder_ge_3,
        seal_money_total=seal_total,
        status=status,
        errors=errors,
    )


def sector_breadth_evidence(
    snapshot: SentimentSnapshot,
    *,
    sector_by_symbol: Mapping[str, str],
    sector_id: str,
) -> tuple[str, ...]:
    """把市场快照投影成单个板块的 breadth 证据串（fail-closed）。

    只统计显式映射到 ``sector_id`` 的标的；池不可用时该池证据缺席。池可用而
    板块内 0 家是**真实事实**（"没有涨停"），照常计数 —— 单票上涨在板块宽度
    里只是 1 家，永远升格不成主线。
    """

    evidence: list[str] = []
    for name, pool in (
        ("limit_up", snapshot.limit_up),
        ("limit_down", snapshot.limit_down),
        ("limit_break", snapshot.limit_break),
    ):
        if pool.status != "ok":
            continue
        members = sorted(
            str(item["thscode"])
            for item in pool.items
            if isinstance(item.get("thscode"), str)
            and sector_by_symbol.get(str(item["thscode"])) == sector_id
        )
        evidence.append(f"{name}:{sector_id}:{len(members)}")
        for symbol in members:
            evidence.append(f"{name}:{sector_id}:{symbol}")
    if snapshot.limit_up.status == "ok":
        sector_ladders = [
            _ladder(item)
            for item in snapshot.limit_up.items
            if isinstance(item.get("thscode"), str)
            and sector_by_symbol.get(str(item["thscode"])) == sector_id
        ]
        if sector_ladders:
            evidence.append(f"max_ladder:{sector_id}:{max(sector_ladders)}")
    if snapshot.break_rate_pct is not None:
        evidence.append(f"break_rate_pct:{snapshot.break_rate_pct:.2f}")
    return tuple(evidence)


__all__ = [
    "MAX_PAGES",
    "POOL_COMMANDS",
    "PoolResult",
    "SENTIMENT_ALGORITHM",
    "SENTIMENT_ALGORITHM_VERSION",
    "SentimentSnapshot",
    "build_sentiment_snapshot",
    "sector_breadth_evidence",
]
