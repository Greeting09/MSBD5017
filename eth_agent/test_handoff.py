import unittest
from .agent import ROOT, answer
from .evidence import EvidenceStore

class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.store = EvidenceStore(ROOT/'data/eth_daily_activity.csv', ROOT.parent/'eth_dex_baseline_four_indicators_evaluation.csv', ROOT/'data/metadata.json')

    def test_activity(self):
        self.assertEqual(len(self.store.rows), 1778)
        r = answer('Activity on 2025-03-01 as_of 2025-03-03', self.store)
        e = r['evidence'][0]
        self.assertEqual(e['metrics']['transaction_count']['value'], 1121214)
        self.assertAlmostEqual(e['dex_vs_previous30_pct'], -43.5998, places=2)
        self.assertIn('-0.94%', r['answer'])
        self.assertIn('Coin Metrics Community', r['answer'])
        self.assertIn('DefiLlama', r['answer'])
        self.assertNotIn('SHA256', r['answer'])
        self.assertIn('sha256', e['source'])

    def test_partial_history(self):
        r = answer('Activity 2022-01-01 as_of 2022-01-03', self.store)
        self.assertIn('Insufficient', r['answer'])
        self.assertIn('1,180,989', r['answer'])

    def test_all_evaluations(self):
        self.assertEqual(len(self.store.evaluations), 24)
        for h in (1, 7):
            for lag in (0, 1, 2):
                r = answer(f'Evaluate all four for {h} days extra lag {lag}', self.store)
                self.assertEqual(len(r['evidence']), 4)
                self.assertNotRegex(r['answer'], r'[\u4e00-\u9fff]')
                self.assertFalse(any('error' in e for e in r['evidence']))

    def test_date_errors(self):
        for q in ('Activity 2026-11-14 as_of 2026-11-17', 'Activity 2025-03-01 as_of 2025-03-02'):
            r = answer(q, self.store)
            self.assertIn('error', r['evidence'][0])
            self.assertNotRegex(r['answer'], r'[\u4e00-\u9fff]')
