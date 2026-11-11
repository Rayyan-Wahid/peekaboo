# Running and explaining the Peekaboo demonstration

From the checkout on D:, launch the dashboard:

```powershell
.\scripts\start-dashboard.ps1
```

Open `http://127.0.0.1:8501`. The saved historical results, model bundles, and
processed traces must already be present; source alone does not include them.

1. Explain that the classifier sees traffic metadata, not decrypted page content.
   Screenshots confirm which page loaded; they are not classifier inputs.
2. Show Baseline results: 157/168 correct on the historical October 31 split.
   State that those scores have already been inspected and are not a new final test.
3. Show Replay a trace. Label it a saved capture, and explain that the displayed
   forest scores are not calibrated confidence or unknown-website detection.
4. Show Fresh visit and all four development batches. Include the low first batch:
   65/78 correct overall, two unscored attempts. Discuss session variability rather
   than presenting only the later 94.9% result.
5. Show the recorded screenshot observations. Cookie overlays, missing secondary
   resources, and changing page content are limitations of controlled page visits.
6. The existing Defense comparison is the starter jitter simulation. The partner's
   new strategies are not integrated yet and must not be represented as completed.

For an actual new visit, run from a second PowerShell terminal:

```powershell
.\scripts\fresh-demo.ps1 -Site github
```

This uses a fresh browser profile and requires the collection environment,
Wireshark capture support, and a compatible cached Chrome driver. Refresh the
dashboard after the command finishes. A failed prediction is a result to explain,
not something to conceal by repeatedly rerunning until it succeeds. A quality
failure should be displayed as unscored, separately from classification errors.

The targeted repeatability batch is diagnostic: its sites were selected after
seeing errors. Do not combine it with the balanced 20-site accuracy headline.

## Before the final joint evaluation

- Preserve the frozen partner inputs and agree on the exact model version.
- Integrate the partner's reviewed defense runner and documented result schema.
- Freeze both sides' settings before inspecting a new reserved test batch.
- Report fixed and adaptive attackers, simulated delay, and all failed visits.
- Complete the joint conclusions from those results. Timing edits do not measure
  actual page-load latency or live-network protection.

No merge into main or publication is part of this demonstration workflow.
