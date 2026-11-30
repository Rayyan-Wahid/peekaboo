"""Exploratory leave-one-development-session-out training; baseline stays frozen."""
import json
from pathlib import Path

import joblib
import numpy as np

from peekaboo.experiment import load_dataset, forest
from peekaboo.features import file_hash, write_json


def assert_disjoint(training, evaluation):
    for key in ('visit_ids', 'session_ids'):
        if set(training[key]) & set(evaluation[key]):
            raise ValueError(f'Training/evaluation overlap: {key}')


def main():
    root = Path(__file__).resolve().parents[1]
    output = root / 'reports/session-diversity/results.json'
    if output.exists():
        raise FileExistsError('Preserve existing session-diversity results')
    model_path = root / 'models/experiment-v1/baseline.joblib'
    before = file_hash(model_path)
    baseline = joblib.load(model_path)
    _, metadata, rows, matrix, labels, splits = load_dataset(root)
    historical = splits['train']
    historical_ids = dict(visit_ids=[rows[i]['visit_id'] for i in historical],
                          session_ids=[rows[i]['session_id'] for i in historical])
    batches = {}
    paths = sorted((root / 'reports').glob('development-v*/results.json'))
    paths += sorted((root / 'reports').glob('repeatability-v*/results.json'))
    for path in paths:
        report = json.loads(path.read_text())
        assert report['model_sha256'] == before
        outcomes = {r['visit_id']: r for r in report['visits']}
        with np.load(path.with_name('features.npz'), allow_pickle=False) as saved:
            assert list(saved['names']) == metadata['features'] == baseline['features']
            fresh, visits = saved['matrix'].copy(), list(map(str, saved['visit_ids']))
        if len(visits) != report['scored'] or len(set(visits)) != len(visits):
            raise ValueError('Invalid scored identities')
        actual = np.asarray([outcomes[v]['site_id'] for v in visits])
        original = baseline['model'].predict(fresh)
        assert list(original) == [outcomes[v]['result']['prediction'] for v in visits]
        batches[path.parent.name] = dict(matrix=fresh, labels=actual, baseline=original,
            visit_ids=visits, session_ids=[outcomes[v]['session_id'] for v in visits],
            unscored=report['unscored'])
    balanced = [name for name in batches if name.startswith('development-')]
    if len(balanced) < 2:
        raise ValueError('Need multiple development sessions')
    folds = []
    for held_out in balanced:
        sources = [name for name in balanced if name != held_out]
        training_ids = {key: historical_ids[key] + sum([batches[s][key] for s in sources], [])
                        for key in ('visit_ids', 'session_ids')}
        train_x = np.vstack([matrix[historical]] + [batches[s]['matrix'] for s in sources])
        train_y = np.concatenate([labels[historical]] + [batches[s]['labels'] for s in sources])
        model = forest(metadata['config']['model'], baseline['model'].min_samples_leaf)
        evaluation = [held_out] + [name for name in batches if name.startswith('repeatability-')]
        for name in evaluation:
            assert_disjoint(training_ids, batches[name])
        model.fit(train_x, train_y)
        results = []
        for name in evaluation:
            batch = batches[name]
            predicted = model.predict(batch['matrix'])
            actual, old = batch['labels'], batch['baseline']
            result = dict(batch=name, scored=len(actual), unscored=batch['unscored'],
                correct=int(np.sum(predicted == actual)), baseline_correct=int(np.sum(old == actual)),
                fixed_errors=int(np.sum((old != actual) & (predicted == actual))),
                new_errors=int(np.sum((old == actual) & (predicted != actual))))
            print(json.dumps(dict(held_out=held_out, **result)), flush=True)
            result['predictions'] = [dict(visit_id=v, actual=str(a), predicted=str(p))
                                    for v, a, p in zip(batch['visit_ids'], actual, predicted)]
            results.append(result)
        folds.append(dict(held_out=held_out, added_training_batches=sources,
                          train_samples=len(train_y), training_visit_ids=training_ids['visit_ids'],
                          evaluations=results))
    if file_hash(model_path) != before:
        raise RuntimeError('Baseline changed')
    write_json(output, dict(model_sha256=before, historical_train_samples=len(historical),
        fixed_min_samples_leaf=baseline['model'].min_samples_leaf, folds=folds,
        shared_model_replaced=False, historical_test_scored=False,
        limitations=['Development data is repurposed for exploratory cross-validation only.',
                     'Every evaluation session and visit is excluded from its candidate training.',
                     'Historical validation/test rows are excluded; model settings remain fixed.',
                     'Targeted visits are reused across candidates: do not pool as independent samples.',
                     'More training samples and more sessions change together; effects are not separated.',
                     'No model saved or promoted. A prospective frozen final evaluation is still required.']))


if __name__ == '__main__':
    main()
