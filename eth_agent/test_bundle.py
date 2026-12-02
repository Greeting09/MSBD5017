import copy
import unittest
from unittest.mock import patch
from .agent import ROOT, answer
from .bundle import BBundle, EVALUATION, PREDICTIONS, digest
from .evidence import EvidenceError, load_json
from .research import ResearchStore
from .evaluate import run_bank
from .validate_handoff import prediction_rows

class BIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=ROOT/'b_reproduction'
        cls.args=(ROOT/'data/eth_daily_activity.csv',cls.root/EVALUATION,ROOT/'data/metadata.json')
        cls.store=ResearchStore(*cls.args,bundle=cls.root)

    def test_all_artifacts_and_scores(self):
        r=self.store.bundle.report
        self.assertEqual(r['experiments_verified'],24)
        self.assertEqual(r['daily_prediction_checks']['settings_verified'],24)
        self.assertEqual(r['daily_prediction_checks']['rows_verified'],7512)
        self.assertEqual(r['a_b_input_rows_matched'],1778)
        self.assertEqual(r['original_freeze_record']['status'],'not_obtained')
        self.assertIsNone(r['original_freeze_record']['timestamp'])

    def test_b_reference_answer(self):
        r=self.store.get_signal_evaluation('ethereum_tvl_usd',7,2)
        self.assertEqual(r['experiment_id'],'ethereum_tvl_usd-h7-lag2')
        self.assertAlmostEqual(-r['delta_rmse_bp'],-2.885086,places=5)
        self.assertAlmostEqual(r['model_rmse_bp'],833.780910,places=5)
        self.assertEqual(r['prediction_source']['columns']['extension'],'pred_ethereum_tvl_usd')
        self.assertEqual(r['experiment_source']['json_pointer'],'/experiments/22')
        self.assertIn('Exploratory historical evaluation',r['model_status'])
        self.assertEqual(r['reproduction_date'],'2026-12-02')
        self.assertEqual(r['parameter_sources']['models']['extension']['parameters']['model'],'ethereum_tvl_usd')

    def test_full_question_bank_with_b(self):
        r=run_bank(self.store)
        self.assertEqual(r['passed'],r['total'])

    def test_b_english_answer_and_sources(self):
        r=answer('Evaluate active addresses for 7 days lag 1',self.store)
        self.assertIn('active_addresses-h7-lag1',r['answer'])
        self.assertIn('48 RMSE',r['answer'])
        self.assertIn('Exploratory',r['answer'])
        self.assertIn('Reproduced on: 2026-12-02 (Asia/Shanghai',r['answer'])
        self.assertNotIn('freeze time not established',r['answer'])
        self.assertNotIn('freeze record is unavailable',r['answer'])
        self.assertNotRegex(r['answer'],r'[\u4e00-\u9fff]')

    def test_unknown_model_version(self):
        with self.assertRaisesRegex(EvidenceError,'not loaded'):
            self.store.get_signal_evaluation('ethereum_tvl_usd',7,1,model_version='other')

    def test_modified_hash_rejected(self):
        real=digest
        with patch('eth_agent.bundle.digest',side_effect=lambda p:'0'*64 if str(p).endswith('eth_daily_features.csv') else real(p)):
            with self.assertRaisesRegex(EvidenceError,'hash/size mismatch'):
                ResearchStore(*self.args,bundle=self.root)

    def test_modified_parameter_binding_rejected(self):
        real=load_json
        def modified(p):
            obj=real(p)
            if str(p).endswith('experiment_manifest.json'):
                obj=copy.deepcopy(obj)
                obj['experiments'][0]['models']['extension']['parameters']['intercept']+=1
            return obj
        with patch('eth_agent.bundle.load_json',side_effect=modified):
            with self.assertRaisesRegex(EvidenceError,'parameter pointer'):
                ResearchStore(*self.args,bundle=self.root)

    def test_wide_adapter_does_not_add_joint_model(self):
        rows=list(prediction_rows(self.root/PREDICTIONS))
        self.assertEqual(len(rows),7512)
        self.assertFalse(any(r['metric']=='joint_all_four' for r in rows))
