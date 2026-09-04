import hashlib
import json
from datetime import date

import pytest

from panfeng.validation.evaluation import (
    build_rolling_windows,
    build_train_test_windows,
    evaluate_returns,
)


def test_validation_windows_cover_train_test_and_rolling_segments():
    train, test = build_train_test_windows(
        start=date(2026, 1, 1),
        end=date(2026, 1, 10),
        train_days=4,
        test_days=2,
    )
    rolling = build_rolling_windows(
        start=date(2026, 1, 1),
        end=date(2026, 1, 10),
        train_days=4,
        test_days=2,
        step_days=2,
    )

    assert train.kind == "train"
    assert train.start == date(2026, 1, 1)
    assert train.end == date(2026, 1, 4)
    assert test.kind == "test"
    assert test.start == date(2026, 1, 5)
    assert test.end == date(2026, 1, 6)
    assert [item.label for item in rolling] == ["roll_1", "roll_2", "roll_3"]
    assert rolling[-1].test_end == date(2026, 1, 10)


def test_evaluation_reports_costs_benchmark_limit_rejects_and_trade_quality():
    result = evaluate_returns(
        (0.10, -0.05, 0.02),
        benchmark_returns=(0.03, -0.01, 0.01),
        turnover=1.5,
        commission=12.0,
        stamp_tax=2.0,
        slippage=1.0,
        limit_rejects=2,
        missing_bars=1,
        trade_outcomes=(
            {"net_return": 0.10, "mfe": 0.14, "mae": -0.03},
            {"net_return": -0.05, "mfe": 0.04, "mae": -0.08},
            {"net_return": 0.02, "mfe": 0.03, "mae": -0.01},
        ),
    )

    assert result.trades == 3
    assert result.total_return > 0
    assert result.benchmark_return > 0
    assert result.max_drawdown < 0
    assert result.turnover == 1.5
    assert result.commission == 12.0
    assert result.stamp_tax == 2.0
    assert result.slippage == 1.0
    assert result.limit_rejects == 2
    assert result.mfe == pytest.approx(0.14)
    assert result.mae == pytest.approx(-0.08)
    assert result.consecutive_losses == 1
    assert result.missing_bars == 1
    assert (
        result.confidence_interval[0]
        <= result.win_rate
        <= result.confidence_interval[1]
    )


def test_evaluation_rejects_non_finite_returns():
    with pytest.raises(ValueError):
        evaluate_returns((float("nan"),))


def test_oos_validate_cli_is_immutable_and_rejects_content_mismatch(tmp_path, capsys):
    module = __import__("tools.oos_validate", fromlist=["main"])
    input_path = tmp_path / "oos-input.json"
    output_dir = tmp_path / "oos-output"
    input_payload = {
        "report_id": "oos-2026-09-04-1",
        "config": {
            "mode": "split",
            "as_of": "2026-09-04",
            "start": "2026-09-01",
            "end": "2026-09-04",
            "train_days": 2,
            "test_days": 1,
            "allowed_asset_types": ["stock"],
        },
        "universe": [
            {
                "symbol": "000426.SZ",
                "asset_type": "stock",
                "valid_from": "2020-01-01",
                "listed": True,
            },
            {
                "symbol": "159652.SZ",
                "asset_type": "etf",
                "valid_from": "2020-01-01",
                "listed": True,
            },
        ],
        "returns": [0.01, -0.02, 0.03],
        "benchmark_returns": [0.0, -0.01, 0.01],
        "trade_outcomes": [
            {"net_return": 0.01, "mfe": 0.03, "mae": -0.01},
            {"net_return": -0.02, "mfe": 0.02, "mae": -0.03},
        ],
        "outcomes": ["missed", "ambiguous", "data_blocked"],
        "turnover": 1.2,
        "commission": 5.0,
        "stamp_tax": 1.0,
        "slippage": 0.5,
        "limit_rejects": 2,
        "missing_bars": 1,
    }
    input_path.write_text(
        json.dumps(input_payload, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    expected_hash = hashlib.sha256(input_path.read_bytes()).hexdigest()

    exit_code = module.main(
        [
            "--input",
            str(input_path),
            "--output",
            str(output_dir),
            "--refresh",
            "none",
        ]
    )
    stdio = capsys.readouterr()
    assert exit_code == 0
    assert stdio.out == ""
    report_path = output_dir / "report.json"
    markdown_path = output_dir / "report.md"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["report_id"] == "oos-2026-09-04-1"
    assert report["input_manifest_hash"] == f"sha256:{expected_hash}"
    assert report["mode"] == "oos"
    assert report["evaluation"]["limit_rejects"] == 2
    assert report["missed"] == 1
    assert markdown_path.exists()

    second_exit = module.main(
        [
            "--input",
            str(input_path),
            "--output",
            str(output_dir),
            "--refresh",
            "none",
        ]
    )
    capsys.readouterr()
    assert second_exit == 0

    input_payload["returns"] = [0.02, -0.02, 0.03]
    input_path.write_text(
        json.dumps(input_payload, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    mismatch_exit = module.main(
        [
            "--input",
            str(input_path),
            "--output",
            str(output_dir),
            "--refresh",
            "none",
        ]
    )
    mismatch_stderr = capsys.readouterr().err
    assert mismatch_exit != 0
    assert "immutable bundle conflict" in mismatch_stderr
    assert (
        json.loads(report_path.read_text(encoding="utf-8"))["input_manifest_hash"]
        == f"sha256:{expected_hash}"
    )
