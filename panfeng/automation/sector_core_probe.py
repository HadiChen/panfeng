"""Point-in-time derivation of same-sector core probe symbols.

11-05 板块换血后，每个板块在 ``core_symbols_by_sector`` 里只有一只票，而它
正是 watchlist 中被评估的那只；``signal_input`` 按 ``core_code != code`` 排除
自身后 ``core_probes`` 恒空，``BREAKOUT_FOLLOW`` 的 required ``sector_sync``
因此永远 ``unknown``。11-28 只扩了抓取范围，没解决消费端恒空。

这里从真实的 ``sector_memberships`` 派生同板块代表股：取截至当日的最新成分
快照，按截至当日最新交易日的成交额排序，排除被评估标的与显式排除集合。
不写死代码、不猜数据；缺表或缺成交一律 fail-closed 返回空集。
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import date

from panfeng.storage.duckdb_store import DuckDBStore

DEFAULT_CORE_PROBE_LIMIT = 2

_REQUIRED_TABLES = ("sector_memberships", "daily_bars")


def _table_exists(store: DuckDBStore, name: str) -> bool:
    row = store.connection.execute(
        "SELECT COUNT(*) FROM information_schema.tables "
        "WHERE table_name = ? AND table_schema = 'main'",
        [name],
    ).fetchone()
    return row is not None and bool(row[0])


def select_sector_core_probes(
    store: DuckDBStore,
    *,
    sector_codes: Sequence[str],
    excluded_codes: Collection[str],
    as_of: date,
    limit: int = DEFAULT_CORE_PROBE_LIMIT,
) -> dict[str, tuple[str, ...]]:
    """Pick the most liquid non-excluded members of each sector as core probes.

    ``as_of`` bounds both the membership snapshot and the daily bar used for
    ranking, so the choice never sees future information. Only symbols with a
    strictly positive turnover are eligible: a suspended name is not evidence
    of intraday synchronization.
    """

    sectors = tuple(dict.fromkeys(code for code in sector_codes if code))
    if not sectors or limit <= 0:
        return {}
    if not all(_table_exists(store, name) for name in _REQUIRED_TABLES):
        return {}

    placeholders = ",".join("?" for _ in sectors)
    sql = f"""
        WITH member_date AS (
            SELECT sector_code, MAX(as_of_date) AS d
            FROM sector_memberships
            WHERE sector_code IN ({placeholders}) AND as_of_date <= ?
            GROUP BY 1
        ), bar_date AS (
            SELECT thscode, MAX(trade_date) AS d
            FROM daily_bars
            WHERE trade_date <= ?
            GROUP BY 1
        )
        SELECT m.sector_code, m.thscode, MAX(b.turnover) AS turnover
        FROM sector_memberships m
        JOIN member_date md
          ON md.sector_code = m.sector_code AND md.d = m.as_of_date
        LEFT JOIN bar_date bd ON bd.thscode = m.thscode
        LEFT JOIN daily_bars b
          ON b.thscode = bd.thscode AND b.trade_date = bd.d
        WHERE m.sector_type = 'industry'
        GROUP BY 1, 2
    """
    rows = store.connection.execute(sql, [*sectors, as_of, as_of]).fetchall()

    excluded = set(excluded_codes)
    ranked: dict[str, list[tuple[float, str]]] = {}
    for sector, code, turnover in rows:
        if not isinstance(code, str) or code in excluded:
            continue
        try:
            value = float(turnover)
        except (TypeError, ValueError):
            continue
        if value <= 0:
            continue
        ranked.setdefault(str(sector), []).append((-value, code))
    return {
        sector: tuple(code for _, code in sorted(items)[:limit])
        for sector, items in ranked.items()
        if items
    }


__all__ = ["DEFAULT_CORE_PROBE_LIMIT", "select_sector_core_probes"]
