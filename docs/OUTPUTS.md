# Saved inputs and results

Every study is a self-contained directory, for example `runs/ml4d`. Keep the
complete directory to retain inputs, optimization histories, answers and judging
records. Reports can be regenerated offline.

## Inputs

| Path relative to a study | Contents |
|---|---|
| `config.yaml`, `models.yaml` | Saved experimental settings, model profiles and dated fallback prices |
| `split.json` | Scenario-level training/validation/test assignment |
| `manifest.json` | Software/runtime metadata and credential lookup directory; no key values |
| `inputs/data/` | HEERBench C1–C10 task, source and reference snapshot |
| `inputs/prompts/` | Generator, judge, task and optimizer prompt snapshots |
| `inputs/doctrine/pages.json` | Fixed JP 5-0 excerpt used by S2/S4/S5 |
| `pilot_summary.json` | Integration-only session outcomes, candidate counts, route checks and readiness flags |
| `test_plan.json` | Planned final-test cells and questions, written before the first test call |
| `recovery/provenance.json`, `original_config.yaml`, `original_manifest.json` | Origin and retained settings of a recovered seed-only pilot; absent in ordinary new studies |
| `inputs/legacy_prompts/` | Former prompt copies retained when recovering a seed-only pilot |

The target receives scenario data, its current question and the condition's added
context. Current-question references and scoring criteria remain evaluator-only.
`test_plan.json` retains planned-but-unstarted cells in reporting denominators;
these cells have no observed score. It is absent until final evaluation starts.

## Skills and optimizer actions

| Path | Contents |
|---|---|
| `artifacts/<id>/artifact.json` | Condition, optimizer, repetition and provenance |
| `artifacts/<id>/skill.md` | Complete initial or selected skill; empty for S0/S5 |
| `artifacts/S5_rNN/context.md` | Exact page-labelled doctrine text supplied by S5 |
| `artifacts/<id>/construction.json` | Original S1/S2 construction request, raw response and completion metadata; retained unchanged |
| `artifacts/<id>/construction_repairs/attempt_NN.json` | Each bounded correction request, response and completion metadata |
| `artifacts/<id>/construction_drafts/dNNN.md` | Complete original and correction drafts before shortening |
| `artifacts/<id>/construction_status.json` | Attempt measurements, completion checks, accepted draft, effective counts and shortening provenance |
| `sessions/<id>/state.json` | Saved agent progress, counters, available candidates and completion state |
| `sessions/<id>/transcript.jsonl` | Agent requests, responses, actions, observations and active-revision links |
| `sessions/<id>/revisions/rNNN.md` | Every accepted effective revision, including unevaluated drafts |
| `sessions/<id>/proposals/pTURN.md`, `.json` | Submitted skill text and its length check, including overlength proposals awaiting correction |
| `sessions/<id>/candidates/cNNN/` | Evaluated candidate metadata and exact skill text |
| `selections/<id>.json` | Validation results and final checkpoint selection |

For example, `S1_deepseek_v4_flash_r01` identifies an unoptimized initial skill;
`S3_deepseek_v4_flash_r01` identifies the corresponding optimization session and
selected artifact. S0 and S5 are shared across optimizer comparisons and have IDs
such as `S0_r01` and `S5_r01`.

Every revision is retained, but only evaluated candidates enter validation.
Candidate zero is the exact paired effective seed and counts against the evaluation
budget. Selection starts after every planned optimization session finishes.
Saved construction attempts and their correction allowance are reused on resume.
A successful construction is not sampled again.
The session state records `optimization_outcome`, `distinct_revised_evaluations`
and, where applicable, the coordinator's `terminal_evaluation`. Candidate metadata
records the trigger and turn. A terminal evaluation is a separate coordinator
event, not an extra optimizer action.

The first valid construction draft is used. At most two correction calls are
allowed, with the same saved allowance on resume. The resulting `skill.md` is the
exact effective text used for evaluation and as the paired optimization seed.
Construction and proposal records retain original/effective word counts,
completion state and any deterministic shortening. Their token counts are
explicit estimates from character length; actual API usage is recorded separately.
A failed or rejected proposal does not overwrite the valid incumbent. Three
consecutive invalid optimizer actions record `stop_reason: invalid_action_allowance`
and end that session within the original action budget. A following action after
a token-limited optimizer response uses the declared 8,192-token recovery cap.
A construction draft retained after provider truncation is marked by
`normalization.provider_truncated`, even if no word-limit cut was needed.

A study created with `recover-pilot` retains the original pilot and records its
origin. Saved former prompt copies are retained under `inputs/legacy_prompts/`;
original construction messages remain authoritative for previously generated
drafts. Recovery does not relabel those calls as newly generated with updated
prompts. Use a fresh main study for the complete revised protocol.

## Evaluation records

One evaluation cell is stored in
`evaluations/<train|validation|pilot|test>/<artifact_id>/<target>/`.

| File in a cell | Contents |
|---|---|
| `cell.json` | Cell identity and all planned question IDs |
| `answers/<question_id>.json` | Target outcome and text, complete judge attempts, validated verdicts and derived scores |
| `summary.json` | Coverage, errors, unscorable counts, category-level observed scores and selection utility |

Generation and judging statuses are separate. Valid empty answers can be scored;
a transport failure is not a substantive answer error. Reused answers carry
`reused_from`, identifying their original observation. S5 is recorded as direct
doctrine context and is excluded from learned-skill rating exports.

The full study has 126 nominal final-test cells and 23,940 planned answer records.
S0 and S5 are each generated once per target/repetition and shared across the
appropriate comparisons. They are not re-generated for each optimizer.

The `selection_utility` is an internal optimization objective. It uses positive
criterion scores for valid scorable answers and zero for unavailable planned
outcomes, with equal scenario and category weights. Observed performance fields
retain missing values. Do not substitute utility for reported answer quality.

## Judging and retries

GPT-6 Luna is the only judge. New studies fix its output budget to 16,384 tokens
and allow up to three recorded judge attempts per answer **in total across resumes**.
Returned responses and validation errors remain in `judge_attempts`. The first
protocol-valid judgement is retained; valid unscorable outcomes are terminal.
`--retry-failed` can use remaining attempts but does not reset an exhausted budget.
A failed judge does not erase a successful target answer. Exhausted judgements
remain failed, unscored observations; `n_judge_exhausted` records their count in
the cell summary. They reduce coverage without blocking a cell containing valid
scored or unscorable judgements. Fresh provider exceptions still stop execution.
A cell where every planned answer fails judging and no valid judgement exists
also stops, rather than supplying wholly invalid optimization feedback.

Provider HTTP retries are a separate bounded mechanism and appear in the API
journal. Older study configurations without `judge_attempt_scope: total` retain
the earlier per-invocation policy for compatibility; the saved settings identify
which policy applied.

## API journal and cost accounting

`logs/api.jsonl.gz` contains complete request and response/error events. Each
HTTP attempt retains its call ID, attempt number, model profile, purpose, study
context, body, usage, latency and reported/estimated cost. Authorization headers
are omitted and echoed key values are redacted. Provider-returned reasoning or
truncation fields remain in the raw response where supplied.

Requests are journaled before submission and outcomes after completion. An
interruption between a returned response and its saved answer can cause a repeated
call on resume. The journal supports inspection but cannot guarantee exactly-once
billing. Keep failed attempts when accounting for expenditure.

Use `costs --study runs/ml4d` for a summary. Provider-reported cost, rate estimates,
unknown usage and a reported zero remain distinct. Output-token totals already
include reasoning where reported that way. Summed request latency is not elapsed
runtime when calls overlap. To inspect plain JSONL:

```powershell
# Export to a new filename; existing exports are protected.
.\.venv\Scripts\python.exe -m martial export-log --input runs/ml4d/logs/api.jsonl.gz --output runs/ml4d/logs/api.jsonl
```

## Main reports

`run` generates all reports. `report --study runs/ml4d` rebuilds them offline.

| File in `reports/` | Contents |
|---|---|
| `report.md` | Coverage, interpretation and report links |
| `question_scores.csv` | Planned/observed questions, statuses, score flags and provenance |
| `scenario_scores.csv` | Cell × scenario × analytical category summaries |
| `stage_scores.csv` | Scenario-balanced summaries by cell and A/B/F |
| `paired_effects.csv` | Matched final-test effects, per repetition and aggregated |
| `stage_performance.png`, `.pdf` | Optional final-test figures when observed scores are available |

Machine fields retain compatibility with the underlying score records:

| Field | Paper terminology and interpretation |
|---|---|
| `criterion_score` | Positive criterion fulfilment |
| `fully_correct`, `fully_correct_rate` | Complete-answer success |
| `source_fidelity_error` | Original boolean source-fidelity error flag |
| `source_fidelity_rate` | Mean of `1 − source_fidelity_error` on eligible scorable answers |
| `has_error`, `error_rate` | Presence/rate of any applicable negative criterion, including source errors |
| `source_fidelity_rate_n` | Number of observations contributing to source fidelity |

Source fidelity is not the complement of the all-error rate. Historical records
without a fidelity flag cannot count as successful fidelity. Each metric retains
its own observed denominator; missing fields are empty in CSV and null in JSON.
CSV uses UTF-8 with a byte-order mark for spreadsheet import. Scores and effects
are fractions; multiply differences by 100 for percentage points.

Questions are averaged within scenario/category, then scenarios receive equal
weight. A/B/F remain separate. Paired comparisons match question, target,
repetition and optimizer where applicable. Shared S5−S0 is counted once per
target/repetition; learned skills also compare against S5. An incomplete comparison
is conditional on the available pairs and must be reported with coverage.

## Additional analyses and review

| Output | Purpose |
|---|---|
| `optimization_trajectories.csv` and optional figures | Training/validation scores and resources by candidate |
| `api_usage.csv` | Unique logged HTTP attempts and accounting availability |
| `repair_regression_questions.csv`, `repair_regression_rates.csv` | Correctness and material-error transitions with denominators |
| `negative_transfer.csv` | Descriptive deterioration relative to S0, paired seeds and S5 |
| `doctrine_optimization_interaction.csv`, `interaction_questions.csv` | Complete matched S1–S4 interaction inputs and estimates |
| `skill_inventory.csv`, `skill_evolution.csv` | Complete skill provenance, lengths and textual changes |
| `skill_checks.csv` | Every recorded construction attempt and optimizer write proposal, raw text links, counts, acceptance and shortening |
| `skill_recovery_summary.json` | First-pass validity, construction corrections and final shortening, overall and by condition/optimizer |
| `skill_iterations.csv`, `skill_diffs/` | Action-to-skill links and readable revision differences |
| `analysis.md`, `skill_analysis.md` | Interpretation and data-availability notes |
| `expert_review/` in the study root | Full skill texts, blank reviewer forms and separate analyst mappings |

Rejected proposals remain available in the study and are linked from
`skill_checks.csv`; the blind expert-review packet contains the accepted saved
skill revisions. Historical studies without recovery records have no inferred
correction or truncation outcomes.

The automatic workflow creates an expert packet only when its destination is
absent or empty; existing ratings are preserved. Export an updated packet to a
new directory explicitly. Precise analysis definitions are in
[ANALYSIS.md](ANALYSIS.md); packet contents and rating instructions are in
[EXPERT_REVIEW.md](EXPERT_REVIEW.md).

MOCK outputs are marked throughout. Unscorable mock judgements create tables and
inspectable skill histories without invented performance values. Figures require
observed scorable data in the relevant phase.
