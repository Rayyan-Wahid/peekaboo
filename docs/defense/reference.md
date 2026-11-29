# Reference: the starter jitter and its reproduction

## How the starter works (`jitter_trace`)

1. **Seeding.** `sha256(f"{seed}:{capture_sha256}")` is computed and its first 8 bytes
   seed a NumPy `default_rng`. Scheduling therefore depends only on the experiment seed and
   the capture hash, never on the site label. The same visit gets the same schedule in every
   run.
2. **Delays.** Each packet independently draws a candidate delay `U[0, B)`, where `B` is
   `max_delay_ms`.
3. **Ordering.** The trace is walked in original order. Within one `(flow, direction)`, a
   packet's delivery time becomes `max(own candidate, previous delivery in that flow/direction)`.
   This keeps per-connection, per-direction order (no simulated TCP reordering). Different
   flows and opposite directions may interleave differently.
4. **Bound.** Inheriting a predecessor's time still respects the bound. The predecessor
   arrived no later (`t_prev ≤ t_i`) and was delivered by `t_prev + B`, so the wait is at most
   `t_prev + B − t_i ≤ B`.
5. **Output.** Packets are stable-sorted by delivery time and every array is reordered
   together. Costs are the mean, p95, and max per-packet delay, the trace-finish extension
   (`last delivery − last original arrival`), and byte overhead fixed at 0.

**Why zero delay reproduces the baseline.** With `B = 0`, every draw is exactly 0. The
running maximum over nondecreasing times leaves them unchanged, and a stable sort of an
already-sorted array is the identity, ties included. The defended arrays therefore equal
the originals bit for bit, so the 107 features are identical. The runner enforces this: any
0 ms setting must reproduce the saved feature matrix within 1e-12, or the run fails.

## Assumptions and what this cannot simulate

- **TCP feedback.** ACK clocking, congestion windows, flow control, and retransmissions
  would respond to added delay. Here, timestamps move and nothing else does.
- **Application dependencies.** Delaying a request in reality also delays its response
  and any resources it triggers. The simulation delays each packet independently, so a
  response can stay early relative to its delayed request. Cross-direction causality is
  not modelled.
- **Actual page loading.** Mean delay and finish extension measure edits to the trace.
  They are not page-load times.
- **Observation window.** Traces were cut to `[0, 20 s)` before defending. Packets that are
  pushed past 20 s are kept, as the assignment contract requires, so `duration` can exceed
  20 s. A real fixed-window observer would drop them.
- **Fresh-profile loopback captures** of 20 known sites (closed world). These are not
  Wi-Fi or ISP vantage points.

## Code changes relative to the starter

`jitter_trace` keeps its signature, cost keys, RNG derivation, and output for every valid
trace. `test_starter_seed_derivation_is_unchanged` re-derives the schedule independently
to pin this. The only change is shared input validation, which turns some silent
misbehaviour into clear `ValueError`s: unequal array lengths, a missing key, 2-D arrays,
non-positive sizes, directions other than ±1, and non-numeric or boolean bounds.

## Reproduction procedure

```powershell
. .\scripts\use-d-drive.ps1
.\.venv-research\Scripts\python.exe -m peekaboo.defense_evaluation `
    --config configs/defense-reference.toml --run-name reference-repro-v1
```

This evaluates the frozen baseline and the 0/5/20/50/100 ms jitter grid (seeds 42, 43, 44)
on validation and on the historical test split. Test is allowed here
(`allow_historical_test = true`) **only** to compare against
`reports/experiment-v1/results.json`. It is never used to choose settings. The comparison
is written to `run.json → reference_comparison`, with per-setting accuracy and macro-F1
differences in percentage points and an `exact_match` flag.

The reference experiment reused the baseline as the "adaptive" model at 0 ms. This runner
retrains it on the identical training features with the same `random_state`. A
deterministic Random Forest should produce identical predictions. A nonzero difference
there would point to a library or version difference, not to a defense effect.

## Reference numbers to reproduce (from the reference experiment)

| Quantity (historical test, 168 visits) | Reference |
|---|---:|
| Baseline accuracy / macro F1 | 93.45% / 0.9347 |
| Jitter 100 ms, fixed model (mean of 3 seeds) | 91.47% |
| Jitter 100 ms, adaptive model (mean of 3 seeds) | 92.86% |

## Observed reproduction (2026-11-30)

The inputs came from `peekaboo-partner-inputs-2026-11-28.zip`. `verify-partner-inputs.py`
reported PASS: 1618 files, 803 traces, 107 features, baseline 157/168.

| Item | Value |
|---|---|
| Command / run name | command above, run name `reference-repro-v1` (71 s) |
| Git commit (`run.json → code.git`) | `44b743b`, no uncommitted changes |
| Python, numpy, scikit-learn, joblib | 3.13.16, 2.5.4, 1.9.1, 1.6.0 (pinned lock; private uv-managed Python 3.13 in `.venv-research`) |
| Model SHA-256 | `0caf1addba09aa7bd183762881ad708af17ee4dbd2dfd4c065857e56b9ce5544` |
| Dataset manifest SHA-256 | `63bc69237cc410fa208c995f022ce3b3037314c952c2021228f2f0c0fc1f95c3` |
| Baseline validation / test accuracy | 91.98% / 93.45% (157/168), test macro F1 0.9347 |
| Jitter 100 ms test, fixed / adaptive (3-seed mean) | 91.47% / 92.86% |
| Max absolute difference vs reference (pp) | **0.0** over 54 comparisons (`exact_match: true`) |
| Explanation of any difference | None to explain |

Every number reproduces exactly: baseline, all bounds, all seeds, both attackers, and both
splits. The input package was built with Python 3.13.7, and this run used 3.13.16 with the
same pinned libraries. The patch-version difference had no observable effect. Retraining
the 0 ms "adaptive" model instead of reusing the baseline also gave identical predictions,
as expected for a deterministic forest. See [results.md](results.md) section 2 for the
per-bound table.
