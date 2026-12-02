"""Recompute B's evaluation RMSE from prediction rows; no model fitting."""
import argparse
import csv
import datetime as dt
import hashlib
import math
from pathlib import Path
from .evidence import EvidenceError, iso
from .research import ResearchStore
from .agent import ROOT

def prediction_rows(path):
    """Accept either the agreed long schema or B's actual wide schema."""
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if 'pred_baseline' not in (reader.fieldnames or []):
            yield from reader
            return
        from .evidence import EVALUATION_METRICS
        for row in reader:
            day = iso(row['entry_close_date_utc'])
            if iso(row['market_feature_date_utc']) != day-dt.timedelta(days=1):
                raise EvidenceError('Wide predictions have incorrect market-feature dates')
            if iso(row['onchain_feature_date_utc']) != day-dt.timedelta(days=1+int(row['extra_lag_days'])):
                raise EvidenceError('Wide predictions have incorrect on-chain-feature dates')
            for metric in EVALUATION_METRICS:
                yield {'metric':metric, 'horizon_days':row['horizon_days'], 'extra_lag_days':row['extra_lag_days'],
                    'origin_utc':row['entry_close_date_utc'], 'exit_utc':row['exit_close_date_utc'],
                    'actual_return':row['actual_return'], 'baseline_prediction':row['pred_baseline'],
                    'model_prediction':row['pred_'+metric]}

def validate_predictions(store, path):
    grouped, labels, baselines = {}, {}, {}
    for row in prediction_rows(path):
        required = {'metric','horizon_days','extra_lag_days','origin_utc','exit_utc','actual_return','baseline_prediction','model_prediction'}
        if not required <= row.keys(): raise EvidenceError('Prediction columns missing: '+str(required-row.keys()))
        key = (row['metric'],int(row['horizon_days']),int(row['extra_lag_days']))
        day, end = iso(row['origin_utc']), iso(row['exit_utc'])
        if end-day != dt.timedelta(days=key[1]): raise EvidenceError('Prediction target dates do not match horizon')
        values = [float(row[k]) for k in ('actual_return','baseline_prediction','model_prediction')]
        if not all(math.isfinite(v) for v in values): raise EvidenceError('Non-finite prediction or label')
        actual, baseline, model = values
        if day.isoformat() in store.rows and end.isoformat() in store.rows:
            a = store.rows[day.isoformat()][0].get('eth_price_usd')
            b = store.rows[end.isoformat()][0].get('eth_price_usd')
            if a and b and not math.isclose(float(b)/float(a)-1, actual, rel_tol=0, abs_tol=1e-7):
                raise EvidenceError('Actual return does not match reference-price target')
        label_key, base_key = (day,key[1]), (day,key[1],key[2])
        if label_key in labels and not math.isclose(labels[label_key],actual,abs_tol=1e-12):
            raise EvidenceError('Actual labels differ across models')
        if base_key in baselines and not math.isclose(baselines[base_key],baseline,abs_tol=1e-12):
            raise EvidenceError('Baseline predictions differ within the same setting')
        labels[label_key],baselines[base_key] = actual,baseline
        group = grouped.setdefault(key,{})
        if day in group: raise EvidenceError('Duplicate forecast origin within model setting')
        group[day] = (end,(actual-baseline)**2,(actual-model)**2)
    expected = {(r['metric'],r['horizon'],r['lag']) for r in store.evaluations}
    if set(grouped) != expected: raise EvidenceError('Prediction settings do not match evaluation settings')
    for record in store.evaluations:
        key = (record['metric'],record['horizon'],record['lag']); group = grouped[key]
        if len(group)!=record['n'] or min(group)!=iso(record['sample_start']) or max(group)!=iso(record['sample_end']):
            raise EvidenceError('Prediction sample range/count does not match evaluation: '+str(key))
        if record.get('last_exit') and max(v[0] for v in group.values())!=iso(record['last_exit']):
            raise EvidenceError('Last outcome date does not match evaluation')
        for index, column in ((1,'baseline_rmse_bp'),(2,'model_rmse_bp')):
            rmse = math.sqrt(sum(v[index] for v in group.values())/len(group))*10000
            if not math.isclose(rmse,record[column],rel_tol=0,abs_tol=1e-6):
                raise EvidenceError('RMSE recomputation mismatch: '+str(key)+' '+column)
    for h in (1,7):
        for lag in (0,1,2):
            sets = [set(v) for k,v in grouped.items() if k[1:]==(h,lag)]
            if sets and any(v != sets[0] for v in sets[1:]): raise EvidenceError('Scoring dates differ across indicators')
    if store.manifest and store.manifest.get('predictions_sha256'):
        if hashlib.sha256(Path(path).read_bytes()).hexdigest()!=store.manifest['predictions_sha256']:
            raise EvidenceError('Prediction fingerprint does not match manifest')
    return {'settings_verified':len(grouped),'rows_verified':sum(len(v) for v in grouped.values()),
            'scope':'RMSE/sample consistency only; does not certify training leakage, bootstrap intervals or freeze timing'}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--predictions',required=True); parser.add_argument('--manifest')
    parser.add_argument('--bundle', help='Native B reproduction directory, alternatively to --manifest')
    parser.add_argument('--activity',default=str(ROOT/'data/eth_daily_activity.csv'))
    parser.add_argument('--evaluations')
    args=parser.parse_args()
    try:
        evaluations = args.evaluations or str(Path(args.bundle)/'outputs/eth_dex_baseline_four_indicators_evaluation.csv' if args.bundle else ROOT.parent/'eth_dex_baseline_four_indicators_evaluation.csv')
        store=ResearchStore(args.activity,evaluations,ROOT/'data/metadata.json',manifest=args.manifest,bundle=args.bundle)
        print(validate_predictions(store,args.predictions))
    except (EvidenceError, ValueError, OSError) as e:
        parser.exit(1,'Validation failed: '+str(e)+'\n')

if __name__=='__main__': main()
