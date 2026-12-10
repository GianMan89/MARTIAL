# MARTIAL final-study exports

Extract these four files into the repository root. Both scripts use Python's standard library; no network or paid inference is needed. They read the completed `runs/ml4d` study and leave its saved records unchanged.

## Targeted qualitative review

```powershell
.\.venv\Scripts\python.exe .\export_martial_review.py
```

Upload `MARTIAL_targeted_review.zip` for analysis. The fixed `review_selection.json` was derived from the final report before inspecting raw answers: 100 matched cases, 80 DeepSeek / 10 Qwen / 10 Gemma optimizer cases, 22 Identify / 30 Assess / 48 Conclude, across all target models, repetitions and four test scenarios. Each main case contains all six conditions; additional nine failed-judgement records are separate diagnostics. The sample intentionally includes gains, regressions, unchanged fulfilment and fidelity trade-offs; it is not representative. The archive includes 609 saved answer records and four shared scenario packets plus filtered reference records. It excludes the full study and API journals. Keep this analysis archive separate from material intended for public release.

## Publication skills

```powershell
.\.venv\Scripts\python.exe .\export_martial_publication_skills.py
```

Inspect `MARTIAL_publication_skills.zip`: it contains 18 initial and 18 validation-selected artifacts (31 distinct texts), manifest with provenance and SHA-256, and README. After checking public-release clearance, extract it into the repository root, then `git add skills/` and review `git status` before committing and pushing. Do not force-add the full ignored run directory. No Git operations are performed automatically.

## Verification

The fixed sample is checked against the complete 23,940-row test report. Publication export was executed against the actual final expert-review archive; all 36 file checksums were verified. The targeted export mechanism was tested using a genuine saved pilot answer and its reference files. The final raw answer files were not provided, so the full 100-case export must be executed on the user's completed study. The script validates the records against the frozen sample before writing the archive.
