# Traffic-volume feature experiment

Reproduce with `scripts/compare-volume.py` in the research environment. Results
are saved separately in `reports/volume-comparison/results.json`; an existing
report is never overwritten. The frozen model's hash is checked before and after.
Cached development features must reproduce every saved baseline prediction.

Two Random Forest candidates use the original historical training rows, seed,
tree count and validation-only leaf-size selection. Historical test rows are
removed before fitting/scoring. Development visits never enter training. The
original feature extractor, model and partner inputs remain unchanged.

| Model | Historical validation | Balanced development | Targeted repeats |
|---|---:|---:|---:|
| Frozen baseline | 91.98% | 65/78 | 16/24 |
| Remove absolute packet/byte/burst totals | 89.84% | 65/78 | 16/24 |
| Packet-size distributions and direction fractions only | 77.54% | 54/78 | 16/24 |

The balanced batches retain two unscored attempts, outside the 78 scored visits.
Targeted checks are selected-site diagnostics, not a 20-site accuracy estimate.

| Session | Baseline | Without totals | Size distributions/fractions |
|---|---:|---:|---:|
| development-v1 | 9/19 | 9/19 | 8/19 |
| development-v2 | 18/20 | 18/20 | 17/20 |
| development-v3 | 19/20 | 19/20 | 13/20 |
| development-v4 | 19/19 | 19/19 | 16/19 |
| repeatability-v1 | 1/6 | 1/6 | 2/6 |
| repeatability-v2 | 6/6 | 6/6 | 6/6 |
| repeatability-v5 | 5/6 | 5/6 | 5/6 |
| repeatability-v6 | 4/6 | 4/6 | 3/6 |

Removing totals fixes one development error but introduces another. The smaller
feature family fixes two development errors but introduces 13, and exchanges one
targeted error for another. Reporting only fixes would conceal these regressions.

Neither candidate supports replacing the baseline. Lower packet counts can mark
changing capture conditions without being the feature causing misclassification.
Removing totals also does not guarantee independence from volume: burst and timing
statistics can still change when less content arrives. The smaller family also
removes timing and burst information, so its regression is not a pure test of
volume alone.

No new model is saved or promoted. This is exploratory reuse of development and
validation data, not independent proof. A next distinct experiment could examine
training-session diversity or partial-load augmentation, with separate candidate
outputs and evaluation by whole session. Agree on that experiment before expanding
training data or replacing the shared baseline; do not request repeated captures
merely to obtain a better displayed score.
