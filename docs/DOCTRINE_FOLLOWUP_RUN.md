# Run S6 with all three optimizers

The S6 runner executes **S6 only**, using DeepSeek V4 Flash, Qwen 3.5 9B and
Gemma 4 31B as optimizers, with three repetitions each. It reuses the exact nine
saved S2 skills and the existing S2/S4 test results. S2 and S4 are not rerun.
DeepSeek remains the common training and validation target. All three models
are final-test targets. See the [S6 protocol](DOCTRINE_FOLLOWUP.md) for the
mandatory consultation requirement and shared experimental settings.

## 1. Prerequisites

S6 is included in the repository; no separate update installer is required.
Follow the [repository quick start](../README.md#quick-start) for the Python
environment, installation and API key setup. Run the commands below from the
repository root in PowerShell. If you have already installed MARTIAL in editable
mode, use the existing environment. The S0–S5 study must be available locally.

## 2. Prepare the new S6 study

Use a separate S6 study directory and specify the completed S0–S5 study as the
source. It must contain its saved inputs, artifacts, sessions, selections and
test results. The examples use `runs/ml4d`; change the path if necessary.

```powershell
.\.venv\Scripts\python.exe -m martial.doctrine_followup prepare --study runs/doctrine_required_all --from-study runs/ml4d
```

Preparation makes no model calls. It imports each optimizer's three original S2
skills, checks the corresponding S4 provenance and freezes the original inputs
and model settings. The only refinement and test condition is S6. Historical
answers are used for offline comparisons, never as optimizer input. Keep the
original study available until the result export is complete.

## 3. Check the plan and run

```powershell
.\.venv\Scripts\python.exe -m martial.doctrine_followup run --study runs/doctrine_required_all --dry-run --key-root .
.\.venv\Scripts\python.exe -m martial.doctrine_followup run --study runs/doctrine_required_all --key-root . --concurrency 5
```

The dry run checks frozen inputs, credential presence and planned workload.
**Only the second command starts paid inference.** It completes all nine
refinement sessions before validation, then selects one skill per session and
evaluates the nine selected skills on all three target models.

To resume after an interruption, repeat the same run command. If eligible
failed records remain, add `--retry-failed`; exhausted judgement-attempt limits
are retained. The concurrency argument can be adjusted on resumption. Run only
one process per study directory, and do not prepare an already-running study
again. Inspect progress with

```powershell
.\.venv\Scripts\python.exe -m martial.doctrine_followup status --study runs/doctrine_required_all
```

## 4. Report and export results

After testing, the following command regenerates the S6 reports from the saved
study and its historical S2/S4 results, without model calls.

```powershell
.\.venv\Scripts\python.exe -m martial.doctrine_followup report --study runs/doctrine_required_all --baseline-study runs/ml4d
```

For complete quantitative evaluation without the large answer and judge texts,
use the compact export. It contains question-level scores, paired comparisons,
selection and consultation metadata, and resource accounting.

```powershell
.\.venv\Scripts\python.exe export_martial_s6_compact.py --study runs/doctrine_required_all --baseline-study runs/ml4d --out exports/MARTIAL_S6_compact_results.zip
```

The separate diagnostic export samples 300 matched cases across the 27 test
configurations and includes available saved answers and judgements from S0–S6,
with the corresponding references and scenario documents. It is intended for
qualitative review, not representative frequency estimates.

```powershell
.\.venv\Scripts\python.exe export_martial_s6.py review --study runs/doctrine_required_all --baseline-study runs/ml4d --cases 300 --out exports/MARTIAL_S6_targeted_review.zip
```

The selected-skill export reproduces the nine frozen S6 texts and merges their
records into the existing publication manifest. It requires the 36 original
published S1–S4 records and checks their text hashes. Existing skill files are
not modified. See [skills/README.md](../skills/README.md) for the artifact
inventory and public-release limitations.

```powershell
.\.venv\Scripts\python.exe export_martial_s6.py skills --study runs/doctrine_required_all --baseline-study runs/ml4d --out exports/MARTIAL_S6_publication_skills.zip
```

All three offline export commands require new output ZIP filenames. The compact
and diagnostic archives are for analysis; review data and permissions before
sharing them. For a complete archival export including saved answers,
judgements, skills and revision histories, use:

```powershell
.\.venv\Scripts\python.exe -m martial.doctrine_followup export --study runs/doctrine_required_all --baseline-study runs/ml4d --out exports/MARTIAL_S6_all_optimizers_results.zip
```

Credential files and raw API journals are excluded from the archival export.
Partial runs can also be exported for diagnosis with the archival command.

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
