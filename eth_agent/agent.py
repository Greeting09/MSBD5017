import argparse
import json
import re
import sys
import time
import datetime as dt
from pathlib import Path

from .app_server import AppServer
from .evidence import EvidenceError, EvidenceStore, METRICS, EVALUATION_METRICS
from .research import ResearchStore

ROOT = Path(__file__).resolve().parent
def validate_plan(plan):
    if not isinstance(plan, dict) or not isinstance(plan.get("calls"), list):
        raise EvidenceError("规划器返回格式错误")
    if plan.get('clarification') is not None and not isinstance(plan['clarification'], str):
        raise EvidenceError('Clarification must be English text or null')
    if len(plan["calls"]) > 4:
        raise EvidenceError("单次最多四个查询")
    for call in plan["calls"]:
        if not isinstance(call, dict):
            raise EvidenceError("调用格式错误")
        expected = {"get_daily_activity": ({"date"}, {"as_of", "chain"}),
                    "get_decision_report": ({"date","position"},{"metric","horizon","lag","chain"}),
                    "get_trade_decision": ({"date","position"},{"chain"}),
                    "backtest_trade_rules": ({"start_date","end_date"},{"fee_bp","slippage_bp"}),
                    "get_signal_evaluation": ({"metric", "horizon", "lag"}, {"chain", "model_version"}),
                    "get_activity_trend": ({"start_date", "end_date", "metric"}, {"chain"}),
                    "compare_signal_evaluations": ({"metrics", "horizon", "lags"}, {"chain", "model_version"})}
        tool, args = call.get("tool"), call.get("arguments")
        if not isinstance(tool, str) or tool not in expected or not isinstance(args, dict):
            raise EvidenceError("工具名或参数不符合接口契约")
        required, optional = expected[tool]
        if not required <= args.keys() or not args.keys() <= required | optional:
            raise EvidenceError('Missing or unexpected tool arguments')
        for name, value in args.items():
            if name in ('fee_bp','slippage_bp'):
                valid = type(value) in (int,float) and 0<=value<=500
            elif name == 'position':
                valid = value in ('flat','long')
            elif name in ('horizon', 'lag'):
                valid = type(value) is int and value in ((1, 7) if name == 'horizon' else (0, 1, 2))
            elif name == 'lags':
                valid = isinstance(value, list) and 1 <= len(value) <= 3 and all(type(v) is int and v in (0, 1, 2) for v in value)
            elif name == 'metrics':
                valid = isinstance(value, list) and 1 <= len(value) <= 4 and all(isinstance(v, str) and v in EVALUATION_METRICS for v in value)
            else:
                valid = isinstance(value, str) or (name in ('as_of', 'model_version') and value is None)
            if not valid:
                raise EvidenceError('Invalid argument: ' + name)
    if not plan["calls"] and not plan.get("clarification"):
        raise EvidenceError("空计划必须提供澄清说明")
    return plan


def answer(question, store, backend="offline", executable="codex", model=None):
    started = time.monotonic()
    if backend == "codex":
        with AppServer(executable) as client:
            raw = client.complete(PROMPT + json.dumps(question, ensure_ascii=False), model)
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
        plan = validate_plan(json.loads(raw))
    else:
        plan = validate_plan(offline_plan(question))
    results = []
    for call in plan["calls"]:
        try:
            results.append(getattr(store, call["tool"])(**call["arguments"]))
        except (EvidenceError, TypeError, ValueError) as e:
            results.append({"tool": call["tool"], "error": english_error(e)})
    text = "\n\n".join(render(r) for r in results) or plan["clarification"]
    return {"backend": backend, "question": question, "plan": plan,
            "evidence": results, "answer": text, "elapsed_seconds": round(time.monotonic()-started, 4),
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat()}


def main():
    parser = argparse.ArgumentParser(description="ETH evidence terminal agent")
    parser.add_argument("--backend", choices=("offline", "codex"), default="offline")
    parser.add_argument("--activity", default=str(ROOT.parent/'eth_daily_activity_ab.csv' if (ROOT.parent/'eth_daily_activity_ab.csv').exists() else ROOT / "data/eth_daily_activity.csv"))
    parser.add_argument("--evaluations", help="Defaults to B's evaluation when its bundle is present")
    parser.add_argument("--metadata", default=str(ROOT / "data/metadata.json"))
    parser.add_argument("--codex-bin", default="codex")
    parser.add_argument("--model", help="Optional model supported by your Codex account")
    parser.add_argument("--question")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--output", help="Save full plan and evidence trace as JSON")
    parser.add_argument("--manifest", help="B's experiment manifest (optional; fingerprints checked)")
    parser.add_argument("--bundle", help="Native b_reproduction directory (automatically loaded if present)")
    parser.add_argument("--no-bundle", action="store_true", help="Explicitly use standalone legacy results")
    parser.add_argument("--verification-output", help="Save B bundle validation results as JSON")
    parser.add_argument("--log", help="Append full query/evidence traces to a local JSONL file; opt-in")
    args = parser.parse_args()
    try:
        if not args.no_bundle and not args.manifest and not args.bundle and not (ROOT/'b_reproduction').exists() and (ROOT.parent/'b_reproduction.zip').exists():
            from .prepare_bundle import prepare
            prepare()
        bundle = None if args.no_bundle or args.manifest else args.bundle or (str(ROOT/'b_reproduction') if (ROOT/'b_reproduction').exists() else None)
        if args.bundle and (args.no_bundle or args.manifest):
            raise EvidenceError('--bundle conflicts with --no-bundle/--manifest')
        evaluations = args.evaluations or str(Path(bundle)/'outputs/eth_dex_baseline_four_indicators_evaluation.csv' if bundle else ROOT.parent/'eth_dex_baseline_four_indicators_evaluation.csv')
        store = ResearchStore(args.activity, evaluations, args.metadata, manifest=args.manifest, bundle=bundle)
        if args.verification_output:
            Path(args.verification_output).write_text(json.dumps(store.bundle.report if store.bundle else {'status':'No B bundle loaded'},indent=2),encoding='utf-8')
        while True:
            question = args.question or input("ETH research question (exit to quit)> ").strip()
            if question.lower() in ("exit", "quit"):
                return
            if not question:
                continue
            result = answer(question, store, args.backend, args.codex_bin, args.model)
            serialized = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
            print(serialized if args.json else result["answer"])
            if args.output:
                Path(args.output).write_text(serialized, encoding="utf-8")
            if args.log:
                with Path(args.log).open('a', encoding='utf-8') as log:
                    log.write(json.dumps(result, ensure_ascii=False, allow_nan=False)+'\n')
            if args.question:
                return
    except (EvidenceError, OSError, RuntimeError, TimeoutError, json.JSONDecodeError) as e:
        print("Error: " + english_error(e), file=sys.stderr)
        sys.exit(1)
    except (EOFError, KeyboardInterrupt):
        print("\nGoodbye")


def english_error(error):
    text = str(error)
    translations = {'范围': 'Date outside the dataset coverage.', '最早': 'Observation is not yet available under the configured release-lag assumption.',
        '日期': 'Invalid date; use YYYY-MM-DD.', '缺少': 'Required data or metadata is missing for this query.',
        '不支持': 'Unsupported metric or query setting.', '期限': 'Only 1-day and 7-day horizons are supported.',
        '滞后': 'Only extra lags 0, 1 and 2 are supported.', '重复': 'Duplicate evidence records; query is ambiguous.'}
    if re.search(r'[\u4e00-\u9fff]', text):
        return next((v for k, v in translations.items() if k in text), 'Evidence validation failed; check the input files and query parameters.')
    return text


# English is the public interface; legacy helpers above remain for compatibility.
from .interface import PROMPT, offline_plan, render

if __name__ == "__main__":
    main()
