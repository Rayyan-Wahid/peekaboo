"""Describe loading conditions without treating navigation timings as causal measurements."""
import json
import statistics
from pathlib import Path

from peekaboo.features import file_hash, write_json


def timing(navigation, end, start=None):
    finish = navigation.get(end)
    begin = navigation.get(start) if start else 0
    # Zero end timestamps mean the event was not recorded/completed, not zero latency.
    if not isinstance(finish, (int, float)) or finish <= 0:
        return None
    if not isinstance(begin, (int, float)) or finish < begin:
        return None
    return finish - begin


def summarize(rows):
    result = {'visits': len(rows)}
    for key in ('request_to_first_byte_ms', 'response_transfer_ms', 'load_event_ms',
                'all_packets', 'out_packets', 'proxy_error_count'):
        values = [r[key] for r in rows if r.get(key) is not None]
        result[key] = {'observed': len(values),
                       'median': statistics.median(values) if values else None}
    result['ready_complete'] = sum(r['ready_state'] == 'complete' for r in rows)
    result['load_event_missing'] = sum(r['load_event_ms'] is None for r in rows)
    return result


def main():
    root = Path(__file__).resolve().parents[1]
    model_hash = file_hash(root / 'models/experiment-v1/baseline.joblib')
    rows, batches, incomplete = [], [], []
    identities = set()
    folders = sorted((root / 'data/development').glob('*-v*'))
    for folder in folders:
        report_path = root / 'reports' / folder.name / 'results.json'
        if not report_path.exists():
            incomplete.append({'batch': folder.name, 'reason': 'No saved evaluation; not pooled',
                               'recorded_attempts': sum(len(p.read_text().splitlines())
                                                        for p in folder.glob('*/manifest.jsonl'))})
            continue
        report = json.loads(report_path.read_text())
        if report['model_sha256'] != model_hash:
            raise ValueError(f'Model mismatch: {folder.name}')
        outcomes = {r['visit_id']: r for r in report['visits']}
        drift = json.loads(report_path.with_name('drift.json').read_text())
        features = {r['visit_id']: r['features'] for r in drift['visits']}
        batch_rows = []
        for manifest in sorted(folder.glob('*/manifest.jsonl')):
            if file_hash(manifest) != report['manifest_sha256'][str(manifest.relative_to(folder))]:
                raise ValueError(f'Manifest changed: {manifest}')
            for line in manifest.read_text().splitlines():
                raw = json.loads(line)
                visit = raw['visit_id']
                if visit in identities:
                    raise ValueError(f'Duplicate visit: {visit}')
                identities.add(visit)
                outcome = outcomes[visit]
                nav = raw.get('navigation', {})
                row = dict(batch=folder.name, visit_id=visit, site_id=raw['site_id'],
                           browser_version=raw.get('browser_version'),
                           scored='result' in outcome, correct=outcome.get('correct'),
                           prediction=outcome.get('result', {}).get('prediction'),
                           ready_state=raw.get('ready_state'),
                           proxy_error_count=len(raw.get('proxy_errors', [])),
                           request_to_first_byte_ms=timing(nav, 'responseStart', 'requestStart'),
                           response_transfer_ms=timing(nav, 'responseEnd', 'responseStart'),
                           load_event_ms=timing(nav, 'loadEventEnd'),
                           dom_complete_ms=timing(nav, 'domComplete'))
                row.update({key: features.get(visit, {}).get(key, {}).get('fresh')
                            for key in ('all_packets', 'out_packets')})
                batch_rows.append(row)
        if len(batch_rows) != report['attempted']:
            raise ValueError(f'Attempt count mismatch: {folder.name}')
        batches.append({'batch': folder.name,
                        'correct': summarize([r for r in batch_rows if r['correct'] is True]),
                        'incorrect': summarize([r for r in batch_rows if r['correct'] is False]),
                        'unscored': summarize([r for r in batch_rows if not r['scored']])})
        rows.extend(batch_rows)
    # Keep targeted repeats separate and retain session/site identity in all records.
    groups = {kind: {state: summarize([r for r in rows if r['batch'].startswith(kind + '-')
                                     and r['correct'] is value])
                     for state, value in [('correct', True), ('incorrect', False)]}
              for kind in ('development', 'repeatability')}
    site_groups = {kind: {site: {state: summarize([
        r for r in rows if r['batch'].startswith(kind + '-') and r['site_id'] == site
        and r['correct'] is value])
        for state, value in [('correct', True), ('incorrect', False)]}
        for site in sorted({r['site_id'] for r in rows if r['batch'].startswith(kind + '-')})}
        for kind in ('development', 'repeatability')}
    result = dict(model_sha256=model_hash, batches=batches, groups=groups, by_site=site_groups,
                  incomplete_batches=incomplete, visits=rows,
                  limitations=['Descriptive associations, not causal effects or independent samples.',
                               'Request-to-first-byte combines network and server delay.',
                               'Navigation timing describes the main document, not every resource.',
                               'Complete/load-event does not guarantee images or dynamic content finished.',
                               'No measured connection speed, CPU load, or confirmed quiet-network label.',
                               'Cross-site medians can reflect site mix; inspect within-site/session rows.'])
    write_json(root / 'reports/loading-analysis/results.json', result)
    print(json.dumps({'groups': groups, 'incomplete_batches': incomplete}, indent=2))


if __name__ == '__main__':
    main()
