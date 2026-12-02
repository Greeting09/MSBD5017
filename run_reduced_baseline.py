"""Compare original and reduced market baselines and their transaction-count extensions."""

import csv
import math
from pathlib import Path

import signal_research as research


def main():
    old_core = research.CORE
    new_core = ["return_1d", "volatility_30d"]
    metric = "transaction_count"
    delivery = research.OUTPUT
    scratch = research.ROOT / "work" / "reduced_baseline"
    scratch.mkdir(exist_ok=True)
    research.OUTPUT = scratch
    research.FROZEN = scratch / "frozen_models.json"
    research.VARIANTS = {
        "mean": [],
        "baseline": old_core,
        metric: old_core + [metric],
        "reduced_baseline": new_core,
        "reduced_plus_transaction_count": new_core + [metric],
    }
    research.freeze()
    research.export()

    filename = "eth_signal_model_comparison.csv"
    original = {key(r): r for r in read(delivery / filename)}
    rows = read(scratch / filename)
    assert len(rows) == 30
    lookup = {key(r): r for r in rows}
    for row in rows:
        h, lag, model = key(row)
        if model in ("mean", "baseline", metric):
            assert row == original[h, lag, model]
        new_base = float(lookup[h, lag, "reduced_baseline"]["test_rmse_bps"])
        row["rmse_change_vs_reduced_baseline_bp"] = float(row["test_rmse_bps"]) - new_base
        row["rmse_change_vs_original_baseline_bp"] = -float(row["test_rmse_gain_vs_baseline_bps"])
        assert math.isfinite(row["rmse_change_vs_reduced_baseline_bp"])

    destination = delivery / "eth_reduced_baseline_comparison.csv"
    with destination.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    assert len(read(destination)) == len(rows)


def read(path: Path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def key(row):
    return row["horizon_days"], row["extra_lag_days"], row["model"]


if __name__ == "__main__":
    main()
