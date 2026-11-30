"""Validate the reserved output and write per-session accuracy from saved predictions."""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path


def summarize(run_dir):
    run = json.loads((run_dir / 'run.json').read_text(encoding='utf-8'))
    if run['status'] != 'complete' or len(run['attempts']) != 31:
        raise ValueError('Expected a complete 31-setting run')
    ledger = run['inputs']['reserved_attempts']
    eligible = {row['visit_id']: row for row in ledger if row['status'] == 'candidate'}
    if len(ledger) != 60 or len(eligible) != 59 or run['split_counts']['train'] != 448:
        raise ValueError('Unexpected reserved or training visit counts')

    settings = defaultdict(dict)
    with (run_dir / 'per_visit.csv').open(encoding='utf-8', newline='') as file:
        for row in csv.DictReader(file):
            setting, visit = row['setting_id'], row['visit_id']
            if (row['split'] != 'reserved' or visit in settings[setting]
                    or row['actual'] != eligible[visit]['site_id']):
                raise ValueError(f'Mismatched or duplicate prediction for {setting}, {visit}')
            settings[setting][visit] = row
    if set(settings) != {setting['id'] for setting in run['attempts']}:
        raise ValueError('Prediction settings do not match the run manifest')

    session_ids = sorted({row['session_id'] for row in ledger})
    result = []
    for setting, predictions in settings.items():
        if predictions.keys() != eligible.keys():
            raise ValueError(f'Incomplete paired predictions for {setting}')
        for session in session_ids:
            visits = [row for row in ledger if row['session_id'] == session]
            rows = [predictions[row['visit_id']] for row in visits if row['visit_id'] in predictions]
            result.append({
                'setting_id': setting,
                'session_id': session,
                'attempted': len(visits),
                'scored': len(rows),
                'unscored': len(visits) - len(rows),
                **{f'{model}_correct': sum(row[f'{model}_prediction'] == row['actual'] for row in rows)
                   for model in ('undefended', 'fixed', 'adaptive')},
            })

    output = run_dir / 'per_session.csv'
    with output.open('w', encoding='utf-8', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=list(result[0]))
        writer.writeheader()
        writer.writerows(result)
    print(f'Verified {len(settings)} settings, each with {len(eligible)} paired predictions')
    print(output)


if __name__ == '__main__':
    summarize(Path(sys.argv[1]))
