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
6. Show Reliability audit: the prospective pilot tied at 19/19 for both models,
   with one unscored Stack Overflow verification page. Show the recorded screenshot
   observations and sampled integrity checks. Do not infer that variability is fixed.
7. Open Defense comparison and start with the final reserved evaluation. It scored
   59 of 60 visits across three sessions, with EFF unscored in Session 3. Show the
   undefended 46/59 result, then explain that the preselected 20 ms jitter raised
   recognition slightly. At 100 ms batching, recognition fell to 55.37% for the
   original classifier and recovered to 75.71% after retraining.
8. Use the accuracy versus delay chart to compare the strategies. Show the validation
   and historical starter results below for context. Explain that the delay values
   come from simulating packet waiting time.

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

## Saved evidence for the final evaluation

The completed run is under `reports/partner-defense/reserved-defense-v1-retry/`.
Use `INTERPRETATION.md` for the findings, `per_session.csv` for the breakdown by
session, and `plots/` for accuracy, macro F1, and per-site recall. The dashboard
ships a small aggregate table derived from that run.

To reproduce the reserved evaluation from the repository root, use the saved
captures, completed visual reviews, frozen dataset and model, and the pinned
research environment. Use a fresh run name for each execution.

```powershell
. .\scripts\use-d-drive.ps1
$snapshot = Join-Path $env:TEMP ('partner-defense-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $snapshot | Out-Null
git archive --format=zip --output="$snapshot/source.zip" c2c8d2dcef093ac08ae2091850888c15c7d61da9
if ($LASTEXITCODE -ne 0) { throw 'Fetch the frozen partner commit before reproducing the run.' }
Expand-Archive -LiteralPath "$snapshot/source.zip" -DestinationPath $snapshot
$env:PYTHONPATH = Join-Path $snapshot 'src'
$env:Path = 'C:\Program Files\Wireshark;' + $env:Path
$run = 'reserved-defense-reproduction-v1'
& .\.venv-research\Scripts\python.exe scripts/evaluate-reserved-defense.py $run
if ($LASTEXITCODE -ne 0) { throw 'Reserved evaluation failed. Keep the run directory for review.' }
& .\.venv-research\Scripts\python.exe scripts/summarize-reserved-defense.py "reports/partner-defense/$run"
```
