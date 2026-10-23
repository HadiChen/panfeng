"""Batch 41 (P3-1e) ML readiness / validation tests — red first."""

from __future__ import annotations

from datetime import date
import json
import math
from pathlib import Path

import pandas as pd
import pytest

from panfeng.ml.baseline import fit_logistic, predict_proba
from panfeng.ml.features import (
    FEATURE_NAMES,
    build_feature_panel,
    make_labels,
)
from panfeng.ml.readiness import evaluate_ml_readiness
from panfeng.ml.validation import (
    MLValidationError,
    check_future_leakage,
    extreme_output_report,
    feature_drift_report,
    label_permutation_control,
    overfit_gap,
    regime_breakdown,
)


def _history(n: int = 120, seed: float = 0.0) -> pd.DataFrame:
    """Synthetic OHLCV frame: deterministic **stationary** oscillation.

    平稳是有意设计：正对照面板必须让特征分布跨期稳定（PSI 小），否则
    readiness 的 feature_stability 门本就该判不通过。
    """

    dates = pd.date_range("2026-01-05", periods=n, freq="B")
    closes = [10.0 + 1.5 * math.sin(i / 6.0) + 0.05 * (i % 7) for i in range(n)]
    return pd.DataFrame(
        {
            "thscode": "000001.SZ",
            "trade_date": dates,
            "open": [c * 0.995 for c in closes],
            "high": [c * 1.01 for c in closes],
            "low": [c * 0.99 for c in closes],
            "close": closes,
            "volume": [1_000_000 + 1000 * (i % 11) for i in range(n)],
            "turnover": [c * 1_000_000 for c in closes],
        }
    )


def _panel(symbols: int = 4, n: int = 160) -> pd.DataFrame:
    frames = []
    for index in range(symbols):
        frame = _history(n=n)
        frame["thscode"] = f"{600000 + index}.SH"
        # 让不同标的有不同节奏，避免全同数据（并列/退化面板）。
        frame["close"] = frame["close"] * (1.0 + 0.01 * index)
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


# ---------------- features ----------------


def test_feature_panel_is_point_in_time():
    panel = build_feature_panel(_panel())
    assert set(FEATURE_NAMES) <= set(panel.columns)
    # 特征面不得出现未来列（future_*/forward_*）。
    leaks = [name for name in panel.columns if name.startswith(("future_", "forward_"))]
    assert leaks == []
    # 第一行特征应为 NaN（预热不足），不是用未来数据补齐。
    assert panel[list(FEATURE_NAMES)].iloc[0].isna().all()
    # 末行必须有特征（用 t 及之前信息）。
    assert panel[list(FEATURE_NAMES)].iloc[-1].notna().all()


def test_labels_use_forward_window_and_are_time_aligned():
    panel = build_feature_panel(_panel())
    labelled = make_labels(panel, horizon=5, threshold=0.03)
    assert "forward_return_5d" in labelled.columns
    assert "label" in labelled.columns
    assert "label_realized_at" in labelled.columns
    # 最后 horizon 行没有标签（未来未实现），标签必须是 NaN 而不是 0。
    last_symbol = labelled["thscode"].iloc[-1]
    tail = labelled[labelled["thscode"] == last_symbol].tail(5)
    assert tail["label"].isna().all()
    # 标签实现日 = as_of 后移 horizon 个交易日。
    head = labelled[labelled["label"].notna()].head(1).iloc[0]
    assert head["label_realized_at"] > head["trade_date"]


def test_atr_true_range_does_not_cross_symbols():
    """TR 的前一收盘必须按标的取：前一只股票的收盘不得进后一只的 TR。"""

    base = build_feature_panel(_panel(symbols=2, n=60))
    scaled_input = _panel(symbols=2, n=60)
    mask = scaled_input["thscode"] == "600000.SH"
    for column in ("open", "high", "low", "close"):
        scaled_input.loc[mask, column] = scaled_input.loc[mask, column] * 100.0
    scaled = build_feature_panel(scaled_input)

    rows_base = base[base["thscode"] == "600001.SH"].reset_index(drop=True)
    rows_scaled = scaled[scaled["thscode"] == "600001.SH"].reset_index(drop=True)
    # 600001 的特征不得因 600000 的价格量级变化而变化（atr_pct_20 是唯一
    # 依赖"前一根收盘"的特征，跨标的污染在这里现形）。
    pd.testing.assert_series_equal(
        rows_base["atr_pct_20"], rows_scaled["atr_pct_20"], check_names=False
    )


def test_complete_labelled_rows_aligns_features_and_labels():
    """拟合子集必须同时具备标签与全部特征，且索引与行一一对应。"""

    from panfeng.ml.features import complete_labelled_rows

    panel = build_feature_panel(_panel(symbols=2, n=40))
    labelled = make_labels(panel, horizon=5, threshold=0.03)
    complete = complete_labelled_rows(labelled)
    assert complete["label"].notna().all()
    assert complete[list(FEATURE_NAMES)].notna().all().all()
    assert complete.index.is_unique
    # 没有比"标签非空 ∩ 特征齐全"更多的行。
    expected = labelled.dropna(subset=["label", *list(FEATURE_NAMES)])
    assert len(complete) == len(expected)


def test_fit_logistic_ignores_rows_with_missing_features():
    """特征 NaN 的行不得进矩阵把权重污染成 NaN。"""

    frame = pd.DataFrame(
        {
            "x1": [0.0, 1.0, float("nan"), 2.0, 1.5],
            "x2": [1.0, 0.0, 1.0, 1.0, 0.5],
        }
    )
    labels = [0, 1, 1, 0, 1]  # 第三行特征缺失但标签存在
    model = fit_logistic(frame, labels)
    assert all(math.isfinite(value) for value in model["weights"].values())
    assert math.isfinite(model["bias"])


# ---------------- readiness ----------------


def test_readiness_blocks_on_insufficient_samples():
    panel = build_feature_panel(_panel(symbols=2, n=40))
    labelled = make_labels(panel, horizon=5, threshold=0.03)
    result = evaluate_ml_readiness(labelled, min_samples_per_fold=10_000)
    assert result["ready"] is False
    assert "sample_size" in result["failed_gates"]


def test_readiness_blocks_on_degenerate_labels():
    panel = build_feature_panel(_panel())
    labelled = make_labels(panel, horizon=5, threshold=5.0)  # 阈值高到无正例
    result = evaluate_ml_readiness(labelled, min_samples_per_fold=10)
    assert result["ready"] is False
    assert "label_clarity" in result["failed_gates"]


def test_readiness_passes_on_healthy_panel():
    # n=400 让 ma60 预热占比（60/400=15%）落到缺失率阈值内。
    labelled = make_labels(build_feature_panel(_panel(symbols=6, n=400)), horizon=5)
    result = evaluate_ml_readiness(
        labelled,
        min_samples_per_fold=10,
        min_positives_per_fold=1,
        folds=3,
        embargo_days=1,
    )
    # 合成面板稳定：门槛应通过，且每折边界显式落工件。
    assert result["ready"] is True
    assert result["failed_gates"] == []
    assert len(result["folds"]) == 3
    for fold in result["folds"]:
        assert fold["purge_days"] == 5
        assert fold["embargo_days"] == 1
        assert fold["train_end"] < fold["test_start"]


# ---------------- baseline model ----------------


def test_logistic_baseline_separates_obvious_classes():
    rows = []
    for index in range(200):
        signal = 1.0 if index % 2 == 0 else -1.0
        rows.append([signal + (index % 3) * 0.01, 1.0 if signal > 0 else 0.0])
    frame = pd.DataFrame(rows, columns=["f1", "label"])
    model = fit_logistic(frame[["f1"]], frame["label"], l2=1e-3, rounds=400)
    probs = predict_proba(model, frame[["f1"]])
    assert 0.0 <= probs.min() and probs.max() <= 1.0
    # 正类样本平均概率必须显著高于负类。
    assert probs[frame["label"] == 1].mean() > probs[frame["label"] == 0].mean() + 0.2


def test_standardization_is_fit_on_training_fold_only():
    frame = pd.DataFrame(
        {"f1": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0], "label": [0, 0, 0, 1, 1, 1]}
    )
    model = fit_logistic(frame[["f1"]], frame["label"])
    assert model["mean"]["f1"] == pytest.approx(3.5)
    # 预测不重新拟合标准化参数。
    assert predict_proba(model, pd.DataFrame({"f1": [10.0]}))[0] > 0.5


# ---------------- TODO:739 checks ----------------


def test_future_leakage_detected_and_clean_panel_passes():
    labelled = make_labels(build_feature_panel(_panel()), horizon=5)
    clean = check_future_leakage(labelled)
    assert clean["violations"] == []

    poisoned = labelled.copy()
    poisoned["future_peak"] = poisoned["close"].shift(-1)
    dirty = check_future_leakage(poisoned)
    assert [item["field"] for item in dirty["violations"]] == ["future_peak"]


def test_label_permutation_control_flags_noise_fitting():
    # 特征与标签无关：真实 AUC 应贴近 0.5，置换对照必须判 suspect。
    frame = pd.DataFrame(
        {
            "f1": [float(i % 7) for i in range(140)],
            "label": [1.0 if i % 3 == 0 else 0.0 for i in range(140)],
        }
    )
    control = label_permutation_control(frame[["f1"]], frame["label"], rounds=5)
    assert control["real_auc"] is not None
    assert abs(control["real_auc"] - 0.5) < 0.05
    assert control["verdict"] == "suspect"


def test_overfit_gap_and_drift_and_regime_reports():
    gap = overfit_gap(0.72, 0.51, tolerance=0.15)
    assert gap["gap"] == pytest.approx(0.21)
    assert gap["overfit_suspect"] is True

    train = pd.DataFrame({"f1": [1.0] * 50})
    live = pd.DataFrame({"f1": [1.0] * 25 + [9.0] * 25})
    drift = feature_drift_report(train, live, threshold=0.1)
    assert drift["drifted_features"] == ["f1"]

    breakdown = regime_breakdown({"trend": (0.6, 0.55), "weak": (0.4, 0.48)})
    assert set(breakdown) == {"trend", "weak"}
    # weak: OOS 0.48 > in 0.40 → OOS 确实更好；trend: 0.55 < 0.6 → 否
    assert breakdown["weak"]["sample_oos_better"] is True
    assert breakdown["trend"]["sample_oos_better"] is False


def test_extreme_output_report_clamps_probabilities():
    probs = [0.0, 0.5, 1.0, 0.999, 0.001]
    report = extreme_output_report(probs, clip_low=0.01, clip_high=0.99)
    # 5 个里 4 个落在 [0.01, 0.99] 之外（0.0/1.0/0.999/0.001）。
    assert report["extreme_share"] == pytest.approx(0.8)
    summary = report["clipped_summary"]
    assert summary["count"] == 5
    assert summary["clipped_at_low"] == 2  # 0.0 与 0.001
    assert summary["clipped_at_high"] == 2  # 1.0 与 0.999
    assert summary["min"] == 0.01
    assert summary["max"] == 0.99
    assert summary["mean"] == pytest.approx(0.5)


def test_extreme_output_report_never_dumps_raw_values():
    """工件不得再逐值落概率：曾把 437 万个 float 写进 124MB 工件。"""

    report = extreme_output_report([0.0, 0.5, 1.0, 0.2, 0.9])
    assert not any(isinstance(value, list) for value in report.values())
    assert len(json.dumps(report)) < 2000


def test_artifact_forbids_action_fields(tmp_path: Path):
    from panfeng.ml.validation import build_ml_artifact, load_ml_artifact

    payload = build_ml_artifact(
        as_of=date(2026, 10, 16),
        run_id="run-x",
        readiness={"ready": False, "failed_gates": ["sample_size"]},
        rows=[],
        validation={"violations": []},
    )
    path = tmp_path / "ml.json"
    path.write_text(
        __import__("json").dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    loaded = load_ml_artifact(str(path))
    assert loaded["constraint_boundaries"]["budget"] == "downstream"

    poisoned = dict(payload)
    poisoned["rows"] = [{"thscode": "000001.SZ", "probability": 0.9, "buy": True}]
    bad = tmp_path / "poisoned.json"
    bad.write_text(
        __import__("json").dumps(poisoned, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with pytest.raises(MLValidationError):
        load_ml_artifact(str(bad))


def test_registry_ml_candidate_never_active():
    from panfeng.strategies.definitions import default_registry

    definition = default_registry().latest("ml_probability_rank")
    assert definition.lifecycle_status == "candidate"
    assert definition.output_contract.research_only is True
    assert definition.family == "machine_learning"


# ---------------- batch 50: feature rank-mode (遗留项 1) ----------------


def test_rank_features_by_day_is_bounded_and_point_in_time():
    from panfeng.ml.features import rank_features_by_day

    panel = build_feature_panel(_panel(symbols=3, n=120))
    ranked = rank_features_by_day(panel)
    # 排名值域 (0,1]；只新增/覆盖特征列，不带入未来列。
    for name in FEATURE_NAMES:
        assert ranked[name].max() <= 1.0
        assert ranked[name].min() > 0.0
    leaks = [
        column
        for column in ranked.columns
        if column.startswith(("future_", "forward_"))
    ]
    assert leaks == []
    # 逐日横截面排名：当日第一名必须是当日原值最大者。
    day = sorted(ranked["trade_date"].unique())[-1]
    raw = panel[panel["trade_date"] == day].reset_index(drop=True)
    rk = ranked[ranked["trade_date"] == day].reset_index(drop=True)
    top_raw = raw.loc[raw["ret_20d"].idxmax(), "thscode"]
    top_ranked = rk.loc[rk["ret_20d"].idxmax(), "thscode"]
    assert top_raw == top_ranked


def test_rank_features_by_day_is_regime_invariant():
    """价格整体等比缩放不影响排名；分段 regime 跳变后 PSI 仍须远低于 0.25。"""

    from panfeng.ml.features import rank_features_by_day
    from panfeng.ml.readiness import _psi

    bars = _panel(symbols=3, n=120)
    base = rank_features_by_day(build_feature_panel(bars))

    # 1) 全序列 ×2 是纯尺度变换：所有价量特征都不该变，排名必须逐值相等。
    scaled = bars.copy()
    for column in ("open", "high", "low", "close"):
        scaled[column] *= 2.0
    rescaled = rank_features_by_day(build_feature_panel(scaled))
    both = base.merge(
        rescaled, on=["thscode", "trade_date"], suffixes=("_base", "_scaled")
    )
    for name in ("vol_20d", "atr_pct_20", "ret_20d", "distance_ma20_pct"):
        pair = both[[f"{name}_base", f"{name}_scaled"]].dropna()
        assert not pair.empty
        assert (pair.iloc[:, 0] - pair.iloc[:, 1]).abs().max() < 1e-9

    # 2) 后半段整体 regime 跳变（真实波动率切换）：排名 PSI 必须远低于原始
    #    口径的 0.6。跳变当天起的真实波动抬升会改变排名，这是市场事实。
    shifted = bars.copy()
    cutoff = sorted(shifted["trade_date"].unique())[60]
    for column in ("open", "high", "low", "close"):
        shifted.loc[shifted["trade_date"] >= cutoff, column] *= 2.0
    moved = rank_features_by_day(build_feature_panel(shifted))

    days = sorted(moved["trade_date"].unique())
    mid = len(days) // 2
    first = moved[moved["trade_date"].isin(days[:mid])]
    second = moved[moved["trade_date"].isin(days[mid:])]
    for name in ("vol_20d", "atr_pct_20"):
        value = _psi(first[name], second[name])
        assert value is not None and value < 0.25


def test_readiness_gate_uses_effective_feature_names():
    """门必须评估调用方给定的特征面（列名），而不是全局默认常量。"""

    import panfeng.ml.features as features_module

    original = features_module.FEATURE_NAMES
    renamed = tuple(f"rank_{name}" for name in original)
    # 先算默认特征面，再换名：等价于调用方注入了一份外部特征面
    # （rank_* 列），readiness 必须按面板实际出现的特征列评估，而不是
    # 回读全局默认常量。
    labelled = make_labels(build_feature_panel(_panel(symbols=6, n=400)))
    labelled = labelled.rename(columns={name: f"rank_{name}" for name in original})
    result = evaluate_ml_readiness(
        labelled, min_samples_per_fold=10, min_positives_per_fold=1
    )
    assert set(result["feature_stability"]["evaluated_features"]) == set(renamed)
    assert result["ready"] is True


def _make_test_db(path: Path, symbols: int = 12, n: int = 420) -> None:
    """Synthetic DuckDB fixture: CLI tests must never touch the production DB."""

    import duckdb

    bars = _panel(symbols=symbols, n=n)
    con = duckdb.connect(str(path))
    try:
        con.execute(
            """
            CREATE TABLE daily_bars (
                thscode VARCHAR, trade_date DATE,
                open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE,
                volume BIGINT, turnover DOUBLE,
                source VARCHAR, adjust VARCHAR
            )
            """
        )
        con.executemany(
            "INSERT INTO daily_bars VALUES (?,?,?,?,?,?,?,?,?,?)",
            [
                (
                    row.thscode,
                    row.trade_date.date(),
                    row.open,
                    row.high,
                    row.low,
                    row.close,
                    int(row.volume),
                    float(row.turnover),
                    "test",
                    "forward",
                )
                for row in bars.itertuples()
            ],
        )
    finally:
        con.close()


def test_run_ml_readiness_rank_mode(tmp_path: Path):
    import json

    from tools.run_ml_readiness import main

    db = tmp_path / "test.duckdb"
    _make_test_db(db)
    out_dir = tmp_path / "ml-out"
    exit_code = main(
        [
            "--db",
            str(db),
            "--date",
            "2027-08-13",
            "--out-dir",
            str(out_dir),
            "--feature-mode",
            "rank",
            "--folds",
            "3",
            "--generated-at",
            "2026-10-22T00:00:00+00:00",
        ]
    )
    assert exit_code == 0
    artifact = json.loads((out_dir / "ml-readiness-20270813.json").read_text())
    assert artifact["validation"]["feature_mode"] == "rank"
    # rank 模式下主门槛必须通过（遗留项 1 的判定）；特征名保持原样，
    # 但特征值已是逐日横截面排名（有界 (0,1]）。
    assert artifact["readiness"]["ready"] is True
    assert artifact["readiness"]["failed_gates"] == []


# ---------------- batch 50: discrimination gate (真实信号审查) ----------------


def test_label_permutation_control_passes_real_signal():
    """有真实可分信号时置换对照必须判 ok（现状实现会误判 suspect）。"""

    # 单调可分且**逐日平衡**（每日一半正例）：置换后逐日残差无法靠
    # 类先验得分，margin 必须显著。
    # 线性可分：x = 横截面位次（每日 0..9 重复），标签 = 位次 >= 5。
    rows = []
    for day in range(20):
        for name in range(10):
            rows.append({"trade_date": day, "x": float(name)})
    features = pd.DataFrame(rows)
    labels = [1.0 if (index % 10) >= 5 else 0.0 for index in range(200)]
    result = label_permutation_control(features, labels)
    assert result["real_auc"] > 0.9
    assert result["permuted_mean_auc"] < result["real_auc"] - 0.05
    assert result["verdict"] == "ok"


def test_label_permutation_control_scales_within_day_before_rotation():
    """不平衡标签 + 确定性轮转不得被类先验吃掉 margin（面板数据现实）。"""

    # 逐日面板：10 天 × 20 只，正例率 20%（与 top-quintile 标签同构）。
    frames = []
    for day in range(10):
        for name in range(20):
            signal = ((day * 20 + name) % 5) / 4.0
            frames.append(
                {
                    "trade_date": day,
                    "x": signal,
                    "label": 1.0 if signal >= 0.75 else 0.0,
                }
            )
    frame = pd.DataFrame(frames)
    result = label_permutation_control(frame[["x"]], frame["label"])
    assert result["real_auc"] > result["permuted_mean_auc"]
    assert result["verdict"] == "ok"


def test_discrimination_gate_blocks_coin_flip():
    from panfeng.ml.validation import discrimination_gate

    result = discrimination_gate(
        aucs=[0.49, 0.51, 0.50],
        permutation={"verdict": "suspect"},
        top_quantile_lift=[0.0, -0.01, -0.01],
    )
    assert result["passed"] is False
    assert "auc" in result["failed_checks"]


def test_discrimination_gate_passes_real_signal():
    from panfeng.ml.validation import discrimination_gate

    result = discrimination_gate(
        aucs=[0.56, 0.58, 0.62],
        permutation={"verdict": "ok"},
        top_quantile_lift=[0.02, 0.03, 0.05],
    )
    assert result["passed"] is True
    assert result["failed_checks"] == []


def test_auc_rejects_non_finite_probabilities():
    """NaN 概率不能让 AUC 变成 NaN 后被门禁当作有效读数放行。"""

    from panfeng.ml.validation import _auc

    assert _auc([0.0, 1.0], [0.1, float("nan")]) is None


def test_discrimination_gate_requires_all_folds_and_mean_auc():
    """单折侥幸不得通过；任一折缺 AUC 也必须 fail-closed。"""

    from panfeng.ml.validation import discrimination_gate

    missing_fold = discrimination_gate(
        aucs=[0.80, None, 0.49],
        permutation={"verdict": "ok"},
        top_quantile_lift=[0.02, 0.01, -0.01],
    )
    assert missing_fold["passed"] is False
    assert missing_fold["auc_mean"] is None
    assert "auc" in missing_fold["failed_checks"]

    # 三折里只有一折很强、其余低于随机：均值不足，不能靠单折通过。
    weak_mean = discrimination_gate(
        aucs=[0.80, 0.35, 0.35],
        permutation={"verdict": "ok"},
        top_quantile_lift=[0.02, 0.01, 0.01],
    )
    assert weak_mean["passed"] is False
    assert "auc" in weak_mean["failed_checks"]

    # 真实全市场读数：lift [+0.0002, +0.0006, -0.0012]，均值 -0.0001；
    # 旧口径"任一折为正"会放行，必须改为均值 > 0 才过。
    near_zero_lift = discrimination_gate(
        aucs=[0.5646, 0.5545, 0.57],
        permutation={"verdict": "ok"},
        top_quantile_lift=[0.0002, 0.0006, -0.0012],
    )
    assert near_zero_lift["passed"] is False
    assert near_zero_lift["lift_mean"] < 0
    assert "top_quantile_lift" in near_zero_lift["failed_checks"]

    # 缺任一折 lift 也必须 fail-closed。
    missing_lift = discrimination_gate(
        aucs=[0.60, 0.60, 0.60],
        permutation={"verdict": "ok"},
        top_quantile_lift=[0.01, None, 0.01],
    )
    assert missing_lift["passed"] is False
    assert "top_quantile_lift" in missing_lift["failed_checks"]


def test_run_ml_readiness_never_reads_bars_after_as_of(tmp_path: Path):
    """工件声明 as_of 却喂进更晚行情 = 前视；截断必须发生在建面板之前。"""

    import json

    from tools.run_ml_readiness import main

    db = tmp_path / "test.duckdb"
    _make_test_db(db)
    out_dir = tmp_path / "ml-asof"
    assert (
        main(
            [
                "--db",
                str(db),
                "--date",
                "2027-08-13",
                "--out-dir",
                str(out_dir),
                "--feature-mode",
                "rank",
                "--generated-at",
                "2026-10-22T00:00:00+00:00",
            ]
        )
        == 0
    )
    artifact = json.loads((out_dir / "ml-readiness-20270813.json").read_text())
    assert artifact["as_of_date"] == "2027-08-13"
    # 标签实现日不得晚于 as_of：否则 forward_return_5d 用到了未来数据。
    for fold in artifact["readiness"]["folds"]:
        assert fold["test_end"] <= "2027-08-13"

    # 直接断言截断语义：晚于 as_of 的 bar 不得出现在面板里。
    from tools.run_ml_readiness import _load_bars

    import duckdb

    con = duckdb.connect(str(db), read_only=True)
    try:
        loaded = _load_bars(con, date(2026, 1, 10))
    finally:
        con.close()
    latest = loaded["trade_date"].max()
    latest = latest.date() if hasattr(latest, "date") else latest
    assert latest <= date(2026, 1, 10)
