"""P0-1 gap #4 (TODO.md:72): downstream layers must not mutate upstream candidates.

The closure audit (docs/v2/implementation-plan/end-to-end/evidence/
p0-1-p0-2-closure/README.md, section 六 #4) flagged that the portfolio / budget
/ risk / position-state layers wrote derived fields *back into* the candidate
dict handed in by the provider.  This file locks the opposite invariant: the
upstream candidate facts a run receives are never changed by any downstream
layer.  The chain may copy and enrich them into the returned candidate list
(`strategy_candidates` in the bundle), but the provider's original objects stay
pristine, so a re-read or a second run never sees stale downstream derivations.

If any of these tests turn red, a downstream layer is mutating its input again.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from panfeng.automation.v2_pipeline import run_minimal_v2_pipeline
from panfeng.contracts import EvidenceStatus, SourceGate
from panfeng.portfolio.budget import BudgetContext, BudgetPolicy
from panfeng.portfolio.ledger import LotLedger, PortfolioSnapshot, PortfolioTransaction

TZ = timezone(timedelta(hours=8))
TRADE_DATE = "2026-09-22"
GENERATED_AT = datetime(2026, 9, 22, 7, 30, tzinfo=TZ)
SYMBOL = "600000.SH"


def _gate() -> SourceGate:
    return SourceGate(
        gate_id=f"source-gate:{TRADE_DATE}",
        status=EvidenceStatus.AVAILABLE,
        reason="sources available",
        evidence_refs=("fact:2026-09-22",),
    )


def _policy() -> BudgetPolicy:
    return BudgetPolicy(
        symbol_cap=Decimal("50000"),
        strategy_cap=Decimal("50000"),
        sector_cap=Decimal("50000"),
        correlation_cap=Decimal("50000"),
        hard_risk_cash_reserve=Decimal("1000"),
    )


def candidate(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "candidate_id": f"{SYMBOL}:{TRADE_DATE}:trend_reclaim_vwap",
        "code": SYMBOL,
        "structure_stage": "trend_extension",
        "setup_type": "trend_reclaim_vwap",
        "setup_status": "signal",
        "classification": "confirmed_entry",
        "action_type": "open",
        "entry_band": [9.9, 10.2],
        "pressure": 11.0,
        "invalidation": 9.0,
        "current_price": 10.0,
        "role": "trading",
        "strategy_id": "trend_reclaim_vwap",
        "evidence_refs": ["evidence:test"],
        "has_position": False,
    }
    base.update(overrides)
    return base


def t_candidate(**overrides: object) -> dict[str, object]:
    base = candidate(
        action_type="positive_t",
        classification="hold_manage",
        desired_quantity=500,
        current_price=10.0,
    )
    base.update(overrides)
    return base


def held_snapshot(
    *,
    trading: int = 500,
    core: int = 0,
    starting_cash: str = "100000",
) -> PortfolioSnapshot:
    ledger = LotLedger(starting_cash=Decimal(starting_cash), calendar=None)
    day = 21
    if trading:
        ledger.record(
            PortfolioTransaction(  # type: ignore[name-defined]  # noqa: F821
                transaction_id="tx-trading",
                symbol=SYMBOL,
                side="buy",
                quantity=trading,
                price=Decimal("9"),
                executed_at=datetime(2026, 9, day, 10, 0, tzinfo=TZ),
                role="trading",
                strategy_id="trend_reclaim_vwap",
                reconciliation_source="broker_import",
                account_id="paper-account-001",
                holding_horizon="swing_position",
                source_action_id=None,
                fee=Decimal("0"),
            )
        )
    if core:
        ledger.record(
            PortfolioTransaction(  # type: ignore[name-defined]  # noqa: F821
                transaction_id="tx-core",
                symbol=SYMBOL,
                side="buy",
                quantity=core,
                price=Decimal("9"),
                executed_at=datetime(2026, 9, day, 10, 30, tzinfo=TZ),
                role="core",
                strategy_id="trend_core",
                reconciliation_source="broker_import",
                account_id="paper-account-001",
                holding_horizon="cycle_position",
                source_action_id=None,
                fee=Decimal("0"),
            )
        )
    return ledger.snapshot_at(GENERATED_AT)


def _run(
    *, cand: dict[str, object], snapshot: PortfolioSnapshot, tmp_path: Path
) -> dict[str, object]:
    result = run_minimal_v2_pipeline(
        run_id=f"{TRADE_DATE}-close-mutation-check",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "c" * 64,
        source_gate=_gate(),
        output_dir=tmp_path,
        candidate_provider=lambda: (cand,),
        portfolio_snapshot=snapshot,
        budget_context=BudgetContext(
            as_of=GENERATED_AT, available_cash=snapshot.cash_balance
        ),
        budget_policy=_policy(),
        risk_budget=Decimal("1000"),
        tradability=None,
    )
    return result.bundle.to_dict()["payload"]


def _snapshot(value: object) -> object:
    return json.loads(json.dumps(value, default=str, sort_keys=True))


def test_flat_account_open_candidate_is_not_mutated(tmp_path: Path) -> None:
    """Exercises the sizing / risk / budget write-back path."""
    cand = candidate()
    before = _snapshot(cand)
    _run(cand=cand, snapshot=held_snapshot(trading=0), tmp_path=tmp_path)
    after = _snapshot(cand)
    assert before == after


def test_held_position_t_candidate_is_not_mutated(tmp_path: Path) -> None:
    """Exercises the position-state / tradability / T-leg write-back path."""
    cand = t_candidate()
    before = _snapshot(cand)
    _run(cand=cand, snapshot=held_snapshot(trading=500), tmp_path=tmp_path)
    after = _snapshot(cand)
    assert before == after
