# Security analysis: website fingerprinting and timing defenses

**In short.** HTTPS hides the content of a page but not the shape of its traffic. In our
20-site closed-world experiment:

- A Random Forest given only packet sizes, directions and timings identified the visited
  site **93.45%** of the time on a held-out day (random guessing: 5%).
- Timing-only defenses cost 2–71 ms of simulated mean delay and did not protect against an
  attacker who retrains on defended traffic. The best result cut that attacker's accuracy by
  only **2.67 percentage points**.
- One defense, burst batching, cut a non-adapting attacker to **70.23%**, but retraining
  restored **91.44%**.
- On **59 newly reserved visits** from fresh sessions, the same pattern held. The frozen,
  preselected defense (jitter 20 ms) gave no protection: the adaptive attacker scored
  78.53% against 77.97% undefended. Batching at 100 ms fooled the frozen model (55.37%)
  but not the retrained one (75.71%).

The main lesson: a defense that leaves packet sizes and counts unchanged cannot hide sites
whose fingerprints live in sizes and counts. All defense numbers are trace simulations, not
live-network measurements.

## 1. Threat model

| Aspect | Assumption |
|---|---|
| Adversary | A passive on-path observer, such as someone on shared Wi-Fi, an employer network or an ISP. They can see encrypted packets but cannot decrypt TLS or modify traffic |
| What they observe | Per-packet timestamp, size and direction, and connection grouping, for one page visit at a time |
| What they know | Which 20 sites are possible (closed world). They have labelled example visits to train a classifier |
| Goal | Name the website from the traffic metadata alone |
| Adaptive adversary | Knows which defense is deployed and retrains on traffic defended the same way. This is the realistic case, as in Deep Fingerprinting (Sirinam et al., 2018) |
| Defender | Can delay outgoing and incoming packets within a bound. Cannot add bytes (padding is out of scope) |

Hostnames, IPs, TLS server names and payloads were deliberately **excluded** from the
model's features. This tests what leaks *even if* those obvious identifiers were hidden,
for example behind a VPN or with Encrypted Client Hello.

## 2. Attack results (baseline)

| Measure | Result |
|---|---|
| Historical test accuracy (Oct 31, 168 visits) | **93.45%** (157/168), macro F1 0.9347 |
| Validation accuracy (Oct 30, 187 visits) | 91.98%, macro F1 0.9229 |
| Random guess / majority class | 5% / 2.98% |
| Most important features | Outgoing packet sizes: `out_size_median`, `out_size_std`, `out_size_p75` |

**Interpretation.** Each site's page requests a distinctive set of resources, so the sizes
of the browser's requests and the server's responses form a stable fingerprint across
days. On validation, the errors that remain are mostly between similar sites: apache↔debian,
bbc↔guardian/cnn, rust/wikimedia↔debian.

**This confirms the proposal's premise:** HTTPS protects confidentiality of content, not
privacy of which site is being browsed.

**The fingerprint weakens over time.** On 59 fresh visits collected later in new sessions
(Rayyan's reserved set), the same frozen model scored **77.97%** (46/59), compared with
93.45% on the historical test day. Pages and network conditions change, so an attacker
would need to retrain periodically. Even so, 78% is still about 16 times random guessing.

## 3. Defenses evaluated

All three defenses only delay packets. Each has a hard per-packet delay bound
(0, 5, 20, 50 or 100 ms) and keeps every packet, size and per-connection order. Specs are
in [strategies.md](strategies.md).

| Defense | Idea | What it can change |
|---|---|---|
| `jitter` (starter) | Independent random delay per packet | Timing; burst structure slightly |
| `slots` | Release packets only on a fixed clock (every B ms) | Timing only. Burst structure is provably unchanged |
| `batch` | Hold same-direction packets for a random time and release them together | Timing **and** burst structure |

None of them can change the 32 count, byte and size features.

## 4. Defense results (validation, 187 visits, undefended accuracy 91.98%)

| Defense | Bound | Frozen attacker | Adaptive attacker | Mean delay | p95 delay |
|---|---:|---:|---:|---:|---:|
| jitter | 20 ms | 91.98% (±0.00 pp) | **89.30% (−2.67 pp)** | 12.3 ms | 19.1 ms |
| jitter | 100 ms | 91.09% (−0.89) | 90.55% (−1.43) | 71.2 ms | 96.5 ms |
| slots | 100 ms | 90.37% (−1.60) | 91.44% (−0.53) | 49.8 ms | 94.7 ms |
| batch | 50 ms | 82.89% (−9.09) | 90.20% (−1.78) | 20.0 ms | 43.7 ms |
| batch | 100 ms | **70.23% (−21.75)** | 91.44% (−0.53) | 38.5 ms | 85.8 ms |

These are means of 3 seeds for jitter and batch; slots is deterministic. The full 31-setting
table, per-site recall, confusion matrices and plots are in [results.md](results.md) and the
run folders.

**Findings.**

1. **Retraining defeats the only strong effect.** Batching at 100 ms makes the frozen model
   misclassify 43 more visits. It pushes predictions toward github, nasa and openstreetmap,
   and per-site recall for cnn, python, wikipedia, ubuntu and ted falls by 57–89 pp. An
   attacker retrained on batched traffic recovers 21.2 of the 21.8 lost points. The frozen
   model failed because batched traffic looked unlike anything it was trained on, not
   because the site information was hidden.
2. **Jitter and slots are ineffective.** Changes for either attacker stay between +0.4 and
   −2.7 pp. That is at most 5 of 187 visits, close to the noise from retraining a forest on
   slightly perturbed features. The protection does **not** grow with delay: jitter at
   100 ms protects less than jitter at 20 ms.
3. **The best trade-off still gives almost nothing.** The non-dominated settings for the
   adaptive attacker are jitter 5 ms, jitter 20 ms and batch 5 ms. Every 50 ms and 100 ms
   setting is dominated: another setting has both lower attacker accuracy and less delay.
   Paying more delay bought no privacy.
4. **Reproduction.** The starter's earlier numbers reproduced exactly (0.0 pp over 54
   comparisons). This confirms the pipeline is deterministic and the comparisons are fair.

### Final evaluation on newly reserved data (59 visits)

Rayyan collected three new sessions of one visit per site: 60 attempts, of which 59 were
eligible. He then ran the frozen defense code and configuration (commit `c2c8d2d`) once,
without retuning. Results are from `src/peekaboo/defense-reserved.csv` on `main`. One visit
is 1.69 pp. Jitter and batch use the mean of three seeds.

| Defense | Bound | Frozen attacker | Adaptive attacker | Mean delay |
|---|---:|---:|---:|---:|
| none | — | 77.97% | 77.97% | 0 |
| **jitter (preselected)** | **20 ms** | 80.23% (+2.26 pp) | **78.53% (+0.56 pp)** | 13.9 ms |
| jitter | 100 ms | 79.66% (+1.69) | 80.23% (+2.26) | 80.5 ms |
| slots | 100 ms | 81.36% (+3.39) | 76.27% (−1.69) | 49.7 ms |
| batch | 50 ms | 65.54% (−12.43) | 79.10% (+1.13) | 18.4 ms |
| batch | 100 ms | **55.37% (−22.60)** | 75.71% (−2.26) | 36.3 ms |

- **The preselected defense failed.** The small validation drop for jitter 20 ms
  (−2.67 pp) did **not** carry over. On fresh data the adaptive attacker did slightly
  *better* than with no defense.
- **The batching pattern repeated on new data.** Batching again fooled only the frozen
  model, by −22.6 pp at 100 ms, and retraining again recovered almost everything.
- **Every adaptive result was within ±2.3 pp of undefended,** which is ±1–2 visits. That is
  indistinguishable from no defense.

## 5. Why timing-only defenses fail here

- **The fingerprint lives in sizes and counts.** The classifier's top features are packet
  sizes and counts. Any timing-only defense leaves these 32 features *identical*, so the
  retrained attacker simply relies on them.
- **Timing was never the main signal.** Removing fine timing entirely (slots quantize every
  gap to the slot clock, and all strategies drive the median inter-arrival time to 0)
  barely changes accuracy.
- **Structure can be disturbed, but it can be relearned.** Batching changes burst counts by
  −32% and burst lengths by +47%. These changes are consistent for each site, so a
  retrained model learns the new shape. Hiding a site needs changes that make *different*
  sites look the same, not just changes that make each site look different from before.

This matches the literature cited in the proposal. Effective website-fingerprinting
defenses such as WTF-PAD (Juarez et al., 2016) and FRONT/GLUE (Gong & Wang, 2020) add
**dummy packets**, which cost bandwidth, because size and volume features dominate.

## 6. Performance and cost

| Cost | Finding |
|---|---|
| Simulated latency | Mean added delay of 2–71 ms per packet, and 2–73 ms trace-finish extension. Batching achieves its frozen-model effect with half the mean delay of jitter at the same bound |
| Bandwidth | 0% overhead. This holds **by construction** for timing-only simulation, not as a measurement |
| Page-load time | **Not measured.** Delaying packets in a real stack slows TCP and the browser, so the real slowdown would likely exceed the simulated delay |
| Compute | The full 31-setting evaluation runs in 147 s and the reference in 71 s on a laptop. Verifying the 803 traces takes 22 s |

## 7. Validity and limitations

- **Simulation, not live traffic.** There is no TCP feedback, retransmission or
  request→response causality. A live defense would interact with congestion control, which
  could leak or hide more.
- **Loopback proxy captures, not Wi-Fi or ISP traces.** Segmentation and timing differ
  from a real network vantage point.
- **Closed world, small scale.** 20 known sites, one page each, fresh browser profiles, four
  collection dates. Real browsing includes unknown sites, caching and many pages per site.
- **Small evaluation sets.** 187 validation visits, with 6–10 per site. One visit changes
  overall accuracy by 0.53 pp and site recall by 10–17 pp.
- **Three seeds are not three datasets.** Seed ranges describe simulation variability on
  the same visits. No confidence interval is claimed.
- **Small final test.** The independent reserved evaluation has 59 visits (about 3 per
  site), so one visit is 1.69 pp. It can confirm that there is no large effect, but it
  can't resolve differences of a few points.

## 8. Lessons learned

1. **Test against an adaptive attacker.** Batching looked like a 22-point win against the
   frozen model. Against the retrained model it was worth half a point. Reporting only the
   frozen result would have badly overstated the protection.
2. **Know what the classifier uses before designing a defense.** Inspecting feature
   importance and which features each defense can change explained the results before
   they arrived.
3. **Small validation wins may not survive fresh data.** Jitter 20 ms was chosen by a
   rule fixed in advance for its −2.67 pp validation drop. On reserved data the change was
   +0.56 pp. Freezing the choice before seeing new data is what made this failure visible
   instead of hidden.
4. **More delay is not more privacy.** The 50 ms and 100 ms settings were all dominated.
   Cost should be justified by measured protection, not assumed.
5. **Reproducibility checks pay off.** Matching the earlier experiment exactly showed that
   any differences in the new results come from the defenses, not from the pipeline.
6. **Engineering discipline prevents self-deception.** Several safeguards keep the results
   honest:
   - fixed date splits, and adaptive training on training rows only;
   - validation for decisions, with the inspected test set used only for reproduction;
   - zero-delay identity controls;
   - unique run names and hashes in every result.

## 9. Recommendations and future work

- **To defend against this attack:** change sizes and volume, not only timing. Options
  include padding to fixed size buckets, dummy traffic (FRONT/GLUE-style), or constant-rate
  tunnels. Each needs a cooperating endpoint and costs bandwidth. The proposal kept padding
  as an optional extension.
- **If timing is used,** combine batching with padding. Batching changes burst structure
  cheaply, and padding removes the size signal the adaptive attacker falls back on.
- **Measure live.** Repeat the best settings with Linux `tc netem` on a validated capture
  setup to measure real page-load cost and retransmissions.
- **Evaluate more broadly.** Collect a larger reserved set with more visits per site, and
  extend to open-world settings with unknown sites.

## 10. Ethics

All traffic was generated by the team on their own devices, visiting public pages without
logins, with pacing to avoid load on the sites. No other users' traffic was captured, and
nothing was decrypted. Raw captures, which contain hostnames, never leave the team's
machines and are excluded from Git.
