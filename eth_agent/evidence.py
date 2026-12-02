"""Replaceable connection layer. No model results are inferred from activity CSVs."""
import csv
import datetime as dt
import hashlib
import json
import math
import statistics
from pathlib import Path

METRICS = ("transaction_count", "active_addresses", "ethereum_dex_volume_usd")
EVALUATION_METRICS = ("transaction_count", "active_addresses", "ethereum_tvl_usd", "ethereum_tvl_log_change_1d_z30")


def load_evaluations(path):
    if Path(path).suffix.lower() != ".csv":
        return load_json(path)
    records = []
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        for line, r in enumerate(csv.DictReader(f), 2):
            try:
                base, model = float(r["dex_baseline_rmse_bp"]), float(r["model_rmse_bp"])
                change = float(r["rmse_change_vs_dex_baseline_bp"])
                if not math.isclose(model - base, change, abs_tol=1e-8):
                    raise EvidenceError(f"第 {line} 行 RMSE 差值不一致")
                intervals = {str(b): [float(r[f"change_ci95_low_bp_block{b}"]),
                                     float(r[f"change_ci95_high_bp_block{b}"])] for b in (7, 14, 28)}
                if any(not all(math.isfinite(v) for v in ci) or ci[0] > ci[1] for ci in intervals.values()):
                    raise EvidenceError("分块区间无效")
                records.append({"metric": r["model"], "horizon": int(r["horizon_days"]),
                    "lag": int(r["extra_lag_days"]), "sample_start": r["test_first_entry_utc"],
                    "sample_end": r["test_last_entry_utc"], "last_exit": r["test_last_exit_utc"],
                    "n": int(r["test_n"]), "baseline_rmse_bp": base, "model_rmse_bp": model,
                    "market_only_rmse_bp": float(r["market_only_rmse_bp"]),
                    "rmse_change_vs_dex_baseline_bp": change, "change_ci_by_block": intervals,
                    "delta_ci95_bp": [-intervals["14"][1], -intervals["14"][0]],
                    "baseline_definition": "Fixed DEX baseline; extended model adds one indicator only",
                    "feature_definition": r["model"] + " (see accompanying evaluation report for transformations)",
                    "lag_definition": "On-chain observation date = forecast origin minus 1 minus extra_lag_days (evaluation report)",
                    "evidence_source": f"{Path(path).resolve()}:{line}", "csv_line": line,
                    "mode": "snapshot"})
            except (KeyError, ValueError) as exc:
                raise EvidenceError(f"评估 CSV 第 {line} 行无效：{exc}") from exc
    expected = {(m, h, l) for m in EVALUATION_METRICS for h in (1, 7) for l in (0, 1, 2)}
    keys = [(r["metric"], r["horizon"], r["lag"]) for r in records]
    if len(keys) != 24 or set(keys) != expected:
        raise EvidenceError("评估 CSV 必须包含四指标 × 两期限 × 三滞后的 24 个唯一组合")
    for h in (1, 7):
        for lag in (0, 1, 2):
            group = [r for r in records if r["horizon"] == h and r["lag"] == lag]
            if len({(r["sample_start"], r["sample_end"], r["last_exit"], r["n"], r["baseline_rmse_bp"]) for r in group}) != 1:
                raise EvidenceError("同期限同滞后的基准或样本范围不一致")
    return records


class EvidenceError(ValueError):
    pass


def iso(value):
    try:
        return dt.date.fromisoformat(value) if '/' not in value else dt.datetime.strptime(value, '%Y/%m/%d').date()
    except (TypeError, ValueError):
        raise EvidenceError("日期必须是 YYYY-MM-DD") from None


def load_json(path):
    def reject(value):
        raise EvidenceError("JSON 不允许非有限值：" + value)
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), parse_constant=reject)


class EvidenceStore:
    def __init__(self, activity, evaluations=None, metadata=None):
        self.path = Path(activity).resolve()
        self.digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.meta = load_json(metadata) if metadata else {}
        self.rows = {}
        with self.path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            required = {"date", *METRICS}
            if not required.issubset(reader.fieldnames or []):
                raise EvidenceError("活动 CSV 缺少字段：" + str(required - set(reader.fieldnames or [])))
            for line, row in enumerate(reader, 2):
                day = iso(row["date"])
                if day.isoformat() in self.rows:
                    raise EvidenceError("活动 CSV 存在重复日期")
                for metric in METRICS:
                    try:
                        value = float(row[metric])
                    except (TypeError, ValueError):
                        raise EvidenceError(f"第 {line} 行 {metric} 非数值") from None
                    if not math.isfinite(value) or value <= 0:
                        raise EvidenceError(f"第 {line} 行 {metric} 必须为正有限值")
                self.rows[day.isoformat()] = (row, reader.line_num)
        if not self.rows:
            raise EvidenceError("活动 CSV 为空")
        self.eval_path = Path(evaluations).resolve() if evaluations else None
        self.evaluations = load_evaluations(evaluations) if evaluations else []
        if not isinstance(self.evaluations, list):
            raise EvidenceError("评估 JSON 必须是记录数组")

    def get_daily_activity(self, date, as_of=None):
        day = iso(date)
        if day.isoformat() not in self.rows:
            raise EvidenceError(f"日期不在数据中，可用范围 {min(self.rows)} 至 {max(self.rows)}")
        release_lag = self.meta.get("release_lag_days")
        if as_of is not None and release_lag is None:
            raise EvidenceError("缺少 release_lag_days；无法判断当时可用性，请连接方提供元数据")
        if as_of is not None and (type(release_lag) is not int or release_lag < 1):
            raise EvidenceError("release_lag_days 必须是至少 1 的整数，按 UTC 日开始时点查询")
        available_on = day + dt.timedelta(days=release_lag) if as_of is not None else None
        if as_of is not None and iso(as_of) < available_on:
            raise EvidenceError(f"该日数据按配置最早在 {available_on} UTC 可用")
        row, line = self.rows[day.isoformat()]
        history = []
        for n in range(30, 0, -1):
            key = (day - dt.timedelta(days=n)).isoformat()
            if key not in self.rows:
                history = []
                break
            history.append(self.rows[key][0])
        values = {}
        for metric in METRICS:
            logs = [math.log(float(r[metric])) for r in history]
            std = statistics.pstdev(logs) if logs else 0
            values[metric] = {"value": float(row[metric]),
                "unit": "USD/day" if metric.endswith("usd") else "count/day",
                "z30": (math.log(float(row[metric])) - statistics.mean(logs)) / std if std else None}
        mean = statistics.mean(float(r['ethereum_dex_volume_usd']) for r in history) if history else None
        return {"tool": "get_daily_activity", "date": date, "as_of": as_of,
                "price_usd": float(row['eth_price_usd']) if row.get('eth_price_usd') else None,
                "return_1d_pct": float(row['eth_return_1d']) * 100 if row.get('eth_return_1d') else None,
                "dex_previous30_mean_usd": mean,
                "dex_vs_previous30_pct": (float(row['ethereum_dex_volume_usd']) / mean - 1) * 100 if mean else None,
                "history_days": len(history),
                "window_start": (day-dt.timedelta(days=30)).isoformat(),
                "window_end": (day-dt.timedelta(days=1)).isoformat(),
                "timezone": "UTC", "available_on": available_on.isoformat() if available_on else None,
                "availability_basis": self.meta.get("availability_basis", "configured assumption") if as_of is not None else "Historical snapshot lookup; publication-time availability not assessed",
                "mode": self.meta.get("mode", "snapshot"), "metrics": values,
                "method": "ln(X_t) vs prior 30 calendar days; population standard deviation",
                "source": {"file": str(self.path), "line": line, "sha256": self.digest},
                "limitations": self.meta.get("limitations", ["A historical snapshot does not establish publication or revision history"])}

    def get_signal_evaluation(self, metric, horizon, lag):
        if metric not in (*METRICS, *EVALUATION_METRICS, "combined"):
            raise EvidenceError("不支持的指标")
        if type(horizon) is not int or horizon not in (1, 7):
            raise EvidenceError("预测期限只支持 1 或 7 日")
        if type(lag) is not int or lag not in (0, 1, 2):
            raise EvidenceError("额外滞后只支持 0、1、2 日")
        matches = [(i, r) for i, r in enumerate(self.evaluations) if
                   (r.get("metric"), r.get("horizon"), r.get("lag")) == (metric, horizon, lag)]
        if not matches:
            raise EvidenceError("缺少该设定的模型评估；请连接方提供结果，不能用活动数据代替")
        if len(matches) != 1:
            raise EvidenceError("评估记录重复，请连接方消除歧义")
        index, r = matches[0]
        required = {"sample_start", "sample_end", "n", "baseline_rmse_bp", "model_rmse_bp",
                    "feature_definition", "lag_definition", "evidence_source", "mode"}
        if not required.issubset(r):
            raise EvidenceError("评估记录缺少字段：" + str(required - r.keys()))
        if iso(r["sample_start"]) > iso(r["sample_end"]):
            raise EvidenceError("评估样本起止日期错误")
        if type(r["n"]) is not int or r["n"] <= 0:
            raise EvidenceError("评估样本量必须是正整数")
        for key in ("baseline_rmse_bp", "model_rmse_bp"):
            if type(r[key]) not in (int, float) or not math.isfinite(r[key]) or r[key] < 0:
                raise EvidenceError("RMSE 必须是非负有限数，单位 bp")
        ci = r.get("delta_ci95_bp")
        if ci is not None and (not isinstance(ci, list) or len(ci) != 2 or
                any(type(v) not in (int, float) or not math.isfinite(v) for v in ci) or ci[0] > ci[1]):
            raise EvidenceError("置信区间格式错误")
        delta = r["baseline_rmse_bp"] - r["model_rmse_bp"]
        verdict = "Insufficient evidence: no confidence interval supplied"
        if ci:
            verdict = "Interval includes zero; insufficient incremental evidence"
            if ci[0] > 0:
                verdict = "Error reduction supported in this setting; stability requires verification"
            elif ci[1] < 0:
                verdict = "Prediction error increased in this setting"
        return {**r, "tool": "get_signal_evaluation", "delta_rmse_bp": delta,
                "verdict": verdict, "timezone": "UTC",
                "source": {"file": str(self.eval_path), "json_pointer": f"/{index}",
                           **({"line": r["csv_line"]} if "csv_line" in r else {}),
                           "sha256": hashlib.sha256(self.eval_path.read_bytes()).hexdigest()}}
