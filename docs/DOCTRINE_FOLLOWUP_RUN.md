# Run S6 with all three optimizers

This revised update runs **S6 only**, using DeepSeek V4 Flash, Qwen 3.5 9B and
Gemma 4 31B as optimizers, with three repetitions each. It reuses the exact nine
original S2 skills and the existing S2/S4 test results. S2 and S4 are not rerun.
DeepSeek remains the common training and validation target. All three models
remain final-test targets. The doctrine requirement and other settings are
unchanged from the preceding S6 package.

This is follow-up version 1.1 for MARTIAL 0.3.2, based on repository commit
`8df10632963078657a3da2317cdbc7b7080b9776`. It installs over either the original
repository or the previous S6 update. Use a new study directory for this plan.
Previously prepared DeepSeek-only S6 runs are not silently expanded.

## 1. Install

Extract this revised ZIP into `Downloads\MARTIAL_doctrine_followup_update`.
From your existing MARTIAL repository root in PowerShell, run

```powershell
py "$env:USERPROFILE\Downloads\MARTIAL_doctrine_followup_update\install_update.py" --repo . --apply
.\.venv\Scripts\python.exe -m pip install -e .
```

The installer checks all files before writing and backs up replaced files under
`runs/update_backups`. It accepts the original code and the previous update,
and refuses conflicting local edits. Existing runs and credentials are preserved.
No new dependency or API key is needed. These commands use your existing `.venv`.

## 2. Prepare the new S6 study

Replace `runs/ml4d_main` with the directory of the completed original study.
It must contain its saved inputs, artifacts, sessions, selections and test results.

```powershell
.\.venv\Scripts\python.exe -m martial.doctrine_followup prepare --study runs/doctrine_required_all --from-study runs/ml4d_main
```

Preparation makes no model calls. It imports each optimizer's three original S2
skills, checks the corresponding S4 provenance and freezes the original inputs
and model settings. The only refinement and test condition is S6. Historical
answers are used for offline comparisons, never as optimizer input. Keep the
original study available until the result export is complete.

## 3. Check the plan and run

```powershell
.\.venv\Scripts\python.exe -m martial.doctrine_followup run --study runs/doctrine_required_all --dry-run --key-root .
.\.venv\Scripts\python.exe -m martial.doctrine_followup run --study runs/doctrine_required_all --key-root . --concurrency 10
```

The dry run checks frozen inputs, credential presence and planned workload.
**Only the second command starts paid inference.** It completes all nine
refinement sessions before validation, then selects one skill per session and
evaluates the nine selected skills on all three target models.

To resume after an interruption, repeat the same run command. Saved progress and
judge-attempt allowances are retained. Run only one process per study directory.
You can inspect progress with

```powershell
.\.venv\Scripts\python.exe -m martial.doctrine_followup status --study runs/doctrine_required_all
```

## 4. Export and send the results

```powershell
.\.venv\Scripts\python.exe -m martial.doctrine_followup export --study runs/doctrine_required_all --out exports/MARTIAL_S6_all_optimizers_results.zip
```

Upload that ZIP in this conversation. It contains the S6 results, matched
historical S2/S4 comparisons, exact skills, revision histories, doctrine-read
records, judgements, coverage and resource summaries. Credential files and raw
API journals are excluded. Partial runs can also be exported for diagnosis.

Reports are written under `runs/doctrine_required_all/reports/followup`. A report
can be marked partial when some answers remain unscorable or unresolved even
though refinement has finished. Its coverage and session status show the
remaining limitations. If the original run has moved, `report` and `export`
accept `--baseline-study NEW_PATH`, with the original frozen files still required.

## Planned workload

| Item | Number |
|---|---:|
| Optimizers | 3 |
| Repetitions per optimizer | 3 |
| New S6 refinement sessions | 9 |
| Maximum evaluated candidates, including the initial skills | 90 |
| Maximum training answer records | 17,910 |
| Maximum validation answer records | 8,910 |
| Final-test configurations | 27 |
| Planned S6 final-test answer records | 5,130 |
| Maximum total answer records | 31,950 |

Each answer also requires judging. At the planning ceiling, one target and one
judge call per answer plus at most 540 optimizer calls gives 64,440 model calls.
Early stopping can reduce this total. Failed judge outputs and HTTP retries can
increase request counts. No S2 construction or S2/S4 final testing is scheduled.

## Optional offline check

```powershell
.\.venv\Scripts\python.exe -m martial.doctrine_followup demo --study runs/doctrine_followup_demo_all
```

This checks the three-optimizer S6 workflow with a small mock dataset and no API
calls. Mock answers are deliberately unscorable and comparisons are unavailable.
They are not experimental results. Use a new demo directory.
