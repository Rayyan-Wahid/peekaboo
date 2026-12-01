# Defense evaluation output schema

Each run writes to `reports/partner-defense/<run-name>/`, which Git ignores. Existing run
names are never overwritten.

**Consumers must check `run.json → status == "complete"` first.** A run with status
`running` or `failed` may hold partial rows, and its `SUMMARY.md` begins with
"INCOMPLETE RUN".

## Files

| File | Contents |
|---|---|
| `run.json` | Status, provenance, the list of attempts (including failures), and the reference comparison |
| `settings.jsonl` | One JSON record per setting, with full metrics and confusion matrices. This is the source for every other table. |
| `summary.csv` | One row per setting × split × attacker |
| `aggregate.csv` | Seed-aggregated rows per strategy × bound × split × attacker, plus dominance |
| `per_site.csv` | Per-site precision, recall, F1, support, and recall change |
| `per_visit.csv` | Per-visit predictions and simulated costs (evaluated splits only) |
| `SUMMARY.md` | Human-readable tables, failures, representative visits, and the reference comparison |
| `plots/<split>-accuracy-vs-delay.svg` | Accuracy vs measured mean packet delay, fixed and adaptive panels, with an undefended line |
| `plots/<split>-macro_f1-vs-delay.svg` | Same layout for macro F1 |
| `plots/<split>-fixed-vs-adaptive.svg` | Accuracy vs configured bound, fixed (solid) and adaptive (dashed) |
| `plots/<split>-per-site-recall-change.svg` | Heatmap of per-site recall change at each strategy's largest bound |

`python -m peekaboo.defense_evaluation --summarize RUN_DIR` rebuilds every CSV, plot, and
the summary from `run.json` and `settings.jsonl` without retraining. A dashboard can call
`peekaboo.defense_evaluation.summarize` or read the CSVs directly.

## Names and units

- **Strategy names:** `none` (undefended reference: the frozen model on original features),
  `jitter`, `slots`, `batch`.
- **Setting id:** `<strategy>-<bound>ms[-s<seed>]`, for example `jitter-20ms-s43`,
  `slots-50ms`, or `none`. Deterministic strategies have no seed.
- **Attacker:** `fixed` is the frozen baseline. `adaptive` is retrained per setting on
  defended training rows with the baseline hyperparameters. For `none`, the two are the
  same model.
- **Split:** `validation` (development) or `test` (historical test, reproduction runs only).
- **Times:** milliseconds. Accuracy, recall, precision, F1, and macro F1 are fractions in
  [0, 1]. Columns ending in `_pp` are percentage points (×100) relative to `none` on the
  same split. `byte_overhead_percent` is always 0 (simulation invariant).
- **Cost aggregation:** each per-visit cost is averaged over the split's visits.
  `visit_p95_mean_packet_delay_ms` is the 95th percentile across visits of each visit's mean
  delay. `aggregate.csv` then averages seeds. The definition is also stored in
  `run.json → cost_aggregation`.

## `run.json`

| Field | Meaning |
|---|---|
| `status` | `running`, `complete`, or `failed` |
| `error`, `traceback` | Present on failure |
| `label` | Simulation disclaimer |
| `run_name`, `started_utc`, `finished_utc`, `command` | Run identity |
| `config` | `path`, `sha256`, and the full TOML `values` |
| `inputs` | SHA-256 of the dataset manifest, features, visits, accepted index, and model; model path; extractor version; feature count |
| `code` | `git.commit`, `git.uncommitted_changes`, and SHA-256 of `defense.py` and `defense_evaluation.py` |
| `versions` | Python, numpy, scikit-learn, scipy, joblib |
| `evaluation_splits` | Split name and its role label |
| `split_counts` | Visit counts per split (train / validation / test) |
| `adaptive_policy` | Training rule for the adaptive attacker |
| `attempts` | `[{id, status, error}]` for every configured setting, in order |
| `reference_comparison` | `status`, plus `comparisons[]`, `max_abs_accuracy_difference_pp`, and `exact_match` when compared |

## `settings.jsonl` record

```json
{"id": "batch-20ms-s42", "strategy": "batch", "bound_ms": 20, "seed": 42,
 "stochastic": true, "control": false, "status": "complete",
 "adaptive_training": {"split": "train", "samples": 448, "min_samples_leaf": 1,
                       "hyperparameters": "baseline-selected; not retuned"},
 "splits": {"validation": {
     "samples": 187,
     "costs": {"mean_packet_delay_ms": 8.1, "p95_packet_delay_ms": 17.4,
               "max_packet_delay_ms": 19.6, "trace_finish_extension_ms": 9.3,
               "byte_overhead_percent": 0.0, "visit_p95_mean_packet_delay_ms": 9.0},
     "fixed":    {"accuracy": 0.0, "macro_f1": 0.0, "samples": 187,
                  "per_class": {"<site>": {"precision": 0, "recall": 0, "f1-score": 0, "support": 0}},
                  "confusion_matrix": [[0]]},
     "adaptive": {"...": "same structure as fixed"}}}}
```

The numbers above only illustrate the structure. Failed settings have
`"status": "failed", "error": "<Type>: <message>"` and no `splits`.

## CSV columns

- **`summary.csv`:** `setting_id, strategy, bound_ms, seed, split, attacker, samples,
  accuracy, macro_f1, accuracy_change_pp, macro_f1_change, mean_packet_delay_ms,
  p95_packet_delay_ms, max_packet_delay_ms, trace_finish_extension_ms,
  byte_overhead_percent, visit_p95_mean_packet_delay_ms`
- **`aggregate.csv`:** `strategy, bound_ms, split, attacker, seeds, accuracy_mean,
  accuracy_seed_sd, accuracy_min, accuracy_max, accuracy_change_pp, macro_f1_mean,
  macro_f1_seed_sd, macro_f1_min, macro_f1_max, mean_packet_delay_ms, p95_packet_delay_ms,
  max_packet_delay_ms, trace_finish_extension_ms, byte_overhead_percent, dominated_by`.
  - `accuracy_seed_sd` is the sample standard deviation across seeds. It measures
    simulation variability only, not a confidence interval.
  - `dominated_by` lists other defended (nonzero-bound) settings on the same split and
    attacker whose accuracy and mean delay are both lower or equal, with at least one
    strictly lower.
- **`per_site.csv`:** `setting_id, strategy, bound_ms, seed, split, attacker, site,
  precision, recall, f1, support, recall_change_pp`
- **`per_visit.csv`:** `setting_id, strategy, bound_ms, seed, visit_id, split, actual,
  undefended_prediction, fixed_prediction, adaptive_prediction, packets, bytes`, followed
  by the five per-visit cost keys. `packets` and `bytes` are metadata of the original
  trace, and timing-only defenses keep them unchanged.

## Small synthetic example

`tests/test_defense_evaluation.py::build_repo` creates a three-site synthetic repository
(alpha, beta, gamma) that `load_dataset` accepts. The rows below come from a smoke run of
`configs/defense-validation.toml` against `build_repo(root, per_site=8)`. They are
synthetic, not project results.

```csv
setting_id,strategy,bound_ms,seed,visit_id,split,actual,undefended_prediction,fixed_prediction,adaptive_prediction,packets,bytes,mean_packet_delay_ms,p95_packet_delay_ms,max_packet_delay_ms,trace_finish_extension_ms,byte_overhead_percent
slots-20ms,slots,20,,20261030-alpha-0,validation,alpha,alpha,alpha,alpha,30,6813,11.066,18.657,19.460,2.010,0.0
batch-20ms-s42,batch,20,42,20261030-alpha-0,validation,alpha,alpha,alpha,alpha,30,6813,7.342,16.570,19.164,5.031,0.0
```

Note the empty `seed` for the deterministic `slots` strategy. Numbers are rounded here; the
files contain full precision.
