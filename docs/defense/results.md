# Timing-defense results

**All results are SIMULATION.** Timestamp edits cannot establish real page-load slowdown or
retransmission overhead. Zero added bytes is a consequence of the simulation, not a
measured live-network finding.

This file has three sections that stay separate:

1. Validation findings (development; design decisions are made here).
2. Historical-test reproduction (already inspected; reproduction only).
3. Results on newly reserved data (the final independent evaluation).

## Summary

- On validation, the undefended frozen attacker identifies **91.98%** of 187 visits.
- **`batch` defeats the frozen attacker but not a retrained one.** At a 100 ms bound
  (38 ms mean delay), frozen-model accuracy falls to **70.23% (−21.75 pp)**. A model
  retrained on batched training traffic recovers to **91.44% (−0.53 pp)**, so retraining
  restores 21.2 of the 21.8 lost points.
- **`jitter` and `slots` change little for either attacker.** Their changes range from
  +0.4 to −2.7 pp, which is at most 5 of 187 visits.
- **No timing-only setting gives meaningful protection against an adaptive attacker.** The
  largest adaptive drop is −2.67 pp (`jitter` 20 ms). The main reason is that the model's
  most important features are packet sizes and counts, which timing cannot change.
- The reference jitter experiment **reproduces exactly**, with 0.0 pp difference across all
  54 comparisons.
- **Reserved data (59 fresh visits) confirms this.** The preselected jitter 20 ms gives
  +0.56 pp for the adaptive attacker, which is no protection. See section 3. See section 2 and [reference.md](reference.md).

## Inputs and runs

| Item | Value |
|---|---|
| Inputs | `peekaboo-partner-inputs-2026-11-28.zip`; `verify-partner-inputs.py` reported PASS (1618 files, 803 traces, 107 features, baseline 157/168) |
| Model SHA-256 | `0caf1addba09aa7bd183762881ad708af17ee4dbd2dfd4c065857e56b9ce5544` |
| Dataset manifest SHA-256 | `63bc69237cc410fa208c995f022ce3b3037314c952c2021228f2f0c0fc1f95c3` |
| Code | commit `44b743b`, no uncommitted changes at run time |
| Environment | Python 3.13.16, numpy 2.5.4, scikit-learn 1.9.1, scipy 1.18.1, joblib 1.6.0 (pinned lock) |
| Validation run | `reports/partner-defense/defense-validation-v1` (31 settings, all complete, 147 s) |
| Reference run | `reports/partner-defense/reference-repro-v1` (13 settings, all complete, 71 s) |

Reproduce both runs from the repository root:

```powershell
. .\scripts\use-d-drive.ps1
$py = '.\.venv-research\Scripts\python.exe'
& $py -m peekaboo.defense_evaluation --config configs/defense-reference.toml  --run-name reference-repro-v1
& $py -m peekaboo.defense_evaluation --config configs/defense-validation.toml --run-name defense-validation-v1
```

Run names cannot be reused, so a repeat needs a new name. Plots are in each run's
`plots/` folder. Full metrics and confusion matrices for both attackers are in
`settings.jsonl`.

## 1. Validation findings

**Design.** The evaluation uses 187 validation visits (20 sites, 6–10 visits each). The
fixed attacker is the frozen `experiment-v1` baseline. The adaptive attacker uses the same
hyperparameters, refit for each setting on that setting's defended training rows (448).
Accuracy for `jitter` and `batch` is the mean of seeds 42, 43, and 44. `slots` is
deterministic and runs once per bound. Changes are in percentage points (pp) against the
undefended frozen model. One validation visit is 0.53 pp.

### Accuracy, macro F1 and simulated delay

| Strategy | Bound | Fixed acc. (seed range) | Δ pp | Adaptive acc. (seed range) | Δ pp | Fixed F1 | Adaptive F1 | Mean delay | p95 delay | Finish ext. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| none | — | 91.98% | — | 91.98% | — | 0.9229 | 0.9229 | 0 | 0 | 0 |
| jitter | 5 ms | 92.34% (91.4–93.6) | +0.36 | 89.84% (88.8–92.0) | −2.14 | 0.9270 | 0.9035 | 2.76 ms | 4.75 ms | 2.85 ms |
| jitter | 20 ms | 91.98% (91.4–92.5) | +0.00 | **89.30%** (88.2–89.8) | **−2.67** | 0.9234 | 0.8965 | 12.28 ms | 19.13 ms | 12.57 ms |
| jitter | 50 ms | 91.44% (90.9–92.0) | −0.53 | 89.84% (88.8–90.9) | −2.14 | 0.9187 | 0.9025 | 33.44 ms | 48.03 ms | 34.11 ms |
| jitter | 100 ms | 91.09% (90.4–92.0) | −0.89 | 90.55% (89.8–91.4) | −1.43 | 0.9146 | 0.9101 | 71.20 ms | 96.46 ms | 72.70 ms |
| slots | 5 ms | 91.98% | +0.00 | 91.44% | −0.53 | 0.9234 | 0.9191 | 2.51 ms | 4.74 ms | 2.37 ms |
| slots | 20 ms | 90.91% | −1.07 | 91.44% | −0.53 | 0.9113 | 0.9186 | 10.03 ms | 18.98 ms | 7.29 ms |
| slots | 50 ms | 90.91% | −1.07 | 90.37% | −1.60 | 0.9103 | 0.9069 | 24.95 ms | 47.37 ms | 15.74 ms |
| slots | 100 ms | 90.37% | −1.60 | 91.44% | −0.53 | 0.9051 | 0.9175 | 49.84 ms | 94.69 ms | 23.76 ms |
| batch | 5 ms | 91.98% (91.4–92.5) | +0.00 | 90.55% (90.4–90.9) | −1.43 | 0.9231 | 0.9099 | 2.24 ms | 4.60 ms | 2.27 ms |
| batch | 20 ms | 90.02% (89.8–90.4) | −1.96 | 90.02% (89.3–90.4) | −1.96 | 0.9033 | 0.9044 | 8.31 ms | 17.93 ms | 8.98 ms |
| batch | 50 ms | 82.89% (80.7–85.0) | −9.09 | 90.20% (89.8–90.9) | −1.78 | 0.8242 | 0.9056 | 19.96 ms | 43.71 ms | 21.46 ms |
| batch | 100 ms | **70.23%** (69.5–71.1) | **−21.75** | 91.44% (90.9–92.5) | −0.53 | 0.6835 | 0.9182 | 38.47 ms | 85.77 ms | 39.11 ms |

**How costs are aggregated.** Each per-visit cost is averaged over the 187 validation
visits, and then over seeds. "p95 delay" is the mean of each visit's 95th-percentile packet
delay. Byte overhead is 0% for every setting, by construction. Every 0 ms identity control
reproduced the baseline features exactly (tolerance 1e-12) and the baseline's predictions.

Plots in `reports/partner-defense/defense-validation-v1/plots/`:
- `validation-accuracy-vs-delay.svg` and `validation-macro_f1-vs-delay.svg`: fixed and
  adaptive panels against measured mean delay, with the undefended line.
- `validation-fixed-vs-adaptive.svg`
- `validation-per-site-recall-change.svg`

### Does retraining defeat the apparent protection?

Yes. Adaptive minus fixed accuracy, in pp:

| Bound | jitter | slots | batch |
|---:|---:|---:|---:|
| 5 ms | −2.50 | −0.53 | −1.43 |
| 20 ms | −2.67 | +0.53 | +0.00 |
| 50 ms | −1.60 | −0.53 | **+7.31** |
| 100 ms | −0.53 | +1.07 | **+21.21** |

- **`batch`.** Its only large effect is on the frozen model, and retraining erases it. The
  frozen model was trained on unbatched traffic, so batched bursts fall outside what it
  learned.
- **`jitter` and `slots`.** The frozen model is barely affected. The adaptive model is
  sometimes slightly *worse* than the frozen one, by 0.5–2.7 pp. That reflects a forest
  refit on slightly noisier timing features, not a meaningful defense. Even at only
  2–3 ms of mean delay, all three strategies show adaptive drops of 0.5–2.1 pp, which
  suggests refitting on noisier features accounts for drops of about this size.

### Delay trade-off and dominated settings

A setting is **dominated** when another defended setting has both lower or equal adaptive
accuracy and lower or equal mean delay, with at least one strictly lower. For the adaptive
attacker:

- **Non-dominated:** `batch` 5 ms, `jitter` 5 ms, `jitter` 20 ms.
- **Dominated:** every other setting. `jitter` 20 ms (12 ms mean delay) beats all of the
  50 ms and 100 ms settings of every strategy on both accuracy and delay.

For the frozen attacker the picture is different. `batch` is the only strategy whose
accuracy falls steadily as delay grows, and it does so with about half the mean delay of
`jitter` at the same bound (38 ms vs 71 ms at 100 ms).

### Per-site results

The table shows recall change at the 100 ms bound, seed mean. Sites have 6–10 validation
visits, so one visit is 10–17 pp of a site's recall.

| Site | batch fixed | batch adaptive | jitter fixed | jitter adaptive | slots fixed | slots adaptive |
|---|---:|---:|---:|---:|---:|---:|
| cnn | −89 | −4 | −4 | 0 | 0 | 0 |
| python | −73 | −3 | 0 | −10 | 0 | 0 |
| wikipedia | −60 | 0 | 0 | 0 | −10 | 0 |
| ubuntu | −59 | +4 | 0 | +4 | 0 | 0 |
| ted | −57 | 0 | 0 | 0 | 0 | 0 |
| stackoverflow | −40 | 0 | 0 | 0 | 0 | +10 |
| guardian | −27 | −7 | −10 | −10 | −10 | 0 |
| mozilla | −22 | −7 | −4 | −4 | −11 | 0 |

- **Frozen model under `batch`.** Recall collapses for cnn, python, wikipedia, ubuntu and
  ted. In seed 42, the 43 visits that became misclassified were mostly predicted as github
  (12), nasa (9) and openstreetmap (9). Batched traffic pushes predictions toward a few
  classes.
- **Adaptive model.** No site loses more than one visit's worth of recall under any
  strategy: the biggest drops are −7 pp (`batch`) and −10 pp (`jitter`, `slots`). Many
  sites are unchanged.

### Representative visits (metadata only)

`batch` 100 ms, seed 42, adaptive attacker:

- **Still identified:** 170 of 187 visits.
- **Newly hidden:** 4 visits that the undefended model got right:
  - a mozilla visit predicted as ubuntu (1,523 packets, 4.3 MB);
  - an openstreetmap visit predicted as mozilla (1,580 packets, 15.5 MB);
  - an apache visit predicted as mozilla (1,168 packets, 3.2 MB);
  - a guardian visit predicted as cnn (415 packets, 1.0 MB).

These are pairs the undefended model already tended to confuse. The 15 visits the
undefended model got wrong were mostly between similar documentation and news sites, such
as apache→debian and bbc→guardian. Traces have a median of 1,328 packets (range 20–7,184).

### Why timing-only defenses are limited here

- **What the model relies on.** The ten most important baseline features are mostly sizes
  and counts: `out_size_median` (0.071), `out_size_std`, `out_size_p75`, `out_size_p25`,
  `out_size_mean`, `out_bytes` and `out_packets`. Two are burst statistics
  (`out_burst_packets_std`, `out_burst_packets_max`) and only one is timing
  (`out_iat_mean`). The importances are descriptive, not causal.
- **What timing can change.** Count, byte and size features (32 of 107) are identical
  under every timing-only defense. These are exactly the features the retrained attacker
  leans on.
- **Measured changes at 100 ms.** These are median changes over validation traces:

  | Strategy | Burst counts | Mean incoming burst length | Median inter-arrival time | Packet count |
  |---|---:|---:|---:|---:|
  | batch | −32% | +47% | → 0 | 0% |
  | jitter | about −3% | about +3% | → 0 | 0% |
  | slots | 0% (provably) | 0% | → 0 | 0% |

  This explains why only `batch` moves the frozen model.

### Hypotheses (stated before running; see [strategies.md](strategies.md))

| Hypothesis | Verdict |
|---|---|
| H-jitter: small fixed drop, mostly recovered by adaptation | **Partly supported.** The fixed drop is small (≤0.9 pp). The adaptive model shows equally small drops of −1.4 to −2.7 pp, not a recovery. |
| H-slots: weak; the adaptive model recovers almost fully | **Supported.** At most −1.6 pp for either attacker. |
| H-batch: the most likely to reduce adaptive accuracy, but no large drop | **Partly supported.** It is the only strategy with a large effect, but that effect is on the frozen model. Its adaptive drops (−0.5 to −2.0 pp) are no larger than jitter's. |

### Seed variation

Seed min–max ranges are shown in the table above. The largest is `jitter` 5 ms adaptive at
88.8–92.0%. The three seeds are repeated simulations on the same 187 visits, not
independent datasets, so these ranges describe simulation variability only. No bootstrap
interval is reported. The planned resampling unit would be the validation visit, assuming
exchangeable visits, but visits from the same collection session are correlated.

### Validation decision (frozen before the reserved evaluation)

Applying the pre-stated rule from the plan below picks **`jitter` 20 ms**. It has the lowest
adaptive validation accuracy (89.30%), its seed range (88.2–89.8%) does not overlap the
undefended 91.98%, and no setting dominates it. The effect is only about 5 of 187 visits and
does not grow with more delay, so it is weak protection at best.

**Frozen configuration:** `configs/defense-validation.toml` (the full 31-setting grid) at the
commit that adds this document, with no retuning. `jitter` 20 ms is the pre-declared primary
setting for the reserved evaluation, and the other settings are reported alongside it.

## 2. Historical-test reproduction

Run `reference-repro-v1` evaluated the starter jitter on the already-inspected historical
test split (168 visits) and compared it with `reports/experiment-v1/results.json`:

- All 54 accuracy and macro F1 values matched, across baseline, fixed and adaptive, both
  splits, every bound and every seed.
- Maximum absolute difference: **0.0 pp** (`exact_match: true`).

| Setting | Fixed acc. | Adaptive acc. | Reference (fixed / adaptive) |
|---|---:|---:|---|
| none (baseline) | 93.45% (157/168), F1 0.9347 | — | 93.45%, F1 0.9347 |
| jitter 5 ms | 93.25% | 92.66% | identical |
| jitter 20 ms | 91.67% | 90.67% | identical |
| jitter 50 ms | 91.47% | 91.47% | identical |
| jitter 100 ms | 91.47% | 92.86% | 91.47% / 92.86% |

These numbers reproduce an already-inspected split. They were not used to choose any
setting.

## 3. Newly reserved data (final independent evaluation)

Rayyan collected three new sessions of one visit per site (seeds 2301–2303): 60 attempts,
59 eligible. He scored them with the frozen code and configuration at commit `c2c8d2d`,
with no retuning. The protocol is in `docs/reserved-defense-evaluation.md` and the results
table in `src/peekaboo/defense-reserved.csv`, both on `main`.

- Each adaptive model was fit on the defended **historical** training rows (448).
- Every setting is scored on the same 59 eligible visits.
- One visit is 1.69 pp. Jitter and batch use the mean of seeds 42–44.

| Strategy | Bound | Fixed acc. | Δ pp | Adaptive acc. | Δ pp | Adaptive F1 | Mean delay | p95 delay |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| none | — | 77.97% | — | 77.97% | — | 0.7613 | 0 | 0 |
| jitter | 5 ms | 80.79% | +2.82 | 79.66% | +1.69 | 0.7703 | 2.9 ms | 4.8 ms |
| **jitter** | **20 ms** | 80.23% | +2.26 | **78.53%** | **+0.56** | 0.7640 | 13.9 ms | 19.2 ms |
| jitter | 50 ms | 80.23% | +2.26 | 77.97% | +0.00 | 0.7494 | 38.1 ms | 48.3 ms |
| jitter | 100 ms | 79.66% | +1.69 | 80.23% | +2.26 | 0.7747 | 80.5 ms | 97.1 ms |
| slots | 5 ms | 83.05% | +5.08 | 77.97% | +0.00 | 0.7613 | 2.5 ms | 4.8 ms |
| slots | 20 ms | 79.66% | +1.69 | 77.97% | +0.00 | 0.7613 | 10.0 ms | 19.0 ms |
| slots | 50 ms | 77.97% | +0.00 | 77.97% | +0.00 | 0.7645 | 25.0 ms | 47.4 ms |
| slots | 100 ms | 81.36% | +3.39 | 76.27% | −1.69 | 0.7435 | 49.7 ms | 94.9 ms |
| batch | 5 ms | 74.01% | −3.96 | 79.10% | +1.13 | 0.7706 | 2.0 ms | 4.5 ms |
| batch | 20 ms | 71.19% | −6.78 | 80.23% | +2.26 | 0.7824 | 7.6 ms | 17.1 ms |
| batch | 50 ms | 65.54% | −12.43 | 79.10% | +1.13 | 0.7669 | 18.4 ms | 41.8 ms |
| batch | 100 ms | **55.37%** | **−22.60** | 75.71% | −2.26 | 0.7279 | 36.3 ms | 82.4 ms |

**Findings on reserved data:**

1. **The preselected setting failed.** The adaptive change for jitter 20 ms was +0.56 pp
   on reserved data, compared with −2.67 pp on validation. The validation result does not
   replicate, so timing jitter gives no measurable protection against an adaptive attacker.
2. **Batching again fools only the frozen model.** At 100 ms the frozen model drops by
   22.6 pp, but the adaptive attacker recovers to within 2.3 pp of undefended. This matches
   the validation pattern on fresh traffic.
3. **No adaptive result is distinguishable from no defense.** Every adaptive result is
   within ±2.3 pp (±1–2 visits) of undefended.
4. **The fingerprint drifts over time.** The undefended baseline is lower on fresh
   sessions: 77.97% versus 93.45% on the historical test. That is a baseline
   generalization issue (Rayyan's area), but it bounds what any defense comparison here
   can show.

**Conclusion:** timing-only defenses are not effective against an adaptive website
fingerprinting attacker in this setting. See [security-analysis.md](security-analysis.md).

## Experiment plan (recorded before the real runs)

**Conditions.** Undefended reference, `jitter`, `slots`, and `batch` at maximum per-packet
delays of 0, 5, 20, 50, and 100 ms. Seeds 42, 43, and 44 for the stochastic strategies;
one run per bound for deterministic `slots`. 0 ms runs once per strategy as an identity
control. Total: 31 settings.

**Attackers.**
- *Fixed:* the frozen baseline.
- *Adaptive:* the same hyperparameters, refit for each setting on defended training rows
  only. No extra adaptive tuning.

**Split use.** Training (448) is used only for adaptive fitting. Validation (187) is used
for all comparisons and decisions. The historical test (168) is used only for
reproduction.

**Metrics.** Accuracy and macro F1 (changes in pp), per-site recall, confusion matrices,
mean and p95 delay, finish extension, and byte overhead (an invariant).

**Decision rule.** Among non-dominated settings for the adaptive attacker, prefer the
lowest adaptive validation accuracy whose seed range does not overlap the undefended value.
Freeze the code and configuration before the reserved batch, and do not retune afterwards.

## Known simulation limits

- **No feedback or causality.** There is no TCP or browser feedback, no retransmission
  modelling, and no request→response causality: packets in opposite directions are delayed
  independently.
- **Not page-load time.** Delay is measured on the trace. Packets pushed past the 20 s
  window are kept, so a fixed-window observer would see slightly less.
- **Limited data.** A closed world of 20 sites, fresh-profile loopback captures, four
  collection dates, and one validation day with 6–10 visits per site.
- **No byte changes.** Byte overhead is 0% by construction. Padding, which would change
  the invariant size features that drive this classifier, is out of scope.
