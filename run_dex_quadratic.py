"""Run a quadratic DEX extension using the original model and scoring code."""

import csv
from functools import wraps

import signal_research as research


DEX = "ethereum_dex_volume_usd"
SQUARED = "dex_z30_squared"
OUTPUT = research.OUTPUT
research.OUTPUT = research.ROOT / "work" / "dex_quadratic"
research.OUTPUT.mkdir(exist_ok=True)
research.FROZEN = research.OUTPUT / "frozen_models.json"
research.VARIANTS = {
    "mean": [],
    "baseline": research.CORE,
    DEX: research.CORE + [DEX],
    "dex_quadratic": research.CORE + [DEX, SQUARED],
}
original_frame = research.frame


@wraps(original_frame)
def frame(df, horizon, lag):
    features = original_frame(df, horizon, lag).copy()
    features[SQUARED] = features[DEX] ** 2
    return features


research.frame = frame
research.freeze()
research.export()


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


name = "eth_signal_model_comparison.csv"
original = {
    (row["horizon_days"], row["extra_lag_days"], row["model"]): row
    for row in read_csv(OUTPUT / name)
}
rows = read_csv(research.OUTPUT / name)
for row in rows:
    if row["model"] == "dex_quadratic":
        continue
    key = (row["horizon_days"], row["extra_lag_days"], row["model"])
    assert row == original[key], key

for current, delivery in {
    name: "eth_dex_quadratic_comparison.csv",
    "eth_signal_oos_predictions.csv": "eth_dex_quadratic_predictions.csv",
}.items():
    (OUTPUT / delivery).write_bytes((research.OUTPUT / current).read_bytes())
