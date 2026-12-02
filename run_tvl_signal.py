"""Compare a TVL anomaly extension with the established market baseline."""

import csv

import numpy as np

import signal_research as research


TVL = "ethereum_tvl_usd"
OUTPUT = research.OUTPUT
original_frame = research.frame


def frame(df, horizon, lag):
    features = original_frame(df, horizon, lag).copy()
    assert (df[TVL] > 0).all()
    log_tvl = np.log(df[TVL])
    history = log_tvl.shift(1).rolling(30)
    z = (log_tvl - history.mean()) / history.std(ddof=0)
    features[TVL] = z.shift(1 + lag)
    assert np.isfinite(features[TVL]).all()
    return features


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def main():
    research.OUTPUT = research.ROOT / "work" / "tvl_signal"
    research.OUTPUT.mkdir(exist_ok=True)
    research.FROZEN = research.OUTPUT / "frozen_models.json"
    research.VARIANTS = {"mean": [], "baseline": research.CORE, TVL: research.CORE + [TVL]}
    research.frame = frame
    research.freeze()
    research.export()

    comparison = "eth_signal_model_comparison.csv"
    index = lambda row: (row["horizon_days"], row["extra_lag_days"], row["model"])
    original = {index(row): row for row in read_rows(OUTPUT / comparison)}
    rows = read_rows(research.OUTPUT / comparison)
    assert len(rows) == 18
    for row in rows:
        if row["model"] != TVL:
            assert row == original[index(row)], index(row)
            continue
        print(*(row[key] for key in (
            "horizon_days", "extra_lag_days", "test_n", "test_rmse_bps",
            "test_rmse_gain_vs_baseline_bps", "gain_ci95_low_bps_block14",
            "gain_ci95_high_bps_block14", "validation_gain_vs_baseline_bps",
        )))
    (OUTPUT / "eth_tvl_signal_comparison.csv").write_bytes(
        (research.OUTPUT / comparison).read_bytes()
    )


if __name__ == "__main__":
    main()
