# Baseline reliability work on rayyan-dev

The partner's 803-visit dataset, 107-feature interface, baseline model, and
experiment-v1 results remain frozen. Development experiments write separate
reports and do not replace these inputs.

## Completed investigation

Run from the repository on D: after activating the analysis environment:

```powershell
. .\scripts\use-d-drive.ps1
& .\.venv-research\Scripts\python.exe scripts/audit-baseline.py
& .\.venv-research\Scripts\python.exe scripts/compare-baselines.py
```

The comparison refuses to overwrite an existing report. It fits candidates on
448 training visits and scores only the 187 validation visits. Historical test
rows are removed before fitting/scoring. Models are temporary and are not saved
over the shared baseline.

| Feature family | Validation accuracy | Validation macro F1 |
|---|---:|---:|
| All 107 features | 91.98% | 0.9229 |
| Exclude outgoing size statistics | 83.42% | 0.8374 |
| Exclude timing features | 92.51% | 0.9281 |
| Exclude burst features | 91.98% | 0.9210 |

Removing outgoing size statistics hurts validation performance substantially.
Removing timing adds only one correct validation prediction (173 versus 172).
That is insufficient evidence to replace the baseline. These are exploratory
comparisons motivated by a known fresh failure, not independent final results.

The audit compared six recorded collection settings across 32 historical sessions.
The only differences were absent collector-revision labels in seven early
sessions. This does not establish equivalent network conditions or page content.
The earlier raw-reextraction check reproduced historical features exactly, while
the fresh GitHub visit had unusual outgoing sizes and burst lengths. The cause
of that shift remains unresolved.

Historical errors had median winning forest scores of 0.27 on validation and
0.3033 on test. The fresh mistake scored 0.3833. These observations do not justify
an arbitrary confidence cutoff; forest scores are not calibrated probabilities.

## Fresh-visit display

The dashboard's Fresh visit tab displays the separately collected visit, actual
label, prediction, ranking, capture-quality errors, and pending visual review.
It does not combine one fresh result with historical test accuracy or hide errors.
The supplied command collects a fresh browser profile through the existing CLI.

## Next collection and evaluation boundary

Collect development visits across all 20 sites, not only GitHub. Mark their role
before collection and keep them outside the accepted 803-visit index. Preserve
session settings, capture hashes, quality flags, and screenshots. Inspect failures
without silently deleting them from the denominator.

Use those development visits to investigate repeatability and collection drift.
Choose model changes using development/training/validation data. Before final
evaluation, freeze both our model and the partner's strategies/configurations.
Then collect a separate, newly reserved batch across the 20 sites on later
sessions. Do not inspect predictions from that batch until both sides are frozen.
The final batch does not exist yet; current historical results must not be
presented as evidence that the fresh-visit failure is fixed.
