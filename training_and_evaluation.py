"""Audit the saved handoff, or independently refit it into a separate directory."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

import research_core as core


B = Path(__file__).resolve().parents[1]
TVL = "ethereum_tvl_usd"
CHANGE = "ethereum_tvl_log_change_1d_z30"
original_frame = core.frame


def read(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def features(df, horizon, lag):
    x = original_frame(df, horizon, lag).copy()
    log = np.log(df[TVL])
    history = log.shift(1).rolling(30)
    x[TVL] = ((log - history.mean()) / history.std(ddof=0)).shift(1 + lag)
    change = log.diff()
    history = change.shift(1).rolling(30)
    x[CHANGE] = ((change - history.mean()) / history.std(ddof=0)).shift(1 + lag)
    x = x.loc[df.index[34]:]
    assert np.isfinite(x[[TVL, CHANGE]].to_numpy()).all()
    return x


def configure():
    core.DATA = B / "data/eth_daily_features.csv"
    core.FROZEN = B / "saved_parameters.json"
    core.frame = features
    market = ["return_1d", "volatility_30d"]
    baseline = market + ["ethereum_dex_volume_usd"]
    core.VARIANTS = {
        "mean": [], "market_only": market, "baseline": baseline,
        **{name: baseline + [name] for name in ("transaction_count", "active_addresses", TVL, CHANGE)},
        "joint_all_four": market + [*core.ANOMALIES, TVL],
    }


def audit():
    metadata = json.loads((B / "experiment_metadata.exploratory.json").read_text(encoding="utf-8"))
    for file, expected in metadata["sha256"].items():
        assert hashlib.sha256((B / file).read_bytes()).hexdigest() == expected, file
    saved = json.loads(core.FROZEN.read_text(encoding="utf-8"))
    assert saved["source_sha256"] == core.source_hash()
    models = {(m["model"], m["horizon_days"], m["extra_lag_days"]): m for m in saved["models"]}
    evaluations = read(B / "evaluations.csv")
    forecasts = read(B / "oos_predictions.csv")
    keys = ["metric", "horizon_days", "extra_lag_days", "origin_utc"]
    assert len({tuple(r[k] for k in keys) for r in forecasts}) == len(forecasts) == 7512
    assert len({(r["model"], r["horizon_days"], r["extra_lag_days"]) for r in evaluations}) == 24
    df = core.load("2026-11-13")
    groups = {}
    details = []
    for e in evaluations:
        metric, horizon, lag = e["model"], int(e["horizon_days"]), int(e["extra_lag_days"])
        rows = [r for r in forecasts if (r["metric"], int(r["horizon_days"]), int(r["extra_lag_days"])) ==
                (metric, horizon, lag)]
        rows.sort(key=lambda r: r["origin_utc"])
        test = core.split(features(df, horizon, lag), "test")
        origin = pd.to_datetime([r["origin_utc"] for r in rows])
        exit = pd.to_datetime([r["exit_utc"] for r in rows])
        assert list(origin) == list(test.index)
        assert all((exit - origin).days == horizon)
        observed = pd.to_datetime([r["feature_observation_utc"] for r in rows])
        assert all((origin - observed).days == 1 + lag)
        actual = np.array([float(r["actual_return"]) for r in rows])
        expected_actual = (df.eth_price_usd.loc[exit].to_numpy() /
                           df.eth_price_usd.loc[origin].to_numpy() - 1)
        np.testing.assert_allclose(actual, expected_actual, rtol=0, atol=1e-14)
        baseline = np.array([float(r["baseline_prediction"]) for r in rows])
        model = np.array([float(r["model_prediction"]) for r in rows])
        np.testing.assert_allclose(baseline, core.predict(models["baseline", horizon, lag], test),
                                   rtol=0, atol=1e-12)
        np.testing.assert_allclose(model, core.predict(models[metric, horizon, lag], test),
                                   rtol=0, atol=1e-12)
        identity = [(r["origin_utc"], r["exit_utc"], r["actual_return"], r["baseline_prediction"]) for r in rows]
        same_group = groups.setdefault((horizon, lag), identity)
        assert same_group == identity
        n = len(rows)
        assert n == int(e["test_n"])
        assert (rows[0]["origin_utc"], rows[-1]["origin_utc"], rows[-1]["exit_utc"]) == (
            e["test_first_entry_utc"], e["test_last_entry_utc"], e["test_last_exit_utc"])
        base_loss, model_loss = (baseline - actual) ** 2, (model - actual) ** 2
        base_rmse, model_rmse = np.sqrt(base_loss.mean()) * 10000, np.sqrt(model_loss.mean()) * 10000
        np.testing.assert_allclose([base_rmse, model_rmse, model_rmse - base_rmse],
            [float(e[k]) for k in ("dex_baseline_rmse_bp", "model_rmse_bp", "rmse_change_vs_dex_baseline_bp")],
            rtol=0, atol=1e-9)
        market_rmse = np.sqrt(np.mean((core.predict(models["market_only", horizon, lag], test) - actual) ** 2)) * 10000
        assert abs(market_rmse - float(e["market_only_rmse_bp"])) < 1e-9
        for block in (7, 14, 28):
            # Both loss arrays use the identical sampled indices.
            gain_low, gain_high = core.rmse_gain_interval(base_loss, model_loss, core.circular_indices(n, block))
            np.testing.assert_allclose([-gain_high, -gain_low],
                [float(e[f"change_ci95_{bound}_bp_block{block}"]) for bound in ("low", "high")],
                rtol=0, atol=1e-9)
        details.append({"metric": metric, "horizon_days": horizon, "extra_lag_days": lag,
                        "n": n, "rmse_recomputed": True, "saved_parameters_replayed": True,
                        "ci_blocks_verified": [7, 14, 28]})
    return {"status": "pass", "evaluation_groups": 24, "prediction_rows": 7512,
            "bootstrap_intervals_verified": 72, "sample_previously_inspected": True,
            "freeze_timestamp_verified": False, "details": details}


def retrain(destination):
    destination = Path(destination).resolve()
    assert destination != B and B not in destination.parents, "Choose a destination outside the handoff folder"
    destination.mkdir(parents=True, exist_ok=True)
    core.OUTPUT = destination
    core.FROZEN = destination / "refitted_parameters.json"
    core.freeze()
    core.export()
    # Compare this new reproduction against the handed-over saved parameters.
    old = json.loads((B / "saved_parameters.json").read_text(encoding="utf-8"))
    new = json.loads(core.FROZEN.read_text(encoding="utf-8"))
    assert len(old["models"]) == len(new["models"]) == 48
    for a, b in zip(old["models"], new["models"]):
        for name in ("model", "horizon_days", "extra_lag_days", "columns", "penalty",
                     "exploration_n", "validation_n", "refit_n"):
            assert a[name] == b[name], name
        for name in ("intercept", "center", "scale", "coefficients"):
            if name in a:
                np.testing.assert_allclose(a[name], b[name], rtol=1e-10, atol=1e-12)
    print("All 48 refitted parameter records match saved records within numerical tolerance.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrain-output")
    args = parser.parse_args()
    configure()
    if args.retrain_output:
        retrain(args.retrain_output)
    else:
        result = audit()
        (B / "validation_report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print("PASS: 24 RMSE groups, 7512 forecasts, 72 intervals, saved model replay and hashes.")
