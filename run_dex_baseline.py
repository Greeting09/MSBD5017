"""Score the DEX-inclusive baseline and three single-indicator extensions."""

import csv
import math
from argparse import ArgumentParser
from decimal import Decimal

import numpy as np

import signal_research as research
from run_reduced_indicators import read
from run_tvl_signal import TVL, frame


def key(row):
    return row["horizon_days"], row["extra_lag_days"]


TVL_CHANGE = "ethereum_tvl_log_change_1d_z30"


def frame_with_tvl_change(df, horizon, lag):
    features = frame(df, horizon, lag).copy()
    change = np.log(df[TVL]).diff()
    trailing = change.shift(1).rolling(30)
    anomaly = (change - trailing.mean()) / trailing.std(ddof=0)
    features[TVL_CHANGE] = anomaly.shift(1 + lag)
    # The daily change needs an extra raw observation. Share the cutoff across lags.
    first_entry = df.index[30 + 2 + max(research.LAGS)]
    features = features.loc[first_entry:]
    assert np.isfinite(features[TVL_CHANGE]).all()
    return features


def main(include_tvl_change=False):
    output = research.OUTPUT
    previous = read(output / "eth_reduced_indicator_evaluation.csv")
    previous = {(key(row), row["indicator"]): row for row in previous}
    dex = "ethereum_dex_volume_usd"
    market = ["return_1d", "volatility_30d"]
    baseline = market + [dex]
    additions = ["transaction_count", "active_addresses", TVL]
    if include_tvl_change:
        additions.append(TVL_CHANGE)
    research.VARIANTS = {
        "mean": [], "market_only": market, "baseline": baseline,
        **{name: baseline + [name] for name in additions},
        "joint_all_four": market + [*research.ANOMALIES, TVL],
    }
    research.frame = frame_with_tvl_change if include_tvl_change else frame
    run = "dex_baseline_four_indicators" if include_tvl_change else "dex_baseline"
    research.OUTPUT = research.ROOT / "work" / run
    research.OUTPUT.mkdir(exist_ok=True)
    research.FROZEN = research.OUTPUT / "frozen_models.json"
    research.freeze()
    research.export()

    scores = read(research.OUTPUT / "eth_signal_model_comparison.csv")
    predictions = read(research.OUTPUT / "eth_signal_oos_predictions.csv")
    groups = {(key(row), row["model"]): row for row in scores}
    output_rows = []
    for row in scores:
        k = key(row)
        model = row["model"]
        base = groups[k, "baseline"]
        market_row = groups[k, "market_only"]
        previous_name = {"baseline": dex, "market_only": "baseline"}.get(model, model)
        if not include_tvl_change and model in ("baseline", "market_only", "mean", "joint_all_four"):
            assert row["test_rmse_bps"] == previous[k, previous_name]["model_rmse_bp"]
        samples = [p for p in predictions if key(p) == k]
        assert len(samples) == int(row["test_n"])
        actual_rmse = math.sqrt(math.fsum(
            (float(p["pred_" + model]) - float(p["actual_return"])) ** 2
            for p in samples
        ) / len(samples)) * 10000
        assert math.isclose(actual_rmse, float(row["test_rmse_bps"]), abs_tol=1e-9)
        change = -Decimal(row["test_rmse_gain_vs_baseline_bps"])
        assert math.isclose(float(change), actual_rmse - float(base["test_rmse_bps"]), abs_tol=1e-9)
        result = {
            "model": "dex_baseline" if model == "baseline" else model,
            "horizon_days": k[0],
            "extra_lag_days": k[1],
            "test_first_entry_utc": row["test_first_entry_utc"],
            "test_last_entry_utc": row["test_last_entry_utc"],
            "test_last_exit_utc": samples[-1]["exit_close_date_utc"],
            "test_n": row["test_n"],
            "market_only_rmse_bp": market_row["test_rmse_bps"],
            "dex_baseline_rmse_bp": base["test_rmse_bps"],
            "model_rmse_bp": row["test_rmse_bps"],
            "rmse_change_vs_dex_baseline_bp": change,
        }
        for block in (7, 14, 28):
            result[f"change_ci95_low_bp_block{block}"] = -Decimal(row[f"gain_ci95_high_bps_block{block}"])
            result[f"change_ci95_high_bp_block{block}"] = -Decimal(row[f"gain_ci95_low_bps_block{block}"])
        if not include_tvl_change or model in additions:
            output_rows.append(result)
    expected = 24 if include_tvl_change else 42
    assert len(output_rows) == expected and len(predictions) == 1878
    target = output / f"eth_{run}_evaluation.csv"
    with target.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(output_rows[0]))
        writer.writeheader()
        writer.writerows(output_rows)
    assert read(target) == [{key: str(value) for key, value in row.items()} for row in output_rows]
    for row in output_rows:
        print(row["horizon_days"], row["extra_lag_days"], row["model"],
              *(round(float(row[field]), 4) for field in (
                  "model_rmse_bp", "rmse_change_vs_dex_baseline_bp",
                  "change_ci95_low_bp_block14", "change_ci95_high_bp_block14")))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--include-tvl-change", action="store_true")
    main(parser.parse_args().include_tvl_change)
