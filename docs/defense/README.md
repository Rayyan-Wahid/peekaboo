# Timing-defense subsystem (partner work)

Branch `partner/defense`. All results are **simulations**: timestamps in extracted
metadata traces are edited. Packet sizes, counts, and bytes never change, so the 0%
byte overhead is a property of the simulation, not a measured network cost.

| Document | Contents |
|---|---|
| [running.md](running.md) | **How to run:** environment setup, tests, inputs, evaluation commands, outputs, troubleshooting |
| [architecture.md](architecture.md) | **Architecture:** the end-to-end pipeline, the defense subsystem's components and data flow, design decisions, trust boundaries |
| [security-analysis.md](security-analysis.md) | **Security analysis:** threat model, attack and defense results, performance, limitations, lessons, recommendations |
| [reference.md](reference.md) | How the starter jitter works, its limits, and the reference reproduction procedure |
| [strategies.md](strategies.md) | Specifications for `jitter`, `slots`, and `batch` (rules, bounds, ordering, edge cases, hypotheses) |
| [results.md](results.md) | Experiment plan, validation findings, historical-test reproduction, reserved-data results |
| [output-schema.md](output-schema.md) | Files, fields, units, and a small synthetic example for dashboard integration |

## Owned files

- `src/peekaboo/defense.py`: `jitter_trace` (starter, unchanged behaviour), `slot_trace`, `batch_trace`, `STRATEGIES`
- `src/peekaboo/defense_evaluation.py`: runner, summaries, SVG plots
- `tests/test_defense.py`, `tests/test_defense_evaluation.py`
- `configs/defense-validation.toml` (main comparison), `configs/defense-reference.toml` (reproduction)
- Generated output goes to `reports/partner-defense/<run-name>/`, which Git ignores

## Commands (PowerShell, from the repository root on D:)

```powershell
. .\scripts\use-d-drive.ps1                    # caches on D:, PYTHONPATH=src
$py = '.\.venv-research\Scripts\python.exe'    # pinned shared environment (Python 3.13)

# Clean-checkout tests: no raw PCAPs, browser, generated data, or model needed
& $py -m unittest discover -s tests

# Milestone 1: reproduce the reference (needs the supplied inputs below)
& $py -m peekaboo.defense_evaluation --config configs/defense-reference.toml --run-name reference-repro-v1

# Main comparison on the validation split
& $py -m peekaboo.defense_evaluation --config configs/defense-validation.toml --run-name defense-validation-v1

# Rebuild tables/plots from saved outputs without retraining
& $py -m peekaboo.defense_evaluation --summarize reports/partner-defense/defense-validation-v1
```

`--root PATH` points to a different folder containing `data/` and `models/` when the
supplied inputs are not in the checkout itself. Exit code 2 indicates a configuration or
input error, and the message says what is wrong.

## Required generated inputs (supplied separately by Rayyan)

```
configs/analysis.toml                             (tracked)
data/processed/accepted-visits.jsonl
data/processed/dataset-summary.json
data/processed/analysis-v1/dataset.json
data/processed/analysis-v1/features.csv
data/processed/analysis-v1/visits.jsonl
data/processed/analysis-v1/traces/<visit_id>.npz + .json
models/experiment-v1/baseline.joblib
reports/experiment-v1/results.json                (reference reproduction only)
```

The runner checks these with the shared `load_dataset` checks: manifest hashes, the
feature allowlist and its order, row identities and splits, and per-trace hashes. It also
checks that the model bundle's feature order, extractor version, accepted-index hash,
classes, and `condition == 'baseline'` all match. If anything is missing it stops before
creating a run folder. Do not rebuild the baseline to fill a gap.
