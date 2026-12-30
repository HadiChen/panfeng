"""Local automation overrides: bind an account without touching the published config.

Why this exists: `configs/automation.yaml` is published, and
`test_heartbeat_portfolio.py::test_shipped_automation_config_has_no_live_portfolio_binding`
rightfully pins that the published config carries **no live account binding** —
otherwise a fresh checkout degrades because no account has ever been imported.

But development (and paper trading) *needs* a binding.  Without a local override
path the only way to get one is to edit the published file, which breaks that
contract.  This module pins the escape hatch instead: a sibling
``automation.local.yaml`` that is never committed.

The contract that matters: **absent a local file, behaviour must be identical to
before.**  The override is opt-in by presence, never a silent default.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from panfeng.automation.signal_input import load_automation_config
from panfeng.config import load_watchlist

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "configs" / "automation.yaml"

LOCAL_YAML = """
portfolio:
  account_id: paper-account-001
  budget_policy:
    symbol_cap_ratio: "0.20"
    strategy_cap_ratio: "0.80"
    sector_cap_ratio: "0.40"
    correlation_cap_ratio: "0.20"
    hard_risk_cash_reserve: "10000"
  max_staleness_sessions: 60
"""


def _load(tmp_path: Path, *, local_path: Path | None):
    return load_automation_config(
        CONFIG_PATH,
        watchlist=load_watchlist(root=ROOT),
        project_root=ROOT,
        local_path=local_path,
    )


def test_local_override_binds_the_account(tmp_path: Path) -> None:
    local = tmp_path / "automation.local.yaml"
    local.write_text(LOCAL_YAML, encoding="utf-8")

    config = _load(tmp_path, local_path=local)

    assert config.portfolio is not None
    assert config.portfolio.account_id == "paper-account-001"
    assert config.portfolio.budget_policy.symbol_cap_ratio == Decimal("0.20")
    assert config.portfolio.budget_policy.strategy_cap_ratio == Decimal("0.80")
    assert config.portfolio.budget_policy.hard_risk_cash_reserve == Decimal("10000")
    assert config.portfolio.max_staleness_sessions == 60


def test_without_a_local_file_the_account_stays_unbound(tmp_path: Path) -> None:
    """The published config must stay unbound — this is the whole point."""

    config = _load(tmp_path, local_path=tmp_path / "does-not-exist.yaml")

    assert config.portfolio is None


def test_absent_local_file_leaves_everything_else_untouched(tmp_path: Path) -> None:
    baseline = _load(tmp_path, local_path=tmp_path / "does-not-exist.yaml")
    local = tmp_path / "automation.local.yaml"
    local.write_text(LOCAL_YAML, encoding="utf-8")
    overridden = _load(tmp_path, local_path=local)

    assert (
        overridden.history_lookback_calendar_days
        == baseline.history_lookback_calendar_days
    )
    assert overridden.max_probe_candidates == baseline.max_probe_candidates
    assert overridden.sector_by_symbol == baseline.sector_by_symbol


def test_local_override_rejects_unknown_keys(tmp_path: Path) -> None:
    local = tmp_path / "automation.local.yaml"
    local.write_text("portfolio:\n  account_id: x\nbogus_key: 1\n", encoding="utf-8")

    with pytest.raises(ValueError, match="unsupported keys"):
        _load(tmp_path, local_path=local)


def test_local_override_rejects_a_non_mapping(tmp_path: Path) -> None:
    local = tmp_path / "automation.local.yaml"
    local.write_text("- just\n- a\n- list\n", encoding="utf-8")

    with pytest.raises(ValueError, match="mapping"):
        _load(tmp_path, local_path=local)
