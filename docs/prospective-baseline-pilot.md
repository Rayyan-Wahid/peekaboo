# Frozen prospective baseline comparison

## Completed pilot: November 13, 2026 (Pakistan time)

Session `20261112T222833Z-65dc2f` attempted all 20 websites. Both frozen models
correctly classified all 19 quality-eligible visits: 19/19 each, zero fixes and
zero regressions. Stack Overflow showed a Cloudflare human-verification page and
was excluded by the existing quality rules. It remains one unscored attempt;
this is not 20/20 accuracy. Successful scored predictions covered 19/20 attempts.

All 20 screenshots were reviewed; hashes and observations are saved separately in
`reports/prospective-v1/visual-review.json`. Guardian displayed a consent overlay,
Ubuntu a cookie banner, CNN a failed ad frame, and TED missing hero/thumbnail
images with text visible. These observations do not retrospectively alter the
automated eligibility rules. Original evaluation reports retain their initial
pending-review field; the separate review file records completion.

Both model hashes still match the frozen protocol. This pilot provides no
observed advantage for the new candidate. Recommendation: retain the original
baseline and keep the candidate separate. A single successful session does not
resolve prior session variability or establish performance across networks.
The final joint defense evaluation remains outstanding.

The user-authorized separate candidate is `models/session-candidate-v1/baseline.joblib`.
It uses the same 107 features and fixed Random Forest settings as the original,
trained on 448 historical training visits plus 78 eligible development-v1..v4
visits (526 total). No historical validation/test or targeted-repeat visits enter
training. This does not change the accepted dataset, splits or partner model.

`scripts/freeze-session-candidate.py` created the model and `protocol.json` once.
The protocol records source hashes, training identities, both model checksums,
freeze time, all previously observed identities/sessions, website-list checksum,
and the pilot plan: all 20 sites, one visit each, seed 1313, 20-second windows.
No hyperparameter tuning or automatic model promotion occurs in this pilot.

## Run from PowerShell

Pause streaming, downloads and active browsing, then run:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File D:\Peekaboo\peekaboo\scripts\compare-fresh.ps1
```

The launcher sets D: caches, checks model/site-list hashes and the exact cached
ChromeDriver version, then writes the comparison purpose before collection.
It uses the installed matching driver; it never downloads one implicitly.
Captured data stays under `data/development/prospective-v1`. A pre-existing batch
is refused, including an interrupted run; preserve it for review rather than
deleting it and silently retrying.

Both models evaluate the same new captures. Outputs are separate files under
`reports/prospective-v1`: `baseline.json`, `candidate.json`, `comparison.json`.
The evaluator rejects visits collected before freezing and any previously seen
visit/session. It checks the declared collection plan against the frozen protocol.
Each model's full report retains failures. Paired correct counts use only visits
successfully scored by both, and separately count attempts excluded from that
paired comparison. Screenshot review remains pending until performed manually.

## Interpretation

This is one prospective baseline pilot, not the final joint defense evaluation.
All model choices are fixed before inspecting its predictions. Report the complete
result even if accuracy declines. One visit per website cannot establish robustness
across sessions or justify automatic promotion. If the pilot informs another model
change, it becomes development evidence; new independent data is needed afterward.
The partner continues using experiment-v1 regardless of the pilot outcome until a
replacement is explicitly agreed. No push or merge is part of this workflow.
