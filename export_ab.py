import csv
import math
import statistics
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path


OUT = Path(__file__).resolve().parents[1] / "outputs"
METRICS = ("transaction_count", "active_addresses", "ethereum_dex_volume_usd")
BLOCK_LENGTHS = (7, 14, 28)


def read_csv(name):
    with (OUT / name).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(name, rows):
    with (OUT / name).open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    assert read_csv(name) == [
        {k: "" if v is None else str(v) for k, v in row.items()} for row in rows
    ]


def daily_activity():
    rows = read_csv("eth_daily_features.csv")
    first = date.fromisoformat(rows[0]["date"])
    logs = {m: [math.log(float(row[m])) for row in rows] for m in METRICS}
    dex = [float(row["ethereum_dex_volume_usd"]) for row in rows]
    for i, row in enumerate(rows):
        assert date.fromisoformat(row["date"]) == first + timedelta(days=i)
        count = min(i, 30)
        row["prior_history_days"] = count
        mean = statistics.fmean(dex[i - 30:i]) if count == 30 else None
        row["dex_volume_prev30d_mean_usd"] = mean
        row["dex_volume_vs_prev30d_mean_pct"] = (dex[i] / mean - 1) * 100 if mean else None
        for name, values in logs.items():
            z = None
            if count == 30:
                window = values[i - 30:i]
                std = statistics.pstdev(window)
                if std:
                    z = (values[i] - statistics.fmean(window)) / std
            row[name + "_z30"] = z
    return rows


def model_evaluation(predictions, activity):
    by_date = {row["date"]: row for row in activity}
    groups = {}
    for row in predictions:
        key = (row["horizon_days"], row["extra_lag_days"])
        groups.setdefault(key, []).append(row)
        observation = row["onchain_feature_date_utc"]
        entry = date.fromisoformat(row["entry_close_date_utc"])
        assert date.fromisoformat(observation) == entry - timedelta(days=1 + int(key[1]))
        assert date.fromisoformat(row["exit_close_date_utc"]) == entry + timedelta(days=int(key[0]))
        for metric in METRICS:
            assert math.isclose(float(row["z_" + metric]), by_date[observation][metric + "_z30"],
                                abs_tol=1e-9)

    source = read_csv("eth_signal_model_comparison.csv")
    rows = []
    for key, predictions_for_key in sorted(groups.items(), key=lambda item: tuple(map(int, item[0]))):
        models = {r["model"]: r for r in source if (r["horizon_days"], r["extra_lag_days"]) == key}
        base = models["baseline"]
        first_entry = min(r["entry_close_date_utc"] for r in predictions_for_key)
        last_entry = max(r["entry_close_date_utc"] for r in predictions_for_key)
        last_exit = max(r["exit_close_date_utc"] for r in predictions_for_key)
        n = len(predictions_for_key)
        for model_name in (*METRICS, "joint"):
            model = models[model_name]
            for name in ("baseline", model_name):
                rmse = math.sqrt(statistics.fmean(
                    (float(p["pred_" + name]) - float(p["actual_return"])) ** 2
                    for p in predictions_for_key)) * 10000
                summary = models[name]
                assert math.isclose(rmse, float(summary["test_rmse_bps"]), abs_tol=1e-9)
                assert (summary["test_first_entry_utc"], summary["test_last_entry_utc"],
                        int(summary["test_n"])) == (first_entry, last_entry, n)
            change = -Decimal(model["test_rmse_gain_vs_baseline_bps"])
            assert math.isclose(float(change), float(model["test_rmse_bps"]) -
                                float(base["test_rmse_bps"]), abs_tol=1e-9)
            row = {
                "indicator": model_name,
                "horizon_days": key[0], "extra_lag_days": key[1],
                "is_primary_lag": int(key[1] == "1"),
                "test_first_entry_utc": first_entry, "test_last_entry_utc": last_entry,
                "test_last_exit_utc": last_exit, "test_n": n,
                "baseline_rmse_bp": base["test_rmse_bps"],
                "model_rmse_bp": model["test_rmse_bps"], "rmse_change_bp": change,
            }
            for block in BLOCK_LENGTHS:
                low = -Decimal(model[f"gain_ci95_high_bps_block{block}"])
                high = -Decimal(model[f"gain_ci95_low_bps_block{block}"])
                assert low <= high
                row.update({f"rmse_change_ci95_low_bp_block{block}": low,
                            f"rmse_change_ci95_high_bp_block{block}": high})
            rows.append(row)
    return rows


activity = daily_activity()
evaluation = model_evaluation(read_csv("eth_signal_oos_predictions.csv"), activity)
assert len(activity) == 1778 and len(evaluation) == 24
for field in ["dex_volume_prev30d_mean_usd", "dex_volume_vs_prev30d_mean_pct",
              *(m + "_z30" for m in METRICS)]:
    assert [i for i, row in enumerate(activity) if row[field] is None] == list(range(30))
sample = next(r for r in activity if r["date"] == "2025-03-01")
assert round(sample["dex_volume_vs_prev30d_mean_pct"], 2) == -43.60
sample = next(r for r in evaluation if (r["indicator"], r["horizon_days"], r["extra_lag_days"]) ==
              ("ethereum_dex_volume_usd", "7", "1"))
assert round(sample["rmse_change_bp"], 3) == Decimal("0.034")
write_csv("eth_daily_activity_ab.csv", activity)
write_csv("eth_model_evaluation_ab.csv", evaluation)
print("Verified 1778 activity rows, 24 evaluations, all saved forecasts and corresponding z-scores.")
