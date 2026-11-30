"""Independent packet accounting, label provenance and randomized-label controls."""
import csv
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import joblib
import numpy as np

from peekaboo.collect import executable
from peekaboo.experiment import load_dataset, forest
from peekaboo.features import file_hash, load_trace, extract_capture, write_json


def independent_packets(path, port):
    # Read raw TCP fields, not the production HTTP dissector/boundary selector.
    fields = ['frame.time_epoch', 'tcp.stream', 'tcp.srcport', 'tcp.seq', 'tcp.len', 'tcp.payload']
    command = [executable('tshark'), '-n', '-r', str(path),
               '-o', 'tcp.relative_sequence_numbers:TRUE', '-Y', f'tcp.port=={port} && tcp.len>0',
               '-T', 'fields', '-E', 'occurrence=f']
    for field in fields:
        command += ['-e', field]
    output = subprocess.check_output(command, text=True, timeout=180)
    packets, streams = [], defaultdict(dict)
    for line in output.splitlines():
        stamp, stream, source, sequence, length, payload = line.split('\t')
        stream, source, sequence, length = map(int, (stream, source, sequence, length))
        direction = -1 if source == port else 1
        packets.append((float(stamp), stream, direction, sequence, length))
        # Only a small prefix is needed to reassemble the plaintext CONNECT header.
        for offset, byte in enumerate(bytes.fromhex(payload.replace(':', ''))):
            if sequence + offset < 16384:
                streams[(stream, direction)].setdefault(sequence + offset, byte)
    boundaries = {}
    for key, data in streams.items():
        sequence = min(data)
        content = bytearray()
        while sequence + len(content) in data:
            content.append(data[sequence + len(content)])
        end = content.find(b'\r\n\r\n')
        valid = (content.startswith(b'CONNECT ') if key[1] == 1
                 else content.startswith(b'HTTP/1.1 200 '))
        if valid and end >= 0:
            boundaries[key] = sequence + end + 4
    selected = []
    for stamp, stream, direction, sequence, length in packets:
        if (stream, 1) not in boundaries or (stream, -1) not in boundaries:
            continue
        begin = max(sequence, boundaries[(stream, direction)])
        if sequence + length > begin:
            selected.append((stamp, sequence + length - begin, direction, stream))
    selected.sort(key=lambda row: row[0])
    if not selected:
        raise ValueError('Independent parser found no complete tunnels')
    start = selected[0][0]
    return np.asarray([(t - start, size, direction, stream)
                       for t, size, direction, stream in selected if t - start < 20])


def main():
    root = Path(__file__).resolve().parents[1]
    output = root / 'reports/model-data-audit/results.json'
    if output.exists():
        raise FileExistsError('Preserve previous audit')
    folder, manifest, rows, matrix, labels, splits = load_dataset(root)
    model_path = root / 'models/experiment-v1/baseline.joblib'
    before = file_hash(model_path)
    baseline = joblib.load(model_path)
    accepted = [json.loads(line) for line in (root / 'data/processed/accepted-visits.jsonl').read_text().splitlines()]
    sites = {r['site_id']: r['url'] for r in csv.DictReader((root / 'configs/sites.csv').open())}
    manifests = {}
    issues = []
    for row in accepted:
        session = row['session_id']
        if session not in manifests:
            manifests[session] = {r['visit_id']: r for r in map(json.loads,
                (root / 'data/raw' / session / 'manifest.jsonl').read_text().splitlines())}
        raw = manifests[session][row['visit_id']]
        for key in ('site_id', 'sha256', 'proxy_port'):
            if raw[key] != row[key]:
                issues.append({'visit': row['visit_id'], 'field': key})
        if raw['url'] != sites[row['site_id']]:
            issues.append({'visit': row['visit_id'], 'field': 'requested_url'})
    session_splits = defaultdict(set)
    vector_splits = defaultdict(set)
    for row, vector in zip(rows, matrix):
        session_splits[row['session_id']].add(row['split'])
        vector_splits[vector.tobytes()].add(row['split'])
    checks = []
    for split in ('train', 'validation', 'test'):
        index = int(splits[split][0])
        source = accepted[index]
        trace_path = folder / 'traces' / (source['visit_id'] + '.npz')
        checks.append((root / source['capture'], source, load_trace(trace_path), split))
    recent = root / 'data/development/repeatability-v6'
    for path in recent.glob('*/manifest.jsonl'):
        for raw in map(json.loads, path.read_text().splitlines()):
            trace, _ = extract_capture(path.parent / raw['capture'], raw['proxy_port'])
            checks.append((path.parent / raw['capture'], raw, trace, 'repeatability-v6'))
    packet_checks = []
    for path, row, trace, split in checks:
        if file_hash(path) != row['sha256']:
            raise ValueError('Capture checksum mismatch')
        independent = independent_packets(path, row['proxy_port'])
        reference = np.column_stack([trace[key] for key in ('time', 'size', 'direction', 'flow')])
        matches = independent.shape == reference.shape and np.allclose(independent, reference, rtol=0, atol=1e-7)
        packet_checks.append(dict(visit_id=row['visit_id'], group=split, matches=bool(matches),
                                  independent_packets=len(independent), production_packets=len(reference)))
        print(json.dumps(packet_checks[-1]), flush=True)
    shuffled = []
    train, val = splits['train'], splits['validation']
    for seed in (17, 43, 101):
        random_labels = np.random.default_rng(seed).permutation(labels[train])
        model = forest(manifest['config']['model'], baseline['model'].min_samples_leaf)
        model.fit(matrix[train], random_labels)
        score = float(np.mean(model.predict(matrix[val]) == labels[val]))
        shuffled.append(dict(seed=seed, validation_accuracy=score))
        print(json.dumps(shuffled[-1]), flush=True)
    sessions = {session: dict(Counter(r['site_id'] for r in rows
                                      if r['session_id'] == session)) for session in session_splits}
    importance = sorted(zip(baseline['features'], baseline['model'].feature_importances_),
                        key=lambda pair: pair[1], reverse=True)
    result = dict(label_provenance_issues=issues, accepted_visits=len(rows),
        session_split_overlap=[s for s, values in session_splits.items() if len(values) > 1],
        cross_split_identical_feature_groups=sum(len(v) > 1 for v in vector_splits.values()),
        accepted_capture_hashes_unique=len({r['sha256'] for r in rows}) == len(rows),
        session_class_counts=sessions, packet_checks=packet_checks, shuffled_labels=shuffled,
        top_impurity_importances=[dict(feature=n, importance=float(v)) for n, v in importance[:15]],
        baseline_validation_accuracy=float(np.mean(baseline['model'].predict(matrix[val]) == labels[val])),
        model_sha256=before, limitations=[
            'Labels checked against requested URLs/manifests, not independent visual review of all historical visits.',
            'Nine packet checks are a sample; both parsers share tshark TCP field decoding.',
            'Three shuffled-label seeds are a sanity check, not a formal permutation significance test.',
            'Impurity importance is descriptive, biased and not a causal attribution.',
            'Session-disjoint splits do not exclude indirect collection-condition artifacts.'])
    if before != file_hash(model_path):
        raise RuntimeError('Baseline changed')
    write_json(output, result)
    print(json.dumps({k: result[k] for k in ('label_provenance_issues', 'session_split_overlap',
          'cross_split_identical_feature_groups', 'accepted_capture_hashes_unique', 'baseline_validation_accuracy')}))


if __name__ == '__main__':
    main()
