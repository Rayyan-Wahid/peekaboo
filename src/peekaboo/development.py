"""Evaluate separately collected development sessions without changing training data."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess

from .experiment import predict_capture
from .features import file_hash, write_json


def summarize_batches(reports):
    """Pool visit counts, not percentages; keep incompatible models separate."""
    if len({report['model_sha256'] for report in reports}) > 1:
        raise ValueError('Cannot pool results from different models')
    identities = [visit['visit_id'] for report in reports for visit in report['visits']]
    if len(set(identities)) != len(identities):
        raise ValueError('Duplicate visits across development reports')
    totals = {key: sum(report[key] for report in reports)
              for key in ('attempted', 'scored', 'unscored', 'correct')}
    totals['accuracy_on_scored'] = totals['correct'] / totals['scored'] if totals['scored'] else None
    return totals


def check_visit(session, row):
    errors = []
    capture = (session / row['capture']).resolve()
    capture.relative_to(session.resolve())
    if row.get('status') != 'candidate':
        errors.append('Collection status is not candidate')
    if row.get('review_reasons'):
        errors.append('Collection has review flags')
    if not capture.is_file() or file_hash(capture) != row.get('sha256'):
        errors.append('Missing capture or checksum mismatch')
    log = capture.with_suffix('.capture.log')
    drops = re.search(r'Packets received/dropped on interface .*?:\s*(\d+)/(\d+)',
                      log.read_text(errors='replace') if log.exists() else '')
    if not drops or int(drops.group(2)):
        errors.append('Capture drop count is missing or nonzero')
    screenshot = capture.with_suffix('.png')
    if not screenshot.is_file() or not screenshot.stat().st_size:
        errors.append('Screenshot missing')
    return capture, errors


def evaluate(folder, model, output):
    folder, model, output = Path(folder).resolve(), Path(model).resolve(), Path(output).resolve()
    role = json.loads((folder / 'purpose.json').read_text())
    if role.get('role') != 'development':
        raise ValueError('Only explicitly designated development data may be scored here')
    if output.exists():
        raise FileExistsError('Preserve the existing evaluation; choose a new output path')
    manifests = sorted(folder.glob('*/manifest.jsonl'))
    if not manifests:
        raise ValueError('No completed collection manifests found')
    identities, outcomes = set(), []
    model_hash = file_hash(model)
    for manifest in manifests:
        for line in manifest.read_text().splitlines():
            row = json.loads(line)
            if row['visit_id'] in identities:
                raise ValueError('Duplicate visit identity across sessions')
            identities.add(row['visit_id'])
            outcome = {'visit_id': row['visit_id'], 'site_id': row['site_id'],
                       'session_id': row['session_id'], 'visual_review': 'pending'}
            try:
                capture, errors = check_visit(manifest.parent, row)
                outcome['quality_errors'] = errors
                if not errors:
                    outcome['result'] = predict_capture(capture, row['proxy_port'], model)
                    outcome['correct'] = outcome['result']['prediction'] == row['site_id']
            except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as error:
                outcome['quality_errors'] = [f'{type(error).__name__}: {error}']
            outcomes.append(outcome)
    scored = [row for row in outcomes if 'result' in row]
    correct = sum(row['correct'] for row in scored)
    attempted_sites = Counter(row['site_id'] for row in outcomes)
    planned = role.get('planned_sites', [])
    missing = [site for site in planned if attempted_sites[site] < role.get('visits_per_site', 1)]
    report = {'role': 'development', 'model_sha256': model_hash,
              'purpose': role, 'missing_planned_sites': missing,
              'planned_coverage_verified': bool(planned) and not missing,
              'manifest_sha256': {str(path.relative_to(folder)): file_hash(path) for path in manifests},
              'attempted': len(outcomes), 'scored': len(scored),
              'unscored': len(outcomes) - len(scored), 'correct': correct,
              'accuracy_on_scored': correct / len(scored) if scored else None,
              'attempts_per_site': dict(Counter(row['site_id'] for row in outcomes)),
              'scored_per_site': dict(Counter(row['site_id'] for row in scored)),
              'visual_review': 'pending', 'visits': outcomes,
              'limitations': ['Development data, not an independent final test.',
                              'Automated quality checks do not replace screenshot review.',
                              'Failed/unscored visits remain in the attempted count.']}
    if file_hash(model) != model_hash:
        raise RuntimeError('Model changed during evaluation')
    write_json(output, report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', type=Path, required=True)
    parser.add_argument('--model', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.folder, args.model, args.output)
    print(json.dumps({key: report[key] for key in
                     ('attempted', 'scored', 'unscored', 'correct', 'accuracy_on_scored')}))


if __name__ == '__main__':
    main()
