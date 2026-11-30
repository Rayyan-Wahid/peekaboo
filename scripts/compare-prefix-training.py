"""Train on historical full traces plus 5/10-second prefixes; never promote a model."""
import json
from pathlib import Path

import joblib
import numpy as np

from peekaboo.experiment import load_dataset, select_baseline, metrics
from peekaboo.features import load_trace, feature_vector, file_hash, write_json


def prefix(trace, seconds):
    if seconds <= 0:
        raise ValueError('Prefix duration must be positive')
    mask = trace['time'] <= trace['time'][0] + seconds
    return {key: values[mask].copy() for key, values in trace.items()}


def main():
    root = Path(__file__).resolve().parents[1]
    output = root / 'reports/prefix-training/results.json'
    if output.exists():
        raise FileExistsError('Preserve the existing prefix experiment')
    model_path = root / 'models/experiment-v1/baseline.joblib'
    original_hash = file_hash(model_path)
    baseline = joblib.load(model_path)
    folder, manifest, rows, matrix, labels, splits = load_dataset(root)
    names, classes = manifest['features'], sorted(set(labels))
    assert baseline['features'] == names
    train = splits['train']
    validation = splits['validation']
    # Test rows are not used for training, selection, or evaluation.
    vectors, targets, provenance = list(matrix[train]), list(labels[train]), []
    for index in train:
        row = rows[index]
        path = folder / 'traces' / (row['visit_id'] + '.npz')
        metadata = json.loads(path.with_suffix('.json').read_text())
        if file_hash(path) != metadata['trace_sha256']:
            raise ValueError(f'Training trace checksum mismatch: {path}')
        trace = load_trace(path)
        for seconds in (5, 10):
            shortened = prefix(trace, seconds)
            # A completed trace shorter than the cutoff adds no new example.
            if len(shortened['time']) == len(trace['time']):
                continue
            vector = feature_vector(shortened)
            vectors.append([vector[name] for name in names])
            targets.append(labels[index])
            provenance.append(dict(visit_id=row['visit_id'], split='train', seconds=seconds))
    augmented_count = len(vectors)
    values = np.vstack([vectors, matrix[validation]])
    actual = np.concatenate([np.asarray(targets), labels[validation]])
    split = dict(train=np.arange(augmented_count),
                 validation=np.arange(augmented_count, len(values)))
    print(f'Training: {len(train)} original + {len(provenance)} prefixes; '
          f'{len(validation)} unchanged validation visits', flush=True)
    candidate, selection = select_baseline(values, actual, split, manifest['config']['model'], classes)
    summary = dict(model_sha256=original_hash, original_train_samples=len(train),
        augmented_train_samples=augmented_count, prefix_seconds=[5, 10],
        augmentation_provenance=provenance, selection=selection,
        selected_leaf=candidate.min_samples_leaf,
        validation=metrics(labels[validation], candidate.predict(matrix[validation]), classes),
        baseline_validation=metrics(labels[validation], baseline['model'].predict(matrix[validation]), classes),
        sessions=[], historical_test_scored=False, shared_model_replaced=False)
    paths = sorted((root / 'reports').glob('development-v*/results.json'))
    paths += sorted((root / 'reports').glob('repeatability-v*/results.json'))
    identities = set()
    for path in paths:
        report = json.loads(path.read_text())
        if report['model_sha256'] != original_hash:
            raise ValueError('Baseline mismatch')
        outcomes = {r['visit_id']: r for r in report['visits']}
        with np.load(path.with_name('features.npz'), allow_pickle=False) as saved:
            assert list(saved['names']) == names
            fresh, visits = saved['matrix'], list(saved['visit_ids'])
        if len(visits) != report['scored'] or len(set(visits)) != len(visits):
            raise ValueError('Invalid feature identities/count')
        if any(str(v) in identities for v in visits):
            raise ValueError('Repeated visit across sessions')
        identities.update(map(str, visits))
        expected = np.asarray([outcomes[str(v)]['site_id'] for v in visits])
        old = baseline['model'].predict(fresh)
        if any(p != outcomes[str(v)]['result']['prediction'] for v, p in zip(visits, old)):
            raise ValueError('Saved baseline predictions do not reproduce')
        predicted = candidate.predict(fresh)
        result = dict(batch=path.parent.name, scored=len(visits), unscored=report['unscored'],
            baseline_correct=int(np.sum(old == expected)), correct=int(np.sum(predicted == expected)),
            fixed_errors=int(np.sum((old != expected) & (predicted == expected))),
            new_errors=int(np.sum((old == expected) & (predicted != expected))))
        print(json.dumps(result), flush=True)
        result['predictions'] = [dict(visit_id=str(v), actual=str(a), predicted=str(p))
                                 for v, a, p in zip(visits, expected, predicted)]
        summary['sessions'].append(result)
    if file_hash(model_path) != original_hash:
        raise RuntimeError('Frozen baseline changed')
    summary['limitations'] = [
        'Exploratory development/validation reuse; independent final evaluation required.',
        'Time truncation simulates an early stop, not network slowing or missing arbitrary resources.',
        'Correlated prefixes are training augmentation, not independent collected visits.',
        'Original and prefix examples receive equal per-row weight; sites may gain unequal prefix counts.',
        'No candidate artifact saved or promoted; frozen partner inputs unchanged.']
    write_json(output, summary)
    print(json.dumps({'validation_accuracy': summary['validation']['accuracy'],
                      'baseline_validation_accuracy': summary['baseline_validation']['accuracy']}))


if __name__ == '__main__':
    main()
