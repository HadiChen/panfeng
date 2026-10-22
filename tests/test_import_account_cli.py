"""The account snapshot import entry point.

This tool is the missing production wiring for the v2 portfolio layer: without
it nothing in `tools/` ever calls `import_account_snapshot`, so a real broker
snapshot could not reach the ledger.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from panfeng.storage.duckdb_store import DuckDBStore
from tools import import_account

TRADE_DATES = ("2026-09-14", "2026-09-15", "2026-09-16")


def snapshot_payload(*, fee: str = "5", version: int = 1) -> dict[str, Any]:
    return {
        "account": {
            "account_id": "broker-account-001",
            "starting_cash": "20000",
            "cash_available": "14995",
            "cash_reserved": "0",
            "total_equity": "20000",
            "risk_budget": "4000",
            "used_risk_budget": "0",
            "snapshot_at": "2026-09-15T15:00:00+08:00",
            "version": version,
            "reconciliation_status": "reconciled",
        },
        "transactions": [
            {
                "transaction_id": "deal-0001",
                "symbol": "600000.SH",
                "side": "buy",
                "quantity": 500,
                "price": "10",
                "executed_at": "2026-09-14T10:00:00+08:00",
                "role": "core",
                "strategy_id": "trend_core",
                "reconciliation_source": "broker_statement",
                "holding_horizon": "cycle_position",
                "fee": fee,
            }
        ],
    }


def project(tmp_path: Path) -> Path:
    (tmp_path / "configs").mkdir(parents=True, exist_ok=True)
    (tmp_path / "configs" / "data_sources.yaml").write_text(
        "storage:\n  database: data/portfolio.duckdb\n", encoding="utf-8"
    )
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    with DuckDBStore(tmp_path / "data" / "portfolio.duckdb") as store:
        for trade_date in TRADE_DATES:
            store.connection.execute(
                """INSERT INTO daily_bars
                (thscode, trade_date, open, high, low, close, volume, turnover,
                 source, adjust, ingested_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, current_timestamp)""",
                [
                    "600000.SH",
                    trade_date,
                    10.0,
                    10.0,
                    10.0,
                    10.0,
                    100,
                    1000.0,
                    "hithink",
                    "none",
                ],
            )
    (tmp_path / "account-snapshot.json").write_text(
        json.dumps(snapshot_payload(), ensure_ascii=False), encoding="utf-8"
    )
    return tmp_path


def test_import_account_cli_persists_a_real_statement_shape(tmp_path, capsys):
    root = project(tmp_path)

    code = import_account.main(
        [
            "--root",
            str(root),
            "--snapshot",
            "account-snapshot.json",
            "--output-json",
            "import-summary.json",
        ]
    )

    assert code == 0
    summary = json.loads((root / "import-summary.json").read_text(encoding="utf-8"))
    assert summary["schema_version"] == 1
    assert summary["artifact_type"] == "account_snapshot_import"
    assert summary["research_only"] is True
    assert summary["offline"] is True
    assert summary["account"]["account_id"] == "broker-account-001"
    assert summary["account"]["total_fees"] == "5"
    assert summary["account"]["cash_balance"] == "14995"
    assert summary["account"]["reconciliation_ok"] is True

    position = summary["positions"][0]
    assert position["symbol"] == "600000.SH"
    assert position["total_quantity"] == 500
    assert position["sellable_quantity"] == 500
    assert position["locked_quantity"] == 0
    assert position["core_quantity"] == 500

    with DuckDBStore(root / "data" / "portfolio.duckdb") as store:
        row = store.connection.execute(
            "SELECT fee FROM portfolio_transactions WHERE transaction_id = 'deal-0001'"
        ).fetchone()
        assert row is not None
        assert Decimal(str(row[0])) == Decimal("5")
        accounts = store.connection.execute(
            "SELECT COUNT(*) FROM holding_accounts"
        ).fetchone()
        assert accounts is not None
        assert accounts[0] == 1

    output = capsys.readouterr().out
    assert "imported account broker-account-001" in output


def test_import_account_cli_is_idempotent_for_identical_content(tmp_path):
    root = project(tmp_path)
    args = ["--root", str(root), "--snapshot", "account-snapshot.json"]

    assert import_account.main(args) == 0
    with DuckDBStore(root / "data" / "portfolio.duckdb") as store:
        from panfeng.portfolio.account import PortfolioRepository

        first = PortfolioRepository(store).digest("broker-account-001")

    assert import_account.main(args) == 0
    with DuckDBStore(root / "data" / "portfolio.duckdb") as store:
        from panfeng.portfolio.account import PortfolioRepository

        assert PortfolioRepository(store).digest("broker-account-001") == first


def test_import_account_cli_rejects_a_conflicting_same_version_snapshot(
    tmp_path, capsys
):
    root = project(tmp_path)
    assert (
        import_account.main(
            ["--root", str(root), "--snapshot", "account-snapshot.json"]
        )
        == 0
    )

    (root / "conflicting.json").write_text(
        json.dumps(snapshot_payload(fee="9")), encoding="utf-8"
    )
    code = import_account.main(["--root", str(root), "--snapshot", "conflicting.json"])

    assert code == 2
    assert "error:" in capsys.readouterr().err


def test_import_account_cli_rejects_a_snapshot_outside_the_project_root(
    tmp_path, capsys
):
    root = project(tmp_path)
    outside = tmp_path.parent / "outside-snapshot.json"
    outside.write_text(json.dumps(snapshot_payload()), encoding="utf-8")

    code = import_account.main(
        ["--root", str(root), "--snapshot", "../outside-snapshot.json"]
    )

    assert code == 2
    assert "inside the project root" in capsys.readouterr().err


def test_import_account_cli_rejects_a_missing_snapshot(tmp_path, capsys):
    root = project(tmp_path)

    code = import_account.main(["--root", str(root), "--snapshot", "nope.json"])

    assert code == 2
    assert "does not exist" in capsys.readouterr().err


def test_import_account_cli_reports_reconciliation_mismatch(tmp_path, capsys):
    root = project(tmp_path)
    payload = snapshot_payload()
    payload["account"]["cash_available"] = "15000"
    (root / "gross.json").write_text(json.dumps(payload), encoding="utf-8")

    code = import_account.main(["--root", str(root), "--snapshot", "gross.json"])

    assert code == 2
    assert "cash reconciliation mismatch" in capsys.readouterr().err
