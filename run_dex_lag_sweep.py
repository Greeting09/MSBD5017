"""Compare DEX lags on a common calendar and quantify paired RMSE differences."""

import csv

import numpy as np

import signal_research as research


def main():
    output = research.OUTPUT
    scratch = research.ROOT / "work" / "dex_lag_sweep"
    scratch.mkdir(exist_ok=True)
    research.OUTPUT = scratch
    research.FROZEN = scratch / "frozen_models.json"
    market = ["return_1d", "volatility_30d"]
    research.LAGS = tuple(range(15))
    research.VARIANTS = {
        "mean": [], "baseline": market, "dex": market + ["ethereum_dex_volume_usd"],
    }
    research.freeze()
    research.export()

    with (scratch / "eth_signal_model_comparison.csv").open(newline="", encoding="utf-8") as file:
        scores = {(int(r["horizon_days"]), int(r["extra_lag_days"]), r["model"]): r
                  for r in csv.DictReader(file)}
    with (scratch / "eth_signal_oos_predictions.csv").open(newline="", encoding="utf-8") as file:
        groups = {}
        for row in csv.DictReader(file):
            key = (int(row["horizon_days"]), int(row["extra_lag_days"]))
            groups.setdefault(key, []).append(row)

    results = []
    for horizon in research.HORIZONS:
        reference = groups[horizon, 2]
        actual = np.array([float(row["actual_return"]) for row in reference])
        market_loss = (np.array([float(row["pred_baseline"]) for row in reference]) - actual) ** 2
        lag2_loss = (np.array([float(row["pred_dex"]) for row in reference]) - actual) ** 2
        dates = [row["entry_close_date_utc"] for row in reference]
        indices = research.circular_indices(len(actual), 14)
        rmse = lambda loss: np.sqrt(loss.mean()) * 10000
        for lag in research.LAGS:
            rows = groups[horizon, lag]
            assert [row["entry_close_date_utc"] for row in rows] == dates
            np.testing.assert_array_equal([float(row["actual_return"]) for row in rows], actual)
            np.testing.assert_array_equal([row["pred_baseline"] for row in rows],
                                          [row["pred_baseline"] for row in reference])
            loss = (np.array([float(row["pred_dex"]) for row in rows]) - actual) ** 2
            score = scores[horizon, lag, "dex"]
            assert np.isclose(rmse(loss), float(score["test_rmse_bps"]), rtol=0, atol=1e-9)
            result = {
                "horizon_days": horizon, "extra_lag_days": lag, "test_n": len(actual),
                "first_entry_utc": dates[0], "last_entry_utc": dates[-1],
                "last_exit_utc": rows[-1]["exit_close_date_utc"],
                "validation_n": score["validation_n"], "exploration_n": score["exploration_n"],
                "validation_dex_rmse_bp": score["validation_rmse_bps"],
                "historical_mean_rmse_bp": scores[horizon, lag, "mean"]["test_rmse_bps"],
                "market_rmse_bp": rmse(market_loss), "dex_rmse_bp": rmse(loss),
                "lag2_rmse_bp": rmse(lag2_loss),
            }
            for name, comparison in (("market", market_loss), ("lag2", lag2_loss)):
                low, high = research.rmse_gain_interval(loss, comparison, indices)
                result[f"rmse_change_vs_{name}_bp"] = rmse(loss) - rmse(comparison)
                result[f"change_vs_{name}_ci95_low_bp"] = low
                result[f"change_vs_{name}_ci95_high_bp"] = high
            results.append(result)

    target = output / "eth_dex_lag_sweep.csv"
    with target.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    with target.open(newline="", encoding="utf-8") as file:
        assert len(list(csv.DictReader(file))) == 30
    for r in results:
        print(r["horizon_days"], r["extra_lag_days"], *(
            round(float(r[k]), 4) for k in (
                "validation_dex_rmse_bp", "dex_rmse_bp", "rmse_change_vs_market_bp",
                "rmse_change_vs_lag2_bp", "change_vs_lag2_ci95_low_bp",
                "change_vs_lag2_ci95_high_bp", "change_vs_market_ci95_low_bp",
                "change_vs_market_ci95_high_bp", "historical_mean_rmse_bp",
            )
        ))


if __name__ == "__main__":
    main()
