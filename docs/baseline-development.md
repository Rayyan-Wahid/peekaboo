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

## Fresh 20-site development batch (7 November 2026, Pakistan time)

The batch attempted each site once: 19 candidate captures, and one TED
ERR_EMPTY_RESPONSE failure retained as an unscored attempt. All 20 screenshots
were inspected; Guardian had a substantial consent overlay, and Ubuntu and
Stack Overflow showed cookie banners. Review observations and screenshot hashes
are saved separately in `reports/development-v1/visual-review.json`.

The unchanged baseline got **9/19 scored visits correct (47.37%)**. GitHub was
again classified as Ubuntu. Other mistakes included Stack Overflow, Rust, BBC,
OpenStreetMap, Apache, Internet Archive, Python, EFF, and Debian. This small batch
does not provide a reliable per-site accuracy estimate, but demonstrates that
the earlier fresh failure was not isolated.

| Previously explored feature family | Correct fresh visits |
|---|---:|
| All features | 9/19 |
| Exclude outgoing size statistics | 6/19 |
| Exclude timing | 10/19 |
| Exclude bursts | 9/19 |

Each candidate was fitted on historical training data with leaf size selected
on historical validation data. No development visit entered fitting. These
comparisons do not establish a reliable fix, so the shared model was not replaced.

All fresh total-packet counts and outgoing-byte totals were within the respective
site's training range. Outgoing median size was outside that range for 6/19,
outgoing p75 size for 7/19, and maximum outgoing burst length for 7/19. This is
descriptive evidence of feature differences, not a causal explanation. Chrome
changed from patch .74 to .80, and the GitHub landing headline also changed.

Reproduce the descriptive analysis after collection/evaluation:

```powershell
& .\.venv-research\Scripts\python.exe scripts/diagnose-development.py
& .\.venv-research\Scripts\python.exe scripts/compare-development.py
```

Reports and a separate development feature cache remain under the ignored
`reports/development-v1/` directory. Existing diagnostic outputs are protected
against accidental overwrite. Repeated development sessions are needed before
choosing changes; an independent final batch must still wait until both sides
freeze their implementations.

## Dashboard presentation

The dashboard's Fresh visit tab displays the separately collected visit, actual
label, prediction, ranking, capture-quality errors, and pending visual review.
It does not combine one fresh result with historical test accuracy or hide errors.
The supplied command collects a fresh browser profile through the existing CLI.

## Comparison of all four development sessions

| Batch | Correct / scored | Unscored | Accuracy |
|---|---:|---:|---:|
| v1 | 9/19 | 1 | 47.37% |
| v2 | 18/20 | 0 | 90.00% |
| v3 | 19/20 | 0 | 95.00% |
| v4 | 19/19 | 1 | 100.00% |
| All batches | 65/78 | 2 | 83.33% |

The later three batches alone scored 56/59 (94.92%). They were requested after
inspecting v1, so the all-batch result must remain visible. These are development
sessions, not an independent final test. All 78 saved predictions were reproduced
from their extracted features using the same unchanged baseline model, and the
source manifest checksums match their evaluation reports.

The later mistakes were Wikimedia predicted as Rust and Ubuntu as Wikimedia in
v2, and BBC as Guardian in v3. Their screenshots show the intended websites.
The excluded v4 Ubuntu screenshot shows the page with a cookie banner, but its
earlier DOM check recorded zero text while loading. Keep the original exclusion:
the later screenshot is not evidence that the page met the earlier quality check.
All 60 screenshots in v2-v4 have now been visually reviewed. Their intended sites
are visible. Additional observations include missing TED images in v3, an ad-frame
failure on CNN in v2, video loading indicators, consent overlays, and a NASA survey
popup. These are recorded in each batch's `visual-review.json` with screenshot
hashes. They do not retrospectively change collection acceptance or model inputs.

All four batches recorded the same browser patch, driver, capture-tool version,
collector revision, capture duration, and fresh-profile policy. Outgoing median
size was outside its site's training range for 6, 2, 1, and 3 visits respectively;
outgoing p75 size for 7, 1, 3, and 1; maximum outgoing burst length for 7, 3, 3,
and 2. Total packet counts were outside training ranges for 0, 11, 4, and 7.
No single range check explains the accuracy difference. These observations
support session variability but do not identify its cause or justify replacing
the baseline. In particular, the browser patch cannot by itself explain the
difference between v1 and the later batches because it is identical across them.

For GitHub specifically, the failed v1 visit had 181 outgoing packets, outgoing
median size 102 bytes, p75 size 337 bytes, and maximum outgoing burst 21 packets.
The correct v2-v4 visits had 248-276 outgoing packets, median sizes 88-89 bytes,
p75 sizes 113.25-117 bytes, and maximum outgoing bursts 53-58 packets. Similar
screenshots therefore do not imply similar packet features. This is an observed
association, not proof that one feature or network condition caused the mistake.

Screenshots are quality-review evidence only. The model extracts 107 numerical
features from packet timing, TCP payload sizes, directions, counts, and bursts;
it never reads screenshot pixels, page text, logos, hostnames, or IP addresses.

A targeted repeat uses `configs/repeatability-sites.csv` (GitHub, BBC, Wikimedia)
with two visits per site. Its `repeatability-v1` output is development data and
must not be pooled into the balanced 20-site headline results: these sites were
chosen because of prior inconsistent predictions.

The 11 November targeted repeat completed six candidate visits and scored 1/6:
both GitHub visits were predicted as Stack Overflow, both Wikimedia visits as
Wikipedia, and BBC was predicted as Guardian once and BBC once. All screenshots
were reviewed; the correctly classified BBC capture showed prominent image
placeholders. This is not an estimate of 20-site accuracy. It reproduces poor
performance under an agent-launched collection but does not identify a cause.
Earlier user-launched sessions performed better; launch context, elapsed time,
site content, and network conditions are confounded. A same-day matched repeat
from the user's terminal is the next useful comparison, not further blind tuning.

Use `scripts/diagnose-development.py --batch development-v2` (and v3/v4) to
generate each batch's feature diagnosis once. Then run `scripts/compare-sessions.py`
to check provenance, reproduce predictions, and write
`reports/development-comparison/results.json`. The dashboard lists every batch
and pools counts rather than averaging percentages. It rejects pooling different
model hashes or duplicate visit identities.

## Collection commands and final evaluation boundary

The isolated development workflow is:

```powershell
.\scripts\collect-development.ps1 -Driver D:\path\to\chromedriver.exe -BatchName development-v1
. .\scripts\use-d-drive.ps1
& .\.venv-research\Scripts\python.exe -m peekaboo.development --folder data/development/development-v1 --model models/experiment-v1/baseline.joblib --output reports/development-v1/results.json
```

The collector writes a development-purpose marker before visiting any sites and
refuses to overwrite a batch. The evaluator refuses non-development data and
existing output paths, verifies capture hashes/drop logs/screenshots, and retains
failed attempts in its report. It does not fit a model or change accepted indices.
The dashboard displays this batch separately from historical test results.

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
