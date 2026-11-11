"""Audit all four development sessions and reproduce saved predictions from features."""
import json
from pathlib import Path

import joblib
import numpy as np

from peekaboo.development import summarize_batches
from peekaboo.features import file_hash, write_json


def main():
    root = Path(__file__).resolve().parents[1]
    model_path = root / 'models/experiment-v1/baseline.joblib'
    bundle = joblib.load(model_path)
    reports, sessions, paired = [], [], {}
    for number in range(1, 5):
        batch = f'development-v{number}'
        folder = root / 'reports' / batch
        report = json.loads((folder / 'results.json').read_text())
        assert report['model_sha256'] == file_hash(model_path)
        by_id = {visit['visit_id']: visit for visit in report['visits']}
        with np.load(folder / 'features.npz', allow_pickle=False) as saved:
            assert list(saved['names']) == bundle['features']
            predicted = bundle['model'].predict(saved['matrix'])
            assert all(by_id[str(visit)]['result']['prediction'] == prediction
                       for visit, prediction in zip(saved['visit_ids'], predicted))
            assert len(predicted) == report['scored']
        raw = []
        for manifest in sorted((root / 'data/development' / batch).glob('*/manifest.jsonl')):
            assert file_hash(manifest) == report['manifest_sha256'][str(manifest.relative_to(root / 'data/development' / batch))]
            raw.extend(json.loads(line) for line in manifest.read_text().splitlines())
        drift = json.loads((folder / 'drift.json').read_text())
        for row in drift['visits']:
            paired.setdefault(row['site_id'], []).append({'batch': batch,
                'correct': row['correct'], 'features': {key: value['fresh']
                                                      for key, value in row['features'].items()}})
        sessions.append({'batch': batch,
            **{key: report[key] for key in ('attempted', 'scored', 'correct', 'unscored', 'accuracy_on_scored')},
            'browser_versions': sorted({row.get('browser_version', 'missing') for row in raw}),
            'outside_training_range_counts': drift['outside_training_range_counts'],
            'errors': [row for row in report['visits'] if row.get('correct') is False],
            'unscored_visits': [{'site': row['site_id'], 'reasons': row.get('review_reasons', [])}
                                for row in raw if row['status'] != 'candidate']})
        reports.append(report)
    result = {'all_batches': summarize_batches(reports), 'later_batches': summarize_batches(reports[1:]),
              'sessions': sessions, 'paired_sites': paired, 'cached_predictions_reproduced': True,
              'conclusion': 'Accuracy varies by session; these observations do not establish a causal explanation.',
              'limits': 'Development data only. Later batches were requested after inspecting the first; report all batches.'}
    write_json(root / 'reports/development-comparison/results.json', result)
    print(json.dumps({key: result[key] for key in ('all_batches', 'later_batches', 'cached_predictions_reproduced')}, indent=2))


if __name__ == '__main__':
    main()
