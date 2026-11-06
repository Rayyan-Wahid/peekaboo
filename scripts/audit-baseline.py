"""Audit the frozen classifier and collection settings without fitting a model."""
import json
from pathlib import Path

import joblib
import numpy as np

from peekaboo.experiment import load_dataset, metrics
from peekaboo.features import file_hash, write_json


def main():
    root = Path(__file__).resolve().parents[1]
    _, manifest, rows, matrix, labels, splits = load_dataset(root)
    model_path = root / 'models/experiment-v1/baseline.joblib'
    before = file_hash(model_path)
    bundle = joblib.load(model_path)
    assert bundle['features'] == manifest['features'], 'Feature order differs'
    assert bundle['accepted_index_sha256'] == manifest['accepted_index_sha256']
    report = {'model_sha256': before, 'fitting_performed': False, 'splits': {}}
    for name in ('validation', 'test'):
        indices = splits[name]
        scores = bundle['model'].predict_proba(matrix[indices])
        predictions = bundle['model'].classes_[scores.argmax(axis=1)]
        correct = predictions == labels[indices]
        maxima = scores.max(axis=1)
        report['splits'][name] = {
            'metrics': metrics(labels[indices], predictions, bundle['classes']),
            'correct_score_median': float(np.median(maxima[correct])) if correct.any() else None,
            'incorrect_score_median': float(np.median(maxima[~correct])) if (~correct).any() else None,
            'errors': [{'visit_id': rows[int(i)]['visit_id'], 'actual': str(labels[i]),
                        'predicted': str(pred), 'forest_score': float(score)}
                       for i, pred, score, ok in zip(indices, predictions, maxima, correct) if not ok]}
    fresh = json.loads((root / 'reports/fresh-demo/latest.json').read_text())
    session = json.loads((Path(fresh['session']) / 'session.json').read_text())
    fields = ('interface', 'seconds', 'scope', 'collector_revision', 'cache_policy', 'dumpcap_version')
    comparisons = []
    for session_id in sorted({r['session_id'] for r in rows}):
        old = json.loads((root / 'data/raw' / session_id / 'session.json').read_text())
        comparisons.append({'session_id': session_id, 'differences': {
            key: {'historical': old.get(key), 'fresh': session.get(key)}
            for key in fields if old.get(key) != session.get(key)}})
    report['collection_comparison'] = comparisons
    report['fresh_visit'] = {'visit_id': fresh['visit_id'], 'actual': fresh['site_id'],
        'prediction': fresh['result']['prediction'],
        'forest_score': fresh['result']['top_three'][0]['forest_score'],
        'quality_errors': fresh['quality_errors']}
    report['limitations'] = [
        'Forest scores are not calibrated probabilities; this audit sets no rejection threshold.',
        'Historical test results were already inspected and are descriptive only.',
        'Matching recorded collection settings does not establish identical network or website behavior.',
        'One fresh visit cannot estimate future accuracy or establish a cause of failure.']
    assert before == file_hash(model_path), 'Frozen model changed during audit'
    output = root / 'reports/baseline-audit/results.json'
    write_json(output, report)
    print(json.dumps({'report': str(output), 'splits': {
        name: {'accuracy': result['metrics']['accuracy'], 'errors': len(result['errors']),
               'incorrect_score_median': result['incorrect_score_median']}
        for name, result in report['splits'].items()},
        'sessions_checked': len(comparisons),
        'sessions_with_setting_differences': sum(bool(x['differences']) for x in comparisons)}, indent=2))


if __name__ == '__main__':
    main()
