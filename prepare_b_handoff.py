"""Package existing experiment evidence without retraining or claiming a freeze date."""

import csv
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import shutil
import sys

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
B = OUT / "B"
EXPERIMENT = ROOT / "work" / "dex_baseline_four_indicators"
METRICS = ["transaction_count", "active_addresses", "ethereum_tvl_usd",
           "ethereum_tvl_log_change_1d_z30"]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    (B / "code").mkdir(parents=True, exist_ok=True)
    (B / "data").mkdir(exist_ok=True)
    for source, target in [
        (OUT / "eth_dex_baseline_four_indicators_evaluation.csv", B / "evaluations.csv"),
        (OUT / "eth_daily_features.csv", B / "data/eth_daily_features.csv"),
        (EXPERIMENT / "frozen_models.json", B / "saved_parameters.json"),
        (OUT / "eth_dex_baseline_four_indicators_report.md", B / "research_report.md"),
        (OUT / "eth_daily_features_sources.md", B / "data/source_definitions.md"),
        (OUT / "eth_raw_api_cache.zip", B / "data/eth_raw_api_cache.zip"),
        (OUT / "collect_eth_sources.mjs", B / "code/collect_eth_sources.mjs"),
        (ROOT / "work/signal_research.py", B / "code/research_core.py"),
    ]:
        shutil.copyfile(source, target)
    saved = json.loads((B / "saved_parameters.json").read_text(encoding="utf-8"))
    data_hash = digest(B / "data/eth_daily_features.csv")
    assert data_hash == saved["source_sha256"]
    experiment_id = "eth-dex-baseline-four-indicators-" + digest(B / "evaluations.csv")[:12]
    version = "saved-parameters-" + digest(B / "saved_parameters.json")[:12]
    predictions = []
    for row in read(EXPERIMENT / "eth_signal_oos_predictions.csv"):
        for metric in METRICS:
            predictions.append({
                "metric": metric, "horizon_days": row["horizon_days"],
                "extra_lag_days": row["extra_lag_days"],
                "origin_utc": row["entry_close_date_utc"], "exit_utc": row["exit_close_date_utc"],
                "actual_return": row["actual_return"],
                "baseline_prediction": row["pred_baseline"],
                "model_prediction": row["pred_" + metric],
                "experiment_id": experiment_id, "model_version": version,
                "feature_observation_utc": row["onchain_feature_date_utc"],
            })
    with (B / "oos_predictions.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(predictions[0]))
        writer.writeheader()
        writer.writerows(predictions)
    assert len(predictions) == 7512
    evaluations = read(B / "evaluations.csv")
    assert len(evaluations) == 24
    fields = ["model", "horizon_days", "extra_lag_days"]
    primary = {r["model"]: r for r in evaluations if r["horizon_days"] == "7" and r["extra_lag_days"] == "1"}
    questions = [
        {
            "id": "tvl_7d_primary", "question": "Does TVL improve ETH 7-day forecasts at extra lag 1?",
            "query": dict(zip(fields, ["ethereum_tvl_usd", 7, 1])),
            "expected": {k: primary["ethereum_tvl_usd"][k] for k in (
                "dex_baseline_rmse_bp", "model_rmse_bp", "rmse_change_vs_dex_baseline_bp",
                "change_ci95_low_bp_block14", "change_ci95_high_bp_block14", "test_n")},
            "expected_conclusion": "TVL lowers the error point estimate, but the interval includes zero; improvement is inconclusive.",
        },
        {
            "id": "active_addresses_7d", "question": "Does adding active addresses help 7-day forecasts?",
            "query": dict(zip(fields, ["active_addresses", 7, 1])),
            "expected": {k: primary["active_addresses"][k] for k in (
                "dex_baseline_rmse_bp", "model_rmse_bp", "rmse_change_vs_dex_baseline_bp",
                "change_ci95_low_bp_block14", "change_ci95_high_bp_block14", "test_n")},
            "expected_conclusion": "Error increases in all three lags; the 14-day block intervals are above zero. Intervals are pointwise, without multiplicity adjustment.",
        },
        {
            "id": "lag_definition", "question": "What does extra lag 0, 1 or 2 mean?",
            "expected_conclusion": "For origin date t, DEX and the added on-chain feature are observed on t-1, t-2 or t-3. The target remains P(t+h)/P(t)-1.",
        },
        {
            "id": "honest_status", "question": "Was this model prospectively frozen before a fresh 2026 test?",
            "expected_conclusion": "Exploratory. The 2026 sample was previously inspected. No reliable timestamp establishes a prospective freeze.",
        },
    ]
    write_json(B / "question_bank_reference.json", {
        "status": "Reference answers only; the Agent's actual question_bank.json was not supplied.",
        "experiment_id": experiment_id, "questions": questions,
    })
    for name in ("numpy", "pandas"):
        module = {"numpy": np, "pandas": pd}[name]
        print(name, module.__version__)
    (B / "requirements.txt").write_text(
        f"numpy=={np.__version__}\npandas=={pd.__version__}\n", encoding="utf-8")
    write_json(B / "experiment_metadata.exploratory.json", {
        "schema_note": "Evidence metadata only. Not a frozen experiment_manifest.json or an adaptation of the missing Agent template.",
        "experiment_id": experiment_id, "model_version": version,
        "status": "Exploratory", "sample_previously_inspected": True, "frozen_at": None,
        "freeze_evidence": "No reliable timestamp in saved parameters. Filesystem times are not used as proof.",
        "packaged_at_utc": datetime.now(timezone.utc).isoformat(),
        "split_dates": {"exploration_end": "2024-12-31", "validation_end": "2025-12-31",
                        "refit_labels_end": "2025-12-31", "evaluation_start": "2026-01-01",
                        "evaluation_labels_end": "2026-11-13"},
        "baseline_columns": ["return_1d", "volatility_30d", "ethereum_dex_volume_usd"],
        "additional_metrics": METRICS,
        "parameters_path": "saved_parameters.json",
        "parameter_order": "Coefficients, center and scale follow each record's columns. prediction=intercept+sum((x-center)/scale*coefficients).",
        "audit_environment": {"python": sys.version, "numpy": np.__version__, "pandas": pd.__version__},
        "original_environment": "Historical execution versions were not recorded; requirements identify the current successful audit environment.",
        "sha256": {str(path.relative_to(B)).replace("\\", "/"): digest(path) for path in
                   [B / "evaluations.csv", B / "oos_predictions.csv",
                    B / "data/eth_daily_features.csv", B / "saved_parameters.json"]},
    })
    print(experiment_id, version, len(predictions))


if __name__ == "__main__":
    main()
