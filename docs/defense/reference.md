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

## Observed reproduction

**Pending: the generated inputs have not yet been supplied to this checkout.** This
working copy contains no `data/processed/analysis-v1`, `models/experiment-v1`, or
`reports/experiment-v1`. Only the source code was available, so the unit and synthetic
end-to-end tests were the only things run. After the inputs are supplied and the command
above is run, record the following here:

| Item | Value |
|---|---|
| Command / run name | |
| Git commit (`run.json → code.git`) | |
| Python, numpy, scikit-learn, joblib | |
| Model SHA-256, dataset manifest SHA-256 | |
| Baseline validation / test accuracy | |
| Max absolute difference vs reference (pp) | |
| Explanation of any difference | |

Known possible sources of difference: the frozen model was trained under Python 3.13 with
the pinned lock (use `.venv-research`); other Python, scikit-learn, or joblib versions can
change unpickling or tree predictions. Do not silently accept a nonzero difference. Report
it in the table.
