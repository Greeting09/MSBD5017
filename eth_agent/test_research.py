import copy
import csv
import datetime as dt
import hashlib
import json
import statistics
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from .agent import ROOT, answer, validate_plan
from .evidence import EVALUATION_METRICS, EvidenceError
from .research import ResearchStore
from .evaluate import run_bank
from .validate_handoff import validate_predictions

class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.paths = (ROOT/'data/eth_daily_activity.csv', ROOT.parent/'eth_dex_baseline_four_indicators_evaluation.csv', ROOT/'data/metadata.json')
        self.store = ResearchStore(*self.paths)

    def test_question_bank(self):
        report = run_bank(self.store)
        self.assertEqual(report['passed'], report['total'], [r for r in report['results'] if not r['passed']])

    def test_snapshot_without_release_assumption(self):
        self.store.meta = {}
        r = self.store.get_daily_activity('2025-03-01')
        self.assertIsNone(r['as_of'])
        self.assertIsNone(r['available_on'])
        self.assertEqual(r['metrics']['transaction_count']['value'], 1121214)

    def test_trend_independent_window_mean(self):
        r = self.store.get_activity_trend('2026-10-01','2026-10-31','active_addresses')
        raw = [float(v[0]['active_addresses']) for d,v in self.store.rows.items() if '2026-10-01' <= d <= '2026-10-31']
        self.assertEqual(r['n'],31)
        self.assertAlmostEqual(r['mean'],statistics.mean(raw))
        self.assertEqual(r['previous_start'],'2026-08-31')
        self.assertEqual(r['previous_end'],'2026-09-30')
        self.assertTrue(all(abs(a['z30'])>=2 for a in r['anomalies']))

    def test_invalid_range(self):
        for a,b in [('2026-11-01','2026-10-01'),('2026-11-01','2026-11-20')]:
            with self.assertRaises(EvidenceError): self.store.get_activity_trend(a,b,'active_addresses')

    def test_comparison_uses_matching_samples(self):
        self.store.evaluations[1]['n'] -= 1
        with self.assertRaisesRegex(EvidenceError,'nonmatching'):
            self.store.compare_signal_evaluations(list(EVALUATION_METRICS),1,[0])

    def test_lag_groups_and_point_stability(self):
        r = self.store.compare_signal_evaluations(list(EVALUATION_METRICS),7,[0,1,2])
        self.assertEqual(len(r['groups']),3)
        self.assertEqual(next(s for s in r['stability'] if s['metric']=='ethereum_tvl_usd')['improving_point_estimates'],3)
        for g in r['groups']:
            self.assertEqual(g['rows'][0]['metric'],'ethereum_tvl_usd')

    def test_claim_mapping_and_provider_scope(self):
        r = self.store.get_signal_evaluation('active_addresses',7,1)
        self.assertIn('active_addresses',[s['source_id'] for s in r['data_sources']])
        self.assertNotIn('ethereum_tvl_usd',[s['source_id'] for s in r['data_sources']])
        self.assertEqual(r['claim_sources']['model_rmse_bp'],['project_experiment'])
        text = answer('Evaluate active addresses for 7 days lag 1',self.store)['answer']
        self.assertIn('Exploratory', text)
        self.assertNotIn('Ethereum TVL —',text)

    def test_unknown_source_rejected(self):
        with self.assertRaisesRegex(EvidenceError,'Unregistered'):
            self.store.provenance(['unknown'])

    def test_unknown_chain(self):
        with self.assertRaisesRegex(EvidenceError,'Unsupported chain'):
            self.store.get_daily_activity('2025-03-01',chain='solana')

    def test_invalid_planner_arguments(self):
        for args in ({'metric':'ethereum_tvl_usd','horizon':True,'lag':1},
                     {'metric':'ethereum_tvl_usd','horizon':7,'lag':1,'shell':'cmd'}):
            with self.assertRaises(EvidenceError):
                validate_plan({'calls':[{'tool':'get_signal_evaluation','arguments':args}]})

    def manifest(self):
        return {'experiment_id':'test-only','model_version':'v1','frozen_at':'2026-12-02T00:00:00Z',
            'training_end':'2024-12-31','validation_end':'2025-12-31',
            'activity_sha256':hashlib.sha256(self.paths[0].read_bytes()).hexdigest(),
            'evaluation_sha256':hashlib.sha256(self.paths[1].read_bytes()).hexdigest(),
            'parameters':{'test':'fixture, not actual fitted parameters'},
            'feature_definitions':{m:'fixture definition' for m in EVALUATION_METRICS},
            'baseline_definition':'fixture baseline','sample_previously_inspected':True}

    def test_manifest_binding_and_version(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            p = Path(tmp)/'manifest.json'; p.write_text(json.dumps(self.manifest()),encoding='utf-8')
            store = ResearchStore(*self.paths,manifest=p)
            r = store.get_signal_evaluation('ethereum_tvl_usd',7,1,model_version='v1')
            self.assertIn('not independently certified',r['model_status'])
            with self.assertRaisesRegex(EvidenceError,'not loaded'):
                store.get_signal_evaluation('ethereum_tvl_usd',7,1,model_version='v2')

    def test_manifest_tampering(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            m = self.manifest(); m['evaluation_sha256']='0'*64
            p = Path(tmp)/'manifest.json'; p.write_text(json.dumps(m),encoding='utf-8')
            with self.assertRaisesRegex(EvidenceError,'fingerprint mismatch'):
                ResearchStore(*self.paths,manifest=p)

    def test_codex_new_tool_dispatch_mock(self):
        plan = {'calls':[{'tool':'get_activity_trend','arguments':{'start_date':'2026-10-01','end_date':'2026-10-31','metric':'active_addresses'}}]}
        with patch('eth_agent.agent.AppServer') as mock:
            mock.return_value.__enter__.return_value.complete.return_value=json.dumps(plan)
            r = answer('Compare address activity in October',self.store,backend='codex')
        self.assertEqual(r['evidence'][0]['n'],31)

    def test_predictions_recompute_and_reject_changed_prediction(self):
        # Construct consistency fixtures, not actual fitted predictions.
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            p = Path(tmp)/'predictions.csv'
            fields = ['metric','horizon_days','extra_lag_days','origin_utc','exit_utc','actual_return','baseline_prediction','model_prediction']
            with p.open('w',newline='',encoding='utf-8') as f:
                writer = csv.DictWriter(f,fieldnames=fields); writer.writeheader()
                for r in self.store.evaluations:
                    day = dt.date.fromisoformat(r['sample_start'])
                    for i in range(r['n']):
                        origin=day+dt.timedelta(days=i); end=origin+dt.timedelta(days=r['horizon'])
                        actual=float(self.store.rows[end.isoformat()][0]['eth_price_usd'])/float(self.store.rows[origin.isoformat()][0]['eth_price_usd'])-1
                        writer.writerow(dict(zip(fields,[r['metric'],r['horizon'],r['lag'],origin.isoformat(),end.isoformat(),actual,actual+r['baseline_rmse_bp']/10000,actual+r['model_rmse_bp']/10000])))
            result=validate_predictions(self.store,p)
            self.assertEqual(result['settings_verified'],24)
            self.store.evaluations[0]['model_rmse_bp']+=1
            with self.assertRaisesRegex(EvidenceError,'RMSE recomputation mismatch'):
                validate_predictions(self.store,p)
