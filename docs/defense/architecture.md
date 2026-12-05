# Project architecture

Peekaboo asks two questions. Can a passive observer identify which of 20 known websites
someone visits, using only the metadata of encrypted HTTPS traffic? And can changing the
timing of that traffic make identification harder? The system has five stages. The first
four existed before the defense work (Rayyan). The defense subsystem (Zoha) plugs in after
feature extraction and reuses the frozen model.

## End-to-end pipeline

```
 ┌──────────────┐   ┌───────────────┐   ┌──────────────────┐   ┌──────────────────┐
 │ 1 Collection │──▶│ 2 Extraction  │──▶│ 3 Baseline model │──▶│ 5 Dashboard      │
 │ Selenium +   │   │ tshark →      │   │ Random Forest,   │   │ Streamlit:       │
 │ CONNECT proxy│   │ metadata trace│   │ date splits      │   │ results, replay  │
 │ + tshark     │   │ → 107 features│   │ (frozen model)   │   │                  │
 └──────────────┘   └───────┬───────┘   └────────┬─────────┘   └────────▲─────────┘
   data/raw/ (PCAP)         │ traces/*.npz       │ baseline.joblib      │ CSV / JSON
                            ▼                    ▼                      │
                    ┌─────────────────────────────────────────────┐     │
                    │ 4 Defense subsystem (this work)             │─────┘
                    │ defense.py: jitter | slots | batch          │
                    │ defense_evaluation.py: fixed vs adaptive    │
                    │ → reports/partner-defense/<run>/            │
                    └─────────────────────────────────────────────┘
```

| Stage | Code | Input | Output |
|---|---|---|---|
| 1. Collection | `src/peekaboo/collect.py`, `scripts/collect-pilot.ps1` | `configs/sites.csv` (20 public pages) | `data/raw/<session>/` captures, manifests, screenshots |
| 2. Extraction | `src/peekaboo/features.py` | Accepted captures | `data/processed/analysis-v1/`: traces, `features.csv`, `visits.jsonl`, `dataset.json` |
| 3. Baseline | `src/peekaboo/experiment.py` | `features.csv`, date splits | `models/experiment-v1/baseline.joblib`, `reports/experiment-v1/` |
| 4. Defense | `src/peekaboo/defense.py`, `src/peekaboo/defense_evaluation.py` | Traces, frozen model, configs | `reports/partner-defense/<run>/` |
| 5. Dashboard | `src/peekaboo/dashboard.py` | Saved reports and traces | Local web page (127.0.0.1:8501) |

The command-line entry point is `python -m peekaboo` (`cli.py`), with the subcommands
`collect`, `extract`, `experiment`, `predict` and `doctor`. The defense runner is
`python -m peekaboo.defense_evaluation`.

## Stages 1–3: attack pipeline (shared, frozen)

**Collection.**
- Selenium opens each site in a fresh Chrome profile with the cache disabled.
- QUIC is disabled, so all traffic is HTTPS over TCP.
- Traffic goes through a local HTTP CONNECT proxy that forwards TLS unchanged. It has no
  keys and decrypts nothing.
- tshark captures only the proxy's port on loopback. One capture covers one visit.
- Visits are randomized and paced across sessions on four dates. Failed or suspicious
  visits are logged and kept out of training.
- 803 visits were accepted (about 40 per site).

**Extraction.** For each visit, the extractor keeps only TCP payload byte counts after
the plaintext CONNECT exchange. Each packet becomes four values:

| Array | Meaning |
|---|---|
| `time` | Seconds from the first packet, within a 20 s window |
| `size` | Payload bytes |
| `direction` | +1 browser→proxy (outgoing), −1 proxy→browser (incoming) |
| `flow` | Anonymous connection index |

Hostnames, IP addresses, ports, TLS server names and payload contents are never saved as
features. From each trace, `feature_vector()` computes 107 numbers:

| Group | Count | Examples |
|---|---:|---|
| Counts, bytes, size statistics, direction fractions | 32 | `out_packets`, `in_bytes`, `out_size_median` |
| Burst structure | 34 | `out_bursts`, `in_burst_bytes_mean` |
| Timing | 41 | `duration`, `all_iat_*`, `*_burst_duration_*` |

A burst is a maximal run of consecutive packets in the same direction.

**Baseline model.**
- A 300-tree `RandomForestClassifier` with balanced class weights and seed 42.
- Splits are by collection date: train on Oct 28–29 (448 visits), validate on Oct 30
  (187), test on Oct 31 (168).
- The leaf size was chosen on validation, and the model is frozen.

## Stage 4: defense subsystem

### Components

```
defense.py
  validate_trace / validate_bound   shared input contract (clear ValueErrors)
  _rng(seed, capture_hash, tag)     per-visit reproducible randomness (no labels)
  jitter_trace                      starter: independent U[0,B) + per-flow/direction FIFO
  slot_trace                        deterministic periodic release slots
  batch_trace                       per-direction burst batching, hold ~ U[0,B)
  _finish                           stable sort by delivery + cost computation
  STRATEGIES                        name → {function, stochastic}

defense_evaluation.py
  parse_config / load_config        TOML validation (names, bounds, seeds, splits, paths)
  expand_settings                   (strategy, bound, seed) grid; 0 ms = identity control
  load_inputs                       load_dataset + model bundle checks + trace integrity
  evaluate_setting                  defend → features → frozen model + refit adaptive model
  run_evaluation                    provenance, incremental outputs, failure recording
  summarize / aggregate             CSVs, dominance, SUMMARY.md (no retraining)
  delay_plot / bound_plot / site_plot   dependency-free SVG plots
```

### Data flow for one setting (for example `batch`, 100 ms, seed 42)

```
for each visit in train ∪ evaluated split:
    trace (time,size,direction,flow) ──strategy(trace, 100, 42, capture_sha256)──▶ defended trace + costs
    defended trace ──feature_vector──▶ 107 features in the model's column order

frozen baseline.predict(defended validation rows)            → "fixed" attacker
forest(baseline hyperparameters).fit(defended TRAIN rows)    → "adaptive" attacker
adaptive.predict(defended validation rows)
metrics(): accuracy, macro F1, per-site, confusion matrix; costs averaged per visit
append to settings.jsonl / per_visit.csv; update run.json
```

### Shared contract

All three strategies follow the same contract:

- **Interface:** `strategy(trace, max_delay_ms, seed, source_hash) -> (defended_trace, costs)`.
  This preserves the starter's interface. The cost keys are `mean_packet_delay_ms`,
  `p95_packet_delay_ms`, `max_packet_delay_ms`, `trace_finish_extension_ms` and
  `byte_overhead_percent`.
- **Timing only:** packets are never added, removed or resized. Delays are bounded by
  `max_delay_ms`. Order within a flow and direction is preserved. The input is never
  mutated.
- **Deterministic:** randomness comes only from the experiment seed and the capture
  hash, so a visit always gets the same schedule. Site labels and predictions never reach
  scheduling.
- **Zero-delay control:** a 0 ms setting must reproduce the baseline features exactly
  (within 1e-12), or the setting fails.

Rules, worked examples and edge cases are in [strategies.md](strategies.md).

## Design decisions and why

| Decision | Reason |
|---|---|
| Simulate defenses on stored traces instead of live `tc netem` | Repeatable, no lab network needed, and every setting sees identical visits. The trade-off is that TCP and browser feedback are not modelled (see [security-analysis.md](security-analysis.md)) |
| Reuse the shared `load_dataset`, `feature_vector`, `forest` and `metrics` | Defended numbers stay comparable to the baseline, and the frozen extractor and trainer are untouched |
| Two attackers: frozen and adaptive | A defense that only fools a model trained on undefended traffic is not real protection; the proposal required both |
| Adaptive models are refit on defended training rows only | Prevents leakage. A spy-estimator test fails if any validation or test row reaches `fit` |
| Validation for decisions; historical test only for reproduction | The test day was already inspected. A fair final score needs newly reserved data |
| Run names are never reused, and every attempt is recorded | Results can't be silently overwritten or cherry-picked |
| Hashes of the model, dataset and code, plus the git commit, in every `run.json` | Any result can be traced to its exact inputs |
| SVG plots written by hand, without matplotlib | Avoids changing the shared pinned dependency set |

## Trust boundaries and data handling

- **Model file.** `baseline.joblib` is pickle-based, so loading it can run code. Only the
  trusted file from the team's own ZIP is loaded. Its SHA-256 is checked and recorded.
- **Input integrity.** The verify scripts check package checksums. The runner rechecks
  manifest hashes, trace hashes and feature order before it does anything.
- **No identifying data.** Features never contain hostnames, IPs, ports or payloads. Raw
  captures (which include CONNECT hostnames) and all generated data stay out of Git.
- **Simulation label.** All defense outputs carry a "SIMULATION" label, so they can't be
  mistaken for live-network measurements.

## Repository layout (defense-relevant paths)

```
configs/defense-validation.toml     main comparison grid (31 settings)
configs/defense-reference.toml      starter reproduction on validation + historical test
src/peekaboo/defense.py             strategies
src/peekaboo/defense_evaluation.py  runner, summaries, plots
tests/test_defense.py               strategy contract and hand-computed schedules (20 tests)
tests/test_defense_evaluation.py    config, isolation, end-to-end, provenance (14 tests)
docs/defense/                       this documentation
reports/partner-defense/<run>/      generated results (Git-ignored)
```
