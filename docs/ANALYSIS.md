# Additional scientific analyses

MARTIAL computes these analyses from saved study files. They make no API calls,
change no skills, and cannot influence the optimizer or checkpoint selection.
For S0–S5, use `report` for the original performance reports plus all additions;
use `analyze` for the additions alone. S6 has its own `martial.doctrine_followup
report` command, which matches S6 to the saved S2/S4 test records and writes
reports under `reports/followup/` in the S6 study. See the
[S6 run guide](DOCTRINE_FOLLOWUP_RUN.md) for commands and exports. Skill-text
outputs are described further in [EXPERT_REVIEW.md](EXPERT_REVIEW.md).

All performance results retain separate **A (Identify), B (Assess), and F
(Conclude)** categories. Unless stated otherwise, questions are averaged within a
scenario, then scenarios receive equal weight. A larger scenario does not become
more influential merely because it contains more questions.

## Files

| File in `reports/` | Purpose |
|---|---|
| `optimization_trajectories.csv` | Candidate-by-stage training and validation performance, progress and attributable/cumulative resources |
| `api_usage.csv` | Unique logged HTTP attempts with purpose, usage, costs and accounting availability |
| `repair_regression_questions.csv` | Matched question-level correctness and material-error transitions |
| `repair_regression_rates.csv` | Transition counts and conditional/unconditional rates with denominators |
| `negative_transfer.csv` | Descriptive deterioration against S0 and matched unoptimized skills |
| `doctrine_optimization_interaction.csv` | Paired S1–S4 interaction using complete question quadruplets |
| `interaction_questions.csv` | The four input scores, availability indicator and interaction for each planned question quadruplet |
| `analysis.md` | Analysis summary, achieved coverage and interpretation notes |
| `optimization_trajectories.png` / `.pdf` | Optional figures when suitable observed trajectory scores are available |
| `skill_inventory.csv` | Every saved skill record and its provenance |
| `skill_evolution.csv` | Text length and changes relative to the previous revision and seed |
| `skill_checks.csv` | Per-draft word measurements, acceptance, correction and shortening provenance |
| `skill_recovery_summary.json` | Constraint recovery frequencies and counts by model and condition |
| `skill_iterations.csv` | Active and evaluated skills available at each action turn |
| `skill_diffs/` | Unified textual differences for inspecting changes |
| `skill_analysis.md` | Skill-history summary and limits of the text metrics |

CSV files use explicit missing values for unavailable measures. A missing
judgment is neither a failed content answer nor a zero score. The internal
availability-adjusted optimization utility has a different purpose and must
not replace observed performance estimates.

## 1. Optimization trajectories

The trajectory table follows every evaluated candidate, including the initial
S1/S2 seed at candidate zero. Training and validation rows have explicit phase
labels. Validation was performed only after the optimizer stopped; displaying
its retrospective trajectory does not imply the agent observed it.

The table distinguishes three concepts:

- **Current revision:** the skill text held by the agent after a particular
  action. It can be unevaluated and can perform worse than an earlier revision.
- **Training best so far:** a retrospective diagnostic calculated only from
  candidates whose training evaluations were already available at that point.
  This does not imply the agent accepted that candidate or reverted to it.
- **Final validation selection:** the checkpoint chosen after optimization using
  the separate validation partition. It is not a per-iteration winner.

Observe stage scores, utility, coverage and actual resource use together. A
skill can improve A while degrading B or F; a higher availability-adjusted
utility can also reflect greater scoring coverage. Do not interpret training
improvement as unseen-scenario improvement. Neither training nor validation
curves can substitute for final-test comparisons.

### Resources and accounting

`api_usage.csv` deduplicates by the logged call identifier and HTTP attempt
number, not by question text or reused answer records. It retains successful
and failed attempts, reported cost, rate-estimated cost, unknown cost, usage
availability and requests with no logged outcome. Provider-returned zero cost
remains zero; missing accounting remains unknown.

Candidate trajectory resources distinguish phase-attributed evaluation work
from cumulative session work. Cumulative training resources include the matched
seed construction, its logged `seed_repair` corrections, and optimizer actions
up to that candidate's evaluation turn;
validation is accounted for separately after the session. The same candidate's
resource fields are repeated in its A/B/F rows: **do not sum them across stages**.
Seed construction can also be referenced from both its unoptimized artifact and its
iterative session, so the attempt-level journal is authoritative for the study's
unique overall cost. Reused test records do not create new API expenditure.

When an intermediate action/evaluation boundary is unavailable, the trajectory
flags whether candidate-level and cumulative optimizer-cost attribution is
complete. The analysis summary also distinguishes a missing API journal from
complete accounting of the attempts that were logged. A sum of known amounts
with incomplete attribution must not be presented as the total cost.

Token fields use provider accounting. Output-token counts already include
reasoning where the service reports them that way. Summed request latency is
work accumulated across calls; with concurrency it is not elapsed wall-clock
runtime. Service latency, token expenditure and USD cost do not establish that
a military decision deadline has been met. Dated fallback prices are estimates,
not invoices or guarantees about current service pricing.

## 2. Repairs, regressions and material-error transitions

Here, repair means an incorrect answer becoming correct in a paired condition
comparison. Construction length corrections are recorded separately in
`skill_checks.csv` and `skill_recovery_summary.json` and are not evidence of
improved answer quality.

For a condition comparison, an answer is eligible for a correctness transition
only when both members have valid, scorable `fully_correct` verdicts. The four
outcomes are:

| Baseline | Compared condition | Transition |
|---|---|---|
| Correct | Correct | Preserved correctness |
| Incorrect | Correct | Repair |
| Correct | Incorrect | Regression |
| Incorrect | Incorrect | Persistent incorrectness |

A comparison matches the same question, optimizer, target and repetition. S0
has no optimizer dimension and is shared across the corresponding comparisons.
The main iterative comparisons are S3–S1 and S4–S2; S4–S3 examines the doctrine
condition, and each skill condition is also compared with S0.

Let `N` denote jointly scorable pairs, `R+` the number of repairs, and `R-` the
number of regressions. The table keeps pooled counts and distinguishes:

- **Unconditional repair fraction:** `R+ / N`.
- **Unconditional regression fraction:** `R- / N`.
- **Conditional repair rate:** repairs divided by baseline-incorrect answers.
- **Conditional regression rate:** regressions divided by baseline-correct answers.

A conditional rate is unavailable when its denominator is zero. An absence of
baseline-correct answers is not evidence of a zero regression risk. Transition
counts summarize the observed pairs, while planned-pair counts and coverage
show what is missing.

Material errors are tracked separately using the paired `has_error` verdicts.
An error-free answer can become erroneous without changing its correctness
category, for example when it was already incomplete. The analysis therefore
also reports newly introduced errors among baseline error-free answers and
removed errors among baseline erroneous answers, together with unconditional
pair fractions and the corresponding denominators.

Scenario-balanced rates first calculate the relevant rate within a scenario
and then average the available scenario rates. Aggregate repetition rows average
within scenario before combining scenarios. These estimates need not equal a
ratio of pooled counts; both views remain available and must be labelled.
Neither the number nor the binary presence of a benchmark error establishes its
operational severity or a system-level safety outcome.

## 3. Negative transfer

Negative transfer is reported when a condition deteriorates against its
specified reference on jointly observed answers. References include S0, the
matched unoptimized seed for iterative conditions, and direct-doctrine S5.
For criterion fulfilment, complete-answer success and source fidelity,
a negative paired difference indicates deterioration;
for material-error rate, a positive difference indicates deterioration.

The flag is **descriptive**, not a hypothesis-test result. It is available by
optimizer, target, repetition and stage and in fixed-repetition aggregates.
Inspect magnitude and coverage, not just the Boolean flag. A very small observed
decrease does not establish a reproducible harmful effect. An unavailable
comparison cannot be labelled successful or free of negative transfer.

S0 and S5 are shared baselines with no optimizer dimension. S5–S0 is counted
once per target and repetition; comparisons of S1–S4 with S5 use the corresponding
shared S5 answer. Source fidelity uses the resolved source-fidelity error flag,
not the all-error flag. Its denominator remains visible when older records lack
that check.

The optimizer–target matrix can reveal that a skill helps one model and harms
another. This is evidence about the tested models and scenarios; it does not
measure general compatibility with an entire model family.

## 4. Doctrine–optimization interaction

For each question with all four conditions available, the interaction is

\[
I_q = (y_{S4,q}-y_{S2,q})-(y_{S3,q}-y_{S1,q}).
\]

This asks whether explicit doctrine changes the benefit of the complete
iterative adaptation procedure beyond its contribution to the initial skill.
The analysis requires a matched **S1/S2/S3/S4 quadruplet** for the same question,
optimizer, target and repetition. It does not subtract separately averaged
condition scores whose observed question sets differ.

Question interactions are averaged within each scenario and stage, then
scenarios receive equal weight. Aggregate rows first average the fixed
repetitions within each scenario. A positive interaction favours the doctrine
condition for criterion fulfilment, complete-answer success and source fidelity.
For error rate, a negative
interaction indicates a larger error reduction with doctrine. Metric direction
must therefore be stated when interpreting the sign.

Descriptive percentile intervals resample scenarios after aggregation within
scenario. The four test scenarios remain the independent scenario units;
questions, three optimizer repetitions and three target models do not turn them
into hundreds of independent scenario replications. Missing quadruplets and
unrepresented scenarios remain visible in coverage. Intervals are conditional
on this split, the fixed models, the observed optimizer runs and the available
quadruplets. No family-wide multiple-testing claim is inferred from the tables.

S4–S3 compares the complete doctrine conditions, including the different S1/S2
initial skills. It does not isolate doctrine-tool access during optimization
alone. Neither that comparison nor the interaction proves that models lacked
the source information in pretraining. S1–S4 versus S5 compares learned skills
with the same excerpt supplied directly at inference time. Their context length
and construction cost differ, so these contrasts do not isolate representation
from information volume or compute. S5 does not test retrieval or a full manual.
An iterative-versus-unoptimized difference includes added inference and feedback;
there is no compute-matched fixed rewrite-loop control in the present design.
Both unoptimized and optimized conditions use the declared constraint-handling
policy. Retain its extra calls, output budgets and shortening rates when
interpreting quality and cost differences.

### Doctrine representation and consultation policy

The following contrasts address complementary aspects of doctrine integration.
They use the same metrics and matched-question, scenario-balanced aggregation.

| Contrast | Interpretation |
|---|---|
| S2–S1 | Contribution of the supplied doctrine to initial skill construction |
| S4–S2 | Incremental effect of refinement with autonomous consultation |
| S4–S3 | Comparison of the complete refinement conditions with different seeds |
| S5–S0 | Effect of directly supplying the fixed excerpt without a generated skill |
| S6–S2 | Incremental effect of refinement with required consultation |
| S6–S4 | Effect of the mandatory versus autonomous consultation policy |

S6 uses the exact S2 seed for the corresponding optimizer and repetition, and
its main comparison is with the corresponding S4 selection. The S6 report uses
jointly scorable records, retaining planned-pair and observed-pair counts.
Compare criterion fulfilment, complete-answer success and source fidelity
separately. The fixed action and evaluation ceilings are shared, but mandatory
reads and rejected proposals can change realized optimization effort. Fresh S6
test generation when selection retains the seed also introduces stochastic
variation relative to the S0–S5 reuse policy. These contrasts do not establish a
causal dose–response relationship between doctrine exposure and performance.

The S6 reports include `question_scores.csv`, `scenario_scores.csv`,
`stage_scores.csv`, `absolute_metrics.csv`, `paired_effects.csv`,
`paired_questions.csv`, `selection_outcomes.csv`, `retrieval_audit.csv`,
`costs.json` and `summary.json`. Use the compact export described in the
[S6 run guide](DOCTRINE_FOLLOWUP_RUN.md) for question-level scores across
training, validation and test, selection metadata, consultation receipts and
resource records without raw answers or judge responses.

Consultation audits distinguish successful full-page reads, distinct pages,
compliant or rejected submissions, and selection of a changed or initial skill.
Repeated reads during a correction are not independent substantive revisions.
The self-reported explanation is not independent evidence of doctrinal
correctness. Read frequency and skill length alone cannot establish effective
integration. A diagnostic sample of matched answers can illustrate changes and
failure modes, but is not a representative estimate of their frequencies.

## 5. Skill evolution and human interpretation

`skill_evolution.csv` describes revision size and literal changes, including
word/character counts, headings, lists and word-sequence changes against the
previous revision and seed. Unified diffs preserve the inspectable edits.
`skill_iterations.csv` links each turn to its active text and available evaluated
candidates. Original revisions and candidate texts remain in the study directory.

These measurements can support questions such as whether revisions become
longer or more structurally complex. They cannot automatically establish
semantic information density, human comprehensibility, correctness, doctrinal
retention or expert utility. Those require explicit definitions and independent
assessment. The review export supports such work by preserving complete skill
texts and providing blank forms; it does not manufacture ratings.

## Timing and reporting of analyses

Record whether each analysis was specified before final results were inspected.
Applying these tools retrospectively to an already examined study should be
reported as retrospective analysis. Human review of frozen skills is descriptive
of those artifacts. If expert feedback subsequently changes skills, that creates
a different intervention and needs a separately identified study and held-out
evaluation.
