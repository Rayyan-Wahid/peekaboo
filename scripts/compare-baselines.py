"""Compare feature families on validation only; never replace the shared model."""
import json
from pathlib import Path

import numpy as np

from peekaboo.experiment import load_dataset, select_baseline, metrics
from peekaboo.features import write_json


def main():
    root = Path(__file__).resolve().parents[1]
    output = root / 'reports/baseline-development/feature-comparison.json'
    if output.exists():
        raise FileExistsError('Preserve the existing comparison before starting another experiment')
    _, manifest, _, matrix, labels, splits = load_dataset(root)
    # Remove historical test rows before any candidate training or scoring.
    train, validation = splits['train'], splits['validation']
    indices = np.concatenate([train, validation])
    matrix, labels = matrix[indices], labels[indices]
    split = {'train': np.arange(len(train)),
             'validation': np.arange(len(train), len(indices))}
    names = manifest['features']
    families = {
        'all_features': list(range(len(names))),
        'without_outgoing_size_statistics': [i for i, n in enumerate(names) if not n.startswith('out_size_')],
        'without_timing': [i for i, n in enumerate(names) if 'iat' not in n and 'duration' not in n],
        'without_bursts': [i for i, n in enumerate(names) if 'burst' not in n],
    }
    results = []
    for family, columns in families.items():
        values = matrix[:, columns]
        model, candidates = select_baseline(values, labels, split, manifest['config']['model'], sorted(set(labels)))
        result = {'family': family, 'feature_count': len(columns), 'selection': candidates,
                  'selected_leaf': model.min_samples_leaf,
                  'validation': metrics(labels[split['validation']],
                      model.predict(values[split['validation']]), sorted(set(labels)))}
        results.append(result)
        print(json.dumps({'family': family, 'accuracy': result['validation']['accuracy'],
                          'macro_f1': result['validation']['macro_f1']}), flush=True)
    write_json(output, {'purpose': 'Exploratory validation-only feature ablation',
        'accepted_index_sha256': manifest['accepted_index_sha256'],
        'train_samples': len(train), 'validation_samples': len(validation),
        'test_scored': False, 'shared_model_replaced': False, 'results': results,
        'limitations': ['Design was motivated by an already observed fresh-visit failure.',
                       'Validation reuse is exploratory; improvement needs independent confirmation.',
                       'Feature removal does not identify the cause of distribution shift.']})


if __name__ == '__main__':
    main()
