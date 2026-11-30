"""Evaluate reserved captures with the runner from the frozen partner checkout."""
import json
import sys
from pathlib import Path

import numpy as np

from peekaboo import defense_evaluation as runner
from peekaboo.features import extract_capture, feature_vector, file_hash


def load_reserved(root, model):
    expected_model = '0caf1addba09aa7bd183762881ad708af17ee4dbd2dfd4c065857e56b9ce5544'
    if file_hash(model) != expected_model:
        raise ValueError('Frozen baseline hash mismatch')
    data = runner.load_inputs(root, model)
    if len(data['split']['train']) != 448:
        raise ValueError('Historical training split has changed')
    seen_ids = {row['visit_id'] for row in data['rows']}
    seen_sessions = {row['session_id'] for row in data['rows']}
    seen_hashes = {row['sha256'] for row in data['rows']}
    for prior in (root / 'data/development').rglob('manifest.jsonl'):
        for line in prior.read_text(encoding='utf-8-sig').splitlines():
            row = json.loads(line)
            seen_ids.add(row.get('visit_id'))
            seen_sessions.add(row.get('session_id'))
            seen_hashes.add(row.get('sha256'))

    labels, vectors, ledger = [], [], []
    protocol = file_hash(root / 'docs/reserved-defense-evaluation.md')
    planned_sites = sorted(data['classes'])
    for number in (1, 2, 3):
        name = f'session-{number}'
        batch = root / 'data/reserved/defense-v1' / name
        purpose = json.loads((batch / 'purpose.json').read_text(encoding='utf-8-sig'))
        if (purpose['protocol_sha256'].lower() != protocol or not purpose['reserved_final_test']
                or purpose['session_number'] != number or purpose['seed'] != 2300 + number
                or purpose['window_seconds'] != 20 or purpose['visits_per_site'] != 1
                or sorted(purpose['planned_sites']) != planned_sites):
            raise ValueError(f'Protocol mismatch for {name}')
        folder, = (p for p in batch.iterdir() if p.is_dir())
        manifest = folder / 'manifest.jsonl'
        review = json.loads((batch / 'visual-review.json').read_text(encoding='utf-8-sig'))
        if (folder.name in seen_sessions or review['session_id'] != folder.name
                or review['manifest_sha256'] != file_hash(manifest)):
            raise ValueError(f'Session or review mismatch for {name}')
        seen_sessions.add(folder.name)
        rows = [json.loads(line) for line in manifest.read_text(encoding='utf-8-sig').splitlines()]
        if sorted(row['site_id'] for row in rows) != planned_sites:
            raise ValueError(f'Site coverage mismatch for {name}')
        reviewed = {v['visit_id']: v for v in review['visits']}
        indices = []
        for row in rows:
            visit = row['visit_id']
            capture = folder / row['capture']
            hashed = file_hash(capture)
            if (visit in seen_ids or hashed in seen_hashes or hashed != row['sha256']
                    or row['session_id'] != folder.name or row['condition'] != 'baseline'
                    or reviewed[visit]['collector_status'] != row['status']
                    or reviewed[visit]['screenshot_sha256'] != file_hash(folder / f'{visit}.png')):
                raise ValueError(f'Visit integrity or overlap check failed for {visit}')
            seen_ids.add(visit)
            seen_hashes.add(hashed)
            ledger.append({k: row[k] for k in ('visit_id', 'site_id', 'session_id', 'status', 'sha256')}
                          | {'review_reasons': row.get('review_reasons', [])})
            if row['status'] != 'candidate':
                continue
            trace, _ = extract_capture(capture, row['proxy_port'], 20)
            vector = feature_vector(trace)
            indices.append(len(data['rows']))
            data['rows'].append({**row, 'split': 'reserved'})
            data['traces'].append(trace)
            labels.append(row['site_id'])
            vectors.append([vector[key] for key in data['names']])
        data['split'][name] = np.asarray(indices, dtype=int)
        print(f'{name}: {len(indices)}/{len(rows)} eligible', flush=True)

    data['split']['reserved'] = np.concatenate([data['split'][f'session-{n}'] for n in (1, 2, 3)])
    data['matrix'] = np.vstack([data['matrix'], vectors])
    data['labels'] = np.concatenate([data['labels'], labels])
    data['provenance'].update(reserved_protocol_sha256=protocol, reserved_attempts=ledger)
    return data


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    config_path = Path(runner.__file__).resolve().parents[2] / 'configs/defense-validation.toml'
    config = runner.load_config(config_path)
    runner.SPLIT_LABELS['reserved'] = 'Final reserved evaluation'
    config['evaluation']['splits'] = ['reserved']
    if len(runner.expand_settings(config)) != 31:
        raise ValueError('Frozen settings count mismatch')
    out = runner.run_evaluation(config, sys.argv[1], root=root, loader=load_reserved,
                                command=f'python scripts/evaluate-reserved-defense.py {sys.argv[1]}')
    print(out, flush=True)
