"""Research tools, provenance registry and experiment-version validation."""
import datetime as dt
import hashlib
import math
import statistics
from pathlib import Path
from .evidence import EvidenceStore, EvidenceError, EVALUATION_METRICS, METRICS, iso, load_json

REGISTRY = {
 'price': {'provider': 'Coin Metrics Community', 'field': 'PriceUSD', 'url': 'https://docs.coinmetrics.io/network-data/network-data-overview/market/price'},
 'transaction_count': {'provider': 'Coin Metrics Community', 'field': 'TxCnt', 'url': 'https://docs.coinmetrics.io/network-data/network-data-overview/transactions/transactions'},
 'active_addresses': {'provider': 'Coin Metrics Community', 'field': 'AdrActCnt', 'url': 'https://docs.coinmetrics.io/network-data/network-data-overview/addresses/active-addresses'},
 'ethereum_tvl_usd': {'provider': 'DefiLlama', 'field': 'Ethereum TVL', 'url': 'https://api.llama.fi/v2/historicalChainTvl/Ethereum'},
 'ethereum_dex_volume_usd': {'provider': 'DefiLlama', 'field': 'Ethereum daily spot DEX volume', 'url': 'https://api.llama.fi/overview/dexs/Ethereum'},
}

class ResearchStore(EvidenceStore):
    def get_decision_report(self,date,position,metric='ethereum_tvl_usd',horizon=7,lag=1,chain='ethereum'):
        """Compose independent paper rules and retrospective research evidence."""
        decision=self.get_trade_decision(date,position,chain)
        try:
            evaluation=self.get_signal_evaluation(metric,horizon,lag,chain)
        except EvidenceError as error:
            evaluation={'error':str(error),'metric':metric,'horizon':horizon,'lag':lag}
        return {'tool':'get_decision_report','decision':decision,'evaluation':evaluation,
            'action':decision['action'],
            'evaluation_settings':{'metric':metric,'horizon':horizon,'lag':lag},
            'evidence_role':'Retrospective full-sample research context only; not an input to the rule action',
            'action_depends_on_evaluation':False,
            'report_status':'Experimental historical paper decision, not a validated trading advantage'}

    def get_trade_decision(self,date,position='flat',chain='ethereum'):
        from .decision import decide
        return decide(self,date,position,chain)

    def backtest_trade_rules(self,start_date,end_date,fee_bp=10.0,slippage_bp=5.0):
        from .decision import backtest
        return backtest(self,start_date,end_date,fee_bp,slippage_bp)

    def __init__(self, *args, manifest=None, bundle=None, **kwargs):
        super().__init__(*args, **kwargs)
        if manifest and bundle:
            raise EvidenceError('Use either the native B bundle or a generic manifest, not both')
        self.manifest = load_json(manifest) if manifest else None
        self.bundle = None
        if self.manifest:
            required = {'experiment_id', 'model_version', 'frozen_at', 'training_end', 'validation_end', 'evaluation_sha256', 'activity_sha256', 'parameters', 'feature_definitions', 'baseline_definition', 'sample_previously_inspected'}
            if not required <= self.manifest.keys():
                raise EvidenceError('Experiment manifest missing required fields: ' + str(required-self.manifest.keys()))
            for path, key in ((self.path, 'activity_sha256'), (self.eval_path, 'evaluation_sha256')):
                if path is None or hashlib.sha256(path.read_bytes()).hexdigest() != self.manifest[key]:
                    raise EvidenceError('Manifest/data fingerprint mismatch: ' + key)
            if iso(self.manifest['training_end']) > iso(self.manifest['validation_end']):
                raise EvidenceError('Training end must not follow validation end')
            frozen = dt.datetime.fromisoformat(self.manifest['frozen_at'].replace('Z', '+00:00'))
            if frozen.tzinfo is None:
                raise EvidenceError('Freeze timestamp must include a timezone')
            if type(self.manifest['sample_previously_inspected']) is not bool:
                raise EvidenceError('sample_previously_inspected must be boolean')
            if not isinstance(self.manifest['parameters'], dict) or not self.manifest['parameters']:
                raise EvidenceError('Per-model parameters must be supplied')
            if not isinstance(self.manifest['feature_definitions'], dict) or not set(EVALUATION_METRICS) <= self.manifest['feature_definitions'].keys():
                raise EvidenceError('Feature definitions must cover every evaluation metric')
            if any(not self.manifest[k] for k in ('experiment_id', 'model_version', 'baseline_definition')):
                raise EvidenceError('Experiment identifiers and baseline definition must not be empty')
        if bundle:
            from .bundle import BBundle
            self.bundle = BBundle(bundle,self)

    def chain_check(self, chain):
        if chain != 'ethereum':
            raise EvidenceError('Unsupported chain. Only Ethereum has integrated data and evaluations.')

    def provenance(self, fields):
        result = []
        for field in dict.fromkeys(fields):
            if field not in REGISTRY:
                raise EvidenceError('Unregistered source field: ' + field)
            result.append({'source_id': field, **REGISTRY[field]})
        return result

    def get_daily_activity(self, date, as_of=None, chain='ethereum'):
        self.chain_check(chain)
        r = super().get_daily_activity(iso(date).isoformat(), as_of)
        r['chain'] = chain
        r['data_sources'] = self.provenance(['price', *METRICS])
        r['claim_sources'] = {'price_usd': ['price'], 'return_1d_pct': ['price'],
                             **{m: [m] for m in METRICS}}
        return r

    def get_signal_evaluation(self, metric, horizon, lag, chain='ethereum', model_version=None):
        self.chain_check(chain)
        version = self.bundle.version if self.bundle else self.manifest['model_version'] if self.manifest else 'legacy-unversioned'
        if model_version is not None and model_version != version:
            raise EvidenceError('Requested model version is not loaded')
        r = super().get_signal_evaluation(metric, horizon, lag)
        added = 'ethereum_tvl_usd' if metric == 'ethereum_tvl_log_change_1d_z30' else metric
        r['data_sources'] = self.provenance(['price', 'ethereum_dex_volume_usd', added])
        r.update(chain=chain, model_version=version,
            experiment_id=self.manifest['experiment_id'] if self.manifest else 'legacy-eth-dex',
            model_status='Manifest matched; freeze declared by researcher, not independently certified' if self.manifest else 'Exploratory: freeze manifest not supplied',
            evidence_id=f'{version}:{metric}:h{horizon}:lag{lag}',
            relative_rmse_change_pct=100*(r['model_rmse_bp']/r['baseline_rmse_bp']-1) if r['baseline_rmse_bp'] else None)
        r['claim_sources'] = {'baseline_rmse_bp': ['project_experiment'], 'model_rmse_bp': ['project_experiment'],
                             'delta_ci95_bp': ['project_experiment'], 'added_feature': [added]}
        r['sample_previously_inspected'] = self.manifest['sample_previously_inspected'] if self.manifest else True
        r['provenance_status'] = 'Local source-to-field mapping; provider URLs not live-verified'
        if self.manifest:
            r['feature_definition'] = self.manifest['feature_definitions'].get(metric, 'Not supplied')
            r['baseline_definition'] = self.manifest['baseline_definition']
        if self.bundle:
            r.update(self.bundle.evidence(metric,horizon,lag))
            design = self.bundle.manifest['design']
            r['feature_definition'] = design['tvl_change_z30'] if metric == 'ethereum_tvl_log_change_1d_z30' else design['z30']
            r['baseline_definition'] = ' + '.join(design['baseline_features'])
        return r

    def get_activity_trend(self, start_date, end_date, metric, chain='ethereum'):
        self.chain_check(chain)
        if metric not in (*METRICS, 'ethereum_tvl_usd'):
            raise EvidenceError('Unsupported activity metric')
        start, end = iso(start_date), iso(end_date)
        count = (end-start).days+1
        if not 1 <= count <= 366:
            raise EvidenceError('Choose a date range of 1 to 366 days')
        days = [start+dt.timedelta(days=i) for i in range(count)]
        def values(days):
            if any(d.isoformat() not in self.rows for d in days):
                raise EvidenceError('Requested or comparison range is outside continuous dataset coverage')
            vs = [float(self.rows[d.isoformat()][0][metric]) for d in days]
            if any(not math.isfinite(v) or v <= 0 for v in vs):
                raise EvidenceError('Trend requires positive finite observations')
            return vs
        current = values(days)
        previous_days = [start-dt.timedelta(days=count)+dt.timedelta(days=i) for i in range(count)]
        previous = None
        try: previous = values(previous_days)
        except EvidenceError: pass
        anomalies = []
        scored = 0
        for day, value in zip(days, current):
            history_days = [day-dt.timedelta(days=i) for i in range(30, 0, -1)]
            try: logs = [math.log(v) for v in values(history_days)]
            except EvidenceError: continue
            sd = statistics.pstdev(logs)
            if not sd: continue
            scored += 1
            z = (math.log(value)-statistics.mean(logs))/sd
            if abs(z) >= 2: anomalies.append({'date': day.isoformat(), 'z30': z, 'value': value})
        mean = statistics.mean(current)
        return {'tool': 'get_activity_trend', 'chain': chain, 'metric': metric,
            'unit': 'USD' if metric == 'ethereum_tvl_usd' else 'USD/day' if metric.endswith('usd') else 'count/day',
            'start': start_date, 'end': end_date, 'n': count, 'mean': mean,
            'previous_start': previous_days[0].isoformat(), 'previous_end': previous_days[-1].isoformat(),
            'previous_mean': statistics.mean(previous) if previous else None,
            'change_pct': 100*(mean/statistics.mean(previous)-1) if previous else None,
            'anomalies': anomalies, 'scored_days': scored, 'threshold': 2,
            'data_sources': self.provenance([metric]),
            'source': {'file': str(self.path), 'sha256': self.digest,
                       'lines': [self.rows[d.isoformat()][1] for d in days],
                       'history_dependency_start': (start-dt.timedelta(days=max(30, count))).isoformat()},
            'mode': self.meta.get('mode', 'snapshot')}

    def compare_signal_evaluations(self, metrics, horizon, lags, chain='ethereum', model_version=None):
        if not metrics or len(metrics) != len(set(metrics)) or not set(metrics) <= set(EVALUATION_METRICS):
            raise EvidenceError('Choose unique supported added metrics')
        if not lags or len(lags) != len(set(lags)):
            raise EvidenceError('Choose unique lag settings')
        rows = [self.get_signal_evaluation(m, horizon, lag, chain, model_version) for lag in lags for m in metrics]
        groups = []
        for lag in lags:
            group = [r for r in rows if r['lag'] == lag]
            if len({(r['sample_start'], r['sample_end'], r['n'], r['baseline_rmse_bp']) for r in group}) != 1:
                raise EvidenceError('Cannot rank nonmatching samples or baselines')
            groups.append({'lag': lag, 'rows': sorted(group, key=lambda r: r['model_rmse_bp'])})
        return {'tool': 'compare_signal_evaluations', 'groups': groups,
                'stability': [{'metric': m, 'improving_point_estimates': sum(r['delta_rmse_bp'] > 0 for r in rows if r['metric']==m), 'settings': len(lags)} for m in metrics]}
