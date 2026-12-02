import copy
import unittest
from unittest.mock import patch
from .agent import ROOT,answer,validate_plan
from .research import ResearchStore
from .decision import decide,backtest
from .evidence import EvidenceError

class PaperDecisionTests(unittest.TestCase):
    def setUp(self):
        self.store=ResearchStore(ROOT.parent/'eth_daily_activity_ab.csv',ROOT.parent/'eth_dex_baseline_four_indicators_evaluation.csv',ROOT/'data/metadata.json')

    def test_actual_wait_and_exit(self):
        self.assertEqual(decide(self.store,'2026-11-13','flat')['action'],'WAIT')
        self.assertEqual(decide(self.store,'2026-11-13','long')['action'],'EXIT')

    def test_position_required_and_no_live(self):
        for q in ('Paper decision today position=flat','Paper decision on 2026-11-13'):
            r=answer(q,self.store)
            self.assertFalse(r['plan']['calls'])

    def test_no_current_or_future_data_in_decision(self):
        before=decide(self.store,'2026-10-01','flat')
        for key,(row,line) in self.store.rows.items():
            if key>='2026-10-01':
                row['eth_price_usd']='1'; row['active_addresses']='1'; row['transaction_count']='1'
        after=decide(self.store,'2026-10-01','flat')
        self.assertEqual(before['values'],after['values'])
        self.assertEqual(before['checks'],after['checks'])
        self.assertEqual(before['action'],after['action'])

    def test_all_conditions_buy_and_hold(self):
        import datetime as dt
        day=dt.date(2026,10,1)
        for i in range(31):
            key=(day-dt.timedelta(days=31-i)).isoformat()
            self.store.rows[key][0]['eth_price_usd']=str(100+i)
        activity={'metrics':{'transaction_count':{'z30':1.0},'active_addresses':{'z30':1.0}},'source':{}}
        with patch.object(self.store,'get_daily_activity',return_value=activity):
            self.assertEqual(decide(self.store,day.isoformat(),'flat')['action'],'BUY')
            self.assertEqual(decide(self.store,day.isoformat(),'long')['action'],'HOLD')
            activity['metrics']['active_addresses']['z30']=4
            self.assertEqual(decide(self.store,day.isoformat(),'flat')['action'],'WAIT')

    def test_invalid_inputs(self):
        for date,position in [('2026-11-14','flat'),('2022-01-01','flat'),('2026-11-13','short')]:
            with self.assertRaises(EvidenceError): decide(self.store,date,position)
        with self.assertRaises(EvidenceError):backtest(self.store,'2026-02-01','2026-01-01')
        with self.assertRaises(EvidenceError):backtest(self.store,'2026-01-01','2026-02-01',fee_bp=-1)

    def test_buy_hold_math_and_costs(self):
        def always_long(store,date,position): return {'action':'BUY' if position=='flat' else 'HOLD'}
        with patch('eth_agent.decision.decide',side_effect=always_long):
            result=backtest(self.store,'2026-01-01','2026-02-01')
            self.assertAlmostEqual(result['strategy_return_pct'],result['buy_hold_return_pct'])
            self.assertEqual(result['orders'],2)
            higher=backtest(self.store,'2026-01-01','2026-02-01',fee_bp=50)
            self.assertLess(higher['strategy_return_pct'],result['strategy_return_pct'])

    def test_agent_routes_paper_request(self):
        r=answer('Paper decision on 2026-11-13 position=long',self.store)
        self.assertEqual(r['plan']['calls'][0]['tool'],'get_decision_report')
        self.assertIn('EXIT',r['answer'])
        self.assertNotRegex(r['answer'],r'[\u4e00-\u9fff]')

    def test_agent_backtest(self):
        r=answer('Backtest rules from 2026-01-01 to 2026-02-01 fee 20 bp slippage 5 bp',self.store)
        self.assertEqual(r['evidence'][0]['fee_bp'],20)
        self.assertIn('Hypothetical',r['answer'])
