"""Simulated timing-defense evaluation against a frozen and an adaptive attacker.

Run a configured comparison (validation is the default development split)::

    python -m peekaboo.defense_evaluation --config configs/defense-validation.toml --run-name NAME

Regenerate tables and SVG plots from saved outputs without any training::

    python -m peekaboo.defense_evaluation --summarize reports/partner-defense/NAME

Every number produced here is a trace-level SIMULATION. Timestamp edits cannot
establish real page-load slowdown or retransmission overhead.
"""
import argparse
import csv
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
import json
import math
from pathlib import Path
import platform
import re
import subprocess
import sys
import tomllib
import traceback

import numpy as np

from .defense import COST_KEYS, STRATEGIES
from .experiment import forest, load_dataset, metrics, schema_names
from .features import VERSION, feature_vector, file_hash, load_trace, write_json

SIMULATION_LABEL = 'SIMULATION: trace timestamp edits only; not a measured live-network result.'
SPLIT_LABELS = {
    'validation': 'validation (development; used for design decisions)',
    'test': 'historical test (already inspected; reproduction only, not a final evaluation)',
}
RUN_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]*')
TOP_KEYS = {'input', 'evaluation', 'strategies'}
INPUT_KEYS = {'root', 'model', 'reference_results'}
EVALUATION_KEYS = {'splits', 'allow_historical_test', 'output_root'}
COST_AGGREGATION = ('For each split, every per-visit cost (mean/p95/max packet delay, finish '
                    'extension, byte overhead) is averaged over that split\'s visits; '
                    '"visit_p95_mean_packet_delay_ms" is the 95th percentile across visits '
                    'of each visit\'s mean packet delay. Seed aggregates then average settings.')
VISIT_FIELDS = ['setting_id', 'strategy', 'bound_ms', 'seed', 'visit_id', 'split', 'actual',
                'undefended_prediction', 'fixed_prediction', 'adaptive_prediction',
                'packets', 'bytes', *COST_KEYS]
SUMMARY_FIELDS = ['setting_id', 'strategy', 'bound_ms', 'seed', 'split', 'attacker', 'samples',
                  'accuracy', 'macro_f1', 'accuracy_change_pp', 'macro_f1_change',
                  *COST_KEYS, 'visit_p95_mean_packet_delay_ms']
SITE_FIELDS = ['setting_id', 'strategy', 'bound_ms', 'seed', 'split', 'attacker', 'site',
               'precision', 'recall', 'f1', 'support', 'recall_change_pp']
AGGREGATE_FIELDS = ['strategy', 'bound_ms', 'split', 'attacker', 'seeds', 'accuracy_mean',
                    'accuracy_seed_sd', 'accuracy_min', 'accuracy_max', 'accuracy_change_pp',
                    'macro_f1_mean', 'macro_f1_seed_sd', 'macro_f1_min', 'macro_f1_max',
                    'mean_packet_delay_ms', 'p95_packet_delay_ms', 'max_packet_delay_ms',
                    'trace_finish_extension_ms', 'byte_overhead_percent', 'dominated_by']


class ConfigError(ValueError):
    """Invalid defense-evaluation configuration."""


# ----------------------------------------------------------------------------- config

def _number_list(value, where, integer=False):
    if not isinstance(value, list) or not value:
        raise ConfigError(f'{where} must be a nonempty list')
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int if integer else (int, float)):
            kind = 'integers' if integer else 'numbers'
            raise ConfigError(f'{where} must contain only {kind}; got {item!r}')
        if not integer and (not math.isfinite(item) or item < 0):
            raise ConfigError(f'{where} values must be finite and nonnegative; got {item!r}')
    if len(set(value)) != len(value):
        raise ConfigError(f'{where} contains duplicates: {value}')
    return list(value)


def parse_config(raw, source='<config>'):
    """Validate a decoded TOML mapping and return a normalized configuration."""
    unknown = set(raw) - TOP_KEYS
    if unknown:
        raise ConfigError(f'{source}: unknown top-level keys {sorted(unknown)}; allowed {sorted(TOP_KEYS)}')
    section = raw.get('input', {})
    if set(section) - INPUT_KEYS:
        raise ConfigError(f'[input] has unknown keys {sorted(set(section) - INPUT_KEYS)}')
    for key in ('root', 'model'):
        if not isinstance(section.get(key), str) or not section[key]:
            raise ConfigError(f'[input].{key} must be a nonempty path string')
    reference = section.get('reference_results', '')
    if not isinstance(reference, str):
        raise ConfigError('[input].reference_results must be a path string ("" to skip)')
    evaluation = raw.get('evaluation', {})
    if set(evaluation) - EVALUATION_KEYS:
        raise ConfigError(f'[evaluation] has unknown keys {sorted(set(evaluation) - EVALUATION_KEYS)}')
    splits = evaluation.get('splits', ['validation'])
    if (not isinstance(splits, list) or not splits or len(set(splits)) != len(splits)
            or not set(splits) <= set(SPLIT_LABELS)):
        raise ConfigError(f'[evaluation].splits must be distinct names from {sorted(SPLIT_LABELS)}; '
                          f'training data is never an evaluation split. Got {splits!r}')
    allow_test = evaluation.get('allow_historical_test', False)
    if not isinstance(allow_test, bool):
        raise ConfigError('[evaluation].allow_historical_test must be true or false')
    if 'test' in splits and not allow_test:
        raise ConfigError('The historical test split was already inspected. Evaluate it only for '
                          'reproduction by setting [evaluation].allow_historical_test = true.')
    output_root = evaluation.get('output_root', 'reports/partner-defense')
    if not isinstance(output_root, str) or not output_root:
        raise ConfigError('[evaluation].output_root must be a nonempty path string')
    strategies = raw.get('strategies')
    if not isinstance(strategies, dict) or not strategies:
        raise ConfigError(f'Configure at least one [strategies.<name>] from {sorted(STRATEGIES)}')
    parsed = []
    for name, options in strategies.items():
        if name not in STRATEGIES:
            raise ConfigError(f'Unknown strategy {name!r}; choose from {sorted(STRATEGIES)}')
        if not isinstance(options, dict) or set(options) - {'bounds_ms', 'seeds'}:
            raise ConfigError(f'[strategies.{name}] accepts only bounds_ms and seeds')
        bounds = _number_list(options.get('bounds_ms'), f'[strategies.{name}].bounds_ms')
        stochastic = STRATEGIES[name]['stochastic']
        if stochastic:
            seeds = _number_list(options.get('seeds'), f'[strategies.{name}].seeds', integer=True)
        else:
            if 'seeds' in options:
                raise ConfigError(f'{name} is deterministic: it needs one run per setting and no seeds '
                                  '(repeating it is not evidence of random variation)')
            seeds = [None]
        parsed.append({'name': name, 'stochastic': stochastic, 'bounds_ms': bounds, 'seeds': seeds})
    return {'source': source, 'raw': raw,
            'input': {'root': section['root'], 'model': section['model'], 'reference_results': reference},
            'evaluation': {'splits': splits, 'allow_historical_test': allow_test,
                           'output_root': output_root},
            'strategies': parsed}


def load_config(path):
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f'Configuration file not found: {path}')
    try:
        raw = tomllib.loads(path.read_text(encoding='utf-8'))
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f'{path}: invalid TOML: {error}') from error
    config = parse_config(raw, str(path))
    config['sha256'] = file_hash(path)
    return config


def expand_settings(config):
    """Every (strategy, bound, seed) to attempt. Zero delay is one identity control."""
    settings = []
    for strategy in config['strategies']:
        for bound in strategy['bounds_ms']:
            seeds = strategy['seeds'][:1] if bound == 0 else strategy['seeds']
            for seed in seeds:
                suffix = '' if seed is None else f'-s{seed}'
                settings.append({'id': f"{strategy['name']}-{bound:g}ms{suffix}",
                                 'strategy': strategy['name'], 'bound_ms': bound, 'seed': seed,
                                 'stochastic': strategy['stochastic'], 'control': bound == 0})
    return settings


# ----------------------------------------------------------------------------- inputs

def required_inputs(root, model):
    folder = root / 'data/processed/analysis-v1'
    return [root / 'configs/analysis.toml', root / 'data/processed/accepted-visits.jsonl',
            root / 'data/processed/dataset-summary.json', folder / 'dataset.json',
            folder / 'features.csv', folder / 'visits.jsonl', folder / 'traces', model]


def validate_bundle(bundle, names, manifest, classes):
    required = {'model', 'features', 'classes', 'extractor_version', 'condition', 'accepted_index_sha256'}
    if not isinstance(bundle, dict) or required - set(bundle):
        raise ValueError(f'Model bundle must contain {sorted(required)}')
    if bundle['extractor_version'] != VERSION:
        raise ValueError(f"Model extractor {bundle['extractor_version']!r} differs from {VERSION!r}")
    if bundle['condition'] != 'baseline':
        raise ValueError('The fixed attacker must be the frozen baseline model, not an adaptive model')
    if bundle['features'] != names or names != schema_names():
        mismatch = next((i for i, (a, b) in enumerate(zip(bundle['features'], names)) if a != b),
                        min(len(bundle['features']), len(names)))
        raise ValueError(f'Model feature order differs from the dataset manifest at column {mismatch}; '
                         'refusing to build vectors in a different order')
    if bundle['accepted_index_sha256'] != manifest['accepted_index_sha256']:
        raise ValueError('Model was trained from a different accepted-visit index than the dataset')
    if [str(c) for c in bundle['classes']] != classes or [str(c) for c in bundle['model'].classes_] != classes:
        raise ValueError('Model classes differ from the dataset site labels')


def load_traces(folder, rows):
    traces = []
    for row in rows:
        path = folder / 'traces' / (row['visit_id'] + '.npz')
        sidecar = path.with_suffix('.json')
        if not path.is_file() or not sidecar.is_file():
            raise FileNotFoundError(f'Missing cached trace or sidecar for {row["visit_id"]}: {path}')
        metadata = json.loads(sidecar.read_text())
        if file_hash(path) != metadata['trace_sha256'] or metadata['key']['sha256'] != row['sha256']:
            raise ValueError(f'Cached trace integrity mismatch for {row["visit_id"]}')
        traces.append(load_trace(path))
    return traces


def load_inputs(root, model_path):
    """Load the shared dataset, frozen model, and traces once, with integrity checks."""
    import joblib
    root, model_path = Path(root).resolve(), Path(model_path)
    missing = [str(path) for path in required_inputs(root, model_path) if not path.exists()]
    if missing:
        raise FileNotFoundError('Missing generated inputs (supplied separately; do not rebuild the '
                                'baseline to compensate):\n  ' + '\n  '.join(missing))
    folder, manifest, rows, matrix, labels, split = load_dataset(root)
    names = manifest['features']
    classes = sorted({str(label) for label in labels})
    # Only load trusted, locally generated joblib files.
    bundle = joblib.load(model_path)
    validate_bundle(bundle, names, manifest, classes)
    return {'rows': rows, 'traces': load_traces(folder, rows), 'matrix': matrix,
            'labels': np.asarray([str(label) for label in labels]), 'split': split,
            'names': names, 'classes': classes, 'baseline': bundle['model'],
            'model_config': manifest['config']['model'],
            'leaf': bundle['model'].min_samples_leaf,
            'provenance': {'dataset_manifest_sha256': file_hash(folder / 'dataset.json'),
                           'features_sha256': manifest['features_sha256'],
                           'visits_sha256': manifest['visits_sha256'],
                           'accepted_index_sha256': manifest['accepted_index_sha256'],
                           'model_sha256': file_hash(model_path), 'model_path': str(model_path),
                           'extractor_version': VERSION, 'feature_count': len(names)}}


# ----------------------------------------------------------------------------- evaluation

def _visit_costs(costs, indices):
    summary = {key: float(np.mean([costs[i][key] for i in indices])) for key in COST_KEYS}
    summary['visit_p95_mean_packet_delay_ms'] = float(
        np.percentile([costs[i]['mean_packet_delay_ms'] for i in indices], 95))
    return summary


def undefended_record(data, splits):
    """The undefended reference: the frozen model on original features."""
    record = {'id': 'none', 'strategy': 'none', 'bound_ms': 0, 'seed': None, 'stochastic': False,
              'control': True, 'status': 'complete', 'splits': {}}
    predictions = {}
    for name in splits:
        index = data['split'][name]
        predicted = np.asarray([str(p) for p in data['baseline'].predict(data['matrix'][index])])
        predictions[name] = dict(zip(index.tolist(), predicted))
        result = metrics(data['labels'][index], predicted, data['classes'])
        record['splits'][name] = {'samples': len(index), 'fixed': result, 'adaptive': result,
                                  'costs': {**{key: 0.0 for key in COST_KEYS},
                                            'visit_p95_mean_packet_delay_ms': 0.0}}
    return record, predictions


def evaluate_setting(setting, data, splits, undefended_predictions=None):
    """Defend train + evaluated rows, test the frozen model, refit an adaptive model on train only."""
    function = STRATEGIES[setting['strategy']]['function']
    train = data['split']['train']
    used = np.unique(np.concatenate([train, *(data['split'][name] for name in splits)]))
    defended = np.full(data['matrix'].shape, np.nan)
    costs = {}
    for i in used.tolist():
        trace, row = data['traces'][i], data['rows'][i]
        # Scheduling input: trace arrays, seed, and capture hash. Never labels or outcomes.
        result, cost = function(trace, setting['bound_ms'], setting['seed'], row['sha256'])
        if (len(result['size']) != len(trace['size']) or int(result['size'].sum()) != int(trace['size'].sum())
                or int((result['direction'] == 1).sum()) != int((np.asarray(trace['direction']) == 1).sum())):
            raise ValueError(f"{setting['id']} changed packets or bytes for {row['visit_id']}")
        vector = feature_vector(result)
        defended[i] = [vector[name] for name in data['names']]
        costs[i] = cost
    if setting['bound_ms'] == 0 and not np.allclose(defended[used], data['matrix'][used], rtol=1e-12, atol=1e-12):
        raise ValueError(f"{setting['id']}: zero delay does not reproduce baseline features")
    adaptive = forest(data['model_config'], data['leaf'])
    adaptive.fit(defended[train], data['labels'][train])
    record = {**setting, 'status': 'complete', 'splits': {},
              'adaptive_training': {'split': 'train', 'samples': len(train),
                                    'min_samples_leaf': data['leaf'],
                                    'hyperparameters': 'baseline-selected; not retuned'}}
    visits = []
    for name in splits:
        index = data['split'][name]
        fixed = np.asarray([str(p) for p in data['baseline'].predict(defended[index])])
        retrained = np.asarray([str(p) for p in adaptive.predict(defended[index])])
        actual = data['labels'][index]
        record['splits'][name] = {'samples': len(index), 'costs': _visit_costs(costs, index),
                                  'fixed': metrics(actual, fixed, data['classes']),
                                  'adaptive': metrics(actual, retrained, data['classes'])}
        for i, fixed_label, adaptive_label in zip(index.tolist(), fixed, retrained):
            trace = data['traces'][i]
            visits.append({'setting_id': setting['id'], 'strategy': setting['strategy'],
                           'bound_ms': setting['bound_ms'], 'seed': setting['seed'],
                           'visit_id': data['rows'][i]['visit_id'], 'split': data['rows'][i]['split'],
                           'actual': str(data['labels'][i]),
                           'undefended_prediction': (undefended_predictions or {}).get(name, {}).get(i, ''),
                           'fixed_prediction': fixed_label, 'adaptive_prediction': adaptive_label,
                           'packets': len(trace['size']), 'bytes': int(np.sum(trace['size'])),
                           **costs[i]})
    return record, visits


def _versions():
    found = {}
    for name in ('numpy', 'scikit-learn', 'scipy', 'joblib'):
        try:
            found[name] = version(name)
        except PackageNotFoundError:
            found[name] = None
    return found


def _git_state():
    here = Path(__file__).resolve().parent
    try:
        commit = subprocess.run(['git', '-C', str(here), 'rev-parse', 'HEAD'], capture_output=True,
                                text=True, timeout=10).stdout.strip()
        dirty = subprocess.run(['git', '-C', str(here), 'status', '--porcelain'], capture_output=True,
                               text=True, timeout=10).stdout.strip()
        return {'commit': commit or None, 'uncommitted_changes': bool(dirty)}
    except (OSError, subprocess.SubprocessError):
        return {'commit': None, 'uncommitted_changes': None}


def compare_reference(path, undefended, records):
    """Differences from the reference experiment's saved results, if supplied."""
    if not path:
        return {'status': 'not requested'}
    path = Path(path)
    if not path.is_file():
        return {'status': 'reference results not supplied', 'path': str(path)}
    reference = json.loads(path.read_text(encoding='utf-8'))
    rows = []
    for split, values in undefended['splits'].items():
        saved = reference.get('baseline', {}).get(split)
        if saved:
            rows.append({'setting': 'baseline', 'split': split, 'attacker': 'fixed',
                         'reference_accuracy': saved['accuracy'], 'observed_accuracy': values['fixed']['accuracy'],
                         'reference_macro_f1': saved['macro_f1'], 'observed_macro_f1': values['fixed']['macro_f1']})
    for record in records:
        if record['strategy'] != 'jitter' or record['status'] != 'complete':
            continue
        for saved in reference.get('defense', []):
            if saved['max_delay_ms'] != record['bound_ms'] or saved['seed'] != record['seed']:
                continue
            for split, values in record['splits'].items():
                for attacker in ('fixed', 'adaptive'):
                    if split in saved.get(attacker, {}):
                        rows.append({'setting': record['id'], 'split': split, 'attacker': attacker,
                                     'reference_accuracy': saved[attacker][split]['accuracy'],
                                     'observed_accuracy': values[attacker]['accuracy'],
                                     'reference_macro_f1': saved[attacker][split]['macro_f1'],
                                     'observed_macro_f1': values[attacker]['macro_f1']})
    for row in rows:
        row['accuracy_difference_pp'] = 100 * (row['observed_accuracy'] - row['reference_accuracy'])
    largest = max((abs(r['accuracy_difference_pp']) for r in rows), default=None)
    return {'status': 'compared', 'path': str(path), 'sha256': file_hash(path), 'comparisons': rows,
            'max_abs_accuracy_difference_pp': largest,
            'exact_match': largest is not None and largest < 1e-9}


def _append_csv(path, fields, rows):
    new = not path.exists()
    with path.open('a', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        if new:
            writer.writeheader()
        writer.writerows(rows)


def run_evaluation(config, run_name, root=None, loader=None, command=None):
    """Run every configured setting once; never overwrite an existing run."""
    if not RUN_NAME.fullmatch(run_name or ''):
        raise ValueError('Run name must contain only letters, numbers, hyphens, and underscores')
    root = Path(root or config['input']['root']).resolve()
    output_root = Path(config['evaluation']['output_root'])
    run_dir = (output_root if output_root.is_absolute() else root / output_root) / run_name
    if run_dir.exists():
        raise FileExistsError(f'{run_dir} already exists. Use a new run name; prior results are preserved.')
    model_path = Path(config['input']['model'])
    model_path = model_path if model_path.is_absolute() else root / model_path
    reference_path = config['input']['reference_results']
    if reference_path and not Path(reference_path).is_absolute():
        reference_path = root / reference_path
    splits = config['evaluation']['splits']
    data = (loader or load_inputs)(root, model_path)
    settings = expand_settings(config)
    run_dir.mkdir(parents=True)
    run = {'status': 'running', 'label': SIMULATION_LABEL, 'run_name': run_name,
           'started_utc': datetime.now(timezone.utc).isoformat(),
           'command': command or ' '.join(sys.argv),
           'config': {'path': config['source'], 'sha256': config.get('sha256'), 'values': config['raw']},
           'inputs': data['provenance'],
           'code': {'git': _git_state(),
                    'defense_sha256': file_hash(Path(__file__).with_name('defense.py')),
                    'defense_evaluation_sha256': file_hash(Path(__file__))},
           'versions': {'python': platform.python_version(), **_versions()},
           'evaluation_splits': {name: SPLIT_LABELS[name] for name in splits},
           'split_counts': {name: len(index) for name, index in data['split'].items()},
           'adaptive_policy': 'Same baseline-selected hyperparameters, refit per setting on defended '
                              'training rows only; validation/test rows never enter fitting.',
           'cost_aggregation': COST_AGGREGATION,
           'attempts': [{'id': s['id'], 'status': 'pending'} for s in settings]}
    run_json = run_dir / 'run.json'
    write_json(run_json, run)
    records = []
    try:
        undefended, predictions = undefended_record(data, splits)
        records.append(undefended)
        with (run_dir / 'settings.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(undefended, allow_nan=False) + '\n')
        for attempt, setting in zip(run['attempts'], settings):
            try:
                record, visits = evaluate_setting(setting, data, splits, predictions)
            except Exception as error:  # record the failure, keep attempting others
                record, visits = {**setting, 'status': 'failed',
                                  'error': f'{type(error).__name__}: {error}'}, []
            records.append(record)
            with (run_dir / 'settings.jsonl').open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(record, allow_nan=False) + '\n')
            if visits:
                _append_csv(run_dir / 'per_visit.csv', VISIT_FIELDS, visits)
            attempt.update({'status': record['status'], 'error': record.get('error')})
            write_json(run_json, run)
            message = record.get('error') or ', '.join(
                f"{n} fixed={v['fixed']['accuracy']:.3f} adaptive={v['adaptive']['accuracy']:.3f}"
                for n, v in record['splits'].items())
            print(f"{setting['id']}: {record['status']} {message}", flush=True)
        run['reference_comparison'] = compare_reference(reference_path, undefended, records)
        failures = [a['id'] for a in run['attempts'] if a['status'] != 'complete']
        run['status'] = 'failed' if failures else 'complete'
        if failures:
            run['error'] = f'{len(failures)} setting(s) failed: {failures}'
    except BaseException as error:
        run['status'] = 'failed'
        run['error'] = f'{type(error).__name__}: {error}'
        run['traceback'] = traceback.format_exc()
        raise
    finally:
        run['finished_utc'] = datetime.now(timezone.utc).isoformat()
        write_json(run_json, run)
    summarize(run_dir)
    return run_dir


# ----------------------------------------------------------------------------- summaries

def read_records(run_dir):
    path = Path(run_dir) / 'settings.jsonl'
    if not path.is_file():
        raise FileNotFoundError(f'No settings.jsonl in {run_dir}')
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def _rows(records):
    """Flatten complete records into summary and per-site rows with changes vs undefended."""
    reference = next(r for r in records if r['strategy'] == 'none')
    summary, sites = [], []
    for record in records:
        if record['status'] != 'complete':
            continue
        for split, values in record['splits'].items():
            base = reference['splits'][split]['fixed']
            for attacker in ('fixed', 'adaptive'):
                result = values[attacker]
                summary.append({'setting_id': record['id'], 'strategy': record['strategy'],
                                'bound_ms': record['bound_ms'], 'seed': record['seed'], 'split': split,
                                'attacker': attacker, 'samples': result['samples'],
                                'accuracy': result['accuracy'], 'macro_f1': result['macro_f1'],
                                'accuracy_change_pp': 100 * (result['accuracy'] - base['accuracy']),
                                'macro_f1_change': result['macro_f1'] - base['macro_f1'],
                                **values['costs']})
                for site, scores in result['per_class'].items():
                    if site in ('accuracy', 'macro avg', 'weighted avg', 'micro avg'):
                        continue
                    sites.append({'setting_id': record['id'], 'strategy': record['strategy'],
                                  'bound_ms': record['bound_ms'], 'seed': record['seed'],
                                  'split': split, 'attacker': attacker, 'site': site,
                                  'precision': scores['precision'], 'recall': scores['recall'],
                                  'f1': scores['f1-score'], 'support': int(scores['support']),
                                  'recall_change_pp': 100 * (scores['recall']
                                                             - base['per_class'][site]['recall'])})
    return summary, sites


def aggregate(summary):
    """Average seeds per (strategy, bound, split, attacker) and mark dominated settings."""
    groups = {}
    for row in summary:
        groups.setdefault((row['strategy'], row['bound_ms'], row['split'], row['attacker']), []).append(row)
    rows = []
    for (strategy, bound, split, attacker), members in groups.items():
        accuracy = np.array([m['accuracy'] for m in members])
        f1 = np.array([m['macro_f1'] for m in members])
        sd = lambda values: float(values.std(ddof=1)) if len(values) > 1 else 0.0  # noqa: E731
        rows.append({'strategy': strategy, 'bound_ms': bound, 'split': split, 'attacker': attacker,
                     'seeds': len(members), 'accuracy_mean': float(accuracy.mean()),
                     'accuracy_seed_sd': sd(accuracy), 'accuracy_min': float(accuracy.min()),
                     'accuracy_max': float(accuracy.max()),
                     'accuracy_change_pp': float(np.mean([m['accuracy_change_pp'] for m in members])),
                     'macro_f1_mean': float(f1.mean()), 'macro_f1_seed_sd': sd(f1),
                     'macro_f1_min': float(f1.min()), 'macro_f1_max': float(f1.max()),
                     **{key: float(np.mean([m[key] for m in members])) for key in COST_KEYS},
                     'dominated_by': ''})
    # Dominance compares defended settings only: zero-delay controls are the undefended
    # reference (reported via accuracy_change_pp), not candidate defenses.
    defended = [row for row in rows if row['strategy'] != 'none' and row['bound_ms'] > 0]
    for row in defended:
        better = [other for other in defended if other is not row
                  and other['split'] == row['split'] and other['attacker'] == row['attacker']
                  and other['accuracy_mean'] <= row['accuracy_mean']
                  and other['mean_packet_delay_ms'] <= row['mean_packet_delay_ms']
                  and (other['accuracy_mean'] < row['accuracy_mean']
                       or other['mean_packet_delay_ms'] < row['mean_packet_delay_ms'])]
        row['dominated_by'] = ';'.join(f"{o['strategy']}-{o['bound_ms']:g}ms" for o in better)
    rows.sort(key=lambda r: (r['split'], r['attacker'], r['strategy'] != 'none', r['strategy'], r['bound_ms']))
    return rows


def _write_csv(path, fields, rows):
    with Path(path).open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def summarize(run_dir):
    """Write tables, plots, and SUMMARY.md from saved records only (no training)."""
    run_dir = Path(run_dir)
    run = json.loads((run_dir / 'run.json').read_text(encoding='utf-8'))
    records = read_records(run_dir)
    summary, sites = _rows(records)
    combined = aggregate(summary)
    _write_csv(run_dir / 'summary.csv', SUMMARY_FIELDS, summary)
    _write_csv(run_dir / 'per_site.csv', SITE_FIELDS, sites)
    _write_csv(run_dir / 'aggregate.csv', AGGREGATE_FIELDS, combined)
    plots = run_dir / 'plots'
    plots.mkdir(exist_ok=True)
    written = []
    for split in sorted({row['split'] for row in combined}):
        chosen = [r for r in combined if r['split'] == split]
        for metric, label in (('accuracy', 'Attacker accuracy (%)'), ('macro_f1', 'Attacker macro F1')):
            path = plots / f'{split}-{metric}-vs-delay.svg'
            path.write_text(delay_plot(chosen, metric, label, split), encoding='utf-8')
            written.append(path.name)
        path = plots / f'{split}-fixed-vs-adaptive.svg'
        path.write_text(bound_plot(chosen, split), encoding='utf-8')
        written.append(path.name)
        path = plots / f'{split}-per-site-recall-change.svg'
        path.write_text(site_plot([s for s in sites if s['split'] == split], combined, split), encoding='utf-8')
        written.append(path.name)
    (run_dir / 'SUMMARY.md').write_text(summary_markdown(run, records, combined, run_dir, written),
                                        encoding='utf-8')
    return run_dir


def _inspection(run_dir, records):
    """Representative visits from the largest-bound adaptive run of each strategy."""
    path = Path(run_dir) / 'per_visit.csv'
    if not path.is_file():
        return []
    with path.open(encoding='utf-8') as stream:
        visits = list(csv.DictReader(stream))
    lines = []
    for strategy in sorted({r['strategy'] for r in records} - {'none'}):
        complete = [r for r in records if r['strategy'] == strategy and r['status'] == 'complete']
        if not complete:
            continue
        top = max(complete, key=lambda r: (r['bound_ms'], -(r['seed'] or 0)))
        chosen = [v for v in visits if v['setting_id'] == top['id']]
        hidden = [v for v in chosen if v['undefended_prediction'] == v['actual'] != v['adaptive_prediction']]
        still = [v for v in chosen if v['adaptive_prediction'] == v['actual']]
        lines.append(f"- **{top['id']}** (adaptive attacker): {len(hidden)}/{len(chosen)} visits that the "
                     f"undefended model identified are now misclassified; {len(still)}/{len(chosen)} are "
                     'still identified.')
        for label, group in (('newly hidden', hidden[:3]), ('still identified', still[:3])):
            for v in group:
                lines.append(f"  - {label}: {v['visit_id']} ({v['actual']} -> {v['adaptive_prediction']}), "
                             f"{v['packets']} packets, {v['bytes']} bytes, mean delay "
                             f"{float(v['mean_packet_delay_ms']):.1f} ms")
    return lines


def summary_markdown(run, records, combined, run_dir, plots):
    text = [f"# Defense evaluation: {run['run_name']}", '', f"**{SIMULATION_LABEL}**", '',
            f"Status: **{run['status']}**" + (f" ({run.get('error')})" if run.get('error') else '')
            + f". Started {run['started_utc']}; finished {run.get('finished_utc', 'pending')}.", '',
            'Evaluated splits: ' + '; '.join(run['evaluation_splits'].values()) + '.', '',
            f"Command: `{run['command']}`", '',
            f"Model SHA-256 `{run['inputs'].get('model_sha256')}`; dataset manifest SHA-256 "
            f"`{run['inputs'].get('dataset_manifest_sha256')}`; code commit "
            f"`{run['code']['git'].get('commit')}` (uncommitted changes: "
            f"{run['code']['git'].get('uncommitted_changes')}).", '']
    if run['status'] != 'complete':
        text += ['> **INCOMPLETE RUN.** Do not treat these tables as complete results.', '']
    for split in sorted({row['split'] for row in combined}):
        text += [f'## {SPLIT_LABELS[split]}', '',
                 'Accuracy is the seed mean (min–max across seeds; seeds are simulation repeats, '
                 'not independent datasets). Change is in percentage points versus the undefended '
                 'frozen model. Delays are means over visits.', '',
                 '| Strategy | Bound | Seeds | Fixed acc. | Adaptive acc. | Fixed Δ pp | Adaptive Δ pp | '
                 'Adaptive F1 | Mean delay | p95 delay | Finish ext. | Dominated (adaptive) |',
                 '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|']
        rows = [r for r in combined if r['split'] == split]
        for fixed in (r for r in rows if r['attacker'] == 'fixed'):
            adaptive = next(r for r in rows if r['attacker'] == 'adaptive' and r['strategy'] == fixed['strategy']
                            and r['bound_ms'] == fixed['bound_ms'])
            span = lambda r: (f"{r['accuracy_mean']:.2%} ({r['accuracy_min']:.1%}–{r['accuracy_max']:.1%})"  # noqa: E731
                              if r['seeds'] > 1 else f"{r['accuracy_mean']:.2%}")
            if fixed['strategy'] != 'none' and fixed['bound_ms'] == 0:
                continue   # identity controls: checked during the run, identical to 'none'
            dominators = adaptive['dominated_by'].split(';') if adaptive['dominated_by'] else []
            dominated = ', '.join(dominators[:2]) + (f' +{len(dominators) - 2}' if len(dominators) > 2 else '')
            text.append(f"| {fixed['strategy']} | {fixed['bound_ms']:g} ms | {fixed['seeds']} | {span(fixed)} | "
                        f"{span(adaptive)} | {fixed['accuracy_change_pp']:+.2f} | {adaptive['accuracy_change_pp']:+.2f} | "
                        f"{adaptive['macro_f1_mean']:.4f} | {fixed['mean_packet_delay_ms']:.2f} ms | "
                        f"{fixed['p95_packet_delay_ms']:.2f} ms | {fixed['trace_finish_extension_ms']:.2f} ms | "
                        f"{dominated or '—'} |")
        defended = [r for r in rows if r['attacker'] == 'adaptive' and r['strategy'] != 'none' and r['bound_ms'] > 0]
        useless = [f"{r['strategy']}-{r['bound_ms']:g}ms" for r in defended if r['accuracy_change_pp'] >= 0]
        text += ['', 'Dominated: another defended setting has both lower-or-equal adaptive accuracy and '
                 'lower-or-equal mean delay (one strictly). Zero-delay identity controls are omitted; they '
                 'matched the undefended row or the run would have failed.',
                 '', f"Defended settings with no adaptive-attacker accuracy reduction: {', '.join(useless) or 'none'}.",
                 '']
        recovery = [(f"{r['strategy']}-{r['bound_ms']:g}ms",
                     100 * (r['accuracy_mean'] - next(f['accuracy_mean'] for f in rows if f['attacker'] == 'fixed'
                                                     and f['strategy'] == r['strategy']
                                                     and f['bound_ms'] == r['bound_ms']))) for r in defended]
        if recovery:
            text += ['Retraining recovery (adaptive minus fixed accuracy, pp): '
                     + ', '.join(f'{name} {value:+.2f}' for name, value in recovery) + '.', '']
    failed = [r for r in records if r['status'] != 'complete']
    if failed:
        text += ['## Failed settings', '', *[f"- {r['id']}: {r.get('error')}" for r in failed], '']
    inspection = _inspection(run_dir, records)
    if inspection:
        text += ['## Representative visits (metadata only)', '', *inspection, '']
    comparison = run.get('reference_comparison', {})
    text += ['## Reference comparison', '', f"Status: {comparison.get('status', 'not run')}."]
    if comparison.get('status') == 'compared':
        text.append(f"Largest absolute accuracy difference: {comparison['max_abs_accuracy_difference_pp']} pp; "
                    f"exact match: {comparison['exact_match']}.")
    text += ['', '## Files', '',
             '`run.json` (provenance/status), `settings.jsonl` (full metrics and confusion matrices), '
             '`summary.csv`, `aggregate.csv`, `per_site.csv`, `per_visit.csv`, and plots: '
             + ', '.join(f'`plots/{name}`' for name in plots) + '.', '',
             'Byte overhead is 0% by construction of a timing-only simulation, not a measured cost.', '']
    return '\n'.join(text)


# ----------------------------------------------------------------------------- SVG plots

COLORS = {'jitter': '#2f6db5', 'slots': '#c8641e', 'batch': '#23895b', 'none': '#555555'}
FONT = 'font-family="Helvetica, Arial, sans-serif"'


def _ticks(low, high, count=5):
    if high <= low:
        high = low + 1
    raw = (high - low) / count
    power = 10 ** math.floor(math.log10(raw))
    step = next(m * power for m in (1, 2, 2.5, 5, 10) if m * power >= raw)
    start = math.floor(low / step) * step
    values = [round(start, 10)]
    while values[-1] < high - step * 1e-9:     # last tick covers the data maximum
        values.append(round(values[-1] + step, 10))
    return values


def _escape(text):
    return str(text).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _svg(width, height, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" {FONT} font-size="12">'
            f'<rect width="100%" height="100%" fill="#ffffff"/>{body}</svg>\n')


def _panel(x0, y0, width, height, series, x_label, y_label, title, reference=None, cap=None):
    """One axis box. series: label, color, dashed, points=[(x, y, low, high)]."""
    xs = [p[0] for s in series for p in s['points']] or [0, 1]
    ys = [v for s in series for p in s['points'] for v in p[1:]] + ([reference] if reference is not None else [])
    x_ticks = _ticks(0, max(xs) * 1.05 or 1)
    y_low, y_high = min(ys or [0]), max(ys or [1])
    pad = max((y_high - y_low) * 0.1, 0.005 * (cap or 100))
    upper = y_high + pad if cap is None else min(y_high + pad, cap)
    y_ticks = _ticks(max(min(y_low - pad, upper - 2 * pad), 0), upper)
    sx = lambda x: x0 + (x - x_ticks[0]) / (x_ticks[-1] - x_ticks[0]) * width  # noqa: E731
    sy = lambda y: y0 + height - (y - y_ticks[0]) / (y_ticks[-1] - y_ticks[0]) * height  # noqa: E731
    out = [f'<text x="{x0 + width / 2}" y="{y0 - 12}" text-anchor="middle" font-weight="bold">{_escape(title)}</text>']
    for tick in y_ticks:
        out.append(f'<line x1="{x0}" x2="{x0 + width}" y1="{sy(tick):.1f}" y2="{sy(tick):.1f}" stroke="#e3e3e3"/>'
                   f'<text x="{x0 - 6}" y="{sy(tick) + 4:.1f}" text-anchor="end" fill="#444">{tick:g}</text>')
    for tick in x_ticks:
        out.append(f'<line x1="{sx(tick):.1f}" x2="{sx(tick):.1f}" y1="{y0}" y2="{y0 + height}" stroke="#f0f0f0"/>'
                   f'<text x="{sx(tick):.1f}" y="{y0 + height + 16}" text-anchor="middle" fill="#444">{tick:g}</text>')
    out.append(f'<rect x="{x0}" y="{y0}" width="{width}" height="{height}" fill="none" stroke="#999"/>')
    out.append(f'<text x="{x0 + width / 2}" y="{y0 + height + 36}" text-anchor="middle">{_escape(x_label)}</text>')
    out.append(f'<text transform="translate({x0 - 44},{y0 + height / 2}) rotate(-90)" text-anchor="middle">'
               f'{_escape(y_label)}</text>')
    if reference is not None:
        out.append(f'<line x1="{x0}" x2="{x0 + width}" y1="{sy(reference):.1f}" y2="{sy(reference):.1f}" '
                   f'stroke="{COLORS["none"]}" stroke-dasharray="2 3" stroke-width="1.5"/>'
                   f'<text x="{x0 + width - 4}" y="{sy(reference) - 5:.1f}" text-anchor="end" '
                   f'fill="{COLORS["none"]}">undefended</text>')
    for s in series:
        points = sorted(s['points'])
        dash = ' stroke-dasharray="6 4"' if s.get('dashed') else ''
        path = ' '.join(f'{sx(x):.1f},{sy(y):.1f}' for x, y, _, _ in points)
        out.append(f'<polyline points="{path}" fill="none" stroke="{s["color"]}" stroke-width="2"{dash}/>')
        for x, y, low, high in points:
            if high > low:
                out.append(f'<line x1="{sx(x):.1f}" x2="{sx(x):.1f}" y1="{sy(low):.1f}" y2="{sy(high):.1f}" '
                           f'stroke="{s["color"]}" stroke-width="1.5"/>')
            shape = (f'<rect x="{sx(x) - 3.5:.1f}" y="{sy(y) - 3.5:.1f}" width="7" height="7" fill="#fff" '
                     f'stroke="{s["color"]}" stroke-width="2"/>' if s.get('dashed') else
                     f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="3.8" fill="{s["color"]}"/>')
            out.append(shape)
    return ''.join(out)


def _legend(x, y, entries):
    out = []
    for i, (label, color, dashed) in enumerate(entries):
        dash = ' stroke-dasharray="6 4"' if dashed else ''
        out.append(f'<line x1="{x}" x2="{x + 24}" y1="{y + i * 18}" y2="{y + i * 18}" stroke="{color}" '
                   f'stroke-width="2"{dash}/><text x="{x + 30}" y="{y + i * 18 + 4}">{_escape(label)}</text>')
    return ''.join(out)


def _strategies(rows):
    return sorted({r['strategy'] for r in rows} - {'none'})


def delay_plot(rows, metric, label, split):
    scale = 100 if metric == 'accuracy' else 1
    body = [f'<text x="20" y="22" font-size="14" font-weight="bold">{_escape(label)} vs measured simulated '
            f'mean packet delay ({_escape(split)})</text>',
            f'<text x="20" y="40" fill="#666">Simulation only. Points: seed mean; bars: seed min–max.</text>']
    reference = next((r for r in rows if r['strategy'] == 'none' and r['attacker'] == 'fixed'), None)
    for column, attacker in enumerate(('fixed', 'adaptive')):
        series = []
        for strategy in _strategies(rows):
            points = [(r['mean_packet_delay_ms'], r[f'{metric}_mean'] * scale, r[f'{metric}_min'] * scale,
                       r[f'{metric}_max'] * scale) for r in rows
                      if r['strategy'] == strategy and r['attacker'] == attacker]
            series.append({'label': strategy, 'color': COLORS.get(strategy, '#333'), 'points': points})
        body.append(_panel(80 + column * 400, 80, 320, 260, series, 'Mean packet delay (ms)', label,
                           f'{attacker.capitalize()} attacker',
                           reference[f'{metric}_mean'] * scale if reference else None, cap=scale))
    body.append(_legend(820, 90, [(s, COLORS.get(s, '#333'), False) for s in _strategies(rows)]))
    return _svg(960, 400, ''.join(body))


def bound_plot(rows, split):
    body = [f'<text x="20" y="22" font-size="14" font-weight="bold">Fixed vs adaptive attacker accuracy by '
            f'delay bound ({_escape(split)})</text>',
            '<text x="20" y="40" fill="#666">Solid/circles: frozen baseline model. Dashed/squares: model '
            'retrained on defended training traffic.</text>']
    reference = next((r for r in rows if r['strategy'] == 'none' and r['attacker'] == 'fixed'), None)
    series = []
    for strategy in _strategies(rows):
        for attacker in ('fixed', 'adaptive'):
            points = [(r['bound_ms'], r['accuracy_mean'] * 100, r['accuracy_min'] * 100, r['accuracy_max'] * 100)
                      for r in rows if r['strategy'] == strategy and r['attacker'] == attacker]
            series.append({'label': f'{strategy} {attacker}', 'color': COLORS.get(strategy, '#333'),
                           'dashed': attacker == 'adaptive', 'points': points})
    body.append(_panel(80, 80, 560, 280, series, 'Configured maximum per-packet delay (ms)',
                       'Accuracy (%)', 'Accuracy by bound',
                       reference['accuracy_mean'] * 100 if reference else None, cap=100))
    body.append(_legend(680, 90, [(s['label'], s['color'], s.get('dashed')) for s in series]))
    return _svg(900, 420, ''.join(body))


def site_plot(sites, combined, split):
    """Seed-mean recall change (pp) per site at each strategy's largest bound."""
    columns = []
    for strategy in _strategies(combined):
        bound = max(r['bound_ms'] for r in combined if r['strategy'] == strategy)
        for attacker in ('fixed', 'adaptive'):
            columns.append((strategy, bound, attacker))
    names = sorted({s['site'] for s in sites})
    cell_w, cell_h, left, top = 96, 20, 150, 92
    body = [f'<text x="20" y="22" font-size="14" font-weight="bold">Per-site recall change vs undefended, '
            f'largest bound ({_escape(split)})</text>',
            '<text x="20" y="40" fill="#666">Percentage points, seed mean. Blue: attacker recall fell '
            '(privacy gain). Orange: recall rose.</text>']
    for c, (strategy, bound, attacker) in enumerate(columns):
        x = left + c * cell_w + cell_w / 2
        body.append(f'<text x="{x}" y="{top - 22}" text-anchor="middle" font-size="11">{_escape(strategy)} '
                    f'{bound:g} ms</text><text x="{x}" y="{top - 8}" text-anchor="middle" font-size="11" '
                    f'fill="#555">{attacker}</text>')
    for r, site in enumerate(names):
        y = top + r * cell_h
        body.append(f'<text x="{left - 8}" y="{y + 14}" text-anchor="end" font-size="11">{_escape(site)}</text>')
        for c, (strategy, bound, attacker) in enumerate(columns):
            values = [s['recall_change_pp'] for s in sites if s['site'] == site and s['strategy'] == strategy
                      and s['bound_ms'] == bound and s['attacker'] == attacker]
            value = float(np.mean(values)) if values else 0.0
            strength = min(abs(value) / 50, 1)
            base = (47, 109, 181) if value < 0 else (200, 100, 30)
            color = tuple(round(255 - (255 - b) * strength) for b in base)
            ink = '#fff' if strength > 0.55 else '#222'
            body.append(f'<rect x="{left + c * cell_w}" y="{y}" width="{cell_w - 2}" height="{cell_h - 2}" '
                        f'fill="rgb{color}" stroke="#d0d0d0"/><text x="{left + c * cell_w + cell_w / 2 - 1}" y="{y + 14}" '
                        f'text-anchor="middle" font-size="11" fill="{ink}">{value:+.0f}</text>')
    width = left + max(len(columns), 1) * cell_w + 30
    return _svg(width, top + len(names) * cell_h + 30, ''.join(body))


# ----------------------------------------------------------------------------- CLI

def main(argv=None):
    parser = argparse.ArgumentParser(description='Simulated timing-defense evaluation (fixed vs adaptive attacker)')
    parser.add_argument('--config', type=Path, help='Defense configuration TOML (configs/defense-*.toml)')
    parser.add_argument('--run-name', help='New, unused run name: letters, numbers, hyphens, underscores')
    parser.add_argument('--root', type=Path, help='Override [input].root (folder holding data/ and models/)')
    parser.add_argument('--summarize', type=Path, metavar='RUN_DIR',
                        help='Rebuild tables/plots from an existing run directory without training')
    args = parser.parse_args(argv)
    try:
        if args.summarize:
            print(summarize(args.summarize))
            return 0
        if not args.config or not args.run_name:
            parser.error('--config and --run-name are required unless --summarize is used')
        config = load_config(args.config)
        print(run_evaluation(config, args.run_name, args.root,
                             command='python -m peekaboo.defense_evaluation ' + ' '.join(argv or sys.argv[1:])))
        return 0
    except (ConfigError, FileNotFoundError, FileExistsError, ValueError) as error:
        print(f'error: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
