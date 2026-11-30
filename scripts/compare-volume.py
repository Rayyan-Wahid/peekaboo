"""Exploratory volume ablations, trained only on historical training data."""
import json
from pathlib import Path

import joblib
import numpy as np

from peekaboo.experiment import load_dataset, select_baseline, metrics
from peekaboo.features import file_hash, write_json


def families(names):
    totals = {f'{direction}_{suffix}' for direction in ('all', 'in', 'out')
              for suffix in ('packets', 'bytes', 'bursts')}
    return {
        'without_absolute_totals': [i for i, name in enumerate(names) if name not in totals],
        'size_distributions_and_direction_fractions': [i for i, name in enumerate(names)
            if '_size_' in name or name in ('out_packet_fraction', 'out_byte_fraction')],
    }


def main():
    root = Path(__file__).resolve().parents[1]
    output = root / 'reports/volume-comparison/results.json'
    if output.exists():
        raise FileExistsError('Preserve the existing exploratory results')
    baseline_path = root / 'models/experiment-v1/baseline.joblib'
    original_hash = file_hash(baseline_path)
    bundle = joblib.load(baseline_path)
    _, manifest, _, matrix, labels, splits = load_dataset(root)
    names = manifest['features']
    assert names == bundle['features']
    # Remove test rows before any candidate fitting or evaluation.
    indices = np.concatenate([splits['train'], splits['validation']])
    matrix, labels = matrix[indices], labels[indices]
    split = {'train': np.arange(len(splits['train'])),
             'validation': np.arange(len(splits['train']), len(indices))}
    classes = sorted(set(labels))
    batches, identities = [], set()
    paths = sorted((root / 'reports').glob('development-v*/results.json'))
    paths += sorted((root / 'reports').glob('repeatability-v*/results.json'))
    for path in paths:
        report = json.loads(path.read_text())
        if report['model_sha256'] != original_hash:
            raise ValueError('Baseline hash mismatch')
        outcomes = {row['visit_id']: row for row in report['visits']}
        with np.load(path.with_name('features.npz'), allow_pickle=False) as saved:
            assert list(saved['names']) == names
            fresh, visits = saved['matrix'].copy(), list(saved['visit_ids'])
        if len(visits) != report['scored'] or any(str(v) in identities for v in visits):
            raise ValueError('Duplicate visits or incorrect scored count')
        identities.update(map(str, visits))
        actual = np.asarray([outcomes[str(v)]['site_id'] for v in visits])
        reproduced = bundle['model'].predict(fresh)
        if any(p != outcomes[str(v)]['result']['prediction'] for v, p in zip(visits, reproduced)):
            raise ValueError('Cached features do not reproduce saved predictions')
        batches.append((path.parent.name, report, fresh, visits, actual, reproduced))
    candidates = [('frozen_baseline', list(range(len(names))), bundle['model'], [])]
    for name, columns in families(names).items():
        model, selection = select_baseline(matrix[:, columns], labels, split,
                                          manifest['config']['model'], classes)
        candidates.append((name, columns, model, selection))
    results = []
    for name, columns, model, selection in candidates:
        sessions = []
        for batch, report, fresh, visits, actual, baseline in batches:
            predicted = model.predict(fresh[:, columns])
            correct = int(np.sum(actual == predicted))
            sessions.append(dict(batch=batch, correct=correct, scored=len(actual),
                unscored=report['unscored'], accuracy=correct / len(actual),
                fixed_errors=int(np.sum((baseline != actual) & (predicted == actual))),
                new_errors=int(np.sum((baseline == actual) & (predicted != actual))),
                predictions=[dict(visit_id=str(v), actual=str(a), predicted=str(p))
                             for v, a, p in zip(visits, actual, predicted)]))
        validation = metrics(labels[split['validation']],
            model.predict(matrix[split['validation']][:, columns]), classes)
        result = dict(family=name, features=[names[i] for i in columns],
                      selected_leaf=model.min_samples_leaf, selection=selection,
                      validation=validation, sessions=sessions)
        results.append(result)
        print(json.dumps({'family': name, 'validation_accuracy': validation['accuracy'],
                          'sessions': [{k: s[k] for k in ('batch', 'correct', 'scored',
                                                         'fixed_errors', 'new_errors')}
                                       for s in sessions]}), flush=True)
    if file_hash(baseline_path) != original_hash:
        raise RuntimeError('Frozen model changed')
    write_json(output, dict(model_sha256=original_hash, results=results,
        train_samples=len(split['train']), validation_samples=len(split['validation']),
        historical_test_scored=False, shared_model_replaced=False,
        limitations=['Exploratory design motivated by already inspected development errors.',
                     'Leaf size selected on historical validation only; no development fitting.',
                     'Each session scored separately; targeted repeats are not representative.',
                     'Removing totals does not guarantee invariance to traffic volume.',
                     'No candidate model saved or promoted; independent final evaluation still needed.']))


if __name__ == '__main__':
    main()
