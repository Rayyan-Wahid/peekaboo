# Shortened-trace training experiment

Run `scripts/compare-prefix-training.py` in the research environment. Results and
per-visit predictions are saved in `reports/prefix-training/results.json`. Existing
results cannot be overwritten. No replacement model artifact is saved.

## Method

Use the original 448 historical training visits plus prefixes ending 5 and 10
seconds after each trace's first selected payload packet. Skip a prefix if it is
identical to the full trace. This produces 887 extra examples, 1335 training rows
total. Prefixes preserve packet sizes, directions and flow identities and do not
modify the original trace arrays. Cached source trace checksums are verified.

Use the same Random Forest configuration and validation-only leaf selection as
the baseline. The 187 historical validation visits remain full-length; historical
test visits are not scored. No development visit or derivative enters training.
Every saved development prediction is first reproduced from its feature cache
with the frozen baseline. The original model hash must remain unchanged.

## Results

| Evaluation | Frozen baseline | Prefix-trained candidate |
|---|---:|---:|
| Historical validation | 91.98% | 92.51% |
| development-v1 | 9/19 | 10/19 |
| development-v2 | 18/20 | 19/20 |
| development-v3 | 19/20 | 19/20 |
| development-v4 | 19/19 | 19/19 |
| Balanced development total | 65/78 | 67/78 |
| repeatability-v1 | 1/6 | 0/6 |
| repeatability-v2 | 6/6 | 6/6 |
| repeatability-v5 | 5/6 | 5/6 |
| repeatability-v6 | 4/6 | 3/6 |
| Targeted repeat total | 16/24 | 14/24 |

Two balanced-development errors are fixed, but two previously correct targeted
visits become errors. Validation improves by only one visit. This is mixed
evidence, not a reliable generalization improvement. Do not promote the candidate
or conceal its targeted regressions. Two unscored balanced-development attempts
remain excluded from accuracy and retained in the attempted count.

## Limits and decision

An early-stop prefix is not a simulation of slower internet, browser latency, or
arbitrary missing resources. Correlated prefixes are not additional independent
visits. Equal per-row weights give traces with more usable prefixes more training
weight. Session/browser differences and prior development inspection remain
limitations. The selected-site checks are reported separately, not pooled into a
20-site accuracy headline.

Keep the original baseline and partner inputs unchanged. Feature removal and this
prefix experiment have not solved fresh-session variability. Before another model
search, agree on whether to expand training-session diversity in a separate
experiment or retain the current baseline and report its limitation. Neither path
supports claiming that the fresh-visit issue is fixed; a new independent final
evaluation is still required after both project components are frozen.
