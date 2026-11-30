"""Freeze a separate baseline candidate before collecting a prospective pilot."""
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np

from peekaboo.experiment import load_dataset, forest
from peekaboo.features import file_hash, write_json


def main():
    root = Path(__file__).resolve().parents[1]
    destination = root / 'models/session-candidate-v1'
    if destination.exists():
        raise FileExistsError('Candidate already exists; never silently refit it')
    baseline_path = root / 'models/experiment-v1/baseline.joblib'
    baseline_hash = file_hash(baseline_path)
    bundle = joblib.load(baseline_path)
    _, metadata, rows, matrix, labels, splits = load_dataset(root)
    assert bundle['features'] == metadata['features']
    train = splits['train']
    matrices, targets = [matrix[train]], [labels[train]]
    train_ids = [rows[i]['visit_id'] for i in train]
    sources = []
    for number in range(1, 5):
        batch = f'development-v{number}'
        report_path = root / 'reports' / batch / 'results.json'
        feature_path = report_path.with_name('features.npz')
        report = json.loads(report_path.read_text())
        assert report['model_sha256'] == baseline_hash
        by_id = {row['visit_id']: row for row in report['visits']}
        for relative, checksum in report['manifest_sha256'].items():
            assert file_hash(root / 'data/development' / batch / relative) == checksum
        with np.load(feature_path, allow_pickle=False) as saved:
            assert list(saved['names']) == bundle['features']
            fresh, identities = saved['matrix'].copy(), list(map(str, saved['visit_ids']))
        assert len(identities) == report['scored']
        predicted = bundle['model'].predict(fresh)
        assert list(predicted) == [by_id[v]['result']['prediction'] for v in identities]
        train_ids.extend(identities)
        matrices.append(fresh)
        targets.append(np.asarray([by_id[v]['site_id'] for v in identities]))
        sources.append(dict(batch=batch, features_sha256=file_hash(feature_path),
                            report_sha256=file_hash(report_path), samples=len(identities)))
    if len(train_ids) != len(set(train_ids)):
        raise ValueError('Duplicate training visit')
    # Exclude every previously inspected capture, including failed/aborted runs.
    seen_ids = {r['visit_id'] for r in rows}
    seen_sessions = {r['session_id'] for r in rows}
    for path in (root / 'data/development').glob('*/*/manifest.jsonl'):
        for row in map(json.loads, path.read_text().splitlines()):
            seen_ids.add(row['visit_id'])
            seen_sessions.add(row['session_id'])
    model = forest(metadata['config']['model'], bundle['model'].min_samples_leaf)
    model.fit(np.vstack(matrices), np.concatenate(targets))
    candidate = dict(bundle, model=model, candidate_name='session-candidate-v1',
                     training_visit_ids=train_ids, added_training_sources=sources)
    if file_hash(baseline_path) != baseline_hash:
        raise RuntimeError('Original model changed')
    destination.mkdir()
    model_path = destination / 'baseline.joblib'
    joblib.dump(candidate, model_path)
    protocol = dict(frozen_utc=datetime.now(timezone.utc).isoformat(),
        baseline_sha256=baseline_hash, candidate_sha256=file_hash(model_path),
        candidate_name='session-candidate-v1', training_samples=len(train_ids),
        historical_training_samples=len(train), added_training_sources=sources,
        historical_features_sha256=metadata['features_sha256'],
        training_visit_ids=train_ids, excluded_visit_ids=sorted(seen_ids),
        excluded_session_ids=sorted(seen_sessions), model_config=metadata['config']['model'],
        fixed_leaf=model.min_samples_leaf, sites_sha256=file_hash(root / 'configs/sites.csv'),
        planned_sites=[r['site_id'] for r in csv.DictReader((root / 'configs/sites.csv').open())],
        batch='prospective-v1', seed=1313, visits_per_site=1, window_seconds=20,
        purpose='Prospective baseline pilot, not final joint defense evaluation',
        decision='Report paired correct counts, fixes and regressions; no automatic promotion.',
        limits=['One visit per site cannot establish robustness across sessions.',
                'Shared partner baseline stays unchanged regardless of this pilot result.'])
    write_json(destination / 'protocol.json', protocol)
    print(json.dumps({key: protocol[key] for key in
                     ('candidate_name', 'training_samples', 'frozen_utc', 'candidate_sha256')}))


if __name__ == '__main__':
    main()
