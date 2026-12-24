"""2026-12-24 风险口径：权益比例预算、总在场风险帽、回撤熔断与存储迁移。

这些是账户级常量与派生函数（预算、熔断共用同一口径），另外钉住
``022_risk_policy.sql`` 对旧库的回填结果：新增列、按权益 1%/3% 重定
``risk_budget``/``total_risk_budget``、``peak_equity`` 以当前权益起算。
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import duckdb
import pytest

from panfeng.portfolio.budget import (
    DEFAULT_MAX_POSITIONS,
    DRAWDOWN_HALT_RATIO,
    MAX_STOP_DISTANCE_RATIO,
    SINGLE_TRADE_RISK_RATIO,
    TOTAL_RISK_RATIO,
    bootstrap_risk_caps,
    drawdown_halted,
    equity_drawdown_ratio,
    risk_caps_for_equity,
)

MIGRATION_022 = (
    Path(__file__).resolve().parents[1]
    / "panfeng"
    / "storage"
    / "migrations"
    / "022_risk_policy.sql"
)


def test_risk_ratios_match_the_agreed_caliber() -> None:
    assert SINGLE_TRADE_RISK_RATIO == Decimal("0.01")
    assert TOTAL_RISK_RATIO == Decimal("0.03")
    assert MAX_STOP_DISTANCE_RATIO == Decimal("0.10")
    assert DRAWDOWN_HALT_RATIO == Decimal("0.10")


def test_risk_caps_are_one_and_three_percent_of_equity_quantized() -> None:
    single, total = risk_caps_for_equity(Decimal("101495.617"))

    assert single == Decimal("1014.956170")
    assert total == Decimal("3044.868510")


def test_risk_caps_zero_equity_and_invalid_inputs() -> None:
    assert risk_caps_for_equity(Decimal("0")) == (
        Decimal("0.000000"),
        Decimal("0.000000"),
    )
    with pytest.raises(ValueError):
        risk_caps_for_equity(Decimal("-1"))
    with pytest.raises(ValueError):
        risk_caps_for_equity(True)  # type: ignore[arg-type]


def test_equity_drawdown_is_zero_at_or_above_peak() -> None:
    assert equity_drawdown_ratio(Decimal("100"), Decimal("100")) == Decimal("0")
    assert equity_drawdown_ratio(Decimal("100"), Decimal("120")) == Decimal("0")
    assert equity_drawdown_ratio(Decimal("0"), Decimal("50")) == Decimal("0")


def test_equity_drawdown_ratio_is_fraction_of_peak() -> None:
    assert equity_drawdown_ratio(Decimal("100"), Decimal("90")) == Decimal("0.1")
    assert equity_drawdown_ratio(Decimal("100000"), Decimal("85000")) == Decimal("0.15")


def test_drawdown_halted_requires_switch_on_and_threshold_reached() -> None:
    # 恰好 10% 回撤即触发（>= 阈值）
    assert drawdown_halted(Decimal("100"), Decimal("90"), enabled=True) is True
    assert drawdown_halted(Decimal("100"), Decimal("90.01"), enabled=True) is False
    # 开关关闭时即使深回撤也不熔断（观测模式）
    assert drawdown_halted(Decimal("100"), Decimal("50"), enabled=False) is False


def test_bootstrap_risk_caps_keep_total_cap_independent() -> None:
    """显式覆盖单笔预算时，总在场风险帽仍按权益×3% 派生，不跟着放大。"""

    single, total = bootstrap_risk_caps(Decimal("100000"))
    assert (single, total) == (
        Decimal("1000.000000"),
        Decimal("3000.000000"),
    )
    single, total = bootstrap_risk_caps(
        Decimal("100000"), single_trade_override=Decimal("2000")
    )
    assert (single, total) == (
        Decimal("2000"),
        Decimal("3000.000000"),
    )
    assert DEFAULT_MAX_POSITIONS == 6


def test_migration_022_backfills_risk_policy_columns(tmp_path: Path) -> None:
    db = tmp_path / "legacy.duckdb"
    conn = duckdb.connect(str(db))
    try:
        conn.execute(
            """
            CREATE TABLE holding_accounts (
                account_id VARCHAR PRIMARY KEY,
                starting_cash DECIMAL(18, 6) NOT NULL,
                cash_available DECIMAL(18, 6) NOT NULL,
                cash_reserved DECIMAL(18, 6) NOT NULL,
                total_equity DECIMAL(18, 6) NOT NULL,
                risk_budget DECIMAL(18, 6) NOT NULL,
                used_risk_budget DECIMAL(18, 6) NOT NULL,
                snapshot_at TIMESTAMP WITH TIME ZONE NOT NULL,
                version BIGINT NOT NULL,
                reconciliation_status VARCHAR NOT NULL,
                content_hash VARCHAR NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO holding_accounts VALUES
              ('paper-account-001', 100000, 92000, 10000, 100000, 2000, 0,
               TIMESTAMP '2026-10-19 15:30:00+08', 1, 'reconciled', 'h1'),
              ('real-ths-account-001', 0, 3000, 3000, -5, 2000, 0,
               TIMESTAMP '2026-10-19 15:30:00+08', 1, 'reconciled', 'h2')
            """
        )
        conn.execute(MIGRATION_022.read_text(encoding="utf-8"))

        rows = conn.execute(
            """
            SELECT account_id, risk_budget, total_risk_budget, peak_equity
            FROM holding_accounts ORDER BY account_id
            """
        ).fetchall()
    finally:
        conn.close()

    by_id = {row[0]: row[1:] for row in rows}
    assert by_id["paper-account-001"] == (
        Decimal("1000.000000"),
        Decimal("3000.000000"),
        Decimal("100000.000000"),
    )
    # 负权益账户按 0 计，不产生负预算/负峰值
    assert by_id["real-ths-account-001"] == (
        Decimal("0.000000"),
        Decimal("0.000000"),
        Decimal("0.000000"),
    )

    # 重复执行迁移不得按当前 total_equity 覆盖新口径已结算的 risk_budget
    conn = duckdb.connect(str(db))
    try:
        conn.execute(
            "UPDATE holding_accounts SET risk_budget = 1234.56, "
            "peak_equity = 150000 WHERE account_id = 'paper-account-001'"
        )
        conn.execute(MIGRATION_022.read_text(encoding="utf-8"))
        row = conn.execute(
            "SELECT risk_budget, total_risk_budget, peak_equity "
            "FROM holding_accounts WHERE account_id = 'paper-account-001'"
        ).fetchone()
    finally:
        conn.close()
    assert row == (
        Decimal("1234.560000"),
        Decimal("3000.000000"),
        Decimal("150000.000000"),
    )
