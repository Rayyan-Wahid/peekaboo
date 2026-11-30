# Loading conditions and prediction reliability

Run `scripts/analyze-loading.py` in the research environment to regenerate
`reports/loading-analysis/results.json`. This joins saved evaluation outcomes,
hash-verified manifests and feature diagnoses without changing models or captures.
The report retains per-visit, per-batch and within-site summaries. Missing or zero
load-event timestamps are missing measurements, not instantaneous loads.

## Evidence from the current saved runs

Four balanced development batches contain 80 attempts: 65 correct, 13 incorrect,
and two unscored. Four completed targeted batches (v1, v2, v5, v6) contain 24 scored
attempts: 16 correct and eight incorrect. Targeted results are kept separate and
are not a representative 20-site accuracy estimate. Interrupted v3/v4 remain
listed as unevaluated runs with three and one recorded attempts respectively.

| Measurement | Development correct / incorrect | Targeted correct / incorrect |
|---|---|---|
| Median request-to-first-byte | 275 / 318 ms | 364 / 313 ms |
| Median observed load event | 2478 / 3557 ms | 3659 / 2552 ms |
| Missing load event | 6 of 65 / 2 of 13 | 1 of 16 / 2 of 8 |
| Median selected payload packet count | 2003 / 1005 | 1042 / 590 |

17 of 21 scored errors have ready-state `complete`. A completed main document
therefore does not establish that the traffic is representative of training, nor
does it establish that all dynamic content and images loaded. Screenshot review
also found incomplete visual content in some correctly classified visits.

Within-site comparisons support investigating traffic volume: incorrect visits
have lower median packet counts for 11 of the 12 development sites with both
outcomes (Wikimedia is the exception), and all three targeted sites. For targeted
BBC the medians are 1917 packets when correct versus 650 when incorrect; GitHub
1042 versus 866; Wikimedia 597 versus 420. These small, session-confounded groups
are descriptive evidence, not independent statistical tests or proof of cause.
Ten development errors came from the first session, so session effects matter.

## Interpretation and next experiment

Neither main-document latency nor `readyState` alone explains the failures.
Lower observed traffic volume is a stronger lead, but could reflect different
resources, loading progress, browser/network conditions, or packet segmentation.
There is no justified threshold for discarding visits or declaring bad internet.
Keep every quality-eligible error in the denominator.

Next compare the frozen baseline with exploratory models that reduce dependence
on absolute traffic volume, using historical training/validation and whole
development sessions for evaluation. Keep the original model and partner inputs
unchanged. Report every session, including regressions; do not select only a
favorable capture or claim an improvement from six targeted visits. Any selected
replacement still requires a separately reserved final evaluation after freezing.

The saved timing is for the main document. Request-to-first-byte combines network
and server delay; response transfer is not a connection-speed measurement. We
have no direct CPU-load measurement or reliable historical quiet-network label.
Browser versions and execution permissions also changed between some repeats.
