# Changes and compatibility

## MARTIAL 0.3.2 — 7 December 2026

- Adds exact local word-count feedback and a labelled token estimate before skill
  acceptance. The optimizer can inspect a proposal with `measure_skill`;
  `write_skill` also checks length automatically.
- Allows at most two same-model construction corrections without benchmark
  feedback. Correction uses a declared 8,192-token output budget; initial
  construction and ordinary optimizer calls retain 4,096 tokens. An optimizer
  action after token exhaustion also uses the 8,192-token recovery cap, within
  the existing action allowance. S1/S2 are unoptimized construction conditions rather than strictly single-call conditions.
- Uses deterministic prefix shortening as the final length safeguard, preserving
  original drafts, effective texts, measurements, completion state and provenance.
  Empty or recognised refusal outputs never become successful skills.
- Keeps optimizer corrections within the existing action budget and preserves
  the valid incumbent while an overlength proposal is corrected. A final pending
  proposal is evaluated only within the existing candidate budget.
- Stops a session after three consecutive invalid optimizer actions, preserving
  its valid candidate history. Reports constraint checks and recovery counts in
  `skill_checks.csv` and `skill_recovery_summary.json`.
- Adds an offline `recover-pilot` command for seed-only, test-disabled pilots.
  Recovery preserves the source study, original requests and accepted seeds,
  with explicit protocol-change provenance. Existing studies do not silently
  adopt the new policy.
- Retains the dataset, split, model/provider identities, judge, metrics, conditions
  and training/validation/test workload. Correction calls are additional and
  included in the saved usage records.

## MARTIAL 0.3.1 — 7 December 2026

- Fix optimizer action-envelope parsing for prose/fenced JSON; reject ambiguous
  or malformed envelopes and retain raw model responses.
- Supply remaining budgets with training observations. Evaluate an outstanding
  final revision at termination within the original evaluation budget; record
  seed-only sessions and terminal candidate provenance.
- Expand the integration pilot to all three configured models, including the
  S0/S5 and matched-skill validation-only checks and readiness summary. No test
  partition access is permitted in the pilot.
- Keep the main split, model profiles, judging protocol, conditions, repetitions,
  evaluation and action caps, and scoring definitions unchanged.
- Start new studies for the revised optimizer protocol; prior completed studies
  remain reportable. An unfinished old optimizer session requires its original
  release rather than silently changing its method.

## MARTIAL 0.3.0 — 7 December 2026

- Directly reuses the dataset, source assembly, E1 prompts and pointwise judge
  components of the HEERBench publication repository, software 1.1.0.
- Bundles the C1–C10 task/source/reference records, model configuration, prompt
  files, fixed JP 5-0 excerpt and PDF, and the author-provided HEERBench paper.
- Adds S5, the shared baseline with the same doctrine excerpt directly in target
  context. New main studies have 126 nominal test cells.
- Adds `run` for initialization, checks, construction, optimization, selection,
  test evaluation when enabled, reports and the expert-review packet.
- Shows execution progress and preserves existing review packets on resume.
- Reports source fidelity alongside criterion fulfilment and complete-answer
  success, retaining any-error flags for error-transition analyses.
- Uses a persisted three-completion judge-attempt budget for new studies, with
  GPT-6 Luna as the only judge.

Existing study directories retain their frozen data, prompts, five-condition
schedule and recorded retry policy. They remain readable through the new CLI;
missing legacy fidelity flags remain unavailable. Do not initialize over an old
study or insert S5 into completed results. Use a new directory for the new design.
If credentials moved, `--key-root` changes key lookup without changing scientific
settings. The publication repository is the primary HEERBench citation.

## MARTIAL 0.2.0 — 4 December 2026

Renamed HEERSkills to MARTIAL. Added offline trajectory, repair/regression,
negative-transfer and interaction analyses, complete skill histories, textual
diffs and protected expert-review exports. The five-condition experiment was
unchanged. Its source release passed 68 offline tests.

## HEERSkills 0.1.0 — 3 December 2026

Initial standalone five-condition study with C1–C10, fixed JP 5-0 excerpt,
training-only agent tools, deferred validation, final cross-model evaluation,
saved state and API records. Its source release passed 46 offline tests.
