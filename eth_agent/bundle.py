"""Read B's delivered schema without executing any supplied research scripts."""
import csv
import hashlib
import math
from pathlib import Path
from .evidence import EvidenceError, iso, load_json

EVALUATION = 'outputs/eth_dex_baseline_four_indicators_evaluation.csv'
INPUT = 'outputs/eth_daily_features.csv'
PREDICTIONS = 'work/dex_baseline_four_indicators/eth_signal_oos_predictions.csv'
PARAMETERS = 'work/dex_baseline_four_indicators/frozen_models.json'

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

class BBundle:
    def __init__(self, root, store):
        self.root = Path(root).resolve()
        self.manifest = load_json(self.root/'experiment_manifest.json')
        self.manifest_hash = digest(self.root/'experiment_manifest.json')
        self.version = 'b-reproduction-'+self.manifest_hash[:12]
        required = {'research_status','reproduction_date_local','timezone','artifacts','design','uncertainty','experiments','code_version'}
        if not required <= self.manifest.keys(): raise EvidenceError('B manifest missing required sections')
        iso(self.manifest['reproduction_date_local'])
        self.verified = {}
        for name, spec in self.manifest['artifacts'].items():
            path = self.root/name
            if not path.resolve().is_relative_to(self.root): raise EvidenceError('B artifact path escapes bundle')
            if digest(path) != spec['sha256'] or path.stat().st_size != spec['bytes']:
                raise EvidenceError('B artifact hash/size mismatch: '+name)
            self.verified[name] = spec['sha256']
        for required_file in (EVALUATION, INPUT, PREDICTIONS, PARAMETERS):
            if required_file not in self.verified: raise EvidenceError('Required B artifact not bound by manifest: '+required_file)
        for name, checksum in self.manifest['code_version']['files'].items():
            if self.verified.get(name) != checksum: raise EvidenceError('B code version mismatch: '+name)
        if digest(store.eval_path) != self.verified[EVALUATION]:
            raise EvidenceError('Loaded evaluation file does not match B bundle; use its outputs evaluation CSV')
        input_rows = {}
        with (self.root/INPUT).open(encoding='utf-8-sig',newline='') as f:
            for row in csv.DictReader(f):
                key = iso(row['date']).isoformat()
                if key in input_rows: raise EvidenceError('Duplicate date in B input')
                input_rows[key] = row
        if input_rows.keys() != store.rows.keys(): raise EvidenceError('A/B dataset dates differ')
        rounding = {}
        for day, row in input_rows.items():
            for field, value in row.items():
                if field == 'date': continue
                # A's exported handoff has rounded decimals. Compare values, not byte hashes.
                difference = abs(float(value)-float(store.rows[day][0][field]))
                rounding[field] = max(rounding.get(field,0),difference)
                # A's spreadsheet export rounds tiny returns in scientific notation.
                tolerance = 5e-8 if field == 'eth_return_1d' else 1e-8
                if not math.isclose(float(value),float(store.rows[day][0][field]),rel_tol=1e-8,abs_tol=tolerance):
                    raise EvidenceError('A/B input values differ: '+day+' '+field)
        params = load_json(self.root/PARAMETERS)
        if params['source_sha256'] != self.verified[INPUT]: raise EvidenceError('Model parameter source hash mismatch')
        self.experiments = {}
        for index, experiment in enumerate(self.manifest['experiments']):
            result = experiment['result']
            key = (result['model'],int(result['horizon_days']),int(result['extra_lag_days']))
            if key in self.experiments: raise EvidenceError('Duplicate B experiment')
            matching = [r for r in store.evaluations if (r['metric'],r['horizon'],r['lag']) == key]
            if len(matching) != 1: raise EvidenceError('B experiment does not match evaluation')
            record = matching[0]
            if experiment['evaluation_csv_line'] != record['csv_line']:
                raise EvidenceError('B evaluation row pointer mismatch')
            expected_id = f'{key[0]}-h{key[1]}-lag{key[2]}'
            if experiment['experiment_id'] != expected_id: raise EvidenceError('B experiment identifier mismatch')
            if experiment['prediction_filter'] != {'horizon_days':key[1],'extra_lag_days':key[2]}:
                raise EvidenceError('B prediction filter mismatch')
            if experiment['prediction_columns'] != {'actual':'actual_return','baseline':'pred_baseline','extension':'pred_'+key[0]}:
                raise EvidenceError('B prediction-column mapping mismatch')
            with (self.root/EVALUATION).open(encoding='utf-8-sig',newline='') as f:
                raw = list(csv.DictReader(f))[record['csv_line']-2]
            for field,value in result.items():
                if field not in raw or str(value) != raw[field]:
                    raise EvidenceError('B manifest result disagrees with CSV: '+field)
            for role, model in experiment['models'].items():
                pointer = model['json_pointer']
                if not pointer.startswith('/models/'): raise EvidenceError('Invalid B model pointer')
                saved = params['models'][int(pointer.split('/')[-1])]
                if saved != model['parameters']: raise EvidenceError('B parameter pointer disagrees with saved model')
                if (saved['horizon_days'],saved['extra_lag_days'],saved['model']) != (key[1],key[2],'baseline' if role=='baseline' else key[0]):
                    raise EvidenceError('B parameter settings mismatch')
                columns = saved['columns']
                if any(len(saved[k])!=len(columns) for k in ('center','scale','coefficients')):
                    raise EvidenceError('Model parameter dimensions differ')
                if any(not math.isfinite(v) for k in ('center','scale','coefficients') for v in saved[k]) or any(v<=0 for v in saved['scale']):
                    raise EvidenceError('Non-finite coefficients or invalid scaling')
            self.experiments[key] = {'index':index, **experiment}
        if set(self.experiments) != {(r['metric'],r['horizon'],r['lag']) for r in store.evaluations}:
            raise EvidenceError('B manifest must cover all evaluation settings')
        from .validate_handoff import validate_predictions
        self.rmse_checks = validate_predictions(store,self.root/PREDICTIONS)
        with (self.root/PREDICTIONS).open(encoding='utf-8-sig',newline='') as f:
            wide_rows = sum(1 for row in csv.DictReader(f))
        with (self.root/'reference/evaluation.csv').open(encoding='utf-8-sig',newline='') as f:
            old = list(csv.DictReader(f))
        with (self.root/EVALUATION).open(encoding='utf-8-sig',newline='') as f:
            new = list(csv.DictReader(f))
        if len(old)!=len(new): raise EvidenceError('B reference/reproduction evaluation counts differ')
        maximum = 0.0
        for a,b in zip(old,new):
            for field,value in a.items():
                if field not in b: raise EvidenceError('B reference/reproduction fields differ')
                try: difference=abs(float(value)-float(b[field]))
                except ValueError:
                    if value!=b[field]: raise EvidenceError('B reference/reproduction settings differ')
                    continue
                maximum=max(maximum,difference)
                if difference>1e-8: raise EvidenceError('B reproduction differs materially from original evaluation')
        self.report = {'model_version':self.version,'manifest_sha256':self.manifest_hash,
            'artifacts_verified':len(self.verified),'experiments_verified':len(self.experiments),
            'wide_prediction_rows':wide_rows, 'rmse_values_verified':2*len(self.experiments),
            'reference_evaluation_max_absolute_numeric_difference':maximum,
            'daily_prediction_checks':self.rmse_checks, 'a_b_input_rows_matched':len(input_rows),
            'a_b_max_absolute_differences':rounding,
            'a_b_numeric_tolerance':'rel=1e-8; abs=5e-8 for decimal returns, abs=1e-8 otherwise (A export rounding)',
            'scope':'Artifact/parameter pointer/input/forecast-date and RMSE checks; no model retraining or bootstrap rerun',
            'research_status':self.manifest['research_status'],
            'reproduction_date':self.manifest['reproduction_date_local'],
            'reproduction_timezone':self.manifest['timezone'],
            'date_basis':'Reproduction date recorded in B delivery; not a pre-evaluation freeze timestamp',
            'original_freeze_record':self.manifest.get('original_freeze_record')}

    def evidence(self, metric, horizon, lag):
        experiment = self.experiments[(metric,horizon,lag)]
        return {'experiment_id':experiment['experiment_id'], 'model_version':self.version,
            'model_status':'Exploratory historical evaluation; artifacts and prediction RMSE verified',
            'reproduction_date':self.manifest['reproduction_date_local'],
            'reproduction_timezone':self.manifest['timezone'],
            'evidence_id':self.version+':'+experiment['experiment_id'], 'sample_previously_inspected':True,
            'bundle_verification':self.report,
            'experiment_source':{'file':str(self.root/'experiment_manifest.json'),'json_pointer':f"/experiments/{experiment['index']}",'sha256':self.manifest_hash},
            'prediction_source':{'file':str(self.root/PREDICTIONS),'filter':experiment['prediction_filter'],
                'columns':experiment['prediction_columns'],'sha256':self.verified[PREDICTIONS]},
            'parameter_sources':{'file':str(self.root/PARAMETERS),'sha256':self.verified[PARAMETERS],
                'models':experiment['models']}, 'uncertainty_method':self.manifest['uncertainty'],
            'original_freeze_record':self.manifest.get('original_freeze_record')}
