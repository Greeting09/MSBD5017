"""Evaluate four individual on-chain indicators and their joint extension."""

import csv
import math
from decimal import Decimal

import numpy as np

import signal_research as research
from run_tvl_signal import TVL, frame


def read(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def main():
    delivery = research.OUTPUT
    scratch = research.ROOT / "work" / "reduced_indicators"
    scratch.mkdir(exist_ok=True)
    market = ["return_1d", "volatility_30d"]
    indicators = [*research.ANOMALIES, TVL]
    research.VARIANTS = {
        "mean": [], "baseline": market,
        **{indicator: market + [indicator] for indicator in indicators},
        "joint_all_four": market + indicators,
    }
    research.frame = frame
    research.OUTPUT = scratch
    research.FROZEN = scratch / "frozen_models.json"
    research.freeze()
    research.export()

    scores = read(scratch / "eth_signal_model_comparison.csv")
    previous = read(delivery / "eth_reduced_baseline_comparison.csv")
    predictions = read(scratch / "eth_signal_oos_predictions.csv")
    assert len(scores) == 42 and len(predictions) == 1878
    result = []
    for h in research.HORIZONS:
        for lag in research.LAGS:
            def matches(row):
                return (int(row["horizon_days"]), int(row["extra_lag_days"])) == (h, lag)

            group = {row["model"]: row for row in scores if matches(row)}
            prior = {row["model"]: row for row in previous if matches(row)}
            sample = [row for row in predictions if matches(row)]
            base = group["baseline"]
            assert base["test_rmse_bps"] == prior["reduced_baseline"]["test_rmse_bps"]
            assert (group["transaction_count"]["test_rmse_bps"] ==
                    prior["reduced_plus_transaction_count"]["test_rmse_bps"])
            actual = np.array([float(row["actual_return"]) for row in sample])
            for name, row in group.items():
                fitted = np.array([float(p["pred_" + name]) for p in sample])
                rmse = float(row["test_rmse_bps"])
                baseline = float(base["test_rmse_bps"])
                assert len(sample) == int(row["test_n"])
                assert math.isclose(rmse, np.sqrt(np.mean((fitted - actual) ** 2)) * 10000)
                gain = Decimal(row["test_rmse_gain_vs_baseline_bps"])
                assert math.isclose(float(-gain), rmse - baseline, abs_tol=1e-9)
                exported = {
                    "indicator": name,
                    "horizon_days": h,
                    "extra_lag_days": lag,
                    "test_first_entry_utc": row["test_first_entry_utc"],
                    "test_last_entry_utc": row["test_last_entry_utc"],
                    "test_last_exit_utc": sample[-1]["exit_close_date_utc"],
                    "test_n": len(sample),
                    "baseline_rmse_bp": base["test_rmse_bps"],
                    "model_rmse_bp": row["test_rmse_bps"],
                    "rmse_change_bp": -gain,
                    "baseline_direction_accuracy": base["test_direction_accuracy"],
                    "model_direction_accuracy": row["test_direction_accuracy"],
                    "validation_rmse_change_bp": -Decimal(row["validation_gain_vs_baseline_bps"]),
                    "ridge_penalty": row["ridge_penalty"],
                }
                for block in (7, 14, 28):
                    low = -Decimal(row[f"gain_ci95_high_bps_block{block}"])
                    high = -Decimal(row[f"gain_ci95_low_bps_block{block}"])
                    assert low <= high
                    exported[f"rmse_change_ci95_low_bp_block{block}"] = low
                    exported[f"rmse_change_ci95_high_bp_block{block}"] = high
                result.append(exported)
    destination = delivery / "eth_reduced_indicator_evaluation.csv"
    with destination.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(result[0]))
        writer.writeheader()
        writer.writerows(result)
    assert len(read(destination)) == len(result)
    for row in result:
        print(row["horizon_days"], row["extra_lag_days"], row["indicator"],
              *(round(float(row[key]), 4) for key in (
                  "model_rmse_bp", "rmse_change_bp", "rmse_change_ci95_low_bp_block14",
                  "rmse_change_ci95_high_bp_block14")))


if __name__ == "__main__":
    main()
