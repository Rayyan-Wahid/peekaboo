# How to run the defense code

This guide runs the timing-defense subsystem from a clean checkout of branch
`partner/defense`. It needs no browser, Wireshark or raw packet captures. Every step uses
the already-extracted metadata traces and the frozen baseline model.

**All results are simulations:** packet timestamps are edited offline. Nothing is sent over
a real network.

## 1. Requirements

| Requirement | Notes |
|---|---|
| Windows with the repository on **D:** | `scripts/use-d-drive.ps1` refuses to run elsewhere and keeps caches and outputs on D: |
| Python **3.13** | The frozen model was saved with 3.13. The package versions come from `requirements-research-lock.txt` |
| Git | To check out `partner/defense` |
| The partner input ZIP from Rayyan | Needed for real results, not for tests |

On Linux or macOS, the same Python commands work. Skip the PowerShell helper and set
`PYTHONPATH=src` yourself.

## 2. Get the code

```powershell
git clone https://github.com/Rayyan-Wahid/peekaboo.git
cd peekaboo
git switch partner/defense
```

## 3. Create the research environment (`.venv-research`)

**Option A: Python 3.13 is already installed** (`py -3.13 --version` works):

```powershell
.\scripts\setup-analysis.ps1
```

**Option B: no Python 3.13 on the machine.** This is what we used. `uv` downloads a private
copy into the project's `.cache`, so nothing is installed system-wide, added to PATH or
written to the registry:

```powershell
$env:UV_PYTHON_INSTALL_DIR = "$PWD\.cache\uv-python"
$env:UV_CACHE_DIR = "$PWD\.cache\uv"
uv python install 3.13 --no-bin --no-registry
uv venv .venv-research --python 3.13 --python-preference only-managed
uv pip install --python .venv-research\Scripts\python.exe --only-binary :all: pip -r requirements-research-lock.txt
```

Check the environment:

```powershell
& .\.venv-research\Scripts\python.exe -c "import sys, numpy, sklearn, joblib; print(sys.version.split()[0], numpy.__version__, sklearn.__version__, joblib.__version__)"
# expected: 3.13.x 2.5.4 1.9.1 1.6.0
```

Git ignores `.venv-research` and `.cache`.

## 4. Run the tests (no data needed)

```powershell
. .\scripts\use-d-drive.ps1          # sets PYTHONPATH=src and D: cache folders
& .\.venv-research\Scripts\python.exe -m unittest discover -s tests
```

Expected output: `Ran 54 tests ... OK (skipped=2)`. The 2 skips are in pre-existing shared
tests. The defense tests build their own tiny synthetic traces and repository, so they run
on a clean checkout.

## 5. Add the generated inputs

The dataset, model and reference results are not in Git. Extract Rayyan's
`peekaboo-partner-inputs-2026-11-28.zip` into the **repository root**, next to `src/` and
`pyproject.toml`, and then verify it:

```powershell
Expand-Archive -LiteralPath 'D:\path\to\peekaboo-partner-inputs-2026-11-28.zip' -DestinationPath .
. .\scripts\use-d-drive.ps1
& .\.venv-research\Scripts\python.exe .\verify-partner-inputs.py
```

The expected output starts with:

```
PASS: 1618 package files; 803 traces; 107 features; baseline 157/168.
```

If it reports a missing or changed file, **stop** and send the message to Rayyan. Do not
re-extract the dataset or retrain the baseline to work around it.

After extraction you should have these files:

```
data/processed/accepted-visits.jsonl
data/processed/dataset-summary.json
data/processed/analysis-v1/{dataset.json, features.csv, visits.jsonl, extraction-audit.json, traces/}
models/experiment-v1/baseline.joblib
reports/experiment-v1/{results.json, SUMMARY.md}
```

## 6. Run the evaluations

Run these from the repository root after `. .\scripts\use-d-drive.ps1`:

```powershell
$py = '.\.venv-research\Scripts\python.exe'

# a) Reproduce the reference jitter experiment (validation + historical test). ~70 s
& $py -m peekaboo.defense_evaluation --config configs/defense-reference.toml --run-name reference-repro-v1

# b) Main comparison: jitter, slots, batch at 0/5/20/50/100 ms, seeds 42-44 (validation). ~2.5 min
& $py -m peekaboo.defense_evaluation --config configs/defense-validation.toml --run-name defense-validation-v1
```

The timings were measured on the development laptop. Each completed setting prints one
progress line, for example:

```
batch-100ms-s42: complete validation fixed=0.695 adaptive=0.909
```

| Option | Meaning |
|---|---|
| `--config FILE` | Strategy, bound, seed and split settings (`configs/defense-*.toml`) |
| `--run-name NAME` | A new, unused name made of letters, digits, `-` and `_`. Existing runs are never overwritten |
| `--root PATH` | Use inputs from another folder that contains `data/` and `models/` |
| `--summarize RUN_DIR` | Rebuild the tables, plots and `SUMMARY.md` from saved results, without retraining |

Exit code `0` means the run completed. Exit code `2` means a configuration or input problem,
and the error message names the problem (for example, a missing file, an unknown strategy,
a negative bound, or a reused run name).

## 7. Read the outputs

Each run writes to `reports/partner-defense/<run-name>/`, which Git ignores:

| File | Use |
|---|---|
| `SUMMARY.md` | Start here: tables, failures, representative visits, reference comparison |
| `plots/*.svg` | Open in any browser: accuracy vs delay, fixed vs adaptive, per-site heatmap |
| `run.json` | Status (`complete` / `failed`), input hashes, versions, commit, every attempted setting |
| `aggregate.csv`, `summary.csv`, `per_site.csv`, `per_visit.csv`, `settings.jsonl` | Machine-readable results for the dashboard and further analysis |

**Check `run.json → status` before using a run.** A failed run says so, and its
`SUMMARY.md` begins with "INCOMPLETE RUN". All fields are documented in
[output-schema.md](output-schema.md).

## 8. Change the experiment

Copy a config and edit it. The runner validates every field before it starts:

```toml
[input]
root = "."
model = "models/experiment-v1/baseline.joblib"
reference_results = ""            # or reports/experiment-v1/results.json to compare

[evaluation]
splits = ["validation"]           # "test" also requires allow_historical_test = true
allow_historical_test = false
output_root = "reports/partner-defense"

[strategies.batch]                # jitter | slots | batch
bounds_ms = [0, 10, 30]
seeds = [42, 43, 44]              # required for jitter/batch; not allowed for slots
```

New strategies go in `src/peekaboo/defense.py`. Each one uses the signature
`fn(trace, max_delay_ms, seed, source_hash) -> (defended_trace, costs)` and must be
registered in `STRATEGIES`. The shared tests in `tests/test_defense.py` check every
registered strategy automatically.

## 9. Use the defenses directly from Python

```python
from pathlib import Path
from peekaboo.experiment import load_dataset
from peekaboo.features import load_trace, feature_vector
from peekaboo.defense import batch_trace

folder, manifest, rows, X, labels, splits = load_dataset(Path('.'))
row = rows[int(splits['validation'][0])]
trace = load_trace(folder / 'traces' / (row['visit_id'] + '.npz'))
defended, costs = batch_trace(trace, 100, seed=42, source_hash=row['sha256'])
print(costs)                         # mean/p95/max delay, finish extension, byte overhead
print(feature_vector(defended)['out_bursts'], feature_vector(trace)['out_bursts'])
```

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `This launcher requires the project on D:` | Move the checkout to a D: path, or set `PYTHONPATH=src` manually |
| `Missing generated inputs ... do not rebuild the baseline` | Extract the partner input ZIP into the repository root (step 5) |
| `Model feature order differs ... at column N` | The model and dataset come from different builds. Ask Rayyan for a matching pair |
| `... already exists. Use a new run name` | Intended behaviour: choose a new `--run-name` |
| `The historical test split was already inspected` | Set `allow_historical_test = true` only for reproduction runs |
| `ModuleNotFoundError: peekaboo` | Run `. .\scripts\use-d-drive.ps1` first, or set `PYTHONPATH=src` |
| Unpickling warnings or different scores | You are not using Python 3.13 and the pinned lock; recreate `.venv-research` |
