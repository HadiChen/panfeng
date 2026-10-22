"""Run the ML readiness gate + TODO:739 checks on real daily bars.

Batch 41 (P3-1e, TODO:738-739).  Reads frozen forward-adjusted daily bars,
builds the point-in-time feature panel, runs the four enablement gates and —
only when they pass — fits the dependency-free logistic baseline per fold and
reports overfit / drift / regime / extreme-output checks.  Emits one
research-only artifact.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
from pathlib import Path
import sys

import duckdb
import pandas as pd

from panfeng.ml.baseline import fit_logistic, predict_proba
from panfeng.ml.features import (
    FEATURE_NAMES,
    build_feature_panel,
    complete_labelled_rows,
    make_labels,
)
from panfeng.ml.readiness import evaluate_ml_readiness
from panfeng.ml.validation import (
    build_ml_artifact,
    check_future_leakage,
    extreme_output_report,
    feature_drift_report,
    label_permutation_control,
    overfit_gap,
    regime_breakdown,
)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/panfeng.duckdb")
    parser.add_argument("--date", required=True, help="as-of trade date, YYYY-MM-DD")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--benchmark", default="000001.SH")
    parser.add_argument("--horizon", type=int, default=5)
    parser.add_argument("--threshold", type=float, default=0.03)
    parser.add_argument("--folds", type=int, default=3)
    parser.add_argument("--generated-at", default=None)
    return parser.parse_args(argv)


def _load_bars(connection: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    rows = connection.execute(
        """
        SELECT thscode, trade_date, open, high, low, close, volume, turnover
        FROM daily_bars
        WHERE adjust = 'forward'
        ORDER BY thscode, trade_date
        """
    ).fetchall()
    return pd.DataFrame(
        rows,
        columns=[
            "thscode",
            "trade_date",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "turnover",
        ],
    )


def _load_regimes(
    connection: duckdb.DuckDBPyConnection, benchmark: str
) -> dict[date, str]:
    """Benchmark regime per date (best-effort; absence is disclosed)."""

    try:
        rows = connection.execute(
            """
            SELECT trade_date, close FROM index_daily_bars
            WHERE thscode = ? ORDER BY trade_date
            """,
            [benchmark],
        ).fetchall()
    except duckdb.Error:
        return {}
    if len(rows) < 60:
        return {}
    frame = pd.DataFrame(rows, columns=["trade_date", "close"])
    try:
        from panfeng.regime.market_regime import market_regime

        series = market_regime(frame)
    except Exception:  # noqa: BLE001 - regime 缺失只降级，不伪造
        return {}
    result: dict[date, str] = {}
    for position, value in enumerate(series):
        if position >= len(frame):
            break
        result[pd.Timestamp(frame.iloc[position]["trade_date"]).date()] = str(value)
    return result


def _run_folds(labelled: pd.DataFrame, folds_rows: list[dict[str, object]]) -> dict:
    accuracies_in: list[float] = []
    accuracies_out: list[float] = []
    oos_probabilities: list[float] = []
    for fold in folds_rows:
        train_mask = labelled["trade_date"].map(
            lambda value: pd.Timestamp(value).date()
        ) <= date.fromisoformat(str(fold["train_end"]))
        test_mask = (
            labelled["trade_date"]
            .map(lambda value: pd.Timestamp(value).date())
            .isin(
                pd.date_range(
                    str(fold["test_start"]), str(fold["test_end"])
                ).date.tolist()
            )
        )
        train = labelled[train_mask].dropna(subset=["label"])
        test = labelled[test_mask].dropna(subset=["label"])
        if train.empty or test.empty:
            continue
        features = list(FEATURE_NAMES)
        model = fit_logistic(train[features], train["label"])
        train_probs = predict_proba(model, train[features])
        test_probs = predict_proba(model, test[features])
        accuracies_in.append(
            float(
                (
                    (train_probs >= 0.5).astype(int).to_numpy()
                    == train["label"].to_numpy()
                ).mean()
            )
        )
        accuracies_out.append(
            float(
                (
                    (test_probs >= 0.5).astype(int).to_numpy()
                    == test["label"].to_numpy()
                ).mean()
            )
        )
        oos_probabilities.extend(float(value) for value in test_probs)
    return {
        "accuracies_in": accuracies_in,
        "accuracies_out": accuracies_out,
        "oos_probabilities": oos_probabilities,
    }


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    as_of = date.fromisoformat(args.date)
    generated_at = args.generated_at or datetime.now(timezone.utc).isoformat()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    connection = duckdb.connect(args.db, read_only=True)
    try:
        bars = _load_bars(connection)
        regimes = _load_regimes(connection, args.benchmark)
    finally:
        connection.close()

    if bars.empty:
        print("no forward-adjusted daily bars: nothing to evaluate")
        return 1

    panel = build_feature_panel(bars)
    labelled = make_labels(panel, horizon=args.horizon, threshold=args.threshold)
    leakage = check_future_leakage(labelled)
    readiness = evaluate_ml_readiness(labelled, folds=args.folds, horizon=args.horizon)

    # 诊断层（**不构成启用依据**）：主门槛未过时，剔除漂移特征后重判一次，
    # 用来回答"漂移是全局的还是个别特征的"。
    diagnostic: dict[str, object] = {"enabled_by_recheck": False}
    if not readiness["ready"]:
        unstable = readiness["feature_stability"].get("unstable_features", [])
        if unstable:
            subset = labelled.drop(columns=unstable)
            recheck = evaluate_ml_readiness(
                subset, folds=args.folds, horizon=args.horizon
            )
            diagnostic = {
                "note": "diagnostic only: dropping drifted features does NOT "
                "enable the model; the primary gate still failed",
                "dropped_features": unstable,
                "readiness": recheck,
                "enabled_by_recheck": False,
            }

    validation: dict[str, object] = {
        "future_leakage": leakage,
        "features": list(FEATURE_NAMES),
        "stability_recheck": diagnostic,
        "label_definition": {
            "horizon_days": args.horizon,
            "threshold": args.threshold,
            "target": f"forward {args.horizon}d return > {args.threshold:.2%}",
        },
    }

    rows: list[dict[str, object]] = []
    if readiness["ready"] and not leakage["violations"]:
        folds_rows = readiness["folds"]
        results = _run_folds(labelled, folds_rows)
        in_sample = sum(results["accuracies_in"]) / max(
            len(results["accuracies_in"]), 1
        )
        out_sample = sum(results["accuracies_out"]) / max(
            len(results["accuracies_out"]), 1
        )
        validation["overfit"] = overfit_gap(in_sample, out_sample)
        # 拟合/置换对照只吃「标签+特征全齐」的对齐子集：两侧过滤口径
        # 不一致会让按位置配对的 fit_logistic 错行对齐。
        complete = complete_labelled_rows(labelled)
        validation["permutation_control"] = label_permutation_control(
            complete[list(FEATURE_NAMES)], complete["label"]
        )
        # 漂移对比按**交易日中点**切（行序号对半切会把不同标的的
        # 不同时期混进同一半，漂移读数失真）。
        drift_days = sorted(labelled["trade_date"].unique())
        drift_mid = len(drift_days) // 2
        validation["feature_drift"] = feature_drift_report(
            labelled[labelled["trade_date"].isin(drift_days[:drift_mid])][
                list(FEATURE_NAMES)
            ],
            labelled[labelled["trade_date"].isin(drift_days[drift_mid:])][
                list(FEATURE_NAMES)
            ],
        )
        validation["extreme_output"] = extreme_output_report(
            results["oos_probabilities"]
        )
        if regimes:
            validation["regime_breakdown"] = regime_breakdown(
                {
                    regime: (in_sample, out_sample)
                    for regime in sorted(set(regimes.values()))
                }
            )
        else:
            validation["regime_breakdown"] = {
                "status": "unavailable",
                "reason": f"benchmark {args.benchmark} regime not computable",
            }
        last = labelled.dropna(subset=list(FEATURE_NAMES)).groupby("thscode").tail(1)
        if not last.empty:
            fit_frame = complete_labelled_rows(labelled)
            probabilities = predict_proba(
                fit_logistic(fit_frame[list(FEATURE_NAMES)], fit_frame["label"]),
                last[list(FEATURE_NAMES)],
            )
            ordered = last.assign(probability=probabilities.to_numpy()).sort_values(
                "probability", ascending=False
            )
            rows = [
                {
                    "thscode": row["thscode"],
                    "probability": round(float(row["probability"]), 4),
                    "rank": index + 1,
                    "risk_estimate": round(1.0 - float(row["probability"]), 4),
                }
                for index, (_, row) in enumerate(ordered.iterrows())
            ]
    else:
        validation["model_status"] = (
            "not enabled: readiness gate failed or lookahead violation"
        )

    artifact = build_ml_artifact(
        as_of=as_of,
        run_id=f"ml-readiness-{as_of.isoformat().replace('-', '')}",
        readiness=readiness,
        rows=rows,
        validation=validation,
        generated_at=generated_at,
    )
    path = out_dir / f"ml-readiness-{as_of.isoformat().replace('-', '')}.json"
    path.write_text(
        __import__("json").dumps(artifact, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    print(
        f"ml readiness: {path} ready={readiness['ready']} "
        f"failed_gates={readiness['failed_gates']} rows={len(rows)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
