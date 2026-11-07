# Timing-defense results

**All results are SIMULATION.** Timestamp edits cannot establish real page-load slowdown or
retransmission overhead. Zero added bytes is a consequence of the simulation, not a
measured live-network finding.

This file has three sections that must stay separate:

1. Validation findings (development; design decisions are made here).
2. Historical-test reproduction (already inspected; reproduction only).
3. Results on newly reserved data (the final independent evaluation, once supplied).

## Current status (2026-11-07)

| Item | Status |
|---|---|
| Strategy code (`jitter`, `slots`, `batch`) | Done, with unit tests |
| Runner, configuration validation, provenance, plots | Done; tested end to end on a synthetic repository |
| Test suite | 54 tests pass (2 pre-existing skips) under Python 3.12 / numpy 2.5.4 / scikit-learn 1.9.1 |
| Real generated inputs (traces, model, reference results) | **Not yet supplied to this checkout** |
| Reference reproduction | **Pending inputs**, see [reference.md](reference.md) |
| Validation comparison | **Pending inputs** |
| Final reserved-data evaluation | Pending Rayyan's reserved batch |

No numbers for the real 20-site dataset appear below because none have been produced yet.
The synthetic smoke run only shows that the pipeline works. Its sites are trivially
separable, so its accuracies are not evidence about any defense.

## Experiment plan (record before running on real data)

**Conditions.** Undefended reference, `jitter`, `slots`, and `batch` at maximum per-packet
delays of 0, 5, 20, 50, and 100 ms. `jitter` and `batch` use seeds 42, 43, and 44 at each
nonzero bound. `slots` is deterministic and runs once per bound. 0 ms runs once per
strategy as an identity control. That is 31 settings
([configs/defense-validation.toml](../../configs/defense-validation.toml)).

**Attackers.**

- *Fixed:* the frozen 300-tree baseline (`models/experiment-v1/baseline.joblib`).
- *Adaptive:* the same hyperparameters (the baseline's selected `min_samples_leaf`, seed 42),
  refit for each setting on that setting's defended **training** rows only. No extra
  adaptive tuning. Any tuning would be reported separately and use validation only.

**Split use.** Training (448) is used only to fit adaptive models. Validation (187) is used
for every comparison and design decision. The historical test (168) is used only in the
reference-reproduction run. Every defended visit stays in its source split.

**Metrics.**

- Accuracy and macro F1, with changes in percentage points versus the undefended frozen
  model.
- Per-site recall (and precision/F1) and confusion matrices for both attackers.
- Mean and p95 packet delay, trace-finish extension, and byte overhead (0, invariant).
  Visit means are aggregated as defined in [output-schema.md](output-schema.md).

**Pre-stated hypotheses** (see [strategies.md](strategies.md)):

1. H-jitter: a small fixed-model drop, mostly recovered by the adaptive model. This
   matches the reference.
2. H-slots: burst structure is provably unchanged, so the adaptive model should recover
   almost fully. Any protection would be against the fixed model only.
3. H-batch: changes burst structure, so it is the most likely of the three to reduce
   adaptive accuracy. A large drop is not expected, because 32 count, byte, and size
   features are invariant.

**Decision rule for selecting a defense to freeze (validation only).**

- Among nonzero settings, take the non-dominated settings for the **adaptive** attacker
  (lower accuracy and lower mean delay). Prefer the setting with the lowest adaptive
  validation accuracy whose seed range does not overlap the undefended value.
- If no setting meets that bar, report that no timing defense showed protection against
  retraining, and freeze the full grid for the reserved evaluation instead of a single
  "winner".
- Record the chosen code commit and configuration here **before** requesting the reserved
  batch, and do not retune after seeing reserved-data scores.

**Interpretation rules.**

- Three seeds are repeated simulations on the same visits, not independent datasets. Seed
  min–max and SD describe simulation variability only.
- Any interval must state its resampling unit. The planned unit is the validation visit,
  bootstrapped within a fixed setting, and it assumes visits are exchangeable even though
  visits from one session are correlated. No interval is reported yet.
- A setting where the adaptive model recovers the fixed model's loss provides no
  protection against a realistic attacker, even if the fixed model drops.
- Inspect representative newly hidden and still-identified visits (`SUMMARY.md` lists them
  from `per_visit.csv`) using metadata only: packets, bytes, and delay. Check whether
  still-identified sites have distinctive totals or sizes that timing cannot hide.

## 1. Validation findings

*Pending.* Run:

```powershell
. .\scripts\use-d-drive.ps1
.\.venv-research\Scripts\python.exe -m peekaboo.defense_evaluation `
    --config configs/defense-validation.toml --run-name defense-validation-v1
```

Then fill in this section from
`reports/partner-defense/defense-validation-v1/SUMMARY.md` and the plots:

- [ ] Table: fixed and adaptive accuracy and macro F1 per strategy and bound (seed mean and
      range), with changes in pp.
- [ ] Delay trade-off: accuracy vs measured mean delay, with the undefended line. Note
      which settings are dominated.
- [ ] Does retraining defeat the apparent protection? Give the adaptive minus fixed
      recovery per setting.
- [ ] Per-site: which sites lose recall, and are they the sites the baseline already
      confused?
- [ ] Representative successes and failures (metadata only).
- [ ] Verdict on each hypothesis, including negative results.

## 2. Historical-test reproduction

*Pending.* Run [configs/defense-reference.toml](../../configs/defense-reference.toml) as
described in [reference.md](reference.md) and record the `reference_comparison`. These
numbers reproduce an already-inspected split. They must not be used to select or justify a
new strategy.

## 3. Newly reserved data

*Pending.* Rayyan is coordinating the reserved batch. Once it is supplied, evaluate the
frozen code and configuration recorded above without retuning, and report it here
separately.

## Known simulation limits

- No TCP or browser feedback, retransmissions, or request→response causality. Packets in
  opposite directions are delayed independently.
- Delay is measured on the trace, not as page-load time. Packets pushed past the 20 s
  window are kept, so a fixed-window observer would see slightly less.
- Closed world of 20 sites, fresh-profile loopback captures, and four collection dates.
- Byte overhead is 0% by construction. Padding, which would change sizes, is out of scope.
