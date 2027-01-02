"""PT-5: the paper execution round -- decisions in, settled account out.

One round covers one trade date *T* and runs after the close heartbeat (the
daily bar for T must be final).  It is the only place where the paper
pipeline's four layers meet, and it treats every layer's output as an
immutable input to the next:

1. decisions -- the frozen v2 reports of T (preopen, intraday) and of the
   previous trading day (close) are read from disk, hash-checked by the CLI;
2. orders   -- each report is projected into a batch.  Same-day reports are
   sized against the ledger as of T's open; the previous close report is
   sized one day late (the ledger has already moved), which the report notes
   honestly rather than pretending a time machine exists;
3. matching -- two runs: yesterday's close decisions fill at T's *open*
   (``next_open``); today's preopen/intraday decisions fill at T's *close*
   (``close``).  T-1's own preopen/intraday fills were settled at T-1's round
   and are excluded by ``already_filled``;
4. writing  -- all fills settle into the lot ledger, which recomputes cash,
   lots, T+1 and the used risk budget, and refuses anything it cannot
   reconcile to the cent.

Afterwards the round replays the *whole* transaction history with its own
arithmetic (``pnl.replay_pnl``) and reconciles plans to orders to fills
(``reconcile.reconcile_round``).  Both results are returned for the report;
neither can silently pass, because both are recomputations, not assertions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Mapping, Sequence

from panfeng.data.time_context import MARKET_TZ, TradingCalendar
from panfeng.execution.broker import (
    FILL_BASIS_CLOSE,
    FILL_BASIS_NEXT_OPEN,
    SESSIONS_DECIDED_BEFORE_CLOSE,
    FillBatch,
    SessionBar,
    match_orders,
)
from panfeng.execution.orders import (
    PaperAccountState,
    PositionState,
    apply_order_amendments,
    build_paper_orders,
)
from panfeng.execution.pnl import replay_pnl
from panfeng.execution.reconcile import (
    ReconciliationReport,
    reconcile_account_state,
    reconcile_round,
)
from panfeng.execution.settlement import (
    PAPER_ACCOUNT_ID,
    SettlementError,
    fill_to_transaction,
    settle_into_store,
)
from panfeng.execution.swing_t_review import (
    PROBE_SESSION_TIMES,
    check_buyback_commitments,
    disclose_probe_drift,
    probe_slippage_disclosure,
)
from panfeng.portfolio.budget import BudgetPolicy, drawdown_halted
from panfeng.portfolio.ledger import LotLedger
from panfeng.stop.persistence import latest_policy_lines
from panfeng.portfolio.tradability import load_tradability
from panfeng.storage.duckdb_store import DuckDBStore

#: A close-basis fill may only use a daily bar ingested after the market
#: closed: 15:05 Beijing time on the trade date.  A bar ingested at noon is a
#: half-built intraday snapshot, and filling "the close" with it is a
#: look-ahead dressed up as efficiency.
_CLOSE_BAR_FRESH_AT = (15, 5)

_SAME_DAY_SESSIONS = ("preopen", "intraday")

#: A cancel/amend instruction is only unambiguous BEFORE the market opens
#: (plan v2 §3.5): after 09:30 a resting order may already have traded in the
#: real market, and this round deliberately does not model intraday
#: cancel-or-fill races (that is P4, minute bars).  Instructions stamped at
#: or after 09:30 market time are refused, never applied.
_AMEND_CUTOFF = (9, 30)


def _screen_amendments(
    amendments: Sequence[Mapping[str, Any]],
    trade_date: str,
) -> tuple[list[Mapping[str, Any]], list[dict[str, Any]]]:
    """Split round amendments into applicable vs refused, fail-closed.

    A rule is applicable only when it targets this round's trade date and was
    created before the market opened that day (market time, Asia/Shanghai).
    Every refusal is recorded, never silently dropped.
    """

    valid: list[Mapping[str, Any]] = []
    refused: list[dict[str, Any]] = []
    for amendment in amendments:
        symbol = str(amendment.get("symbol") or "")
        intent = str(amendment.get("intent") or "")
        record = {
            "symbol": symbol,
            "intent": intent,
            "action": amendment.get("action"),
        }
        stamped = str(amendment.get("trade_date") or "")
        if stamped != trade_date:
            refused.append(
                {
                    **record,
                    "reason": "wrong_trade_date",
                    "detail": stamped or "(missing)",
                }
            )
            continue
        created_raw = str(amendment.get("created_at") or "")
        try:
            created = datetime.fromisoformat(created_raw)
        except ValueError:
            refused.append(
                {**record, "reason": "unreadable_created_at", "detail": created_raw}
            )
            continue
        if created.tzinfo is None:
            refused.append(
                {
                    **record,
                    "reason": "created_at_without_timezone",
                    "detail": created_raw,
                }
            )
            continue
        market_created = created.astimezone(MARKET_TZ)
        cutoff = market_created.replace(
            hour=_AMEND_CUTOFF[0], minute=_AMEND_CUTOFF[1], second=0, microsecond=0
        )
        if market_created >= cutoff:
            refused.append(
                {
                    **record,
                    "reason": "after_market_open",
                    "detail": market_created.isoformat(timespec="seconds"),
                }
            )
            continue
        if market_created.date().isoformat() != trade_date:
            refused.append(
                {
                    **record,
                    "reason": "created_at_not_on_trade_date",
                    "detail": market_created.date().isoformat(),
                }
            )
            continue
        valid.append(amendment)
    return valid, refused


class PaperRoundError(RuntimeError):
    """The round cannot be run as asked."""


@dataclass(frozen=True)
class PaperRoundResult:
    trade_date: str
    order_batches: tuple[Any, ...]
    fill_batches: tuple[FillBatch, ...]
    receipt: Any
    pnl: Any
    reconciliation: ReconciliationReport
    state_mismatches: tuple[dict[str, Any], ...] = ()
    warnings: tuple[str, ...] = field(default=())
    swing_t_review: dict[str, Any] = field(
        default_factory=lambda: {
            "buyback_anomalies": [],
            "probe_slippage_disclosures": [],
        }
    )
    amendments: dict[str, Any] = field(
        default_factory=lambda: {"applied": [], "ignored": []}
    )

    @property
    def fills(self) -> list[Any]:
        return [fill for batch in self.fill_batches for fill in batch.fills]

    def to_dict(self) -> dict[str, Any]:
        return {
            "trade_date": self.trade_date,
            "order_batches": [batch.to_dict() for batch in self.order_batches],
            "fill_batches": [batch.to_dict() for batch in self.fill_batches],
            "settlement": self.receipt.to_dict() if self.receipt else None,
            "pnl": self.pnl.to_dict() if self.pnl else None,
            "reconciliation": self.reconciliation.to_dict(),
            "state_mismatches": list(self.state_mismatches),
            "warnings": list(self.warnings),
            "swing_t_review": self.swing_t_review,
            "amendments": self.amendments,
        }


def _bar_price(value: object) -> Decimal:
    if value is None:
        raise PaperRoundError("daily bar price column is null")
    return Decimal(str(value))


def load_session_bars(
    connection: Any,
    *,
    trade_date: str,
    adjust: str,
    require_fresh_close: bool,
) -> tuple[dict[str, SessionBar], list[str]]:
    """Today's daily bars, as the broker may use them.

    A bar ingested before 15:05 of the trade date is an intraday snapshot;
    for close-basis matching it is refused per symbol rather than silently
    filled with -- the missing bar becomes a ``bar_missing`` refusal, which is
    the honest outcome.  Returns the bars plus warnings for rows that were
    dropped: a malformed row must not take the whole round down, and it must
    not pass silently either.  When one (symbol, date) carries several source
    rows, the latest-ingested row wins -- the ordering is stated, not left to
    whatever the database happens to return.
    """

    rows = connection.execute(
        """
        SELECT thscode, open, close, high, low, ingested_at
        FROM daily_bars
        WHERE trade_date = ? AND adjust = ?
        ORDER BY thscode, ingested_at
        """,
        [trade_date, adjust],
    ).fetchall()
    fresh_from = datetime.fromisoformat(
        f"{trade_date}T{_CLOSE_BAR_FRESH_AT[0]:02d}:{_CLOSE_BAR_FRESH_AT[1]:02d}:00"
    )
    bars: dict[str, SessionBar] = {}
    warnings: list[str] = []
    for symbol, open_, close, high, low, ingested_at in rows:
        symbol = str(symbol)
        if ingested_at is None:
            # The column is NOT NULL in the schema; a NULL here means the
            # store's invariants are broken, not that the bar is fresh.
            warnings.append(f"{symbol} daily bar has no ingested_at; dropped")
            continue
        if require_fresh_close:
            # DuckDB TIMESTAMP is naive; ingestion writes Beijing wall-clock,
            # so compare naive against naive and never shift it.
            if ingested_at < fresh_from:
                continue
        try:
            bars[symbol] = SessionBar(
                symbol=symbol,
                trade_date=trade_date,
                close=_bar_price(close),
                open=_bar_price(open_) if open_ is not None else None,
                high=_bar_price(high) if high is not None else None,
                low=_bar_price(low) if low is not None else None,
            )
        except (ValueError, ArithmeticError) as error:
            warnings.append(f"{symbol} daily bar dropped: {error}")
    return bars, warnings


def load_probe_marks(
    connection: Any,
    *,
    trade_date: str,
    symbols: Sequence[str],
) -> dict[str, dict[str, Decimal]]:
    """Held symbols' probe-slot prices from ``minute_bars``.

    One row per (symbol, probe slot): the minute close stamped exactly at
    that slot (09:35 / 10:30 / 13:30 / 14:30).  When several providers carry
    the same minute the lexicographically first source wins — deterministic,
    and consistent with the store's own single-provider reading habit.
    Missing slots (probe absent that day, app closed) simply leave gaps the
    disclosure layer reports; a probe drift number is never interpolated.
    """
    if not symbols:
        return {}
    slots = ", ".join("?" for _ in PROBE_SESSION_TIMES)
    codes = ", ".join("?" for _ in symbols)
    rows = connection.execute(
        f"""
        SELECT thscode, strftime(timestamp, '%H:%M') AS probe_at, close
        FROM minute_bars
        WHERE CAST(timestamp AS DATE) = CAST(? AS DATE)
          AND strftime(timestamp, '%H:%M') IN ({slots})
          AND close IS NOT NULL
          AND thscode IN ({codes})
        QUALIFY ROW_NUMBER() OVER (
            PARTITION BY thscode, strftime(timestamp, '%H:%M') ORDER BY source
        ) = 1
        """,
        [trade_date, *PROBE_SESSION_TIMES, *symbols],
    ).fetchall()
    marks: dict[str, dict[str, Decimal]] = {}
    for symbol, probe_at, close in rows:
        marks.setdefault(str(symbol), {})[str(probe_at)] = _bar_price(close)
    return marks


def load_raw_session_closes(
    connection: Any,
    *,
    trade_date: str,
    symbols: Sequence[str],
) -> tuple[dict[str, Decimal], dict[str, str]]:
    """Load same-caliber raw closing prices for probe-drift disclosure.

    Priority:
    1. ``minute_raw_close``: latest minute close within ``14:57..15:00`` in
       ``minute_bars`` (same raw source/caliber as probe-slot prices; ties
       broken deterministically by lexicographically first ``source``).
    2. ``daily_raw_close``: ``daily_bars`` row with ``adjust = 'none'`` for
       any symbol missing a closing minute bar (latest ``ingested_at`` wins).
    """
    if not symbols:
        return {}, {}
    closes: dict[str, Decimal] = {}
    calibers: dict[str, str] = {}
    codes = ", ".join("?" for _ in symbols)
    minute_rows = connection.execute(
        f"""
        SELECT thscode, close
        FROM minute_bars
        WHERE CAST(timestamp AS DATE) = CAST(? AS DATE)
          AND strftime(timestamp, '%H:%M') BETWEEN '14:57' AND '15:00'
          AND close IS NOT NULL
          AND thscode IN ({codes})
        QUALIFY ROW_NUMBER() OVER (
            PARTITION BY thscode ORDER BY timestamp DESC, source ASC
        ) = 1
        """,
        [trade_date, *symbols],
    ).fetchall()
    for symbol, close in minute_rows:
        sym = str(symbol)
        closes[sym] = _bar_price(close)
        calibers[sym] = "minute_raw_close"

    remaining = [str(symbol) for symbol in symbols if str(symbol) not in closes]
    if remaining:
        rem_codes = ", ".join("?" for _ in remaining)
        daily_rows = connection.execute(
            f"""
            SELECT thscode, close
            FROM daily_bars
            WHERE trade_date = ?
              AND adjust = 'none'
              AND close IS NOT NULL
              AND thscode IN ({rem_codes})
            ORDER BY thscode, ingested_at
            """,
            [trade_date, *remaining],
        ).fetchall()
        for symbol, close in daily_rows:
            sym = str(symbol)
            closes[sym] = _bar_price(close)
            calibers[sym] = "daily_raw_close"
    return closes, calibers


def _has_newer_daily_bars(
    connection: Any,
    *,
    trade_date: str,
    adjust: str,
    symbols: Sequence[str],
) -> frozenset[str]:
    """Identify symbols where ``trade_date`` is historical under ``adjust``.

    When newer forward-adjusted rows exist, a past ``forward`` close may have
    been rescaled by subsequent dividends/splits and cannot safely be compared
    against raw ``minute_bars`` prices.
    """
    if not symbols or adjust == "none":
        return frozenset()
    codes = ", ".join("?" for _ in symbols)
    rows = connection.execute(
        f"""
        SELECT DISTINCT thscode
        FROM daily_bars
        WHERE adjust = ?
          AND trade_date > CAST(? AS DATE)
          AND thscode IN ({codes})
        """,
        [adjust, trade_date, *symbols],
    ).fetchall()
    return frozenset(str(row[0]) for row in rows)


def _paper_state_from_ledger(
    snapshot: Any,
    *,
    max_positions: int,
    as_of: datetime,
    drawdown_circuit_breaker: bool = False,
) -> PaperAccountState:
    """The account as this round's trade date sees it.

    Sellability is recomputed for ``as_of`` -- T+1 is a trade-date property,
    not a property of whenever the ledger was last settled.  A lot bought
    yesterday reads as sellable today even though the stored snapshot, taken
    yesterday evening, still shows it locked.
    """

    account = snapshot.account
    positions: dict[str, PositionState] = {}
    for position in snapshot.portfolio.positions:
        sellable = sum(
            lot.quantity for lot in position.lots if lot.is_sellable_at(as_of)
        )
        total = int(position.total_quantity)
        positions[position.symbol] = PositionState(
            symbol=position.symbol,
            total_quantity=total,
            sellable_quantity=sellable,
            locked_quantity=total - sellable,
        )
    return PaperAccountState(
        account_id=account.account_id,
        cash_available=account.cash_available,
        cash_reserved=account.cash_reserved,
        risk_budget=account.risk_budget,
        used_risk_budget=account.used_risk_budget,
        max_positions=max_positions,
        positions=positions,
        total_risk_budget=account.total_risk_budget,
        buy_halted=drawdown_halted(
            account.peak_equity,
            account.total_equity,
            enabled=drawdown_circuit_breaker,
        ),
    )


def _state_after(state: PaperAccountState, fills: Sequence[Any]) -> PaperAccountState:
    """The account view after a matching run spent what its fills cost."""

    if not fills:
        return state
    spent = sum((fill.cash_impact for fill in fills), Decimal("0"))
    return PaperAccountState(
        account_id=state.account_id,
        cash_available=state.cash_available + spent,
        cash_reserved=state.cash_reserved,
        risk_budget=state.risk_budget,
        used_risk_budget=state.used_risk_budget,
        max_positions=state.max_positions,
        positions=state.positions,
        total_risk_budget=state.total_risk_budget,
        buy_halted=state.buy_halted,
    )


def _state_after_fills(
    state: PaperAccountState,
    orders: Sequence[Any],
    fills: Sequence[Any],
) -> PaperAccountState:
    """The account view after one batch was matched (plan v2 P0-2).

    Only orders that actually filled consume cash / risk budget / open slots:
    an order that expired untouched (``limit_not_touched``) or was refused
    reserved nothing, so the next batch is sized against the real post-match
    state.  Same accounting as ``_state_after_reservations`` but keyed on the
    fills: cash from ``fill.cash_impact`` (booked cents), risk and slots from
    the filled orders' own reservation figures.
    """

    if not fills:
        return state
    filled_ids = {fill.order_id for fill in fills}
    filled_orders = [order for order in orders if order.order_id in filled_ids]
    spent = sum((fill.cash_impact for fill in fills), Decimal("0"))
    risk_used = sum(
        (
            order.risk_amount
            for order in filled_orders
            if order.side == "buy" and order.risk_amount is not None
        ),
        Decimal("0"),
    )
    opened = {
        order.symbol
        for order in filled_orders
        if order.side == "buy" and order.intent == "open"
    }
    return PaperAccountState(
        account_id=state.account_id,
        cash_available=state.cash_available + spent,
        cash_reserved=state.cash_reserved,
        risk_budget=state.risk_budget,
        used_risk_budget=state.used_risk_budget + risk_used,
        max_positions=state.max_positions,
        positions=state.positions,
        reserved_open_symbols=state.reserved_open_symbols | opened,
        total_risk_budget=state.total_risk_budget,
        buy_halted=state.buy_halted,
    )


def _state_after_reservations(
    state: PaperAccountState, orders: Sequence[Any]
) -> PaperAccountState:
    """The account view after one batch's orders have reserved what they need.

    ``build_paper_orders`` consumes cash, risk budget and open slots
    cumulatively -- but only inside one batch.  Later batches in the same
    round must be sized against what earlier batches already reserved, or a
    preopen order and an intraday order would each see the full budget and
    together spend twice it.  Cash may legitimately go negative here: the
    next batch then sees no spendable cash and refuses, which is the point.
    """

    if not orders:
        return state
    spent = sum(
        (
            order.cash_impact
            for order in orders
            if order.side == "buy" and order.cash_impact is not None
        ),
        Decimal("0"),
    )
    risk_used = sum(
        (
            order.risk_amount
            for order in orders
            if order.side == "buy" and order.risk_amount is not None
        ),
        Decimal("0"),
    )
    opened = {
        order.symbol
        for order in orders
        if order.side == "buy" and order.intent == "open"
    }
    # 新开仓占住槽位。不能靠往 positions 塞 total_quantity=0 的条目——held_symbols
    # 只统计 total_quantity>0，那样下一批仍会看到空槽，跨批次超开（2026-12-24：
    # 补扫 12-17 三笔 + 12-21 一笔，4 只持仓越过 max_positions=3）。
    return PaperAccountState(
        account_id=state.account_id,
        cash_available=state.cash_available + spent,
        cash_reserved=state.cash_reserved,
        risk_budget=state.risk_budget,
        used_risk_budget=state.used_risk_budget + risk_used,
        max_positions=state.max_positions,
        positions=state.positions,
        reserved_open_symbols=state.reserved_open_symbols | opened,
        total_risk_budget=state.total_risk_budget,
        buy_halted=state.buy_halted,
    )


def _plan_invalidation(report: Mapping[str, Any], symbol: str) -> Decimal | None:
    plans = report.get("execution_plans") or []
    for item in plans:
        if not isinstance(item, Mapping) or item.get("symbol") != symbol:
            continue
        plan = item.get("plan")
        if isinstance(plan, Mapping):
            raw = plan.get("invalidation")
            if isinstance(raw, (str, int, float, Decimal)) and not isinstance(
                raw, bool
            ):
                return Decimal(str(raw))
    return None


def _parse_optional_decimal(value: object) -> Decimal | None:
    """Parse an optional finite Decimal; blank/invalid values yield ``None``."""

    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str) and not value.strip():
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _post_fill_positions(
    snapshot: Any,
    fills: Sequence[Any],
    *,
    calendar: TradingCalendar,
    now: datetime,
) -> tuple[Any, ...]:
    """Replay history plus this round's fills to obtain post-fill lots.

    Risk-per-share for partial sells (FIFO lot consumption), adds, and
    multi-buy days must reflect the lots that actually remain after settlement.
    If an incoming fill is invalid or executes after ``now``, fall back to
    the pre-fill positions so ``settle_into_store`` raises its canonical
    ``SettlementError``.
    """

    if not fills:
        return tuple(snapshot.portfolio.positions)
    try:
        incoming = [fill_to_transaction(fill) for fill in fills]
        if any(tx.executed_at > now for tx in incoming):
            return tuple(snapshot.portfolio.positions)
        ledger = LotLedger(
            starting_cash=snapshot.account.starting_cash,
            calendar=calendar,
        )
        ordered = sorted(
            (*snapshot.portfolio.transactions, *incoming),
            key=lambda item: (item.executed_at, item.transaction_id),
        )
        for transaction in ordered:
            ledger.record(transaction)
        return tuple(ledger.snapshot_at(now).positions)
    except (SettlementError, ValueError):
        return tuple(snapshot.portfolio.positions)


def _effective_structural_stops(
    connection: Any,
    *,
    account_id: str,
    positions: Sequence[Any],
    profiles: Mapping[str, Mapping[str, Any]],
    until: datetime | None = None,
) -> tuple[dict[str, Decimal], dict[tuple[str, str], Decimal]]:
    """Return ``(planned_stops, effective_stops_by_role)`` for held positions.

    Each ``(symbol, role)`` takes ``max(planned_invalidation, raised structural_stop)``
    within that role's own open-lot lifecycle up to ``until``, so a tighter
    trailing stop on ``trading_position`` never overrides a ``core_position``
    lot on the same symbol and future adjustments never leak into replays.
    """

    row = connection.execute(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_name = 'stop_policy_adjustments'"
    ).fetchone()
    has_adjustments = row is not None
    planned_stops: dict[str, Decimal] = {}
    effective_stops_by_role: dict[tuple[str, str], Decimal] = {}
    for position in positions:
        quantity = int(getattr(position, "total_quantity", 0) or 0)
        if quantity <= 0:
            continue
        planned = _parse_optional_decimal(
            (profiles.get(position.symbol) or {}).get("planned_invalidation")
        )
        if planned is not None:
            planned_stops[position.symbol] = planned
        roles = sorted({lot.role for lot in position.lots})
        for role in roles:
            candidates: list[Decimal] = []
            if planned is not None:
                candidates.append(planned)
            if has_adjustments:
                role_lots = [lot for lot in position.lots if lot.role == role]
                opened_at = min(lot.executed_at for lot in role_lots)
                since = opened_at if opened_at.tzinfo is not None else None
                lines = latest_policy_lines(
                    connection,
                    account_id=account_id,
                    symbol=position.symbol,
                    position_role=role,
                    since=since,
                    until=until,
                )
                structural = lines.get("structural_stop")
                if structural is not None:
                    candidates.append(structural)
            if candidates:
                effective_stops_by_role[(position.symbol, role)] = max(candidates)
    return planned_stops, effective_stops_by_role


def _risk_per_share(
    fills: Sequence[Any],
    *,
    post_positions: Sequence[Any],
    reports: Mapping[str, Mapping[str, Any]],
    planned_stops: Mapping[str, Decimal],
    effective_stops_by_role: Mapping[tuple[str, str], Decimal],
) -> tuple[dict[str, Decimal], list[str]]:
    """Capital-at-risk per held symbol across post-fill lots, never assumed zero.

    Every buy fill in this round must carry a stated invalidation (located by
    the fill's own report id; ``t_buy`` may fall back to the role's existing
    effective stop or planned invalidation).  Each newly bought lot keeps its
    own ``lot.price - invalidation`` distance so an ADD or second same-day buy
    never overwrites the risk of pre-existing lots.

    Pre-existing lots are grouped by role and measured against that role's
    cost minus its effective structural stop (higher of planned invalidation
    and raised trailing stop).  A trailing stop raised above cost is a normal
    profit lock and floors at zero without warning; a warning fires only when
    the original ``planned_invalidation`` itself sits at/above cost.
    """

    risk: dict[str, Decimal] = {}
    warnings: list[str] = []
    buy_fill_by_lot_id: dict[str, tuple[Any, Decimal]] = {}
    for fill in fills:
        if fill.side != "buy":
            continue
        report_id = getattr(fill, "report_id", None)
        report = reports.get(report_id) if isinstance(report_id, str) else None
        invalidation = (
            _plan_invalidation(report, fill.symbol) if report is not None else None
        )
        if invalidation is None and getattr(fill, "intent", None) == "t_buy":
            invalidation = effective_stops_by_role.get(
                (fill.symbol, fill.role)
            ) or planned_stops.get(fill.symbol)
        if invalidation is None:
            raise PaperRoundError(
                f"fill for {fill.symbol} has no plan invalidation to state its "
                f"risk; refusing to assume a stop"
            )
        buy_fill_by_lot_id[f"{fill.fill_id}:lot"] = (fill, invalidation)

    for position in sorted(post_positions, key=lambda item: item.symbol):
        total_quantity = int(getattr(position, "total_quantity", 0) or 0)
        if total_quantity <= 0:
            continue
        new_lots = []
        existing_lots_by_role: dict[str, list[Any]] = {}
        for lot in position.lots:
            if lot.quantity <= 0:
                continue
            if lot.lot_id in buy_fill_by_lot_id:
                new_lots.append(lot)
            else:
                existing_lots_by_role.setdefault(lot.role, []).append(lot)
        total_risk = Decimal("0")
        missing_stop = False
        for lot in new_lots:
            _fill, invalidation = buy_fill_by_lot_id[lot.lot_id]
            distance = lot.price - invalidation
            if distance <= 0:
                warnings.append(
                    f"{position.symbol} filled at {lot.price} at/below its invalidation "
                    f"{invalidation}; risk distance floored at zero"
                )
                distance = Decimal("0")
            total_risk += Decimal(lot.quantity) * distance
        planned = planned_stops.get(position.symbol)
        for role, role_lots in sorted(existing_lots_by_role.items()):
            stop = effective_stops_by_role.get((position.symbol, role))
            if stop is None:
                missing_stop = True
                break  # settle_fills refuses a held symbol with no stop.
            role_qty = sum(lot.quantity for lot in role_lots)
            role_cost = (
                sum((lot.price * lot.quantity for lot in role_lots), Decimal("0"))
                / Decimal(role_qty)
            ).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
            distance = role_cost - stop
            if distance <= 0:
                if planned is not None and role_cost <= planned:
                    warnings.append(
                        f"{position.symbol} cost {role_cost} at/below its effective stop "
                        f"{stop}; capital risk floored at zero"
                    )
                distance = Decimal("0")
            total_risk += Decimal(role_qty) * distance
        if not missing_stop:
            risk[position.symbol] = total_risk / Decimal(total_quantity)
    return risk, warnings


def _swing_t_review_section(
    orders: Sequence[Any],
    fills: Sequence[Any],
    marks_by_date: Mapping[str, Mapping[str, Decimal]],
    *,
    trade_date: str,
    probe_marks: Mapping[str, Mapping[str, Decimal]],
    held_symbols: frozenset[str],
    raw_closes: Mapping[str, Decimal] | None = None,
    raw_close_calibers: Mapping[str, str] | None = None,
    historical_forward_symbols: frozenset[str] = frozenset(),
    adjust: str = "forward",
) -> tuple[dict[str, Any], list[str]]:
    """Post-trade review of swing T commitments, probe fills and probe drift.

    Batch 69's review helpers run here so every round self-audits: a filled
    inverse-T sell leg without its buyback is flagged, and probe fills are
    disclosed against the session close of their own trade date.  Because
    swing T is observation-only, the round additionally discloses the held
    symbols' probe-slot price drift from the round's own close — the cost
    evidence the eventual G3 verdict will read.  None of these results can
    change the settlement -- they are the report's memory, not its gate.
    Fills are reviewed per trade date (carryover fills carry their own day)
    against the round's whole order book, because a commitment pairs by
    (report_id, symbol), not by batch.
    """
    anomalies: list[dict[str, Any]] = []
    disclosures: list[dict[str, Any]] = []
    warnings: list[str] = []
    for fill_date in sorted({fill.trade_date for fill in fills}):
        date_fills = [fill for fill in fills if fill.trade_date == fill_date]
        anomalies.extend(
            check_buyback_commitments(orders, date_fills, trade_date=fill_date)
        )
        probe_fills = [
            fill for fill in date_fills if str(fill.fill_basis).startswith("probe")
        ]
        if not probe_fills:
            continue
        marks = marks_by_date.get(fill_date)
        if marks is None:
            warnings.append(
                f"probe slippage disclosure skipped for {fill_date}: "
                f"no session bars were loaded for that date"
            )
            continue
        disclosures.extend(probe_slippage_disclosure(date_fills, marks))
    for anomaly in anomalies:
        warnings.append(
            f"unfulfilled buyback commitment: {anomaly['symbol']} sold "
            f"{anomaly['sold_quantity']} bought back "
            f"{anomaly['bought_back_quantity']} on {anomaly['trade_date']}"
        )

    drift_marks = {
        symbol: probe_marks[symbol]
        for symbol in sorted(held_symbols)
        if symbol in probe_marks
    }
    if held_symbols:
        absent = sorted(held_symbols - set(drift_marks))
        incomplete = sorted(
            symbol
            for symbol, slots in drift_marks.items()
            if len(slots) < len(PROBE_SESSION_TIMES)
        )
        if absent:
            warnings.append(
                f"probe drift unavailable for {', '.join(absent)}: "
                f"no minute bars for this round's trade date"
            )
        if incomplete:
            warnings.append(
                f"probe drift incomplete for {', '.join(incomplete)}: "
                f"some probe slots missing from minute_bars"
            )
    drift_close_bars: dict[str, Decimal] = {}
    drift_close_calibers: dict[str, str] = {}
    caliber_skipped: list[str] = []
    session_marks = marks_by_date.get(trade_date, {})
    for symbol in sorted(drift_marks):
        if raw_closes is not None and symbol in raw_closes:
            drift_close_bars[symbol] = raw_closes[symbol]
            drift_close_calibers[symbol] = (
                raw_close_calibers[symbol]
                if raw_close_calibers and symbol in raw_close_calibers
                else "minute_raw_close"
            )
        elif symbol in historical_forward_symbols and adjust != "none":
            caliber_skipped.append(symbol)
        elif symbol in session_marks:
            drift_close_bars[symbol] = session_marks[symbol]
            drift_close_calibers[symbol] = (
                "daily_raw_close" if adjust == "none" else "daily_forward_same_day"
            )
    if caliber_skipped:
        warnings.append(
            f"probe drift skipped for {', '.join(caliber_skipped)} on {trade_date}: "
            f"historical {adjust}-adjusted close cannot be compared with raw minute "
            f"bars without a raw close"
        )
    drift_rows = disclose_probe_drift(
        drift_marks,
        drift_close_bars,
        close_calibers=drift_close_calibers,
    )
    return {
        "buyback_anomalies": anomalies,
        "probe_slippage_disclosures": disclosures,
        "probe_drift_disclosures": drift_rows,
    }, warnings


def run_paper_round(
    *,
    store: DuckDBStore,
    calendar: TradingCalendar,
    trade_date: str,
    reports: Mapping[str, Mapping[str, Any]],
    previous_close: tuple[str, Mapping[str, Any]] | None,
    policy: BudgetPolicy,
    max_positions: int,
    now: datetime,
    adjust: str = "forward",
    position_profiles: Mapping[str, Mapping[str, Any]] | None = None,
    paper_account_ids: frozenset[str] = frozenset({PAPER_ACCOUNT_ID}),
    carryover: Sequence[tuple[str, str, Mapping[str, Any]]] | None = None,
    drawdown_circuit_breaker: bool = False,
    expand_t_legs: bool = False,
    amendments: Sequence[Mapping[str, Any]] = (),
) -> PaperRoundResult:
    """Run one paper execution round for ``trade_date``.

    ``amendments`` are open-before-market cancel/amend instructions (plan v2
    §3.5): only the previous-close batch's limit orders can be addressed --
    the day's own reports have not produced orders yet, and a carryover day's
    orders were already resolved at their own close.  Each instruction is
    screened (this trade date, stamped before 09:30 market time) and applied
    before matching; refusals travel in the result, nothing is dropped
    silently.

    ``expand_t_legs`` defaults to ``False`` as a second safety fuse because
    ``run_paper_round`` currently matches only at ``close`` / ``next_open``
    (no ``probe@HH:MM`` matching branch yet): expanding T legs prematurely
    would fill both legs at the same close price (zero spread, double fees).

    ``reports`` maps same-day session name to the frozen decision report of
    that session (``preopen``/``intraday``).  A same-day ``close`` report is
    deliberately not consumed here: its plans may only fill at the next
    session's open, so tomorrow's round picks it up as ``previous_close`` --
    reconciling it today would either double-count plans that have not had
    their turn, or invent fills for them.  ``previous_close`` is the previous
    trading day's close report paired with its date.

    ``carryover`` is the rescue lane for pending plans whose own evening round
    never ran (2026-12-18/12-21: the envelope outage killed the close
    automation and the evening paper round with it).  Each entry is
    ``(trade_date, session, report)`` for an earlier day's preopen/intraday
    report that still carries a fillable ``execution_plan_pending``.  Such a
    plan was approved for its own day's close before that close happened, so
    matching it against that day's already-frozen bar adds no hindsight -- it
    just performs the execution that was missed.  Idempotency stays with
    ``already_filled``: a report already absorbed by an earlier round is
    refused, never doubled.
    """

    if not isinstance(store, DuckDBStore):
        raise PaperRoundError("store must be a DuckDBStore")
    if store.read_only:
        raise PaperRoundError("the paper round needs a writable store")
    if now.tzinfo is None:
        raise PaperRoundError("now must be timezone-aware, not naive")
    from panfeng.portfolio.account import PortfolioRepository

    repository = PortfolioRepository(store)
    snapshot = repository.load(PAPER_ACCOUNT_ID, calendar=calendar)
    effective_policy = policy.scaled_to_equity(snapshot.account.total_equity)
    state = _paper_state_from_ledger(
        snapshot,
        max_positions=max_positions,
        as_of=datetime.fromisoformat(f"{trade_date}T23:59:00+08:00"),
        drawdown_circuit_breaker=drawdown_circuit_breaker,
    )
    ledger_fill_ids = frozenset(
        transaction.transaction_id for transaction in snapshot.portfolio.transactions
    )

    same_day_reports: dict[str, Mapping[str, Any]] = {}
    for session in _SAME_DAY_SESSIONS:
        report = reports.get(session)
        if report is not None:
            same_day_reports[session] = report

    # --- orders + matching (interleaved) --------------------------------
    # Build one batch at a time and match it before sizing the next: an order
    # that expires (e.g. limit_not_touched) must release the cash / risk /
    # slot it reserved before the batches that still get to trade today are
    # sized.  A build-all-then-match-all layout lets a dead order block later
    # sessions' budget (plan v2 P0-2).
    # Execution order: carryover (each report's own close) -> previous close
    # (today's open) -> today's preopen/intraday (today's close).  The
    # account-state cross-check stays on the untouched snapshot: every
    # same-day report describes the same pre-round ledger, and comparing it
    # against a rolled view would invent mismatches.
    state_mismatches: list[dict[str, Any]] = []
    order_batches: list[Any] = []
    created_at = now.astimezone(timezone.utc).isoformat()
    warnings: list[str] = []
    known_order_ids = frozenset(
        transaction.source_action_id
        for transaction in snapshot.portfolio.transactions
        if transaction.source_action_id
    )
    running_state = state
    fill_batches: list[FillBatch] = []

    close_bars, bar_warnings = load_session_bars(
        store.connection,
        trade_date=trade_date,
        adjust=adjust,
        require_fresh_close=False,
    )
    warnings.extend(bar_warnings)
    fresh_bars, fresh_bar_warnings = load_session_bars(
        store.connection,
        trade_date=trade_date,
        adjust=adjust,
        require_fresh_close=True,
    )
    warnings.extend(fresh_bar_warnings)
    # Settlement marks (fresh close preferred, stale stated) keyed per trade
    # date: the swing T review discloses probe fills against the close of the
    # fill's own date, including carryover dates matched below.
    round_marks = {symbol: bar.close for symbol, bar in close_bars.items()}
    round_marks.update({symbol: bar.close for symbol, bar in fresh_bars.items()})
    marks_by_date: dict[str, dict[str, Decimal]] = {trade_date: round_marks}

    tradability = None
    try:
        tradability = load_tradability(store.connection, trade_date=trade_date)
    except Exception as error:  # noqa: BLE001 - the gate must stay visibly on.
        # load_tradability already turns missing tables and unreadable
        # calendars into unknowns; an exception here is an unexpected bug.
        # Swallowing it silently would switch the limit/suspension gate off
        # with no trace, so the round continues but says so.
        warnings.append(f"tradability load failed ({error}); gate disabled")

    previous_orders: list[Any] = []
    previous_trade_date: str | None = None
    carryover_batches: list[Any] = []
    carryover_reports: list[Mapping[str, Any]] = []

    # Carryover first: an older day's pending plans fill at that day's close,
    # which precedes yesterday-close-at-today-open and today's own close.
    # Like ``previous_close``, no account-state cross-check: the report
    # described the ledger as it stood then, and it has legitimately moved
    # since -- ``already_filled`` keeps a replay from doubling.
    for entry_date, entry_session, entry_report in sorted(
        carryover or [], key=lambda item: (item[0], item[1])
    ):
        if entry_date >= trade_date:
            raise PaperRoundError(
                "carryover reports must be from an earlier trade date, got "
                f"{entry_date} for round {trade_date}"
            )
        entry_bars, entry_bar_warnings = load_session_bars(
            store.connection,
            trade_date=entry_date,
            adjust=adjust,
            require_fresh_close=True,
        )
        warnings.extend(entry_bar_warnings)
        marks_by_date[entry_date] = {
            symbol: bar.close for symbol, bar in entry_bars.items()
        }
        entry_tradability = None
        try:
            entry_tradability = load_tradability(
                store.connection, trade_date=entry_date
            )
        except Exception as error:  # noqa: BLE001 - the gate must stay visibly on.
            warnings.append(
                f"tradability load failed for {entry_date} ({error}); gate disabled"
            )
        carryover_reports.append(entry_report)
        batch = build_paper_orders(
            entry_report,
            account=running_state,
            policy=effective_policy,
            trade_date=entry_date,
            session=entry_session,
            created_at=created_at,
            expand_t_legs=expand_t_legs,
        )
        carryover_batches.append(batch)
        if batch.orders:
            matched = match_orders(
                batch.orders,
                account=running_state,
                policy=effective_policy,
                bars=entry_bars,
                trade_date=entry_date,
                fill_basis=FILL_BASIS_CLOSE,
                tradability=entry_tradability,
                already_filled=known_order_ids,
            )
            fill_batches.append(matched)
            running_state = _state_after_fills(
                running_state,
                batch.orders,
                [fill for fill in matched.fills if fill.fill_id not in ledger_fill_ids],
            )

    # Open-before-market amendments (plan v2 §3.5 / P3): screened first, then
    # applied to the previous-close batch only, after its orders are built.
    amendment_applied: list[dict[str, Any]] = []
    amendment_ignored: list[dict[str, Any]] = []
    applicable_amendments, screened_out = _screen_amendments(amendments, trade_date)
    amendment_ignored.extend(screened_out)

    if previous_close is not None:
        previous_trade_date, previous_report = previous_close
        # No account-state cross-check here, deliberately: the previous close
        # report described the account as it stood yesterday evening, and the
        # ledger has legitimately moved since (yesterday's own fills are in
        # it).  Flagging that as a mismatch would block every replay and
        # mislabel its plans "signal_without_order".  The report's plans are
        # still reconciled by order and fill outcome below -- a replay finds
        # its orders refused as already_filled instead of silently doubled.
        batch = build_paper_orders(
            previous_report,
            account=running_state,
            policy=effective_policy,
            trade_date=previous_trade_date,
            session="close",
            created_at=created_at,
            expand_t_legs=expand_t_legs,
        )
        # Open-before-market amendments (plan v2 §3.5 / P3): only this batch
        # can be cancelled or amended -- a previous-close limit order has not
        # entered the market yet.  Screening happened above; whatever is left
        # addresses plans of this report by (symbol, intent).
        batch, applied_amendments, ignored_amendments = apply_order_amendments(
            batch, applicable_amendments, effective_policy
        )
        amendment_applied.extend(applied_amendments)
        amendment_ignored.extend(ignored_amendments)
        previous_orders.append(batch)
        next_open_orders = [
            order for order in batch.orders if order.trade_date < trade_date
        ]
        if next_open_orders:
            # The next_open batch now reads the fresh daily bar: the limit
            # touch judgment needs the full (open, high, low) of the day, not
            # an intraday snapshot (plan v2 P0-1).
            matched = match_orders(
                next_open_orders,
                account=running_state,
                policy=effective_policy,
                bars=fresh_bars,
                trade_date=trade_date,
                fill_basis=FILL_BASIS_NEXT_OPEN,
                tradability=tradability,
                already_filled=known_order_ids,
            )
            fill_batches.append(matched)
            running_state = _state_after_fills(
                running_state,
                batch.orders,
                [fill for fill in matched.fills if fill.fill_id not in ledger_fill_ids],
            )

    for session in _SAME_DAY_SESSIONS:
        report = same_day_reports.get(session)
        if report is None:
            continue
        mismatch = reconcile_account_state(
            report,
            cash_available=state.cash_available,
            cash_reserved=state.cash_reserved,
        )
        if mismatch is not None:
            state_mismatches.append(mismatch)
            continue
        batch = build_paper_orders(
            report,
            account=running_state,
            policy=effective_policy,
            trade_date=trade_date,
            session=session,
            created_at=created_at,
            expand_t_legs=expand_t_legs,
        )
        order_batches.append(batch)
        same_day_orders = [
            order
            for order in batch.orders
            if batch.session in SESSIONS_DECIDED_BEFORE_CLOSE
        ]
        if same_day_orders:
            if not fresh_bars and close_bars:
                warnings.append(
                    f"no daily bar for {trade_date} was ingested after "
                    f"{_CLOSE_BAR_FRESH_AT[0]:02d}:{_CLOSE_BAR_FRESH_AT[1]:02d}; "
                    f"close-basis fills are refused rather than filled with a "
                    f"stale snapshot"
                )
            matched = match_orders(
                same_day_orders,
                account=running_state,
                policy=effective_policy,
                bars=fresh_bars,
                trade_date=trade_date,
                fill_basis=FILL_BASIS_CLOSE,
                tradability=tradability,
                already_filled=known_order_ids,
            )
            fill_batches.append(matched)
            running_state = _state_after_fills(
                running_state,
                batch.orders,
                [fill for fill in matched.fills if fill.fill_id not in ledger_fill_ids],
            )

    # --- writing --------------------------------------------------------
    # A fill whose id is already a ledger transaction was absorbed by an
    # earlier run of this same round (a scheduler retry).  The ledger will
    # dedupe it anyway, but the round must not count it twice either.
    all_fills = [
        fill
        for batch in fill_batches
        for fill in batch.fills
        if fill.fill_id not in ledger_fill_ids
    ]
    # --- swing T review --------------------------------------------------
    # Post-trade accounting over this round's own order book: buyback
    # commitments and probe slippage land in the report (and warnings), never
    # in the settlement.
    round_orders = [
        order
        for batch in (*carryover_batches, *order_batches, *previous_orders)
        for order in batch.orders
    ]
    # Probe-slot marks feed the observation-mode drift disclosure: held
    # symbols are G3's only legitimate trading surface, so only they are read.
    held_for_review = frozenset(state.held_symbols)
    held_symbols_sorted = sorted(held_for_review)
    probe_marks = load_probe_marks(
        store.connection,
        trade_date=trade_date,
        symbols=held_symbols_sorted,
    )
    raw_closes, raw_close_calibers = load_raw_session_closes(
        store.connection,
        trade_date=trade_date,
        symbols=held_symbols_sorted,
    )
    historical_forward_symbols = _has_newer_daily_bars(
        store.connection,
        trade_date=trade_date,
        adjust=adjust,
        symbols=held_symbols_sorted,
    )
    swing_t_review, review_warnings = _swing_t_review_section(
        round_orders,
        all_fills,
        marks_by_date,
        trade_date=trade_date,
        probe_marks=probe_marks,
        held_symbols=held_for_review,
        raw_closes=raw_closes,
        raw_close_calibers=raw_close_calibers,
        historical_forward_symbols=historical_forward_symbols,
        adjust=adjust,
    )
    warnings.extend(review_warnings)
    receipt = None
    pnl = None
    held_symbols = held_for_review
    if all_fills or held_symbols:
        # Marks prefer a fresh close bar; a symbol whose only bar is stale is
        # still marked (settlement needs every held symbol marked), but the
        # report says so -- a half-day close must not masquerade as the close.
        prices = {symbol: bar.close for symbol, bar in close_bars.items()}
        prices.update({symbol: bar.close for symbol, bar in fresh_bars.items()})
        stale_marks = sorted(set(close_bars) - set(fresh_bars))
        if stale_marks:
            warnings.append(
                f"settlement marks for {', '.join(stale_marks)} used bars not "
                f"ingested after {_CLOSE_BAR_FRESH_AT[0]:02d}:"
                f"{_CLOSE_BAR_FRESH_AT[1]:02d}"
            )
        prior_reports: dict[str, Mapping[str, Any]] = {}
        for report in (
            *same_day_reports.values(),
            *carryover_reports,
            *([previous_close[1]] if previous_close is not None else []),
        ):
            report_id = report.get("report_id")
            if isinstance(report_id, str):
                prior_reports[report_id] = report
        post_positions = _post_fill_positions(
            snapshot,
            all_fills,
            calendar=calendar,
            now=now,
        )
        planned_stops, effective_stops_by_role = _effective_structural_stops(
            store.connection,
            account_id=PAPER_ACCOUNT_ID,
            positions=post_positions,
            profiles=position_profiles or {},
            until=now,
        )
        risk_per_share, risk_warnings = _risk_per_share(
            all_fills,
            post_positions=post_positions,
            reports=prior_reports,
            planned_stops=planned_stops,
            effective_stops_by_role=effective_stops_by_role,
        )
        warnings.extend(risk_warnings)
        receipt = settle_into_store(
            store,
            account_id=PAPER_ACCOUNT_ID,
            fills=all_fills,
            calendar=calendar,
            prices=prices,
            risk_per_share=risk_per_share,
            snapshot_at=now,
            paper_account_ids=paper_account_ids,
        )
        settled = repository.load(PAPER_ACCOUNT_ID, calendar=calendar)
        pnl = replay_pnl(
            [
                {
                    "symbol": transaction.symbol,
                    "side": transaction.side,
                    "role": transaction.role,
                    "strategy_id": transaction.strategy_id,
                    "executed_at": transaction.executed_at.isoformat(),
                    "quantity": transaction.quantity,
                    "price": transaction.price,
                    "fee": transaction.fee,
                }
                for transaction in settled.portfolio.transactions
            ],
            initial_cash=settled.account.starting_cash,
        )

    # --- accounting for what was said ------------------------------------
    reconciliation = reconcile_round(
        [
            *same_day_reports.values(),
            *carryover_reports,
            *([previous_close[1]] if previous_close is not None else []),
        ],
        [*carryover_batches, *order_batches, *previous_orders],
        fill_batches,
        known_transaction_ids=ledger_fill_ids,
    )
    return PaperRoundResult(
        trade_date=trade_date,
        order_batches=tuple([*carryover_batches, *order_batches, *previous_orders]),
        fill_batches=tuple(fill_batches),
        receipt=receipt,
        pnl=pnl,
        reconciliation=reconciliation,
        state_mismatches=tuple(state_mismatches),
        warnings=tuple(warnings),
        swing_t_review=swing_t_review,
        amendments={"applied": amendment_applied, "ignored": amendment_ignored},
    )
