"""Versioned long/flat historical paper rules; no order execution or fitted edge."""
import datetime as dt
import math
import statistics
from .evidence import EvidenceError, iso

RULES = {'version':'paper-trend-activity-v1','fast_days':7,'slow_days':30,
         'max_daily_volatility':0.06,'max_activity_z':3.0,'onchain_extra_lag':1,
         'status':'Unvalidated research hypothesis; thresholds were not optimized'}

def decide(store, date, position='flat', chain='ethereum'):
    store.chain_check(chain)
    if position not in ('flat','long'): raise EvidenceError('position must be flat or long; no shorts or leverage')
    day=iso(date)
    if day.isoformat() not in store.rows: raise EvidenceError('Decision date outside dataset coverage')
    # At day t close: price information only through t-1; on-chain features at t-2.
    price_days=[day-dt.timedelta(days=i) for i in range(31,0,-1)]
    if any(d.isoformat() not in store.rows for d in price_days):
        raise EvidenceError('31 consecutive prior price observations required')
    prices=[float(store.rows[d.isoformat()][0]['eth_price_usd']) for d in price_days]
    if any(not math.isfinite(p) or p<=0 for p in prices): raise EvidenceError('Prices must be positive finite numbers')
    returns=[b/a-1 for a,b in zip(prices,prices[1:])]
    fast,slow=statistics.mean(prices[-7:]),statistics.mean(prices[-30:])
    volatility=statistics.pstdev(returns)
    activity_day=(day-dt.timedelta(days=2)).isoformat()
    activity=store.get_daily_activity(activity_day,as_of=day.isoformat())
    z={m:activity['metrics'][m]['z30'] for m in ('transaction_count','active_addresses')}
    if any(v is None for v in z.values()): raise EvidenceError('Prior activity history is insufficient for decision rules')
    checks={
        'price_above_sma30':prices[-1]>slow,
        'sma7_above_sma30':fast>slow,
        'transactions_not_below_recent_log_mean':z['transaction_count']>=0,
        'addresses_not_below_recent_log_mean':z['active_addresses']>=0,
        'volatility_within_limit':volatility<=RULES['max_daily_volatility'],
        'activity_not_extreme':max(abs(v) for v in z.values())<=RULES['max_activity_z']}
    exit_trigger=not checks['price_above_sma30'] or not checks['volatility_within_limit']
    if position=='long': action='EXIT' if exit_trigger else 'HOLD'
    else: action='BUY' if all(checks.values()) else 'WAIT'
    return {'tool':'get_trade_decision','date':day.isoformat(),'chain':chain,'position':position,
        'action':action,'execution_mode':'historical_paper_only','rulebook':dict(RULES),
        'checks':checks,'values':{'price_t_minus_1':prices[-1],'sma7':fast,'sma30':slow,
            'daily_volatility30':volatility,'activity_z30':z},
        'market_data_through':price_days[-1].isoformat(),'onchain_date':activity_day,
        'dataset_last_date':max(store.rows),'confidence':'Not calibrated; no win probability or proven forecasting advantage',
        'data_sources':store.provenance(['price','transaction_count','active_addresses']),
        'source':{'file':str(store.path),'sha256':store.digest,'activity_evidence':activity['source'],
                  'price_lines':[store.rows[d.isoformat()][1] for d in price_days]},
        'limitations':['Historical snapshot and assumed availability, not live trading advice',
            'B evaluated different regression models, not this trading rule',
            'The existing historical sample has been inspected; this is not an independent test']}

def backtest(store,start_date,end_date,fee_bp=10.0,slippage_bp=5.0):
    start,end=iso(start_date),iso(end_date)
    if not 1<=(end-start).days<=730: raise EvidenceError('Backtest must span 1 to 730 days')
    if any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=500 for v in (fee_bp,slippage_bp)):
        raise EvidenceError('Each one-way cost must be between 0 and 500 bp')
    equity=benchmark=1.0; peak=1.0; drawdown=0.0; position='flat'; rows=[]; orders=0
    for i in range((end-start).days):
        day=start+dt.timedelta(days=i); tomorrow=day+dt.timedelta(days=1)
        if day.isoformat() not in store.rows or tomorrow.isoformat() not in store.rows:
            raise EvidenceError('Missing backtest price dates')
        decision=decide(store,day.isoformat(),position)
        action=decision['action']; changed=action in ('BUY','EXIT')
        if action=='BUY': position='long'
        if action=='EXIT': position='flat'
        price=float(store.rows[day.isoformat()][0]['eth_price_usd'])
        next_price=float(store.rows[tomorrow.isoformat()][0]['eth_price_usd'])
        if any(not math.isfinite(v) or v<=0 for v in (price,next_price)):
            raise EvidenceError('Backtest reference prices must be positive and finite')
        ret=next_price/price-1
        if changed: equity*=1-(fee_bp+slippage_bp)/10000; orders+=1
        equity*=1+ret if position=='long' else 1
        benchmark*=1+ret
        peak=max(peak,equity); drawdown=min(drawdown,equity/peak-1)
        rows.append({'date':day.isoformat(),'action':action,'position':position,'equity':equity,'buy_hold_equity':benchmark})
    # Liquidate both strategies at final reference close, charging equal one-way assumptions.
    if position=='long': equity*=1-(fee_bp+slippage_bp)/10000; orders+=1
    cost=(fee_bp+slippage_bp)/10000
    benchmark*=(1-cost)**2
    peak=max(peak,equity); drawdown=min(drawdown,equity/peak-1)
    return {'tool':'backtest_trade_rules','start':start_date,'end':end_date,'rulebook':dict(RULES),
        'strategy_return_pct':100*(equity-1),'buy_hold_return_pct':100*(benchmark-1),
        'max_drawdown_pct':100*drawdown,'orders':orders,'fee_bp':fee_bp,'slippage_bp':slippage_bp,
        'observations':rows,'assumptions':'Hypothetical execution at daily reference close, not executable quotes; costs per side; cash earns zero; final liquidation included',
        'data_sources':store.provenance(['price','transaction_count','active_addresses']),
        'source':{'file':str(store.path),'sha256':store.digest},
        'status':'Exploratory same-history simulation, not verified future profitability'}
