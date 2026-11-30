"""Evaluate a frozen baseline pair only on new post-freeze captures."""
import json
from datetime import datetime
from pathlib import Path

from peekaboo.development import evaluate
from peekaboo.features import file_hash, write_json


def validate_new_visit(row, protocol):
    if row['visit_id'] in protocol['excluded_visit_ids']:
        raise ValueError('Previously inspected visit cannot be prospective')
    if row['session_id'] in protocol['excluded_session_ids']:
        raise ValueError('Previously inspected session cannot be prospective')
    if datetime.fromisoformat(row['started_utc']) <= datetime.fromisoformat(protocol['frozen_utc']):
        raise ValueError('Capture predates candidate freeze')


def paired_counts(left, right):
    old = {r['visit_id']: r for r in left['visits']}
    new = {r['visit_id']: r for r in right['visits']}
    if old.keys() != new.keys():
        raise ValueError('Models evaluated different visit sets')
    common = [v for v in old if 'result' in old[v] and 'result' in new[v]]
    return dict(attempted=len(old), paired_scored=len(common),
        excluded_from_paired=len(old) - len(common),
        baseline_correct=sum(old[v]['correct'] for v in common),
        candidate_correct=sum(new[v]['correct'] for v in common),
        fixed_errors=sum(not old[v]['correct'] and new[v]['correct'] for v in common),
        new_errors=sum(old[v]['correct'] and not new[v]['correct'] for v in common))


def main():
    root = Path(__file__).resolve().parents[1]
    frozen = root / 'models/session-candidate-v1'
    protocol_path = frozen / 'protocol.json'
    protocol = json.loads(protocol_path.read_text())
    models = {'baseline': root / 'models/experiment-v1/baseline.joblib',
              'candidate': frozen / 'baseline.joblib'}
    for name, path in models.items():
        if file_hash(path) != protocol[name + '_sha256']:
            raise ValueError(f'Frozen {name} changed')
    folder = root / 'data/development' / protocol['batch']
    purpose = json.loads((folder / 'purpose.json').read_text())
    if purpose.get('comparison_protocol_sha256') != file_hash(protocol_path):
        raise ValueError('Capture was not declared for this frozen comparison')
    for key in ('seed', 'visits_per_site', 'window_seconds', 'planned_sites'):
        if purpose[key] != protocol[key]:
            raise ValueError(f'Capture plan mismatch: {key}')
    for manifest in folder.glob('*/manifest.jsonl'):
        for row in map(json.loads, manifest.read_text().splitlines()):
            validate_new_visit(row, protocol)
    output = root / 'reports' / protocol['batch']
    if output.exists():
        raise FileExistsError('Preserve existing prospective output; do not rerun blindly')
    reports = {name: evaluate(folder, path, output / (name + '.json'))
               for name, path in models.items()}
    result = paired_counts(reports['baseline'], reports['candidate'])
    result.update(protocol_sha256=file_hash(protocol_path),
        planned_coverage_verified=reports['baseline']['planned_coverage_verified'],
        screenshot_review='pending', automatic_promotion=False,
        scope=protocol['purpose'])
    write_json(output / 'comparison.json', result)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
