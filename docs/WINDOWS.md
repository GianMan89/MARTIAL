# Running MARTIAL on Windows

Use PowerShell and Python **3.11 or later**. Commands call the virtual environment's
interpreter directly; activation and execution-policy changes are unnecessary.
Keep the source, configuration and data directories together.

## Update an existing 0.3.1 checkout

The update ZIP contains only changed/new repository files, with paths relative
to the repository root. From your existing `MARTIAL` directory:

```powershell
# Apply the update in place; existing keys and run data are retained.
Expand-Archive "$env:USERPROFILE\Downloads\MARTIAL_v0.3.2_update.zip" -DestinationPath . -Force
# Refresh the editable installation and check the version.
.\.venv\Scripts\python.exe -m pip install -e ".[plots]"
.\.venv\Scripts\python.exe -m martial --version
```

If `pilot_v3` stopped during seed construction, recover it into a new directory:

```powershell
# Copy the seed-only pilot and record the new correction policy; no API calls.
.\.venv\Scripts\python.exe -m martial recover-pilot --from-study runs/pilot_v3 --study runs/pilot_v4
# Continue construction and the pilot with the recovered saved settings.
.\.venv\Scripts\python.exe -m martial run --study runs/pilot_v4 --concurrency 5
# Inspect readiness and then open the reports.
Get-Content .\runs\pilot_v4\pilot_summary.json
Invoke-Item .\runs\pilot_v4\reports
```

Omit `--config` on the recovered run: its settings and original construction
inputs are already saved. The source pilot stays unchanged. Accepted initial
skills are reused; the failed construction is measured and corrected within the
new allowance. The recovery command refuses a pilot that has started optimization,
evaluation or selection, or enabled final testing. It does not convert a main
study or rewrite earlier observations. To resume another interruption, repeat
only the `run` command; do not repeat recovery into the same destination.

If there is no eligible seed-only pilot, use the fresh-pilot command in Section 4.

## 1. Extract and install

For a new installation, the complete 0.3.1 base archive provides the bundled
dataset and doctrine. Run the installation commands below, then apply the
0.3.2 update using the preceding section before continuing to the checks. The
update ZIP alone is not a complete repository. Assuming the base archive is in
Downloads:

```powershell
# Create a research directory.
New-Item -ItemType Directory -Force "$env:USERPROFILE\Research" | Out-Null
# Extract the archive, which contains a MARTIAL subdirectory.
Expand-Archive "$env:USERPROFILE\Downloads\MARTIAL_v0.3.1.zip" -DestinationPath "$env:USERPROFILE\Research"
# Enter the repository.
Set-Location "$env:USERPROFILE\Research\MARTIAL"
# Create an isolated environment; use -3.12 if that is your installed version.
py -3.11 -m venv .venv
# Install MARTIAL and optional PNG/PDF plotting support.
.\.venv\Scripts\python.exe -m pip install -e ".[plots]"
```

Choose a fresh extraction directory if `MARTIAL` already exists. All following
commands run from the project directory. The dataset, prompts, doctrine excerpt,
source PDF and HEERBench reference paper are included. No additional benchmark
installation or PDF extraction is required.

## 2. Check the workflow offline

```powershell
# Run construction, optimization, selection, testing and reports with mock responses.
.\.venv\Scripts\python.exe -m martial demo --out runs/demo
# Run the offline test suite.
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
# Open the demonstration report directory.
Invoke-Item .\runs\demo\reports
```

No API key is required. MOCK answers and judgements test software operation;
they are not empirical results. Their judgements are intentionally unscorable,
so the reports do not invent performance values or performance plots.

## 3. Store the API keys

```powershell
# Create the credentials directory.
New-Item -ItemType Directory -Force .\secrets | Out-Null
# Open the OpenRouter key file for DeepSeek, Qwen and Gemma.
notepad.exe .\secrets\openrouter.key
# Open the OpenAI key file for the GPT-6 Luna judge.
notepad.exe .\secrets\openai.key
```

Paste each key as **one line without quotation marks**, then save it with the
exact `.key` extension, not `.key.txt`. Keys are excluded from Git, study input
copies and source-release ZIPs. The client also accepts `OPENROUTER_API_KEY` and
`OPENAI_API_KEY` environment variables; a configured nonempty key file takes
precedence. Do not put key values into YAML or command-line arguments.

## 4. Run a fresh paid pilot

Use a **new study directory** unless resuming a recovered pilot as described
above. Earlier studies retain their saved protocol. All three models act as generators, optimizers
and pilot targets; DeepSeek is still the common training/validation target and
Luna the sole judge. The pilot has one repetition, six optimization sessions,
32 optimizer actions at most per session, and two full training evaluations at
most per session, including the seed. It selects one question per scenario and
analytical category (12 training and six validation questions).

After selection, S0 and S5 and each target's matching S3/S4 skill are evaluated on
the validation subset only (12 cells, 72 answers). These integration checks do
not affect selection. The pilot never evaluates the final-test partition.

```powershell
# Run the revised pilot and generate reports; makes paid API calls.
.\.venv\Scripts\python.exe -m martial run --study runs/pilot_v4 --config configs/pilot.yaml --concurrency 4
# Inspect the readiness checks and results.
Get-Content .\runs\pilot_v4\pilot_summary.json
Invoke-Item .\runs\pilot_v4\reports
```

Use the same run command to resume an interruption. To inspect the saved
configuration, credential presence and workload without model calls, append
`--dry-run` to the first command, then rerun without it. Estimates are not
spending caps or invoices. The maximum planned target-answer count is 288:
144 training, 72 checkpoint validation, 72 pilot integration. The six initial
skills permit up to two correction calls each (at most 18 construction calls
including the originals). Judging and optimizer calls are additional.

Length checks report exact whitespace-separated words and an explicitly approximate
token count. The word limit remains 1,200. Initial construction and ordinary
optimizer calls allow 4,096 output tokens; construction corrections and an
optimizer action immediately following a token-limited response allow 8,192,
separately from the word constraint. Corrections receive no benchmark
scores. If the correction allowance is exhausted, a usable draft is shortened
with a fixed documented rule and the original text remains available. An empty
or recognised refusal output cannot serve as a successful initial skill.
All-empty construction failure is reported after the bounded attempts; preserve
its saved records for diagnosis. Three consecutive invalid optimizer actions end
the affected session and preserve its valid candidate history. A retained initial
draft can still be provider-truncated; that state is recorded separately from any
word-limit cut. These are bounded experimental recovery rules, not changes to
the HTTP retry framework.

Inspect `reports/skill_checks.csv` for individual drafts and
`reports/skill_recovery_summary.json` for correction/shortening rates. Successful
technical completion does not establish that a shortened skill retained all
intended instructions.

Review the recorded action errors, every session's changed candidate evaluations,
and scoring coverage before proceeding. `ready_for_full_study` is a conservative
technical check, not a claim of empirical improvement or operational validity.
A seed legitimately retained by validation does not fail the check; a session
that never evaluated a changed candidate does. Live availability is not implied
by the offline tests. Do not rerun an unchanged completed pilot merely to obtain
better scores.

## 5. Run the full study

Review scientific settings before the first run:

```powershell
# Inspect the split-related paths, repetitions and optimization budgets.
notepad.exe .\configs\study.yaml
# Inspect exact model IDs, routes, output budgets and dated fallback prices.
notepad.exe .\configs\models.yaml
# Run the complete main study; makes paid API calls.
.\.venv\Scripts\python.exe -m martial run --study runs/ml4d --config configs/study.yaml --concurrency 4
```

For a new study, `run` saves the inputs, checks local readiness, constructs S1/S2,
optimizes S3/S4, selects checkpoints on validation, evaluates S0–S5 on test,
and creates all reports and an expert-review packet. S5 supplies the same fixed
doctrine excerpt directly to the target and requires no skill-generation call.
Progress identifies the current phase and completed work.

The full design has three optimizers, three target models and three repetitions.
Its upper workload is 35,820 training, 17,820 validation and 23,940 test target
answers, **77,580 in total before early stopping and reuse**. Judge and optimizer
calls are additional. Initial construction allows 18 original calls and at most
36 correction calls. Actual usage depends on stopping, response lengths,
caching, retries and reuse.

`--concurrency` changes simultaneous requests, not the scientific protocol or
provider billing class. Use one CLI process per study directory. Project config
edits do not change an existing study's saved copies.

## 6. Resume and inspect

```powershell
# Resume with the saved configuration, retaining completed work.
.\.venv\Scripts\python.exe -m martial run --study runs/ml4d --concurrency 4
# Display saved progress and coverage.
.\.venv\Scripts\python.exe -m martial status --study runs/ml4d
# Summarize known, estimated and unavailable cost accounting.
.\.venv\Scripts\python.exe -m martial costs --study runs/ml4d
# Open reports containing all performance and skill analyses.
Invoke-Item .\runs\ml4d\reports
# Open the automatically created skill-review packet.
Invoke-Item .\runs\ml4d\expert_review
```

After resolving a failed provider request, use `--retry-failed` to retry eligible
failed work. Valid scored and unscorable judgements are retained. New studies
allow at most three recorded judge attempts per answer across resumes;
`--retry-failed` does not reset this limit. Exhausted judgements remain failed
and unscored, reducing coverage without blocking an otherwise valid cell.
A fresh provider exception still stops execution, as does a cell where every
planned answer fails judging and no valid scored or unscorable judgement exists.
Inspect the saved responses in that case. HTTP retries are recorded separately.

```powershell
# Resume and retry eligible failures; may incur API charges.
.\.venv\Scripts\python.exe -m martial run --study runs/ml4d --concurrency 4 --retry-failed
```

The saved state supports resumption, but an interruption after an API response
arrives and before its answer file is saved can repeat that request. Retain the
full study directory for inspection.

## 7. Reports and military-expert review

`run` creates all reports automatically. Rebuild them offline when needed:

```powershell
# Regenerate performance reports and every additional analysis.
.\.venv\Scripts\python.exe -m martial report --study runs/ml4d
# Rebuild only the additional analyses and skill-history tables.
.\.venv\Scripts\python.exe -m martial analyze --study runs/ml4d
# Create a new packet after later work, preserving existing human ratings.
.\.venv\Scripts\python.exe -m martial expert-review --study runs/ml4d --out reviews/ml4d_v2
# Export only final learned skills into a separate packet.
.\.venv\Scripts\python.exe -m martial expert-review --study runs/ml4d --scope final --out reviews/ml4d_final
```

The review export includes all saved revisions by default, even unevaluated ones.
It separates complete texts and blank rating forms in `reviewers/` from model,
condition and iteration mappings in `analyst/`. S0 has no skill; S5 is the direct
doctrine baseline, not a learned skill. Neither enters the learned-skill ratings.
Only give `reviewers/` to assessors for the initial independent review.

The automatic workflow preserves an existing packet. To include later changes,
choose a new explicit `--out` directory. Read [EXPERT_REVIEW.md](EXPERT_REVIEW.md)
for rating anchors, metadata masking and interpretation.

## 8. Individual phases and earlier studies

The individual commands remain available for inspecting or scheduling phases:

```powershell
# Construct only the initial artifacts for an initialized study.
.\.venv\Scripts\python.exe -m martial seed --study runs/ml4d
# Run training-only optimization.
.\.venv\Scripts\python.exe -m martial optimize --study runs/ml4d --concurrency 4
# Select checkpoints after every optimization session finishes.
.\.venv\Scripts\python.exe -m martial select --study runs/ml4d --concurrency 4
# Evaluate frozen artifacts on test when enabled.
.\.venv\Scripts\python.exe -m martial evaluate --study runs/ml4d --concurrency 4
```

These are alternatives to `run`, not additional required steps. Saved HEERSkills
and earlier MARTIAL studies remain readable. Their old inputs, five-condition design
and retry policy are not silently replaced:

```powershell
# Rebuild analyses for an older saved study without new inference.
.\.venv\Scripts\python.exe -m martial report --study "C:\path\to\existing_study"
# Check moved credentials relative to the current MARTIAL directory.
.\.venv\Scripts\python.exe -m martial preflight --study "C:\path\to\existing_study" --key-root .
# Export a compressed API journal to a new plain JSONL file.
.\.venv\Scripts\python.exe -m martial export-log --input runs/ml4d/logs/api.jsonl.gz --output runs/ml4d/logs/api.jsonl
```

Do not initialize over an existing study. Use a new directory for the six-condition
study or changes to scientific settings. `--key-root .` is also available for paid
commands when the original credentials directory has moved. Plain journal exports
can be substantially larger than the compressed originals.
