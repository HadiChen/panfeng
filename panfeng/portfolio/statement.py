"""Convert a broker statement into the account-snapshot contract.

Offline, deterministic, no network, no broker.  The supported input is whatever
the user can actually get out of their own broker: a copied table (tab, comma or
column-aligned), an OCR of a screenshot, or a CSV export.  This module exists
because the acceptance of batch 6 needs a real desensitised statement and most
retail channels -- notably the macOS 同花顺 client -- ship no export code path at
all, so "export to Excel" is not always an available step.

The conversion is deliberately conservative.  A row that cannot be represented
in the ledger contract is rejected with a reason rather than guessed at:

* an odd lot (the ledger only accepts whole 100-share lots);
* a non-positive price;
* a non-trade cash movement (bank transfer, dividend, interest, bonus shares) --
  the contract has no transaction type for it, so it must be folded into
  ``starting_cash`` instead of being silently dropped;
* a security the statement only names without a code.

Rejections are reported, never swallowed: a statement that loses rows will fail
cash reconciliation, and it is far better to see why than to write a plausible
but wrong ledger.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any

from panfeng.data.time_context import MARKET_TZ
from panfeng.portfolio.account import _HOLDING_HORIZONS, _POSITION_ROLES
from panfeng.portfolio.ledger import ROUND_LOT_SIZE

__all__ = [
    "ParsedTransaction",
    "RejectedRow",
    "StatementDefaults",
    "StatementParseResult",
    "build_account_payload",
    "derive_starting_cash",
    "parse_statement",
]

# Ordered longest-match table.  A header cell is assigned to the role whose
# keyword is the longest substring of the cell, so 成交金额 beats 金额 and
# 业务名称 beats 名称.
_COLUMN_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "date",
        ("成交日期", "发生日期", "交易日期", "委托日期", "日期", "date"),
    ),
    (
        "time",
        ("成交时间", "委托时间", "发生时间", "交易时间", "时间", "time"),
    ),
    (
        "transaction_id",
        ("成交编号", "委托编号", "合同编号", "流水号", "成交序号", "transaction_id"),
    ),
    (
        "symbol",
        ("证券代码", "股票代码", "证券编码", "合约代码", "代码", "symbol", "code"),
    ),
    ("name", ("证券名称", "股票名称", "证券简称", "名称", "简称", "name")),
    (
        "side",
        (
            "买卖标志",
            "买卖方向",
            "委托方向",
            "交易类别",
            "业务名称",
            "操作",
            "摘要",
            "方向",
            "side",
        ),
    ),
    (
        "quantity",
        (
            "成交数量",
            "成交股数",
            "交易数量",
            "发生数量",
            "数量",
            "quantity",
            "qty",
            "vol",
        ),
    ),
    ("price", ("成交价格", "成交均价", "委托价格", "成交单价", "价格", "price")),
    ("amount", ("成交金额", "发生金额", "交易金额", "成交额", "金额", "amount")),
    (
        "fee",
        (
            "手续费",
            "交易费用",
            "佣金",
            "净佣金",
            "印花税",
            "过户费",
            "其他费用",
            "费用",
            "fee",
            "commission",
        ),
    ),
)

_BUY_TOKENS = ("买入", "证券买入", "买", "buy")
_SELL_TOKENS = ("卖出", "证券卖出", "卖", "sell")

# Cash movements that are not trades.  The contract only models buy/sell, so
# these cannot be represented as transactions without corrupting the ledger.
_NON_TRADE_TOKENS = (
    "银行转帐",
    "银行转账",
    "银证转账",
    "银证转帐",
    "红利",
    "股息",
    "利息",
    "送股",
    "转增",
    "红股",
)

_DELIMITERS = ("\t", ",", ";", "|", "ws")

_TIMESTAMP_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%Y/%m/%d",
    "%Y%m%d %H:%M:%S",
    "%Y%m%d %H%M%S",
    "%Y%m%d",
)

_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")
_TIME_RE = re.compile(r"\d{1,2}:\d{2}")
_TIME_FORMATS = ("%H:%M:%S", "%H:%M", "%H%M%S")
_THSCODE_RE = re.compile(r"^(\d{6})\.(SH|SZ|BJ)$")
_PREFIXED_CODE_RE = re.compile(r"^(SH|SZ|BJ)(\d{6})$")
_BARE_CODE_RE = re.compile(r"^(\d{6})$")

# 六位裸代码的市场推断规则。**两位前缀优先**，命中即返回；未命中才落到首字符兜底。
# 只按首字符判断会出两类静默错误：
#   - 沪市基金/ETF（50/51/52/56/58 开头）首字符是 5，会被兜底判成 .SZ；
#   - 北交所 2024 起启用的 92 段首字符是 9，会被兜底判成 .SH。
_MARKET_BY_PREFIX2: dict[str, str] = {
    # 沪市基金 / ETF / LOF
    "50": "SH",
    "51": "SH",
    "52": "SH",
    "56": "SH",
    "58": "SH",
    # 沪市可转债
    "11": "SH",
    # 科创板（首字符 6 兜底同样命中，显式列出防止将来改动兜底时丢失）
    "68": "SH",
    # 深市基金 / ETF / LOF
    "15": "SZ",
    "16": "SZ",
    # 深市可转债
    "12": "SZ",
    # 创业板（首字符 3 兜底同样命中）
    "30": "SZ",
    # 北交所（含 92 段；首字符 9 会被兜底错判成沪市）
    "43": "BJ",
    "83": "BJ",
    "87": "BJ",
    "88": "BJ",
    "92": "BJ",
}
_MARKET_BY_HEAD: dict[str, str] = {
    "6": "SH",  # 沪市主板 / 科创板
    "9": "SH",  # 沪 B
    "4": "BJ",  # 北交所
    "8": "BJ",  # 北交所
}


class _Rejection(Exception):
    """Internal: a single row cannot be represented in the contract."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class StatementDefaults:
    """Annotation defaults applied to every parsed transaction.

    The broker cannot supply these: ``role``, ``strategy_id`` and
    ``holding_horizon`` are project-internal semantics, so they are either
    defaulted here or overridden per transaction through ``annotations``.
    """

    strategy_id: str
    reconciliation_source: str
    role: str = "core"
    holding_horizon: str = "swing_position"

    def __post_init__(self) -> None:
        if self.role not in _POSITION_ROLES:
            raise ValueError("unsupported role")
        if self.holding_horizon not in _HOLDING_HORIZONS:
            raise ValueError("unsupported holding_horizon")
        if not self.strategy_id.strip():
            raise ValueError("strategy_id must not be empty")
        if not self.reconciliation_source.strip():
            raise ValueError("reconciliation_source must not be empty")


@dataclass(frozen=True)
class ParsedTransaction:
    transaction_id: str
    symbol: str
    side: str
    quantity: int
    price: Decimal
    fee: Decimal
    executed_at: datetime
    role: str
    strategy_id: str
    holding_horizon: str
    reconciliation_source: str
    source_row: int


@dataclass(frozen=True)
class RejectedRow:
    row_number: int
    reason: str
    raw: str


@dataclass(frozen=True)
class StatementParseResult:
    transactions: tuple[ParsedTransaction, ...] = ()
    rejected: tuple[RejectedRow, ...] = ()
    warnings: tuple[str, ...] = ()
    columns: Mapping[str, tuple[int, ...]] = field(default_factory=dict)
    unresolved_names: tuple[str, ...] = ()


def _clean_cell(value: object) -> str:
    text = str(value)
    return text.replace("\u3000", " ").strip().strip('"').strip("'").strip()


def _money(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _to_decimal(value: Decimal | int | str) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise ValueError("value must not be a boolean")
    if isinstance(value, int):
        return Decimal(value)
    try:
        return Decimal(_clean_cell(value).replace(",", ""))
    except (InvalidOperation, ArithmeticError) as exc:
        raise ValueError(f"cannot read a decimal from {value!r}") from exc


def _decimal(raw: object) -> Decimal | None:
    text = _clean_cell(raw).replace(",", "").replace("，", "")
    for symbol in ("￥", "¥", "$", " "):
        text = text.replace(symbol, "")
    if text in {"", "-", "--", "—", "/"}:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        match = _NUMBER_RE.search(text)
        if match is None:
            return None
        try:
            return Decimal(match.group(0))
        except InvalidOperation:
            return None


def _parse_timestamp(raw: object) -> datetime | None:
    text = _clean_cell(raw).replace("T", " ")
    if not text:
        return None
    parsed: datetime | None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        parsed = None
    if parsed is None:
        for candidate in _TIMESTAMP_FORMATS:
            try:
                parsed = datetime.strptime(text, candidate)
            except ValueError:
                continue
            break
    if parsed is None:
        return None
    return parsed.replace(tzinfo=MARKET_TZ) if parsed.tzinfo is None else parsed


def _has_time_component(raw: object) -> bool:
    return bool(_TIME_RE.search(_clean_cell(raw)))


def _parse_time_of_day(raw: object) -> time | None:
    text = _clean_cell(raw)
    if not text:
        return None
    for candidate in _TIME_FORMATS:
        try:
            return datetime.strptime(text, candidate).time()
        except ValueError:
            continue
    return None


def _normalise_symbol(raw: object) -> str | None:
    text = _clean_cell(raw).upper().replace(" ", "")
    if not text:
        return None
    match = _THSCODE_RE.match(text)
    if match is not None:
        return f"{match.group(1)}.{match.group(2)}"
    match = _PREFIXED_CODE_RE.match(text)
    if match is not None:
        return f"{match.group(2)}.{match.group(1)}"
    match = _BARE_CODE_RE.match(text)
    if match is None:
        return None
    digits = match.group(1)
    exchange = _MARKET_BY_PREFIX2.get(digits[:2])
    if exchange is None:
        exchange = _MARKET_BY_HEAD.get(digits[0], "SZ")
    return f"{digits}.{exchange}"


def _normalise_side(raw: object) -> str | None:
    text = _clean_cell(raw).lower()
    if not text:
        return None
    if any(token in text for token in _SELL_TOKENS):
        return "sell"
    if any(token in text for token in _BUY_TOKENS):
        return "buy"
    return None


def _non_trade_reason(raw: object) -> str | None:
    text = _clean_cell(raw)
    for token in _NON_TRADE_TOKENS:
        if token in text:
            return (
                f"non-trade cash movement ({token}) cannot be represented as a "
                "buy/sell transaction; fold it into starting_cash"
            )
    return None


def _split_line(line: str, delimiter: str) -> list[str]:
    if delimiter == "ws":
        return [cell for cell in re.split(r"\s{2,}", line.strip())]
    # Brokers quote any field containing a thousands separator, so a naive split
    # would shift every later column; csv handles the quoting.
    reader = csv.reader(io.StringIO(line), delimiter=delimiter, skipinitialspace=True)
    try:
        return next(reader)
    except StopIteration:
        return []


def _detect_delimiter(lines: Sequence[str]) -> str:
    best: str | None = None
    best_score = 0
    for delimiter in _DELIMITERS:
        widths = [len(_split_line(line, delimiter)) for line in lines if line.strip()]
        if not widths:
            continue
        width = max(widths)
        if width < 2:
            continue
        hits = sum(1 for candidate in widths if candidate == width)
        score = width * hits
        if score > best_score:
            best_score = score
            best = delimiter
    if best is None:
        raise ValueError("could not detect a table layout in the broker statement")
    return best


def _match_columns(header: Sequence[str]) -> dict[str, list[int]]:
    assigned: dict[str, list[int]] = {}
    for index, cell in enumerate(header):
        text = _clean_cell(cell).lower()
        if not text:
            continue
        best_role: str | None = None
        best_length = 0
        for role, keywords in _COLUMN_KEYWORDS:
            for keyword in keywords:
                if keyword in text and len(keyword) > best_length:
                    best_role = role
                    best_length = len(keyword)
        if best_role is None:
            continue
        assigned.setdefault(best_role, []).append(index)
    return assigned


def _find_header(
    rows: Sequence[Sequence[str]],
) -> tuple[int, dict[str, list[int]]]:
    for index, row in enumerate(rows):
        mapping = _match_columns(row)
        if len(mapping) < 3:
            continue
        if "symbol" not in mapping and "name" not in mapping:
            continue
        if "date" not in mapping and "quantity" not in mapping:
            continue
        return index, mapping
    raise ValueError("could not find a statement header row")


def _cell(cells: Sequence[str], mapping: Mapping[str, list[int]], role: str) -> str:
    index = mapping.get(role, [None])[0]  # type: ignore[list-item]
    if index is None or index >= len(cells):
        return ""
    return _clean_cell(cells[index])


def _integral_quantity(raw: object) -> int | None:
    value = _decimal(raw)
    if value is None:
        return None
    if value != value.to_integral_value():
        return None
    return int(value)


def _fallback_transaction_id(
    *, executed_at: datetime, symbol: str, side: str, quantity: int, ordinal: int
) -> str:
    stamp = executed_at.strftime("%Y%m%dT%H%M%S")
    return f"stmt-{stamp}-{symbol}-{side}-{quantity}-{ordinal}"


@dataclass
class _RowContext:
    cells: Sequence[str]
    mapping: Mapping[str, list[int]]
    defaults: StatementDefaults
    annotations: Mapping[str, Mapping[str, str]]
    row_number: int
    ordinal: int


def _annotation_for(
    annotations: Mapping[str, Mapping[str, str]],
    *,
    symbol: str,
    transaction_id: str,
) -> Mapping[str, str]:
    for key in (f"symbol:{symbol}", transaction_id):
        found = annotations.get(key)
        if isinstance(found, Mapping):
            return found
    return {}


def _parse_row(context: _RowContext) -> ParsedTransaction:
    cells = context.cells
    mapping = context.mapping
    defaults = context.defaults

    raw_date = _cell(cells, mapping, "date")
    moment = _parse_timestamp(raw_date)
    if moment is None:
        raise _Rejection(f"unreadable execution timestamp {raw_date!r}")
    if not _has_time_component(raw_date):
        raw_time = _cell(cells, mapping, "time")
        if raw_time:
            time_of_day = _parse_time_of_day(raw_time)
            if time_of_day is None:
                raise _Rejection(f"unreadable execution time {raw_time!r}")
            moment = moment.replace(
                hour=time_of_day.hour,
                minute=time_of_day.minute,
                second=time_of_day.second,
                microsecond=0,
            )
    executed_at = moment

    raw_side = _cell(cells, mapping, "side")
    non_trade = _non_trade_reason(raw_side)
    if non_trade is not None:
        raise _Rejection(non_trade)

    raw_symbol = _cell(cells, mapping, "symbol")
    symbol = _normalise_symbol(raw_symbol)
    if symbol is None:
        name = _cell(cells, mapping, "name")
        if name:
            raise _Rejection(f"security {name!r} has no code; add its code manually")
        raise _Rejection(f"unrecognised security code {raw_symbol!r}")

    quantity = _integral_quantity(_cell(cells, mapping, "quantity"))
    if quantity is None:
        raise _Rejection("unreadable quantity")
    if quantity <= 0:
        raise _Rejection("quantity must be positive")
    if quantity % ROUND_LOT_SIZE != 0:
        raise _Rejection(
            f"quantity {quantity} is not a whole {ROUND_LOT_SIZE}-share lot"
        )

    amount = None
    if "amount" in mapping:
        amount = _decimal(_cell(cells, mapping, "amount"))

    side = _normalise_side(raw_side)
    if side is None:
        if not raw_side and amount is not None and amount != 0:
            side = "buy" if amount < 0 else "sell"
    if side is None:
        raise _Rejection(f"unreadable direction {raw_side!r}")

    price = _decimal(_cell(cells, mapping, "price"))
    if price is None and amount is not None:
        price = abs(amount) / Decimal(quantity)
    if price is None:
        raise _Rejection("no price and no amount to derive one from")
    if price <= 0:
        raise _Rejection("price must be positive")

    fee = Decimal("0")
    for index in mapping.get("fee", []):
        if index < len(cells):
            component = _decimal(cells[index])
            if component is not None:
                fee += component
    if fee < 0:
        raise _Rejection("fee must be non-negative")

    transaction_id = _cell(cells, mapping, "transaction_id")
    if not transaction_id:
        transaction_id = _fallback_transaction_id(
            executed_at=executed_at,
            symbol=symbol,
            side=side,
            quantity=quantity,
            ordinal=context.ordinal,
        )

    annotation = _annotation_for(
        context.annotations, symbol=symbol, transaction_id=transaction_id
    )
    role = annotation.get("role", defaults.role)
    if role not in _POSITION_ROLES:
        raise _Rejection(f"unsupported role {role!r}")
    holding_horizon = annotation.get("holding_horizon", defaults.holding_horizon)
    if holding_horizon not in _HOLDING_HORIZONS:
        raise _Rejection(f"unsupported holding_horizon {holding_horizon!r}")
    strategy_id = annotation.get("strategy_id", defaults.strategy_id)
    if not strategy_id.strip():
        raise _Rejection("strategy_id must not be empty")

    return ParsedTransaction(
        transaction_id=transaction_id,
        symbol=symbol,
        side=side,
        quantity=quantity,
        price=price,
        fee=fee,
        executed_at=executed_at,
        role=role,
        strategy_id=strategy_id,
        holding_horizon=holding_horizon,
        reconciliation_source=defaults.reconciliation_source,
        source_row=context.row_number,
    )


def parse_statement(
    text: str,
    *,
    defaults: StatementDefaults,
    annotations: Mapping[str, Mapping[str, str]] | None = None,
) -> StatementParseResult:
    """Parse a pasted or exported broker statement into ledger transactions."""

    if not isinstance(text, str):
        raise ValueError("statement text must be a string")
    if not isinstance(defaults, StatementDefaults):
        raise ValueError("defaults must be a StatementDefaults")
    annotation_map: Mapping[str, Mapping[str, str]] = annotations or {}

    lines = text.splitlines()
    delimiter = _detect_delimiter(lines)
    rows = [_split_line(line, delimiter) for line in lines if line.strip()]
    header_index, mapping = _find_header(rows)

    warnings: list[str] = []
    if "fee" not in mapping:
        warnings.append(
            "no fee column could be detected: every transaction carries fee 0 and cash "
            "reconciliation will fail unless fees are folded into starting_cash"
        )

    transactions: list[ParsedTransaction] = []
    rejected: list[RejectedRow] = []
    unresolved_names: list[str] = []
    derived_side = False

    header_width = len(rows[header_index])
    for ordinal, cells in enumerate(rows[header_index + 1 :]):
        row_number = header_index + 2 + ordinal
        if len(cells) != header_width:
            # A short row silently shifts every later column, which would corrupt
            # the direction, price and fee of that row.  Fail closed instead.
            rejected.append(
                RejectedRow(
                    row_number=row_number,
                    reason=(
                        f"column count mismatch: the header has {header_width} columns "
                        f"but this row has {len(cells)}; fix the paste so the columns line up"
                    ),
                    raw=delimiter.join(_clean_cell(cell) for cell in cells),
                )
            )
            continue
        context = _RowContext(
            cells=cells,
            mapping=mapping,
            defaults=defaults,
            annotations=annotation_map,
            row_number=row_number,
            ordinal=ordinal,
        )
        try:
            parsed = _parse_row(context)
        except _Rejection as rejection:
            rejected.append(
                RejectedRow(
                    row_number=row_number,
                    reason=rejection.reason,
                    raw=delimiter.join(_clean_cell(cell) for cell in cells),
                )
            )
            if "has no code" in rejection.reason:
                unresolved_names.append(_cell(cells, mapping, "name"))
            continue
        if not _cell(cells, mapping, "side"):
            derived_side = True
        transactions.append(parsed)

    if derived_side:
        warnings.append(
            "direction column was absent for at least one row: side was derived from the "
            "sign of the amount column, and non-trade cash movements cannot be detected "
            "that way"
        )
    if (
        "fee" in mapping
        and transactions
        and all(item.fee == 0 for item in transactions)
    ):
        warnings.append(
            "a fee column was detected but every fee reads as 0: verify the statement "
            "actually carries commission before trusting cash reconciliation"
        )
    if rejected:
        warnings.append(
            f"{len(rejected)} row(s) were rejected and are NOT in the ledger; "
            "cash reconciliation will fail until they are accounted for"
        )
    if unresolved_names:
        warnings.append(
            "some securities were named without a code; supply one via annotations "
            "or fix the statement: " + ", ".join(sorted(set(unresolved_names)))
        )

    return StatementParseResult(
        transactions=tuple(transactions),
        rejected=tuple(rejected),
        warnings=tuple(warnings),
        columns={role: tuple(indices) for role, indices in mapping.items()},
        unresolved_names=tuple(dict.fromkeys(unresolved_names)),
    )


def derive_starting_cash(
    transactions: Sequence[ParsedTransaction], *, cash_available: Decimal | str
) -> Decimal:
    """Back out the implied opening cash from the closing cash and the flow.

    ``cash_available = starting_cash + sum(sell - fee) - sum(buy + fee)``, so the
    opening cash is the closing cash plus the net outflow.  Note that this makes
    the importer's reconciliation check true by construction: it can no longer
    detect a statement that is missing rows.
    """

    available = _to_decimal(cash_available)
    outflow = sum(
        (
            transaction.price * transaction.quantity + transaction.fee
            for transaction in transactions
            if transaction.side == "buy"
        ),
        Decimal("0"),
    )
    inflow = sum(
        (
            transaction.price * transaction.quantity - transaction.fee
            for transaction in transactions
            if transaction.side == "sell"
        ),
        Decimal("0"),
    )
    return available + outflow - inflow


def _transaction_payload(transaction: ParsedTransaction) -> dict[str, Any]:
    return {
        "transaction_id": transaction.transaction_id,
        "symbol": transaction.symbol,
        "side": transaction.side,
        "quantity": transaction.quantity,
        "price": _money(transaction.price),
        "fee": _money(transaction.fee),
        "executed_at": transaction.executed_at.isoformat(),
        "role": transaction.role,
        "strategy_id": transaction.strategy_id,
        "reconciliation_source": transaction.reconciliation_source,
        "holding_horizon": transaction.holding_horizon,
    }


def build_account_payload(
    *,
    account_id: str,
    snapshot_at: str | datetime,
    cash_available: Decimal | str,
    transactions: Sequence[ParsedTransaction],
    starting_cash: Decimal | str | None = None,
    cash_reserved: Decimal | str = Decimal("0"),
    total_equity: Decimal | str | None = None,
    risk_budget: Decimal | str = Decimal("0"),
    used_risk_budget: Decimal | str = Decimal("0"),
    version: int = 1,
    reconciliation_status: str | None = None,
) -> dict[str, Any]:
    """Assemble the contract payload accepted by ``import_account_snapshot``."""

    if not isinstance(account_id, str) or not account_id.strip():
        raise ValueError("account_id must be a non-empty string")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ValueError("version must be a positive integer")

    available = _to_decimal(cash_available)
    if available < 0:
        raise ValueError("cash_available must be non-negative")

    if isinstance(snapshot_at, datetime):
        moment: datetime | None = snapshot_at
    else:
        moment = _parse_timestamp(snapshot_at)
    if moment is None:
        raise ValueError("snapshot_at must be an ISO 8601 timestamp")
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=MARKET_TZ)

    ordered = tuple(
        sorted(transactions, key=lambda item: (item.executed_at, item.transaction_id))
    )
    for transaction in ordered:
        if transaction.executed_at > moment:
            raise ValueError("transaction cannot be later than account snapshot")

    warnings: list[str] = []
    if starting_cash is None:
        opening = derive_starting_cash(ordered, cash_available=available)
        warnings.append(
            "starting_cash was derived from cash_available and the replayed transactions, "
            "so the derived figure is unverified against the broker opening balance: the "
            "importer's cash reconciliation is satisfied by construction and can no longer "
            "detect a statement that is missing rows"
        )
        status = "pending"
    else:
        opening = _to_decimal(starting_cash)
        status = "reconciled"
    if opening < 0:
        raise ValueError(
            "derived starting_cash is negative: the statement is missing transactions or "
            "cash_available is wrong"
        )
    if reconciliation_status is not None:
        if reconciliation_status not in {
            "pending",
            "reconciled",
            "mismatch",
            "unknown",
        }:
            raise ValueError("unsupported reconciliation_status")
        status = reconciliation_status

    reserved = _to_decimal(cash_reserved)
    if reserved > available:
        raise ValueError("cash_reserved cannot exceed cash_available")
    budget = _to_decimal(risk_budget)
    used_budget = _to_decimal(used_risk_budget)
    if used_budget > budget:
        raise ValueError("used_risk_budget cannot exceed risk_budget")
    equity = available if total_equity is None else _to_decimal(total_equity)

    return {
        "schema_version": 1,
        "artifact_type": "broker_statement_import_input",
        "research_only": True,
        "offline": True,
        "account": {
            "account_id": account_id,
            "starting_cash": _money(opening),
            "cash_available": _money(available),
            "cash_reserved": _money(reserved),
            "total_equity": _money(equity),
            "risk_budget": _money(budget),
            "used_risk_budget": _money(used_budget),
            "snapshot_at": moment.isoformat(),
            "version": version,
            "reconciliation_status": status,
        },
        "transactions": [_transaction_payload(item) for item in ordered],
        "warnings": warnings,
    }
