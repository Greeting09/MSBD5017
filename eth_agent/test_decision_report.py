import copy
import unittest
from unittest.mock import patch
from .agent import ROOT,answer,validate_plan
from .research import ResearchStore
from .evidence import EvidenceError

class DecisionReportTests(unittest.TestCase):
    def setUp(self):
        self.store=ResearchStore(ROOT.parent/'eth_daily_activity_ab.csv',ROOT.parent/'eth_dex_baseline_four_indicators_evaluation.csv',ROOT/'data/metadata.json')

    def test_default_sections_and_values(self):
        r=answer('Paper decision on 2026-11-13 position=flat',self.store)
        e=r['evidence'][0]
        self.assertEqual(e['action'],'WAIT')
        self.assertEqual(e['evaluation_settings'],{'metric':'ethereum_tvl_usd','horizon':7,'lag':1})
        self.assertFalse(e['action_depends_on_evaluation'])
        for s in ('Decision Rationale','Finding','Baseline comparison','Uncertainty','Research implication','Sources',
                  '836.800','833.960','-2.840','-9.173','+3.289','manually specified'):
            self.assertIn(s,r['answer'])
        self.assertNotRegex(r['answer'],r'[\u4e00-\u9fff]')

    def test_context_does_not_change_action(self):
        negative=self.store.get_decision_report('2026-11-13','flat',metric='active_addresses')
        positive=self.store.get_decision_report('2026-11-13','flat',metric='ethereum_tvl_usd')
        self.assertEqual(negative['decision'],positive['decision'])
        e=copy.deepcopy(positive['evaluation']); e['delta_rmse_bp']=999; e['delta_ci95_bp']=[1,1000]
        with patch.object(self.store,'get_signal_evaluation',return_value=e):
            changed=self.store.get_decision_report('2026-11-13','flat')
        self.assertEqual(changed['decision'],positive['decision'])

    def test_missing_evidence_still_shows_independent_action(self):
        with patch.object(self.store,'get_signal_evaluation',side_effect=EvidenceError('Missing evidence')):
            r=answer('Paper decision on 2026-11-13 position=long',self.store)
        self.assertEqual(r['evidence'][0]['action'],'EXIT')
        self.assertIn('evaluation evidence unavailable',r['answer'])
        self.assertIn('independent paper action is unchanged',r['answer'])

    def test_explicit_context_settings(self):
        r=answer('Paper decision on 2026-11-13 position=flat with active addresses for 1 day lag 2',self.store)
        self.assertEqual(r['evidence'][0]['evaluation_settings'],{'metric':'active_addresses','horizon':1,'lag':2})

    def test_rules_only_and_unsupported_horizon(self):
        r=answer('Paper decision on 2026-11-13 position=flat rules only',self.store)
        self.assertEqual(r['evidence'][0]['tool'],'get_trade_decision')
        invalid=answer('Paper decision on 2026-11-13 position=flat for 30 days',self.store)
        self.assertFalse(invalid['plan']['calls'])

    def test_retrospective_context_not_historical_knowledge(self):
        r=answer('Paper decision on 2025-03-01 position=flat',self.store)
        self.assertIn('not historical trading knowledge',r['answer'])
        self.assertEqual(r['evidence'][0]['decision']['market_data_through'],'2025-02-28')

    def test_codex_combined_tool_contract(self):
        plan={'calls':[{'tool':'get_decision_report','arguments':{'date':'2026-11-13','position':'flat'}}]}
        validate_plan(plan)
        import json
        with patch('eth_agent.agent.AppServer') as mock:
            mock.return_value.__enter__.return_value.complete.return_value=json.dumps(plan)
            r=answer('Show a paper decision with quantitative evidence',self.store,backend='codex')
        self.assertIn('Quantitative Evidence',r['answer'])
