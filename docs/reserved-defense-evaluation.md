# Reserved defense evaluation

## Frozen inputs

Use the original experiment-v1 classifier with SHA-256 `0caf1addba09aa7bd183762881ad708af17ee4dbd2dfd4c065857e56b9ce5544`. Use `configs/sites.csv` with SHA-256 `f852c8e5757275458b05105033ac63fe3ce4e2a803d7889624477e1e63371eba`.

The defense implementation and `configs/defense-validation.toml` are frozen at `c2c8d2dcef093ac08ae2091850888c15c7d61da9`. Report the preselected 20 ms jitter condition and the full 31-setting grid. Fit each adaptive model only on its corresponding defended historical training rows.

## Collection design

Collect three separate sessions of one visit per site (60 planned attempts). Use seeds 2301, 2302 and 2303 in session order, 20-second windows, and 10 seconds between visits. Store each under data/reserved/defense-v1/session-N. Use the existing collector quality rules. Retain interrupted attempts, exclusions and reasons. Review screenshots before revealing predictions.

## Scoring and reporting

Use the same eligible visits for each paired comparison. Bind extracted traces to visit IDs, source hashes, website labels and capture sessions. Verify disjointness from all previously used visits and sessions before scoring. Record attempted, eligible, correct and unscored counts by session. Report fixed and adaptive accuracy, macro F1, per-site recall, and mean and p95 simulated packet delay. Preserve failed settings and report the denominator for every comparison. Report the reserved experiment separately from the published validation results.
