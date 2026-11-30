# Session-diversity experiment

Run `scripts/compare-session-diversity.py` in the research environment. Detailed
training identities and predictions are in `reports/session-diversity/results.json`.
No candidate model is saved, promoted or substituted for the partner's baseline.

Each of four candidates trains on the original 448 historical training visits
plus three of the four balanced development batches. The fourth batch is held
out completely. Code rejects overlap in either visit IDs or session IDs between
training and evaluation. Historical validation/test rows are not used; forest
settings, including leaf size, are fixed to the existing baseline. Two unscored
development attempts are not training examples and remain reported as unscored.

| Held-out batch | Frozen baseline | Candidate trained on other batches |
|---|---:|---:|
| development-v1 | 9/19 | 10/19 |
| development-v2 | 18/20 | 19/20 |
| development-v3 | 19/20 | 19/20 |
| development-v4 | 19/19 | 19/19 |
| Across held-out predictions | 65/78 (83.33%) | 67/78 (85.90%) |

The 67/78 result combines predictions from four different models, each excluding
its evaluation session. It is not a single deployable model's measured accuracy.
Two errors are fixed and none introduced on these held-out predictions.

All candidates also score the same four targeted batches, which never enter
training. These repeated evaluations must not be counted as independent visits.

| Candidate excluded batch | repeat-v1 | repeat-v2 | repeat-v5 | repeat-v6 | Total |
|---|---:|---:|---:|---:|---:|
| Frozen baseline | 1/6 | 6/6 | 5/6 | 4/6 | 16/24 |
| development-v1 | 1/6 | 6/6 | 6/6 | 4/6 | 17/24 |
| development-v2 | 1/6 | 6/6 | 6/6 | 4/6 | 17/24 |
| development-v3 | 1/6 | 6/6 | 5/6 | 5/6 | 17/24 |
| development-v4 | 2/6 | 6/6 | 6/6 | 4/6 | 18/24 |

No targeted prediction regresses in this experiment. However the difficult first
repeat remains mostly incorrect. Do not choose the fourth candidate merely
because it has the best score on these already-inspected targeted visits.

## Decision and limits

Adding session examples has modest positive evidence; it does not establish a
reliable fresh-visit solution. Training-set size and session diversity increase
together, so this experiment cannot separate their effects. It also uses future
sessions to predict earlier ones in some folds and is not a prospective forecast.
Development results informed the experiment design, so this is exploratory
cross-validation, not independent final-test evidence.

The original 803-visit dataset, accepted index, historical splits and partner
model remain unchanged. The added training examples exist only in memory for
these experiments. Baseline predictions are reproduced from every feature cache,
and the frozen model checksum is verified at the end.

Do not keep searching until a favorable score appears. The next decision is
whether to prepare a separately named candidate trained on the historical train
set plus all four development sessions for a prospective evaluation. That would
require freezing its settings and collecting new, separate later-session data;
it would not replace the shared model without agreement. Partner defense work
can continue against its current frozen baseline meanwhile.
