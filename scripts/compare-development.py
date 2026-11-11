"""Score previously explored feature families on development data, without fitting it."""
import json
from pathlib import Path

import numpy as np

from peekaboo.experiment import load_dataset, select_baseline, metrics
from peekaboo.features import write_json


def main():
    root = Path(__file__).resolve().parents[1]
    if (root / 'reports/development-v1/feature-comparison.json').exists():
        raise FileExistsError('Preserve the existing development comparison')
    _, manifest, _, matrix, labels, split = load_dataset(root)
    report = json.loads((root / 'reports/development-v1/results.json').read_text())
    by_id = {row['visit_id']: row for row in report['visits']}
    with np.load(root / 'reports/development-v1/features.npz', allow_pickle=False) as saved:
        fresh, identities = saved['matrix'], saved['visit_ids']
        assert list(saved['names']) == manifest['features']
    actual = np.asarray([by_id[str(visit)]['site_id'] for visit in identities])
    names = manifest['features']
    families = {
        'all_features': list(range(len(names))),
        'without_outgoing_size_statistics': [i for i, n in enumerate(names) if not n.startswith('out_size_')],
        'without_timing': [i for i, n in enumerate(names) if 'iat' not in n and 'duration' not in n],
        'without_bursts': [i for i, n in enumerate(names) if 'burst' not in n]}
    indices = np.concatenate([split['train'], split['validation']])
    train_count = len(split['train'])
    matrix, labels = matrix[indices], labels[indices]
    development_split = {'train': np.arange(train_count), 'validation': np.arange(train_count, len(indices))}
    results = []
    for name, columns in families.items():
        model, _ = select_baseline(matrix[:, columns], labels, development_split,
                                   manifest['config']['model'], sorted(set(labels)))
        predicted = model.predict(fresh[:, columns])
        outcome = {'family': name, 'metrics': metrics(actual, predicted, sorted(set(labels))),
                   'predictions': [{'visit_id': str(visit), 'actual': str(a), 'predicted': str(p)}
                                   for visit, a, p in zip(identities, actual, predicted)]}
        results.append(outcome)
        print(json.dumps({'family': name, 'correct': int(np.sum(actual == predicted)),
                          'scored': len(actual)}), flush=True)
    write_json(root / 'reports/development-v1/feature-comparison.json', {
        'fitting_data': 'Historical training only; leaf selection on historical validation only',
        'shared_model_replaced': False, 'results': results,
        'limitations': ['Exploratory development comparison; not independent final evaluation.',
                       'One visit per scored site; no reliable per-site accuracy estimate.']})


if __name__ == '__main__':
    main()
