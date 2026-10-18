"""Research-only execution layer: paper orders, matching and settlement.

Nothing here talks to a broker.  The package exists so the decision chain has
something to hand its intentions to that is *not* the ledger: an order can be
refused with a reason, a fill cannot.  PT-2 (orders), PT-3 (matching) and PT-4
(the account write-back) live here.
"""

from .broker import (
    FILL_BASIS_CLOSE,
    FILL_BASIS_NEXT_OPEN,
    SESSIONS_DECIDED_BEFORE_CLOSE,
    Fill,
    FillBatch,
    FillRejection,
    SessionBar,
    match_orders,
)
from .orders import (
    LOT_SIZE,
    SCHEMA_VERSION,
    OrderRejection,
    PaperAccountState,
    PaperOrder,
    PaperOrderBatch,
    PositionState,
    build_paper_orders,
)
from .settlement import (
    PAPER_ACCOUNT_ID,
    PAPER_RECONCILIATION_SOURCE,
    CashReconciliation,
    SettlementError,
    SettlementReceipt,
    SettledAccount,
    account_row_counts,
    apply_settlement,
    ensure_paper_account,
    fill_to_transaction,
    settle_fills,
    settle_into_store,
)

__all__ = [
    "FILL_BASIS_CLOSE",
    "FILL_BASIS_NEXT_OPEN",
    "LOT_SIZE",
    "PAPER_ACCOUNT_ID",
    "PAPER_RECONCILIATION_SOURCE",
    "SCHEMA_VERSION",
    "SESSIONS_DECIDED_BEFORE_CLOSE",
    "CashReconciliation",
    "Fill",
    "FillBatch",
    "FillRejection",
    "OrderRejection",
    "PaperAccountState",
    "PaperOrder",
    "PaperOrderBatch",
    "PositionState",
    "SessionBar",
    "SettlementError",
    "SettlementReceipt",
    "SettledAccount",
    "account_row_counts",
    "apply_settlement",
    "build_paper_orders",
    "ensure_paper_account",
    "fill_to_transaction",
    "match_orders",
    "settle_fills",
    "settle_into_store",
]
