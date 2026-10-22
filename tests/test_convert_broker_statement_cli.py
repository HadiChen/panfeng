"""The broker-statement conversion entry point.

This is the data-prep step in front of `tools/import_account.py`.  It exists
because a broker export is not always obtainable -- the macOS 同花顺 client ships
no export code path -- so the tool has to accept a pasted table too.
"""

from __future__ import annotations

import json
from pathlib import Path

from tools import convert_broker_statement

STATEMENT = (
    "成交日期,成交时间,证券代码,证券名称,买卖标志,成交数量,成交价格,手续费\n"
    "2026-09-10,09:35:12,600183.SH,生益科技,买入,500,18.600,4.74\n"
    "2026-09-14,14:02:31,600183.SH,生益科技,卖出,500,19.800,14.95\n"
)

# One row with an odd lot, which the ledger contract cannot represent.
DIRTY_STATEMENT = (
    "成交日期,证券代码,证券名称,买卖标志,成交数量,成交价格,手续费\n"
    "2026-09-10,600183.SH,生益科技,买入,150,18.600,4.74\n"
    "2026-09-14,600183.SH,生益科技,卖出,500,19.800,14.95\n"
)


def project(tmp_path: Path, statement: str = STATEMENT) -> Path:
    account = tmp_path / "data" / "account"
    account.mkdir(parents=True, exist_ok=True)
    (account / "statement.txt").write_text(statement, encoding="utf-8")
    return tmp_path


def base_args(root: Path) -> list[str]:
    return [
        "--root",
        str(root),
        "--input",
        "data/account/statement.txt",
        "--account-id",
        "broker-account-001",
        "--snapshot-at",
        "2026-09-15T15:00:00+08:00",
        "--cash-available",
        "100000",
        "--starting-cash",
        "99419.69",
        "--strategy-id",
        "trend_core",
        "--reconciliation-source",
        "broker_statement_2026Q3",
    ]


def test_writes_the_default_snapshot_next_to_the_account_inputs(tmp_path: Path) -> None:
    root = project(tmp_path)

    assert convert_broker_statement.main(base_args(root)) == 0

    output = root / "data" / "account" / "account-snapshot-2026-09-15.json"
    assert output.is_file()
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["account"]["starting_cash"] == "99419.69"
    assert payload["account"]["reconciliation_status"] == "reconciled"
    assert len(payload["transactions"]) == 2
    assert payload["transactions"][0]["fee"] == "4.74"


def test_the_written_payload_is_accepted_by_the_importer(tmp_path: Path) -> None:
    from datetime import datetime

    from panfeng.data.time_context import TradingCalendar
    from panfeng.portfolio.account import import_account_snapshot

    root = project(tmp_path)
    assert convert_broker_statement.main(base_args(root)) == 0
    payload = json.loads(
        (root / "data" / "account" / "account-snapshot-2026-09-15.json").read_text(
            encoding="utf-8"
        )
    )
    calendar = TradingCalendar(
        {
            "2026-09-10": ("preopen", "intraday", "close"),
            "2026-09-14": ("preopen", "intraday", "close"),
            "2026-09-15": ("preopen", "intraday", "close"),
        }
    )
    imported = import_account_snapshot(payload, calendar=calendar)

    assert imported.portfolio.cash_balance == 100000
    assert imported.portfolio.transactions[0].executed_at == datetime.fromisoformat(
        "2026-09-10T09:35:12+08:00"
    )


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    root = project(tmp_path)

    assert convert_broker_statement.main([*base_args(root), "--dry-run"]) == 0

    assert not (root / "data" / "account" / "account-snapshot-2026-09-15.json").exists()


def test_a_rejected_row_returns_the_attention_exit_code(tmp_path: Path) -> None:
    root = project(tmp_path, DIRTY_STATEMENT)

    assert convert_broker_statement.main(base_args(root)) == 1

    output = root / "data" / "account" / "account-snapshot-2026-09-15.json"
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert len(payload["transactions"]) == 1


def test_an_output_path_outside_the_project_root_is_refused(tmp_path: Path) -> None:
    root = project(tmp_path)

    result = convert_broker_statement.main(
        [*base_args(root), "--output", "../escaped.json"]
    )

    assert result == 2
    assert not (tmp_path.parent / "escaped.json").exists()


def test_an_input_path_outside_the_project_root_is_refused(tmp_path: Path) -> None:
    root = project(tmp_path)
    outside = tmp_path.parent / "outside.txt"
    outside.write_text(STATEMENT, encoding="utf-8")

    result = convert_broker_statement.main(
        [
            arg if arg != "data/account/statement.txt" else str(outside)
            for arg in base_args(root)
        ]
    )

    assert result == 2


def test_a_missing_input_returns_two(tmp_path: Path) -> None:
    root = project(tmp_path)

    result = convert_broker_statement.main(
        [
            arg if arg != "data/account/statement.txt" else "data/account/nope.txt"
            for arg in base_args(root)
        ]
    )

    assert result == 2


def test_the_statement_can_be_piped_in_on_stdin(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    import io

    root = project(tmp_path)
    monkeypatch.setattr("sys.stdin", io.StringIO(STATEMENT))
    args = [arg for arg in base_args(root) if arg != "data/account/statement.txt"]
    args = [arg for arg in args if arg != "--input"]

    assert convert_broker_statement.main(args) == 0

    output = root / "data" / "account" / "account-snapshot-2026-09-15.json"
    assert output.is_file()
    assert "statement rows accepted : 2" in capsys.readouterr().out


def test_an_unreadable_statement_returns_two(tmp_path: Path) -> None:
    root = project(tmp_path, "这里没有表头\n也没有数据\n")

    assert convert_broker_statement.main(base_args(root)) == 2


def test_annotations_are_applied_per_symbol(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "data" / "account" / "annotations.json").write_text(
        json.dumps(
            {
                "symbol:600183.SH": {
                    "role": "trading",
                    "strategy_id": "sector_rotation",
                    "holding_horizon": "tactical_position",
                }
            }
        ),
        encoding="utf-8",
    )

    args = [*base_args(root), "--annotations", "data/account/annotations.json"]
    assert convert_broker_statement.main(args) == 0

    payload = json.loads(
        (root / "data" / "account" / "account-snapshot-2026-09-15.json").read_text(
            encoding="utf-8"
        )
    )
    assert {item["role"] for item in payload["transactions"]} == {"trading"}
    assert {item["strategy_id"] for item in payload["transactions"]} == {
        "sector_rotation"
    }


def test_gbk_encoded_statement_is_decoded(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "data" / "account" / "statement.txt").write_bytes(
        STATEMENT.encode("gb18030")
    )

    assert convert_broker_statement.main(base_args(root)) == 0
