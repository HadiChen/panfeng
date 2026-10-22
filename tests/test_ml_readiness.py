"""Batch 41 (P3-1e) ML readiness / validation tests — red first."""

from __future__ import annotations

from datetime import date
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
    frame = pd.DataFrame(
        {
            "f1": [float(i % 5) for i in range(100)],
            "label": [i % 2 for i in range(100)],
        }
    )
    control = label_permutation_control(frame[["f1"]], frame["label"], rounds=5)
    # 真实标签下的 in-sample 准确率必须高于置换标签，否则在记噪声。
    assert control["real_accuracy"] >= control["permuted_mean_accuracy"]
    assert control["verdict"] in {"ok", "suspect"}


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
    assert breakdown["weak"]["sample_oos_better"] is False


def test_extreme_output_report_clamps_probabilities():
    probs = [0.0, 0.5, 1.0, 0.999, 0.001]
    report = extreme_output_report(probs, clip_low=0.01, clip_high=0.99)
    assert report["clipped"] == [0.01, 0.5, 0.99, 0.99, 0.01]
    # 5 个里 4 个落在 [0.01, 0.99] 之外（0.0/1.0/0.999/0.001）。
    assert report["extreme_share"] == pytest.approx(0.8)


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
