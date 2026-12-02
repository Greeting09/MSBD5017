"""Generate obviously synthetic fixtures, unrelated to real market observations."""
import csv
import datetime as dt
import json
from pathlib import Path

root = Path(__file__).resolve().parent
with (root / "daily_activity.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["date", "transaction_count", "active_addresses", "ethereum_dex_volume_usd"])
    for i in range(45):
        w.writerow([(dt.date(2026, 10, 1) + dt.timedelta(days=i)).isoformat(),
                    1000000 + i * 1000 + (i % 7) * 500,
                    500000 + i * 500 + (i % 5) * 200,
                    1000000000 + i * 1000000 + (i % 3) * 2000000])
(root / "metadata.json").write_text(json.dumps({
    "mode": "synthetic_demo", "release_lag_days": 2,
    "availability_basis": "演示假设：观测日后第 2 个 UTC 日开始可用，不是真实发布时间",
    "limitations": ["全部数据为合成演示数据", "非逐日历史版本"]}, ensure_ascii=False, indent=2), encoding="utf-8")
records = []
for metric in ("transaction_count", "active_addresses", "ethereum_dex_volume_usd", "combined"):
    for horizon in (1, 7):
        for lag in (0, 1, 2):
            records.append({"metric": metric, "horizon": horizon, "lag": lag,
                "sample_start": "2026-01-01", "sample_end": "2026-11-01", "n": 100,
                "baseline_rmse_bp": 300.0 if horizon == 1 else 800.0,
                "model_rmse_bp": 301.0 if horizon == 1 else 805.0,
                "delta_ci95_bp": [-3.0, 1.0] if horizon == 1 else [-9.0, -1.0],
                "feature_definition": "三项 ln 指标相对前 30 日均值的总体标准化异常值",
                "lag_definition": "收益起点 t，链上日期 t-1-lag；所有模型必须使用相同评分日期",
                "evidence_source": "synthetic_fixture:no_actual_model_run",
                "mode": "synthetic_demo"})
(root / "evaluations.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
