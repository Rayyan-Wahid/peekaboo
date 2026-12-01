"""Runner tests on tiny synthetic datasets; no raw PCAPs, browser, or real model needed."""
import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import joblib
import numpy as np

from peekaboo import defense_evaluation as runner
from peekaboo.defense import jitter_trace
from peekaboo.experiment import forest, model_bundle, schema_names
from peekaboo.features import VERSION, feature_vector, file_hash, write_json

SITES = ('alpha', 'beta', 'gamma')
DATES = {'train': ['20261028', '20261029'], 'validation': ['20261030'], 'test': ['20261031']}
ANALYSIS_TOML = '''[features]
window_seconds = 20.0
workers = 1

[split]
train = ["20261028", "20261029"]
validation = ["20261030"]
test = ["20261031"]

[model]
seed = 42
n_estimators = 8
min_samples_leaf_candidates = [1]
jobs = 1

[defense]
max_delay_ms = [0, 20]
seeds = [42]
'''


def synthetic_trace(site, seed, size_offset=0):
    rng = np.random.default_rng(seed)
    count = 30 + 15 * site
    gaps = rng.exponential(0.002 * (site + 1), count)
    return {'time': np.cumsum(gaps) - gaps[0],
            'size': (rng.integers(100, 400, count) * (site + 1) + size_offset).astype(np.int64),
            'direction': np.where(rng.random(count) < 0.3 + 0.2 * site, 1, -1).astype(np.int8),
            'flow': rng.integers(0, 3, count).astype(np.int32)}


def build_repo(root, per_site=3):
    """Write the minimal generated-input layout that load_dataset/load_inputs verify."""
    root = Path(root)
    (root / 'configs').mkdir(parents=True)
    (root / 'configs/analysis.toml').write_text(ANALYSIS_TOML, encoding='utf-8')
    folder = root / 'data/processed/analysis-v1'
    (folder / 'traces').mkdir(parents=True)
    accepted, traces = [], []
    for split, dates in DATES.items():
        for date in dates:
            for s, site in enumerate(SITES):
                for k in range(per_site):
                    visit = f'{date}-{site}-{k}'
                    digest = f'{abs(hash(visit)):064x}'[-64:]
                    accepted.append({'visit_id': visit, 'site_id': site, 'session_id': f'{date}-a',
                                     'split_group': date, 'capture': f'data/raw/{visit}.pcapng',
                                     'sha256': digest, 'condition': 'baseline', 'proxy_port': 8080})
                    traces.append(synthetic_trace(s, len(traces)))
    index = root / 'data/processed/accepted-visits.jsonl'
    index.write_text(''.join(json.dumps(r) + '\n' for r in accepted), encoding='utf-8')
    write_json(root / 'data/processed/dataset-summary.json',
               {'allowlist_sha256': file_hash(index), 'accepted_total': len(accepted),
                'per_site': {site: len(accepted) // len(SITES) for site in SITES}})
    names = schema_names()
    with (folder / 'features.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=names)
        writer.writeheader()
        writer.writerows(feature_vector(t) for t in traces)
    rows = []
    for row, trace in zip(accepted, traces):
        split = next(name for name, dates in DATES.items() if row['split_group'] in dates)
        rows.append({k: row[k] for k in ('visit_id', 'site_id', 'session_id', 'split_group', 'sha256')}
                    | {'split': split})
        npz = folder / 'traces' / f"{row['visit_id']}.npz"
        np.savez_compressed(npz, **trace)
        write_json(npz.with_suffix('.json'), {'key': {'sha256': row['sha256']}, 'trace_sha256': file_hash(npz)})
    (folder / 'visits.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
    import tomllib
    config = tomllib.loads(ANALYSIS_TOML)
    manifest = {'version': VERSION, 'rows': len(rows), 'features': names, 'config': config,
                'accepted_index_sha256': file_hash(index),
                'features_sha256': file_hash(folder / 'features.csv'),
                'visits_sha256': file_hash(folder / 'visits.jsonl')}
    write_json(folder / 'dataset.json', manifest)
    matrix = np.asarray([[v[n] for n in names] for v in map(feature_vector, traces)])
    labels = np.asarray([r['site_id'] for r in rows])
    train = np.asarray([i for i, r in enumerate(rows) if r['split'] == 'train'])
    model = forest(config['model'], 1).fit(matrix[train], labels[train])
    (root / 'models/experiment-v1').mkdir(parents=True)
    joblib.dump(model_bundle(model, names, config, manifest, 'baseline'),
                root / 'models/experiment-v1/baseline.joblib')
    return root


def small_config(**strategies):
    raw = {'input': {'root': '.', 'model': 'models/experiment-v1/baseline.joblib', 'reference_results': ''},
           'evaluation': {'splits': ['validation'], 'output_root': 'reports/partner-defense'},
           'strategies': strategies or {'jitter': {'bounds_ms': [0, 20], 'seeds': [1, 2]},
                                        'slots': {'bounds_ms': [0, 20]},
                                        'batch': {'bounds_ms': [20], 'seeds': [1]}}}
    return runner.parse_config(raw, 'test-config')


def leak_data():
    """In-memory dataset where split membership is visible in packet sizes."""
    offsets = {'train': 0, 'validation': 5000, 'test': 9000}
    rows, traces, labels = [], [], []
    for split, offset in offsets.items():
        for s, site in enumerate(SITES):
            for k in range(2):
                rows.append({'visit_id': f'{split}-{site}-{k}', 'split': split,
                             'sha256': f'hash-{split}-{site}-{k}', 'site_id': site})
                traces.append(synthetic_trace(s, len(traces), size_offset=offset))
                labels.append(site)
    names = schema_names()
    matrix = np.asarray([[v[n] for n in names] for v in map(feature_vector, traces)])
    split = {name: np.asarray([i for i, r in enumerate(rows) if r['split'] == name]) for name in offsets}

    class Frozen:
        def predict(self, values):
            return np.asarray(['alpha'] * len(values))

    return {'rows': rows, 'traces': traces, 'matrix': matrix, 'labels': np.asarray(labels),
            'split': split, 'names': names, 'classes': list(SITES), 'baseline': Frozen(),
            'model_config': {}, 'leaf': 1, 'provenance': {}}


class GuardedEstimator:
    """Fails if any validation/test-derived row enters fitting."""
    fits = []

    def __init__(self, data):
        self.data = data

    def fit(self, values, labels):
        size_max = values[:, self.data['names'].index('all_size_max')]
        if (size_max >= 5000).any() or len(values) != len(self.data['split']['train']):
            raise AssertionError('Held-out rows entered adaptive fitting')
        np.testing.assert_array_equal(labels, self.data['labels'][self.data['split']['train']])
        GuardedEstimator.fits.append(len(values))
        return self

    def predict(self, values):
        return np.asarray(['beta'] * len(values))


class ConfigValidation(unittest.TestCase):
    def test_valid_config_expands_expected_settings(self):
        config = runner.load_config(Path(__file__).parents[1] / 'configs/defense-validation.toml')
        settings = runner.expand_settings(config)
        counts = {name: sum(s['strategy'] == name for s in settings) for name in ('jitter', 'slots', 'batch')}
        self.assertEqual(counts, {'jitter': 13, 'slots': 5, 'batch': 13})
        self.assertIn('slots-20ms', [s['id'] for s in settings])
        self.assertEqual([s['id'] for s in settings if s['bound_ms'] == 0 and s['strategy'] == 'jitter'],
                         ['jitter-0ms-s42'])
        self.assertEqual(config['evaluation']['splits'], ['validation'])

    def test_reference_config_parses(self):
        config = runner.load_config(Path(__file__).parents[1] / 'configs/defense-reference.toml')
        self.assertEqual(config['evaluation']['splits'], ['validation', 'test'])

    def test_invalid_configs_fail_with_actionable_messages(self):
        base = {'input': {'root': '.', 'model': 'm.joblib'}, 'evaluation': {},
                'strategies': {'jitter': {'bounds_ms': [0, 5], 'seeds': [42]}}}
        cases = {
            'Unknown strategy': {'strategies': {'padding': {'bounds_ms': [5]}}},
            'nonnegative': {'strategies': {'jitter': {'bounds_ms': [-5], 'seeds': [1]}}},
            'only numbers': {'strategies': {'jitter': {'bounds_ms': ['5'], 'seeds': [1]}}},
            'seeds must be a nonempty': {'strategies': {'batch': {'bounds_ms': [5]}}},
            'only integers': {'strategies': {'jitter': {'bounds_ms': [5], 'seeds': [1.5]}}},
            'deterministic': {'strategies': {'slots': {'bounds_ms': [5], 'seeds': [42, 43]}}},
            'duplicates': {'strategies': {'jitter': {'bounds_ms': [5, 5], 'seeds': [1]}}},
            'already inspected': {'evaluation': {'splits': ['validation', 'test']}},
            'training data is never': {'evaluation': {'splits': ['train']}},
            'unknown top-level': {'extra': 1},
            r'\[input\]\.model': {'input': {'root': '.'}},
            'accepts only': {'strategies': {'jitter': {'bounds_ms': [5], 'seeds': [1], 'scale': 2}}},
        }
        for message, override in cases.items():
            with self.assertRaisesRegex(runner.ConfigError, message, msg=message):
                runner.parse_config({**base, **override})

    def test_missing_config_file(self):
        with self.assertRaisesRegex(runner.ConfigError, 'not found'):
            runner.load_config('does-not-exist.toml')


class Isolation(unittest.TestCase):
    def test_adaptive_fit_uses_only_defended_training_rows_and_test_is_untouched(self):
        data = leak_data()
        seen = []

        def spy(trace, max_delay_ms, seed, source_hash):
            seen.append(source_hash)
            self.assertEqual(set(trace), {'time', 'size', 'direction', 'flow'})
            return jitter_trace(trace, max_delay_ms, seed, source_hash)

        GuardedEstimator.fits = []
        setting = {'id': 'jitter-20ms-s1', 'strategy': 'jitter', 'bound_ms': 20, 'seed': 1,
                   'stochastic': True, 'control': False}
        with patch.dict(runner.STRATEGIES, {'jitter': {'function': spy, 'stochastic': True}}), \
                patch.object(runner, 'forest', side_effect=lambda *a: GuardedEstimator(data)):
            record, visits = runner.evaluate_setting(setting, data, ['validation'])
        self.assertEqual(GuardedEstimator.fits, [len(data['split']['train'])])
        test_hashes = {r['sha256'] for r in data['rows'] if r['split'] == 'test'}
        self.assertFalse(test_hashes & set(seen), 'test traces were transformed without being evaluated')
        self.assertFalse(set(SITES) & set(seen), 'site labels entered scheduling')
        self.assertEqual(record['adaptive_training']['samples'], len(data['split']['train']))
        # Original and defended visits stay in the same split, each exactly once.
        expected = {r['visit_id']: r['split'] for r in data['rows'] if r['split'] == 'validation'}
        self.assertEqual({v['visit_id']: v['split'] for v in visits}, expected)
        self.assertEqual(len(visits), len(expected))
        self.assertEqual(record['splits']['validation']['samples'], len(expected))

    def test_zero_delay_control_must_reproduce_features(self):
        data = leak_data()
        data['matrix'] = data['matrix'] + 1    # stale features no longer match traces
        setting = {'id': 'slots-0ms', 'strategy': 'slots', 'bound_ms': 0, 'seed': None,
                   'stochastic': False, 'control': True}
        with patch.object(runner, 'forest', side_effect=lambda *a: GuardedEstimator(data)):
            with self.assertRaisesRegex(ValueError, 'zero delay does not reproduce'):
                runner.evaluate_setting(setting, data, ['validation'])

    def test_bundle_feature_order_mismatch_is_refused(self):
        names = schema_names()
        model = type('M', (), {'classes_': np.asarray(['a'])})()
        bundle = {'model': model, 'features': [names[1], names[0], *names[2:]], 'classes': ['a'],
                  'extractor_version': VERSION, 'condition': 'baseline', 'accepted_index_sha256': 'x'}
        with self.assertRaisesRegex(ValueError, 'column 0'):
            runner.validate_bundle(bundle, names, {'accepted_index_sha256': 'x'}, ['a'])
        with self.assertRaisesRegex(ValueError, 'frozen baseline'):
            runner.validate_bundle({**bundle, 'features': names, 'condition': {'seed': 1}},
                                   names, {'accepted_index_sha256': 'x'}, ['a'])

    def test_missing_inputs_are_listed(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(FileNotFoundError, 'features.csv') as caught:
                runner.load_inputs(folder, Path(folder) / 'model.joblib')
            self.assertIn('do not rebuild the baseline', str(caught.exception))


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = build_repo(self.folder.name)

    def tearDown(self):
        self.folder.cleanup()

    def test_full_run_outputs_provenance_and_refuses_overwrite(self):
        run_dir = runner.run_evaluation(small_config(), 'smoke', self.root)
        run = json.loads((run_dir / 'run.json').read_text())
        self.assertEqual(run['status'], 'complete')
        self.assertIn('SIMULATION', run['label'])
        for key in ('model_sha256', 'dataset_manifest_sha256', 'features_sha256', 'visits_sha256'):
            self.assertEqual(len(run['inputs'][key]), 64, key)
        self.assertEqual(run['split_counts'], {'train': 18, 'validation': 9, 'test': 9})
        self.assertEqual(set(run['evaluation_splits']), {'validation'})
        self.assertTrue(run['versions']['numpy'] and run['versions']['python'])
        self.assertTrue(all(a['status'] == 'complete' for a in run['attempts']))
        # jitter: 0 ms once + 20 ms x 2 seeds; slots: 0 and 20 ms once each; batch: 20 ms x 1 seed.
        self.assertEqual([a['id'] for a in run['attempts']],
                         ['jitter-0ms-s1', 'jitter-20ms-s1', 'jitter-20ms-s2', 'slots-0ms', 'slots-20ms',
                          'batch-20ms-s1'])
        for name in ('settings.jsonl', 'summary.csv', 'aggregate.csv', 'per_site.csv', 'per_visit.csv',
                     'SUMMARY.md', 'plots/validation-accuracy-vs-delay.svg',
                     'plots/validation-fixed-vs-adaptive.svg', 'plots/validation-per-site-recall-change.svg'):
            self.assertTrue((run_dir / name).is_file(), name)
        records = runner.read_records(run_dir)
        by_id = {r['id']: r for r in records}
        # Zero-delay control reproduces the frozen baseline exactly.
        self.assertEqual(by_id['jitter-0ms-s1']['splits']['validation']['fixed'],
                         by_id['none']['splits']['validation']['fixed'])
        with open(run_dir / 'per_visit.csv', encoding='utf-8') as stream:
            visits = list(csv.DictReader(stream))
        self.assertEqual({v['split'] for v in visits}, {'validation'})
        self.assertEqual(len(visits), 9 * (len(records) - 1))
        with self.assertRaises(FileExistsError):
            runner.run_evaluation(small_config(), 'smoke', self.root)
        # Summaries rebuild from saved outputs without any training.
        with patch.object(runner, 'forest', side_effect=AssertionError('retrained')):
            runner.summarize(run_dir)
        self.assertIn('<svg', (run_dir / 'plots/validation-macro_f1-vs-delay.svg').read_text())

    def test_failed_setting_marks_run_failed_but_records_others(self):
        def broken(trace, max_delay_ms, seed, source_hash):
            if max_delay_ms:
                raise RuntimeError('simulated strategy fault')
            return jitter_trace(trace, max_delay_ms, seed, source_hash)

        with patch.dict(runner.STRATEGIES, {'batch': {'function': broken, 'stochastic': True}}):
            run_dir = runner.run_evaluation(small_config(), 'broken', self.root)
        run = json.loads((run_dir / 'run.json').read_text())
        self.assertEqual(run['status'], 'failed')
        self.assertIn('batch-20ms-s1', run['error'])
        statuses = {a['id']: a['status'] for a in run['attempts']}
        self.assertEqual(statuses['batch-20ms-s1'], 'failed')
        self.assertEqual(statuses['slots-20ms'], 'complete')
        self.assertIn('INCOMPLETE RUN', (run_dir / 'SUMMARY.md').read_text())

    def test_missing_model_fails_before_creating_run(self):
        (self.root / 'models/experiment-v1/baseline.joblib').unlink()
        with self.assertRaises(FileNotFoundError):
            runner.run_evaluation(small_config(), 'nomodel', self.root)
        self.assertFalse((self.root / 'reports/partner-defense/nomodel').exists())

    def test_invalid_run_name(self):
        with self.assertRaisesRegex(ValueError, 'Run name'):
            runner.run_evaluation(small_config(), '../escape', self.root)

    def test_cli_reports_config_errors(self):
        config = Path(self.folder.name) / 'bad.toml'
        config.write_text('[input]\nroot = "."\nmodel = "m.joblib"\n[strategies.padding]\nbounds_ms = [5]\n',
                          encoding='utf-8')
        with patch('sys.stderr') as stderr:
            self.assertEqual(runner.main(['--config', str(config), '--run-name', 'x']), 2)
        self.assertIn('Unknown strategy', ''.join(c.args[0] for c in stderr.write.call_args_list))


class ReferenceComparison(unittest.TestCase):
    def test_matching_and_differing_reference_numbers(self):
        undefended = {'splits': {'test': {'fixed': {'accuracy': 0.9, 'macro_f1': 0.88}}}}
        records = [{'id': 'jitter-100ms-s42', 'strategy': 'jitter', 'bound_ms': 100, 'seed': 42,
                    'status': 'complete', 'splits': {'test': {
                        'fixed': {'accuracy': 0.85, 'macro_f1': 0.8},
                        'adaptive': {'accuracy': 0.87, 'macro_f1': 0.86}}}}]
        reference = {'baseline': {'test': {'accuracy': 0.9, 'macro_f1': 0.88}},
                     'defense': [{'max_delay_ms': 100, 'seed': 42,
                                  'fixed': {'test': {'accuracy': 0.85, 'macro_f1': 0.8}},
                                  'adaptive': {'test': {'accuracy': 0.86, 'macro_f1': 0.86}}}]}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'results.json'
            path.write_text(json.dumps(reference))
            result = runner.compare_reference(path, undefended, records)
            self.assertEqual(len(result['comparisons']), 3)
            self.assertAlmostEqual(result['max_abs_accuracy_difference_pp'], 1.0)
            self.assertFalse(result['exact_match'])
            self.assertEqual(runner.compare_reference(Path(folder) / 'none.json', undefended, records)['status'],
                             'reference results not supplied')


if __name__ == '__main__':
    unittest.main()
