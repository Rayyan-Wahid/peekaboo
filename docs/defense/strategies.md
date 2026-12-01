# Timing-defense strategy specifications

All strategies share the interface and return structure below and are registered in
`peekaboo.defense.STRATEGIES`:

```python
strategy(trace, max_delay_ms, seed, source_hash) -> (defended_trace, costs)
```

- **Inputs used for scheduling:** timestamps, directions, flow IDs, the experiment seed,
  and the capture hash. Site labels and predictions are never passed in. Tests check the
  function signatures and confirm that extra trace keys cannot influence the schedule.
- **Preserved for every strategy:** packet count, each packet's size, direction, and flow,
  the order within each `(flow, direction)`, finite and nondecreasing output times, and
  unmodified inputs.
- **Costs:** `mean_packet_delay_ms`, `p95_packet_delay_ms`, `max_packet_delay_ms`,
  `trace_finish_extension_ms`, and `byte_overhead_percent` (always 0).
- **Zero bound** returns the input unchanged (bit-identical arrays, all costs 0).
- **Empty trace:** `ValueError`. This matches the starter, and `feature_vector` also rejects
  empty traces. A **singleton trace** is valid and is delayed by at most the bound.
- **Invalid input** raises `ValueError`. That covers a negative, NaN, infinite, boolean,
  non-numeric, or missing bound; arrays of unequal length or that aren't 1-D; unordered or
  non-finite times; non-positive sizes; and directions other than ±1.
- **Observation boundary:** packets delayed past the 20 s window are kept, and the extension
  is reported as `trace_finish_extension_ms`.
- **Ties** in delivery time are broken by original packet order (stable sort).

## Why timing-only defenses are limited here

There are 107 features. Each strategy can change only some of them. The counts below were
measured with `feature_vector` on random multi-flow traces at a 50 ms bound.

| Feature group | Count | jitter | slots | batch |
|---|---:|---|---|---|
| Counts, bytes, size statistics, direction fractions | 32 | unchanged | unchanged | unchanged |
| Burst structure (burst counts, packets/bytes per burst) | 34 | can change | **unchanged** | can change |
| Timing (duration, inter-arrival times, burst durations) | 41 | can change | can change | can change |

At least 32 features carry the same information after any timing-only defense. An attacker
retrained on defended traffic can lean on them. The research question is whether disturbing
the other 34 to 75 features, within a few tens of milliseconds, lowers accuracy at all.

## 1. `jitter`: independent uniform jitter (starter, reference point)

See [reference.md](reference.md) for the full rule. It is stochastic: each nonzero bound
runs with seeds 42, 43, and 44.

**Hypothesis.** Small independent delays blur inter-arrival statistics. They only change
burst structure where packets of opposite directions arrive within the bound of each other.
The frozen model may lose some accuracy, and a retrained model should recover most of it.
The reference experiment observed exactly this: 100 ms gave a −1.98 pp fixed change and
−0.59 pp adaptive on the historical test.

## 2. `slots`: deterministic periodic release slots

**Scheduling rule.** Let `S = max_delay_ms`. The slot clock starts at the visit's first
packet (trace time 0). A packet arriving at `t` is released at `t` if `t` lies on a
boundary `kS` (tolerance 1e-12 s); otherwise it is released at `ceil(t / S)·S`. Packets in
the same slot are released together, in original order.

| Parameter | Meaning |
|---|---|
| `max_delay_ms` | Slot width `S`. 0 disables the defense. |
| `seed`, `source_hash` | Accepted for the common interface and **unused**. The schedule is deterministic. |

**Maximum per-packet wait.** Less than `S` in exact arithmetic. With floating-point guards,
it is clamped to `[0, S]`.

**Ordering rule.** Release time is a nondecreasing function of arrival time, so the
**global** packet order is unchanged. That includes every flow/direction order and the
merged direction sequence.

**Expected effect on features.** Timing is quantised: most inter-arrival times become 0 or
a multiple of `S`, and duration is rounded up to a slot boundary. Burst structure is
**provably unchanged**, so all 34 burst-count and burst-size features stay identical.

**Hypothesis.** Removing fine timing (sub-slot inter-arrival patterns) may hurt the frozen
model, which learned from unquantised timing. A retrained model sees the same 66 order and
size features as before, plus quantised timing, so slots should be **weak against
adaptation**. This is a control for "timing values only, no structural change". Because it
is deterministic, there is **one run per bound**. Repeating it would not be evidence of
random variation.

**Edge cases.** Tied timestamps are released together. Packets that already lie on a
boundary, such as the first packet at t = 0, are not delayed. Multiple flows and
alternating directions do not affect each other, because the rule depends only on `t`. A
packet at 19.999 s with `S = 100 ms` is released at 20.000 s and kept.

**Real-world counterpart.** A sender-side pacer that flushes queued packets on a fixed
timer started at the first queued packet.

## 3. `batch`: stochastic per-direction burst batching with bounded hold

**Scheduling rule.** Let `B = max_delay_ms`. Each direction is handled separately, with all
flows of that direction batched together:

1. The earliest unbatched packet opens a batch at its arrival time `a` and draws a hold
   `H ~ U[0, B)` from a seeded RNG (tag `batch`, the experiment seed, and the capture hash).
2. Every packet of that direction arriving in `[a, a + H]` joins the batch.
3. The whole batch is released at `a + H`, in original order. The next packet of that
   direction opens a new batch.

| Parameter | Meaning |
|---|---|
| `max_delay_ms` | Upper bound `B` on each hold. 0 disables the defense. |
| `seed` | Experiment seed; seeds 42, 43, 44 for each nonzero bound. |
| `source_hash` | Capture SHA-256, giving each visit an independent but reproducible schedule. |

**Maximum per-packet wait.** The opening packet waits `H < B`, and later members wait
`a + H − t ≤ H`. The defense is **bounded** with no unbounded queue: a batch never waits
for a later packet, and a new batch opens only after the previous one is released.

**Ordering rule.** Batch release times strictly increase within a direction, and members
keep their order. Order within a direction (across all flows) is therefore preserved,
which is stronger than per-flow order. The **interleaving between directions changes**:
outgoing packets held until `a + H` can move past incoming packets that arrived in between.

**Expected effect on features.** Same-direction packets released together become
contiguous in the merged sequence. That means **fewer, longer bursts**, and within-batch
inter-arrival times become 0. Burst counts, packets per burst, and bytes per burst all
change. The tests check that the outgoing burst count decreases on random traces.

**Hypothesis.** Unlike slots, batching changes the structural burst features that
Random-Forest fingerprinting often relies on. If any of these timing defenses hurts the
adaptive attacker, batching is the most likely. It still leaves the 32 count, byte, and
size features intact, so a large adaptive drop is **not** expected.

**Edge cases.** Tied timestamps in the same direction join the same batch. A tie between
directions at a release time is broken by original order. With alternating directions,
each direction batches independently, so a request/response ping-pong within `H` becomes
one outgoing run followed by one incoming run. A singleton forms one batch. A packet near
20 s is released at up to 20 s + `B` and kept.

**Real-world counterpart.** A per-direction send buffer that flushes when its oldest
packet's random hold expires. In a real stack this would interact with TCP feedback, which
is not simulated.

## Hand-computed examples (asserted in `tests/test_defense.py`)

**slots, S = 10 ms.** Arrivals (ms) are 0, 3, 10, 12, 25. Releases are 0, 10, 10, 20, 30.
Delays are 0, 7, 0, 8, 5, giving mean 4 ms, max 8 ms, and finish extension 5 ms. The order
is unchanged.

**batch, B = 10 ms.** Arrivals (ms) are 0↑, 2↑, 4↓, 6↑, 30↓ (↑ outgoing, ↓ incoming), with
holds fixed by a test stub at 5, 1 (outgoing) and 8, 9 (incoming).

- Outgoing batches: {0, 2} released at 5, then {6} released at 7.
- Incoming batches: {4} released at 12, then {30} released at 39.
- Delivered order is ↑5, ↑5, ↑7, ↓12, ↓39. The direction sequence goes from 4 bursts to 2.
- Delays are 5, 3, 8, 1, 9, giving mean 5.2 ms, max 9 ms, and finish extension 9 ms.

## Out of scope

Padding, dummy packets, and live Linux `tc netem` shaping are excluded unless the team
agrees to expand the scope, consistent with the proposal ("padding is an optional
extension"). No strategy here adds bytes.
