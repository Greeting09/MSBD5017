import csv
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "outputs" / "eth_daily_features.csv"
FROZEN = ROOT / "work" / "signal_models_frozen.json"
OUTPUT = ROOT / "outputs"
CORE = ["return_1d", "return_7d", "volatility_30d"]
ANOMALIES = ["transaction_count", "active_addresses", "ethereum_dex_volume_usd"]
VARIANTS = {"mean": [], "baseline": CORE, "joint": CORE + ANOMALIES}
VARIANTS.update({name: CORE + [name] for name in ANOMALIES})
HORIZONS = (1, 7)
LAGS = (0, 1, 2)
PENALTIES = (0.0, 0.01, 0.1, 1.0)
PERIODS = {
    "exploration": ("2022-01-01", "2024-12-31"),
    "validation": ("2025-01-01", "2025-12-31"),
    "test": ("2026-01-01", "2026-11-13"),
}


def source_hash():
    return hashlib.sha256(DATA.read_bytes()).hexdigest()


def load(end):
    df = pd.read_csv(DATA, parse_dates=["date"]).set_index("date").loc[:end]
    assert df.index.equals(pd.date_range(df.index.min(), df.index.max(), name="date"))
    assert not df.isna().any().any()
    assert (df[["eth_price_usd", *ANOMALIES]] > 0).all().all()
    np.testing.assert_allclose(df.eth_price_usd.pct_change().iloc[1:], df.eth_return_1d.iloc[1:],
                               rtol=1e-10, atol=1e-14)
    return df


def frame(df, horizon, lag):
    price = df.eth_price_usd
    x = pd.DataFrame({
        "return_1d": df.eth_return_1d.shift(1),
        "return_7d": price.pct_change(7).shift(1),
        "volatility_30d": df.eth_return_1d.rolling(30).std(ddof=0).shift(1),
    })
    for name in ANOMALIES:
        log = np.log(df[name])
        trailing = log.shift(1).rolling(30)
        z = (log - trailing.mean()) / trailing.std(ddof=0)
        x[name] = z.shift(1 + lag)
    x["target"] = price.shift(-horizon) / price - 1
    x["exit_date"] = x.index + pd.Timedelta(days=horizon)
    # Use the same warm-up cutoff at every lag, so the market baseline stays fixed.
    first_entry = df.index[30 + 1 + max(LAGS)]
    return x.loc[first_entry:].dropna()


def split(x, name):
    start, end = PERIODS[name]
    return x.loc[(x.index >= start) & (x.exit_date <= end)]


def fit(df, columns, penalty):
    y = df.target.to_numpy()
    ymean = y.mean()
    if not columns:
        return {"columns": [], "intercept": float(ymean), "penalty": penalty}
    x = df[columns].to_numpy()
    mean, std = x.mean(axis=0), x.std(axis=0)
    assert (std > 0).all()
    z = (x - mean) / std
    if penalty == 0:
        coefficients = np.linalg.lstsq(z, y - ymean, rcond=None)[0]
    else:
        coefficients = np.linalg.solve(z.T @ z + len(z) * penalty * np.eye(len(columns)),
                                       z.T @ (y - ymean))
    return {"columns": columns, "intercept": float(ymean), "penalty": penalty,
            "center": mean.tolist(), "scale": std.tolist(), "coefficients": coefficients.tolist()}


def predict(model, df):
    if not model["columns"]:
        return np.full(len(df), model["intercept"])
    x = df[model["columns"]].to_numpy()
    z = (x - model["center"]) / model["scale"]
    return model["intercept"] + z @ model["coefficients"]


def freeze():
    # Exclude 2026 values before building any features and labels for model selection.
    df = load(PERIODS["validation"][1])
    frozen = {"source_sha256": source_hash(), "models": []}
    for horizon in HORIZONS:
        for lag in LAGS:
            x = frame(df, horizon, lag)
            train, valid = split(x, "exploration"), split(x, "validation")
            # Refit with all labels fully observed by 2025-12-31, including labels
            # that straddle the old exploration/validation split.
            history = x.loc[x.exit_date <= PERIODS["validation"][1]]
            assert train.exit_date.max() < valid.index.min()
            for name, cols in VARIANTS.items():
                scores = []
                for penalty in PENALTIES if cols else (0.0,):
                    yhat = predict(fit(train, cols, penalty), valid)
                    scores.append((float(np.mean((yhat - valid.target.to_numpy()) ** 2)), penalty))
                score, best = min(scores, key=lambda item: (item[0], -item[1]))
                frozen["models"].append({
                    "horizon_days": horizon, "extra_lag_days": lag, "model": name,
                    "exploration_n": len(train), "validation_n": len(valid), "refit_n": len(history),
                    "validation_rmse_bps": float(np.sqrt(score) * 10000),
                    "validation_grid": [{"penalty": lam, "rmse_bps": float(np.sqrt(mse) * 10000)}
                                        for mse, lam in scores],
                    **fit(history, cols, best),
                })
    FROZEN.write_text(json.dumps(frozen, indent=2), encoding="utf-8")
    print(f"Frozen {len(frozen['models'])} models")


def circular_indices(n, block):
    rng = np.random.default_rng(1729 + n + block)
    starts = rng.integers(0, n, size=(4000, (n + block - 1) // block))
    return ((starts[..., None] + np.arange(block)) % n).reshape(4000, -1)[:, :n]


def rmse_gain_interval(base_loss, loss, indices):
    gain = (np.sqrt(base_loss[indices].mean(axis=1)) - np.sqrt(loss[indices].mean(axis=1))) * 10000
    return np.percentile(gain, [2.5, 97.5]).tolist()


def export():
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    assert frozen["source_sha256"] == source_hash()
    df = load(PERIODS["test"][1])
    summary, forecasts = [], []
    for horizon in HORIZONS:
        for lag in LAGS:
            test = split(frame(df, horizon, lag), "test")
            assert test.index.min() == pd.Timestamp(PERIODS["test"][0])
            assert test.exit_date.max() == pd.Timestamp(PERIODS["test"][1])
            y = test.target.to_numpy()
            models = {m["model"]: m for m in frozen["models"] if m["horizon_days"] == horizon
                      and m["extra_lag_days"] == lag}
            preds = {name: predict(model, test) for name, model in models.items()}
            base_loss = (preds["baseline"] - y) ** 2
            indices = {block: circular_indices(len(y), block) for block in (7, 14, 28)}
            base_validation = models["baseline"]["validation_rmse_bps"]
            for name, pred in preds.items():
                loss = (pred - y) ** 2
                gain = (np.sqrt(base_loss.mean()) - np.sqrt(loss.mean())) * 10000
                interval = {}
                for block, draw in indices.items():
                    low, high = rmse_gain_interval(base_loss, loss, draw)
                    interval.update({f"gain_ci95_low_bps_block{block}": low,
                                     f"gain_ci95_high_bps_block{block}": high})
                summary.append({
                    "horizon_days": horizon, "extra_lag_days": lag, "model": name,
                    "ridge_penalty": models[name]["penalty"],
                    "exploration_n": models[name]["exploration_n"],
                    "validation_n": models[name]["validation_n"],
                    "refit_n": models[name]["refit_n"],
                    "validation_rmse_bps": models[name]["validation_rmse_bps"],
                    "validation_gain_vs_baseline_bps": base_validation - models[name]["validation_rmse_bps"],
                    "test_n": len(y), "test_first_entry_utc": test.index.min().date(),
                    "test_last_entry_utc": test.index.max().date(),
                    "test_rmse_bps": np.sqrt(loss.mean()) * 10000,
                    "test_mae_bps": np.abs(pred - y).mean() * 10000,
                    "test_direction_accuracy": np.mean((pred > 0) == (y > 0)),
                    "test_always_up_accuracy": np.mean(y > 0),
                    "test_oos_r2_vs_baseline": 1 - loss.mean() / base_loss.mean(),
                    "test_rmse_gain_vs_baseline_bps": gain, **interval,
                })
            for i, (day, row) in enumerate(test.iterrows()):
                forecasts.append({
                    "entry_close_date_utc": day.date(), "exit_close_date_utc": row.exit_date.date(),
                    "horizon_days": horizon, "extra_lag_days": lag,
                    "market_feature_date_utc": (day - pd.Timedelta(days=1)).date(),
                    "onchain_feature_date_utc": (day - pd.Timedelta(days=1 + lag)).date(),
                    "actual_return": y[i],
                    **{f"pred_{name}": pred[i] for name, pred in preds.items()},
                    **{f"z_{name}": row[name] for name in ANOMALIES},
                })
    for filename, rows in [("eth_signal_model_comparison.csv", summary),
                           ("eth_signal_oos_predictions.csv", forecasts)]:
        with (OUTPUT / filename).open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    for row in summary:
        if row["model"] == "joint" or row["extra_lag_days"] == 1:
            print(*(row[k] if not isinstance(row[k], float) else round(row[k], 4) for k in [
                "horizon_days", "extra_lag_days", "model", "ridge_penalty", "test_n",
                "validation_gain_vs_baseline_bps", "test_rmse_bps", "test_rmse_gain_vs_baseline_bps",
                "gain_ci95_low_bps_block14", "gain_ci95_high_bps_block14",
                "test_mae_bps", "test_direction_accuracy", "test_oos_r2_vs_baseline"]))


if __name__ == "__main__":
    {"freeze": freeze, "export": export}[sys.argv[1]]()
