"""Compare fresh development metadata with historical training ranges."""
import json
import argparse
import re
from pathlib import Path

import numpy as np

from peekaboo.experiment import load_dataset
from peekaboo.features import extract_capture, feature_vector, write_json


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch', default='development-v1')
    batch = parser.parse_args().batch
    if not re.fullmatch(r'(development|repeatability)-v[1-9][0-9]*', batch):
        parser.error('Batch must be development-vN or repeatability-vN')
    if (root / 'reports' / batch / 'drift.json').exists():
        raise FileExistsError('Preserve the existing development diagnosis')
    _, metadata, _, matrix, labels, splits = load_dataset(root)
    report = json.loads((root / 'reports' / batch / 'results.json').read_text())
    names = metadata['features']
    scored = {row['visit_id']: row for row in report['visits'] if 'result' in row}
    records, vectors = [], []
    keys = ['all_packets', 'out_packets', 'out_bytes', 'out_size_median',
            'out_size_p75', 'out_burst_packets_max', 'in_packets', 'duration']
    for path in sorted((root / 'data/development' / batch).glob('*/manifest.jsonl')):
        for line in path.read_text().splitlines():
            row = json.loads(line)
            if row['visit_id'] not in scored:
                continue
            trace, _ = extract_capture(path.parent / row['capture'], row['proxy_port'])
            vector = feature_vector(trace)
            vectors.append([vector[name] for name in names])
            indices = [i for i in splits['train'] if labels[i] == row['site_id']]
            historical = matrix[indices]
            comparisons = {}
            for name in keys:
                column = historical[:, names.index(name)]
                comparisons[name] = {'fresh': vector[name], 'training_min': float(column.min()),
                    'training_median': float(np.median(column)), 'training_max': float(column.max()),
                    'outside_training_range': bool(vector[name] < column.min() or vector[name] > column.max())}
            records.append({'visit_id': row['visit_id'], 'site_id': row['site_id'],
                            'correct': scored[row['visit_id']]['correct'], 'features': comparisons})
    output = root / 'reports' / batch
    np.savez_compressed(output / 'features.npz', matrix=np.asarray(vectors),
                        names=np.asarray(names), visit_ids=np.asarray([r['visit_id'] for r in records]))
    summary = {name: sum(r['features'][name]['outside_training_range'] for r in records) for name in keys}
    write_json(output / 'drift.json', {'samples': len(records), 'outside_training_range_counts': summary,
        'visits': records, 'interpretation': 'Descriptive training-range comparison; not a causal test or drift significance test.'})
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
