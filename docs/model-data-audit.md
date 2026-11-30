# Model and data integrity audit

Reproduce with `scripts/audit-model-data.py`; results are written separately to
`reports/model-data-audit/results.json`. The audit refuses to overwrite an earlier
report and verifies the frozen model checksum remains unchanged.

## Findings

- All 803 accepted labels, capture hashes and proxy ports match their original
  manifest records; requested URLs match the configured website labels.
- Accepted capture hashes are unique. No collection session crosses historical
  split boundaries. No identical 107-feature row crosses those boundaries.
- Nine sampled captures match independent packet accounting: one from each
  historical split, plus all six repeatability-v6 captures. This includes both
  fresh prediction errors. Packet sizes, directions, timestamps and stream IDs
  agree, not merely total counts. Capture hashes are checked for these samples.
- With the same forest settings and randomly permuted historical training labels,
  validation accuracy is 5.88%, 1.60% and 1.60% for seeds 17, 43 and 101. The real
  baseline scores 91.98% on that validation set. Uniform guessing over 20 labels
  has a 5% expectation. No shuffled model is saved or promoted.

The independent packet implementation reads raw TCP fields, reconstructs initial
CONNECT headers from sequence-addressed bytes, excludes those headers and applies
the 20-second window. It does not call the production HTTP-boundary or packet
selection functions. Both implementations still rely on tshark's TCP decoding.
A synthetic test covers split headers, mixed header/payload segments, directions
and exclusion exactly at the observation-window boundary.

## Collection artifacts remain an open concern

The strongest forest impurity importances include outgoing packet-size median,
standard deviation and upper quartile, followed by outgoing burst statistics.
This supports inspection of outgoing traffic patterns, but impurity importance
is biased and does not explain individual predictions or establish causation.

Session class counts are saved in the audit. Collection includes broad sessions
and narrow retry sessions, some containing just one website. Therefore site and
collection condition can be associated even though session IDs are excluded from
the features and sessions do not cross split boundaries. The existing fresh-run
variability is evidence that generalization remains unresolved; these integrity
checks do not rule out indirect session artifacts.

## What this does and does not establish

The sampled extraction and audited provenance show no detected pipeline mismatch.
The shuffled-label control supports a learned relationship rather than useful
performance with arbitrary labels. It does not prove all learned relationships
are stable website signatures. Three seeds are a sanity check, not a formal
permutation test. Labels were checked against recorded requests, not a fresh
independent visual review of all 803 historical screenshots. Only nine raw
captures were independently decoded; cached features for the rest were not
independently reconstructed in this audit.

Keep the current baseline frozen. A separate session-diversity experiment is now
more justified than blindly retraining the same inputs. Its training sessions
and evaluation sessions must be disjoint, with every derivative of a visit kept
on its source side. Any development-informed selection still requires a newly
reserved final evaluation; it must not be reported as untouched test evidence.
