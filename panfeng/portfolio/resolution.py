"""Resolve a persisted real account into the inputs the v2 pipeline consumes.

The ledger already replayed a real broker account; what was missing was the
bridge that turns it into ``portfolio_snapshot`` + ``budget_context`` +
``budget_policy`` at *decision* time.  Three properties are deliberate:

* T+1 is evaluated at the decision time, not at the account's ``snapshot_at``.
  A lot bought on the snapshot session is locked when the snapshot was taken and
  sellable on the next session, and only the decision time knows that.
* The calendar date comes from Asia/Shanghai.  A preopen run is frequently the
  previous UTC day, so reading ``as_of.date()`` directly would hold lots locked
  for one extra session.
* The budget exposure baseline is mark-to-market (latest local close up to the
  decision date × quantity, 2026-12-30), falling back to lot cost (``lot.price
  * quantity``) when a held symbol has no local bar yet, so exposure tracks the
  same ``total_equity`` base as the ratio-derived caps.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field as dataclass_field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import Any

from panfeng.data.time_context import MARKET_TZ, TradingCalendar
from panfeng.storage.duckdb_store import load_suspension_calendar

from .account import (
    ImportedAccountSnapshot,
    import_account_snapshot,
    load_account_payload,
)
from .budget import BudgetContext, BudgetPolicy
from .ledger import LotLedger, PortfolioSnapshot

_UNKNOWN_SECTOR = "unknown"
_SESSIONS = ("preopen", "intraday", "close")
_ZERO = Decimal("0")
_REQUIRED_POLICY_KEYS = (
    "symbol_cap_ratio",
    "strategy_cap_ratio",
    "sector_cap_ratio",
    "correlation_cap_ratio",
)
_LEGACY_POLICY_KEYS = ("symbol_cap", "strategy_cap", "sector_cap", "correlation_cap")
_OPTIONAL_POLICY_KEYS = (
    "hard_risk_cash_reserve",
    "buy_fee_rate",
    "buy_fee_minimum",
    "sell_fee_rate",
    "slippage_rate",
    "liquidity_participation_rate",
)
_BINDING_KEYS = ("account_id", "budget_policy")
_BINDING_OPTIONAL_KEYS = (
    "max_staleness_sessions",
    "correlation_groups",
    "drawdown_circuit_breaker",
)
# A real account snapshot is a point-in-time reconciliation input, not a live
# feed: the system never connects to a broker, so holdings drift away from the
# snapshot the moment the user trades.  Beyond this many trading sessions the
# snapshot can no longer be trusted to size buys or report sellable lots without
# pointing at phantom cash or phantom shares, so the binding degrades to
# research mode instead of grounding decisions on stale data.  Five sessions is
# roughly one trading week of grace.
_DEFAULT_MAX_STALENESS_SESSIONS = 5


@dataclass(frozen=True)
class PortfolioBinding:
    """The configured real-account binding for an automation run."""

    account_id: str
    budget_policy: BudgetPolicy
    sector_by_symbol: Mapping[str, str]
    # 相关性分组的解析结果（symbol → 组 id）。2026-10-12 口径决策：显式分组
    # 优先、板块指数兜底、unknown 收尾——correlation_cap 不再退化为第二单票上限。
    # 2026-12-30 修订：取消板块指数兜底。兜底让 correlation_cap 与 sector_cap
    # 落在同一个桶上（20% 永远先于 40% 生效，40% 那档成为摆设），属于同一风险源
    # 重复配置。现在只有显式 correlation_groups 里的标的才受相关性帽约束，其余
    # 跳过该档。
    correlation_by_symbol: Mapping[str, str] = dataclass_field(default_factory=dict)
    # How many trading sessions may pass between the snapshot and the decision
    # time before the binding refuses to ground decisions.  See the module
    # constant above for why this exists and why the default is five.
    max_staleness_sessions: int = _DEFAULT_MAX_STALENESS_SESSIONS
    # 回撤熔断（2026-12 口径）：权益自峰值回撤达到 DRAWDOWN_HALT_RATIO 时停止新开仓，
    # 只允许卖出/止损。默认关闭（观测为主）；打开后由 paper round 对买单拒绝。
    drawdown_circuit_breaker: bool = False

    def correlation_bucket(self, symbol: str) -> str | None:
        """相关性桶：只在显式 ``correlation_groups`` 声明时存在（不再按板块兜底）。"""

        return self.correlation_by_symbol.get(symbol)

    def __post_init__(self) -> None:
        _validate_account_id(self.account_id)
        if not isinstance(self.budget_policy, BudgetPolicy):
            raise ValueError("budget_policy must be a BudgetPolicy")
        if not isinstance(self.sector_by_symbol, Mapping):
            raise ValueError("sector_by_symbol must be a mapping")
        for symbol, sector in self.sector_by_symbol.items():
            if not isinstance(symbol, str) or not isinstance(sector, str):
                raise ValueError("sector_by_symbol must map strings to strings")
        if not isinstance(self.correlation_by_symbol, Mapping):
            raise ValueError("correlation_by_symbol must be a mapping")
        for symbol, group in self.correlation_by_symbol.items():
            if not isinstance(symbol, str) or not isinstance(group, str):
                raise ValueError("correlation_by_symbol must map strings to strings")
        if (
            isinstance(self.max_staleness_sessions, bool)
            or not isinstance(self.max_staleness_sessions, int)
            or self.max_staleness_sessions < 1
        ):
            raise ValueError("max_staleness_sessions must be a positive integer")
        if not isinstance(self.drawdown_circuit_breaker, bool):
            raise ValueError("drawdown_circuit_breaker must be a boolean")
        object.__setattr__(
            self, "sector_by_symbol", MappingProxyType(dict(self.sector_by_symbol))
        )
        object.__setattr__(
            self,
            "correlation_by_symbol",
            MappingProxyType(dict(self.correlation_by_symbol)),
        )


@dataclass(frozen=True)
class PortfolioResolution:
    """A replayed account plus the budget inputs derived from it."""

    account_id: str
    as_of: datetime
    snapshot_at: datetime
    snapshot: PortfolioSnapshot
    budget_context: BudgetContext
    budget_policy: BudgetPolicy
    # What the account says it is willing to lose on a new position.  Needed to
    # size one at all: without it there is no risk unit, so a desired quantity
    # would have to be invented.  Zero means "do not size".
    risk_budget: Decimal = Decimal("0")
    warnings: tuple[str, ...] = ()


def _validate_account_id(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or "/" in value
        or "\\" in value
    ):
        raise ValueError("portfolio account_id must be a safe non-empty string")
    return value


def _max_staleness_sessions(value: object) -> int:
    """Coerce the optional config value to a positive session count."""

    if isinstance(value, bool):
        raise ValueError("portfolio max_staleness_sessions must be a positive integer")
    if isinstance(value, int):
        count = value
    elif isinstance(value, str):
        try:
            count = int(value.strip())
        except ValueError as exc:
            raise ValueError(
                "portfolio max_staleness_sessions must be a positive integer"
            ) from exc
    else:
        raise ValueError("portfolio max_staleness_sessions must be a positive integer")
    if count < 1:
        raise ValueError("portfolio max_staleness_sessions must be a positive integer")
    return count


def _cap(value: object, field: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"portfolio budget_policy {field} must be a decimal amount")
    if not isinstance(value, (int, float, str, Decimal)):
        raise ValueError(f"portfolio budget_policy {field} must be a decimal amount")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(
            f"portfolio budget_policy {field} must be a decimal amount"
        ) from exc
    if not amount.is_finite():
        raise ValueError(f"portfolio budget_policy {field} must be finite")
    if amount < 0:
        raise ValueError(f"portfolio budget_policy {field} must be non-negative")
    return amount


def _rate(value: object, field: str) -> Decimal:
    """比例型配置：有限、非负、严格小于 1（费率/参与率都是占比）。"""

    amount = _cap(value, field)
    if amount >= 1:
        raise ValueError(f"portfolio budget_policy {field} must be below 1")
    return amount


def _cap_ratio(value: object, field: str) -> Decimal:
    """敞口帽比例：占当日总权益的比例，须在 (0, 1] 内。"""

    amount = _cap(value, field)
    if amount <= 0 or amount > 1:
        raise ValueError(
            f"portfolio budget_policy {field} must be a ratio in (0, 1] of total equity"
        )
    return amount


def _parse_policy(raw: object) -> BudgetPolicy:
    if not isinstance(raw, Mapping):
        raise ValueError("portfolio budget_policy must be a mapping")
    unknown = sorted(set(raw) - set(_REQUIRED_POLICY_KEYS) - set(_OPTIONAL_POLICY_KEYS))
    if unknown:
        if any(key in _LEGACY_POLICY_KEYS for key in unknown):
            raise ValueError(
                "portfolio budget_policy exposure caps are ratios of total equity now: "
                "use symbol_cap_ratio/strategy_cap_ratio/sector_cap_ratio/"
                "correlation_cap_ratio (0~1) instead of absolute *_cap amounts"
            )
        raise ValueError(
            "portfolio budget_policy has unsupported keys: " + ", ".join(unknown)
        )
    missing = sorted(set(_REQUIRED_POLICY_KEYS) - set(raw))
    if missing:
        raise ValueError(
            "portfolio budget_policy is missing keys: " + ", ".join(missing)
        )
    # 敞口帽不再写死绝对金额：比例随 binding 携带，resolve_portfolio() 按当日
    # 总权益调用 BudgetPolicy.scaled_to_equity() 派生绝对帽。这里的 0 是不可用
    # 占位（未缩放的 policy 拿去预算会 fail-closed 全拒，不会半开）。
    return BudgetPolicy(
        symbol_cap=_ZERO,
        strategy_cap=_ZERO,
        sector_cap=_ZERO,
        correlation_cap=_ZERO,
        symbol_cap_ratio=_cap_ratio(raw["symbol_cap_ratio"], "symbol_cap_ratio"),
        strategy_cap_ratio=_cap_ratio(raw["strategy_cap_ratio"], "strategy_cap_ratio"),
        sector_cap_ratio=_cap_ratio(raw["sector_cap_ratio"], "sector_cap_ratio"),
        correlation_cap_ratio=_cap_ratio(
            raw["correlation_cap_ratio"], "correlation_cap_ratio"
        ),
        hard_risk_cash_reserve=_cap(
            raw.get("hard_risk_cash_reserve", 0), "hard_risk_cash_reserve"
        ),
        buy_fee_rate=_rate(raw.get("buy_fee_rate", 0), "buy_fee_rate"),
        buy_fee_minimum=_cap(raw.get("buy_fee_minimum", 0), "buy_fee_minimum"),
        sell_fee_rate=_rate(raw.get("sell_fee_rate", 0), "sell_fee_rate"),
        slippage_rate=_rate(raw.get("slippage_rate", 0), "slippage_rate"),
        liquidity_participation_rate=_rate(
            raw.get("liquidity_participation_rate", 0),
            "liquidity_participation_rate",
        ),
    )


def parse_portfolio_binding(
    raw: object,
    *,
    sector_by_symbol: Mapping[str, str],
) -> PortfolioBinding | None:
    """Parse the optional ``portfolio`` automation section.  Absent means unbound."""

    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise ValueError("automation config portfolio section must be a mapping")
    unknown = sorted(set(raw) - set(_BINDING_KEYS) - set(_BINDING_OPTIONAL_KEYS))
    if unknown:
        raise ValueError(
            "automation config portfolio has unsupported keys: " + ", ".join(unknown)
        )
    missing = sorted(set(_BINDING_KEYS) - set(raw))
    if missing:
        raise ValueError(
            "automation config portfolio is missing keys: " + ", ".join(missing)
        )
    return PortfolioBinding(
        account_id=_validate_account_id(raw["account_id"]),
        budget_policy=_parse_policy(raw["budget_policy"]),
        sector_by_symbol=dict(sector_by_symbol),
        correlation_by_symbol=_parse_correlation_groups(raw.get("correlation_groups")),
        max_staleness_sessions=_max_staleness_sessions(
            raw.get("max_staleness_sessions", _DEFAULT_MAX_STALENESS_SESSIONS)
        ),
        drawdown_circuit_breaker=_bool_flag(
            raw.get("drawdown_circuit_breaker", False), "drawdown_circuit_breaker"
        ),
    )


def _bool_flag(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"portfolio {field} must be a boolean")
    return value


def _parse_correlation_groups(raw: object) -> dict[str, str]:
    """解析 correlation_groups（组 id → 成员列表）为 symbol → 组 id 平铺映射。"""

    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise ValueError(
            "portfolio correlation_groups must be a mapping of group id to symbol list"
        )
    mapping: dict[str, str] = {}
    for group_id, members in raw.items():
        if not isinstance(group_id, str) or not group_id.strip():
            raise ValueError(
                "portfolio correlation_groups group id must be a non-empty string"
            )
        if not isinstance(members, Sequence) or isinstance(members, (str, bytes)):
            raise ValueError(
                f"portfolio correlation_groups.{group_id} must be a list of symbols"
            )
        for symbol in members:
            if not isinstance(symbol, str) or not symbol.strip():
                raise ValueError(
                    f"portfolio correlation_groups.{group_id} symbols must be "
                    "non-empty strings"
                )
            existing = mapping.get(symbol)
            if existing is not None and existing != group_id:
                raise ValueError(
                    f"portfolio correlation_groups: symbol {symbol} appears in "
                    f"multiple groups ({existing!r} and {group_id!r})"
                )
            mapping[symbol] = group_id.strip()
    return mapping


def trading_calendar_from_bars(
    connection: Any,
    *,
    start: date,
    end: date,
) -> TradingCalendar:
    """Build the trading calendar from local stock and fund bars only."""

    rows = connection.execute(
        """
        SELECT DISTINCT trade_date
        FROM (
          SELECT trade_date FROM daily_bars WHERE trade_date BETWEEN ? AND ?
          UNION
          SELECT trade_date FROM fund_daily_bars WHERE trade_date BETWEEN ? AND ?
        )
        ORDER BY trade_date
        """,
        [start, end, start, end],
    ).fetchall()
    if not rows:
        raise ValueError(
            "no local trading calendar covers the snapshot window; "
            "refresh local bars before resolving an account snapshot"
        )
    return TradingCalendar({str(row[0]): _SESSIONS for row in rows})


def calendar_coverage_warnings(
    calendar: TradingCalendar,
    *,
    start: date,
    end: date,
) -> list[str]:
    known = sorted(calendar.sessions_by_date)
    if not known:
        return []
    warnings: list[str] = []
    first = date.fromisoformat(known[0])
    last = date.fromisoformat(known[-1])
    if start < first:
        warnings.append(
            "transaction history starts before local calendar coverage "
            f"({start.isoformat()} < {first.isoformat()}): "
            "T+1 availability may be overstated"
        )
    if end > last:
        warnings.append(
            "the run date is later than local calendar coverage "
            f"({end.isoformat()} > {last.isoformat()}): same-day buys stay locked"
        )
    return warnings


def _sessions_since_snapshot(
    calendar: TradingCalendar, snapshot_at: datetime, as_of: datetime
) -> int:
    """Count trading sessions strictly after the snapshot day and up to ``as_of``.

    This is the age of the snapshot in trading sessions.  The snapshot's own
    day counts as zero (a same-session decision is fresh), and the run day is
    included because a preopen run legitimately happens before that session's
    bars exist.
    """

    snapshot_day = snapshot_at.date()
    decision_day = as_of.date()
    count = 0
    for session_date in calendar.sessions_by_date:
        session = date.fromisoformat(session_date)
        if snapshot_day < session <= decision_day:
            count += 1
    return count


def _with_run_session(calendar: TradingCalendar, trade_date: date) -> TradingCalendar:
    """Guarantee the run date is a session, even before its bars are fetched.

    A preopen run legitimately happens before the session's bars exist.  Without
    the run date in the calendar, the previous session's buys would fall back to
    ``date.max`` and never unlock.
    """

    if calendar.has_session(trade_date, "close"):
        return calendar
    merged = dict(calendar.sessions_by_date)
    merged[trade_date.isoformat()] = _SESSIONS
    return TradingCalendar(merged)


def _latest_market_prices(
    connection: Any,
    *,
    symbols: Sequence[str],
    up_to: date,
) -> dict[str, Decimal]:
    """Latest positive local close price per symbol on or before ``up_to``.

    Queries both ``daily_bars`` and ``fund_daily_bars``, preferring
    ``adjust='forward'`` over ``'none'`` on the same trade date and breaking
    remaining ties by newest ``ingested_at``.
    """

    if not symbols:
        return {}
    placeholders = ", ".join("?" for _ in symbols)
    rows = connection.execute(
        f"""
        SELECT thscode, close
        FROM (
          SELECT thscode, trade_date, close, adjust, ingested_at
          FROM daily_bars
          WHERE trade_date <= ? AND close IS NOT NULL AND close > 0
            AND thscode IN ({placeholders})
          UNION ALL
          SELECT thscode, trade_date, close, adjust, ingested_at
          FROM fund_daily_bars
          WHERE trade_date <= ? AND close IS NOT NULL AND close > 0
            AND thscode IN ({placeholders})
        )
        QUALIFY ROW_NUMBER() OVER (
          PARTITION BY thscode
          ORDER BY
            trade_date DESC,
            CASE adjust WHEN 'forward' THEN 0 WHEN 'none' THEN 1 ELSE 2 END ASC,
            ingested_at DESC
        ) = 1
        """,
        [up_to, *symbols, up_to, *symbols],
    ).fetchall()
    prices: dict[str, Decimal] = {}
    for symbol, close in rows:
        if close is None or isinstance(close, bool):
            continue
        try:
            price = Decimal(str(close))
        except (InvalidOperation, ValueError):
            continue
        if price.is_finite() and price > _ZERO:
            prices[str(symbol)] = price
    return prices


def _exposures(
    snapshot: PortfolioSnapshot,
    *,
    sector_by_symbol: Mapping[str, str],
    correlation_by_symbol: Mapping[str, str] | None = None,
    market_prices: Mapping[str, Decimal] | None = None,
) -> dict[str, dict[str, Decimal]]:
    """Mark-to-market exposure buckets (with cost fallback when bars are missing).

    Uses ``market_prices[symbol] * lot.quantity`` when a positive market price
    is provided, falling back to ``lot.price * lot.quantity`` otherwise, so
    exposure matches the ``total_equity`` denominator of ratio-derived caps.

    ``correlation_exposure``（2026-10-12 口径决策）按显式分组聚合，与候选请求侧
    （``build_v2_candidates_from_signal_input`` 的 ``correlation_id`` 投影）严格
    同链。2026-12-30 起不再按板块兜底：不在任何显式分组里的持仓不进相关性桶
    ——兜底等于把相关性帽变成第二道板块帽（20% 压过 40%），是同源重复配置。
    """

    symbol_exposure: dict[str, Decimal] = {}
    strategy_exposure: dict[str, Decimal] = {}
    sector_exposure: dict[str, Decimal] = {}
    correlation_exposure: dict[str, Decimal] = {}
    groups = correlation_by_symbol or {}
    prices = market_prices or {}
    for position in snapshot.positions:
        mark = prices.get(position.symbol)
        for lot in position.lots:
            unit_price = mark if (mark is not None and mark > _ZERO) else lot.price
            exposure = unit_price * lot.quantity
            symbol_exposure[position.symbol] = (
                symbol_exposure.get(position.symbol, _ZERO) + exposure
            )
            strategy_exposure[lot.strategy_id] = (
                strategy_exposure.get(lot.strategy_id, _ZERO) + exposure
            )
            sector = sector_by_symbol.get(position.symbol, _UNKNOWN_SECTOR)
            sector_exposure[sector] = sector_exposure.get(sector, _ZERO) + exposure
            bucket = groups.get(position.symbol)
            if bucket is None:
                continue
            correlation_exposure[bucket] = (
                correlation_exposure.get(bucket, _ZERO) + exposure
            )
    return {
        "symbol_exposure": symbol_exposure,
        "strategy_exposure": strategy_exposure,
        "sector_exposure": sector_exposure,
        "correlation_exposure": correlation_exposure,
    }


def resolve_portfolio(
    *,
    connection: Any,
    binding: PortfolioBinding,
    trade_date: date,
    as_of: datetime,
) -> PortfolioResolution:
    """Replay the persisted account and derive the decision-time budget inputs."""

    if not isinstance(binding, PortfolioBinding):
        raise ValueError("binding must be a PortfolioBinding")
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be a timezone-aware datetime")
    local_as_of = as_of.astimezone(MARKET_TZ)

    payload = load_account_payload(connection, binding.account_id)
    raw_account = payload.get("account")
    if not isinstance(raw_account, Mapping):
        raise ValueError("holding account not found")
    snapshot_at = _timestamp(raw_account.get("snapshot_at"))
    executed = _executed_dates(payload)

    start = min([snapshot_at.date(), *executed])
    end = max(snapshot_at.date(), local_as_of.date(), trade_date)
    calendar = _with_run_session(
        trading_calendar_from_bars(connection, start=start, end=end),
        trade_date,
    )
    warnings = tuple(calendar_coverage_warnings(calendar, start=start, end=end))

    # Freshness guard.  A real snapshot is a one-off reconciliation import, not a
    # live feed: the user's holdings drift away from it the moment they trade,
    # and the system has no broker connection to notice.  Past the staleness
    # limit the snapshot would misreport sellable lots (phantom shares) and
    # inflate available cash, so refuse to ground decisions on it and let the
    # caller fall back to research mode.  This is fail-closed, not a soft nudge:
    # stale data that *looks* grounded is more dangerous than no account at all.
    elapsed_sessions = _sessions_since_snapshot(calendar, snapshot_at, local_as_of)
    if elapsed_sessions > binding.max_staleness_sessions:
        raise ValueError(
            "account snapshot is too stale to ground decisions: "
            f"{elapsed_sessions} trading sessions since "
            f"{snapshot_at.date().isoformat()}, "
            f"limit is {binding.max_staleness_sessions}"
        )

    # Suspensions come from the same database the account was replayed from.
    # An empty table means "no suspension evidence yet" and keeps the previous
    # market-calendar-only behaviour - the ledger has to work before the first
    # fetch has ever run.
    suspensions = load_suspension_calendar(connection)
    imported: ImportedAccountSnapshot = import_account_snapshot(
        payload, calendar=calendar, suspensions=suspensions
    )
    if as_of < imported.account.snapshot_at:
        raise ValueError(
            "account snapshot is later than the decision time; "
            "import an account snapshot that is not from the future"
        )

    ledger = LotLedger(
        starting_cash=imported.account.starting_cash,
        calendar=calendar,
        suspensions=suspensions,
    )
    for transaction in imported.portfolio.transactions:
        ledger.record(transaction)
    snapshot = ledger.snapshot_at(local_as_of)

    held_symbols = sorted(
        {
            position.symbol
            for position in snapshot.positions
            if position.total_quantity > 0
        }
    )
    market_prices = _latest_market_prices(
        connection,
        symbols=held_symbols,
        up_to=min(trade_date, local_as_of.date()),
    )
    buckets = _exposures(
        snapshot,
        sector_by_symbol=binding.sector_by_symbol,
        correlation_by_symbol=binding.correlation_by_symbol,
        market_prices=market_prices,
    )
    budget_context = BudgetContext(
        as_of=local_as_of,
        available_cash=snapshot.cash_balance,
        symbol_exposure=buckets["symbol_exposure"],
        strategy_exposure=buckets["strategy_exposure"],
        sector_exposure=buckets["sector_exposure"],
        correlation_exposure=buckets["correlation_exposure"],
    )
    # 敞口帽按当日总权益派生（2026-12-30）：配置里是比例，这里换成绝对金额。
    # 无比例字段（测试/直接构造的 BudgetPolicy）原样返回，行为逐字节不变。
    budget_policy = binding.budget_policy.scaled_to_equity(
        imported.account.total_equity
    )
    return PortfolioResolution(
        account_id=imported.account.account_id,
        as_of=local_as_of,
        snapshot_at=imported.account.snapshot_at,
        snapshot=snapshot,
        budget_context=budget_context,
        budget_policy=budget_policy,
        risk_budget=imported.account.risk_budget,
        warnings=warnings,
    )


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("holding account snapshot_at is missing")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("holding account snapshot_at is invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("holding account snapshot_at must be timezone-aware")
    return parsed


def _executed_dates(payload: Mapping[str, object]) -> list[date]:
    raw_transactions = payload.get("transactions")
    if not isinstance(raw_transactions, Sequence) or isinstance(
        raw_transactions, (str, bytes)
    ):
        return []
    dates: list[date] = []
    for entry in raw_transactions:
        if isinstance(entry, Mapping):
            dates.append(_timestamp(entry.get("executed_at")).date())
    return dates


__all__ = [
    "PortfolioBinding",
    "PortfolioResolution",
    "calendar_coverage_warnings",
    "parse_portfolio_binding",
    "resolve_portfolio",
    "trading_calendar_from_bars",
]
