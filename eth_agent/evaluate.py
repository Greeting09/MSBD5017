"""Run the prioritized question bank. Offline tests are not investor validation."""
import argparse
import json
from pathlib import Path
from .agent import ROOT, answer
from .research import ResearchStore

def run_bank(store, backend='offline', executable='codex', model=None):
    cases = json.loads((ROOT/'question_bank.json').read_text(encoding='utf-8'))
    results = []
    for case in cases:
        try:
            result = answer(case['question'], store, backend, executable, model)
            calls = result['plan']['calls']
            tool_ok = (not calls) if case['tool'] is None else bool(calls) and calls[0]['tool'] == case['tool']
            params_ok = tool_ok and (case['tool'] is None or all(calls[0]['arguments'].get(k) == v for k,v in case.get('params', {}).items()))
            text_ok = case['contains'].lower() in result['answer'].lower()
            error_ok = bool(any('error' in e for e in result['evidence'])) == case.get('error', False)
            results.append({'id':case['id'], 'priority':case['priority'], 'passed':params_ok and text_ok and error_ok,
                            'tool_and_params_ok': params_ok, 'conclusion_check_ok':text_ok, 'error_handling_ok':error_ok,
                            'trace':result})
        except Exception as e:
            results.append({'id':case['id'], 'passed':False, 'error':str(e)})
    return {'backend':backend, 'passed':sum(r['passed'] for r in results), 'total':len(results),
            'scope':'Contract/selected-phrase checks, not complete factual grading or investor testing', 'results':results}

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--backend', choices=['offline','codex'], default='offline')
    p.add_argument('--codex-bin', default='codex'); p.add_argument('--model')
    p.add_argument('--output', help='Optional full JSON evaluation artifact')
    args = p.parse_args()
    bundle = ROOT/'b_reproduction' if (ROOT/'b_reproduction').exists() else None
    evaluation = bundle/'outputs/eth_dex_baseline_four_indicators_evaluation.csv' if bundle else ROOT.parent/'eth_dex_baseline_four_indicators_evaluation.csv'
    store = ResearchStore(ROOT/'data/eth_daily_activity.csv', evaluation, ROOT/'data/metadata.json', bundle=bundle)
    result = run_bank(store, args.backend, args.codex_bin, args.model)
    if args.output: Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"Question bank: {result['passed']}/{result['total']} passed ({args.backend}).")
    for r in result['results']:
        if not r['passed']: print('FAILED:', r['id'])
    raise SystemExit(0 if result['passed']==result['total'] else 1)

if __name__ == '__main__': main()
