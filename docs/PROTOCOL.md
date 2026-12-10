# Experimental protocol

MARTIAL 0.3.2 investigates doctrine-informed procedural skills for military
command and staff decision support. It uses the C1–C10 subset of
[HEERBench](https://github.com/GianMan89/HEERBench), independent task execution
(E1), and the benchmark's pointwise judging and deterministic scoring functions.
The seven conditions vary skill construction, supplied doctrine and consultation
policy; they do not change the question, scenario packet or reference criteria.
The core runner executes S0–S5; S6 uses a separate study with the same frozen
inputs and the corresponding saved S2 seeds. See the [S6 protocol](DOCTRINE_FOLLOWUP.md)
for the additional consultation rule and experimental provenance.

## Tasks and scenario split

The bundled HEERBench adaptation contains 488 questions: 175 Identify (A),
147 Assess (B) and 166 Conclude (F), organised into 150 analytical chains.
MARTIAL executes each task independently in a fresh context. It supplies the
complete scenario packet and current question, plus the condition's skill or
doctrine. It does not supply preceding answers or the current answer key.

| Partition | Scenarios | Questions | A | B | F |
|---|---|---:|---:|---:|---:|
| Training | C1, C4, C5, C8 | 199 | 71 | 61 | 67 |
| Validation | C3, C6 | 99 | 32 | 30 | 37 |
| Test | C2, C7, C9, C10 | 190 | 72 | 56 | 62 |

The scenario assignment and metadata-based rationale are in `data/split.json`.
No scenario is shared across partitions. Model performance did not determine
the split. Question references, criteria and error checks are available to the
training evaluator and optimizer tools where specified, never to the target
answering that question. Validation and test questions and feedback are not
exposed through optimizer tools.

## Conditions

| Condition | Initial construction | Further adaptation | Final target context |
|---|---|---|---|
| S0 | No skill | None | Scenario and question |
| S1 | Unoptimized construction from the common task description | None | S0 plus the skill |
| S2 | Unoptimized construction from task description and fixed doctrine | None | S0 plus the skill |
| S3 | Exact corresponding S1 skill | Training-feedback optimization | S0 plus the selected skill |
| S4 | Exact corresponding S2 skill | Training-feedback optimization with autonomous doctrine consultation | S0 plus the selected skill |
| S5 | No generated skill | None | S0 plus the complete fixed doctrine excerpt |
| S6 | Exact corresponding S2 skill | Training-feedback optimization with mandatory doctrine consultation before each submitted revision | S0 plus the selected skill |

S0 and S5 have no optimizer-model dimension. S1/S3 share the same saved initial
text, as do S2/S4/S6. If validation retains the seed, that result is kept. In the
S0–S5 study, a selected skill identical to its seed may reuse the matching seed's
test answers, with explicit `reused_from` links; those records are not independent
observations. S6 generates fresh test answers even when the initial skill is
selected. Differences between identical skill texts can therefore reflect
stochastic generation or judging variability rather than skill changes.

Initial construction and its bounded corrections receive no benchmark examples
or evaluation feedback. S3/S4/S6
can inspect training questions, source material, reference criteria and training
feedback through bounded tools. They edit one reusable skill for all three
analytical categories. No expert-authored skill is required.

## Doctrine

The common source is **JP 5-0: Joint Planning, 1 December 2020**, printed pages
**III-11–III-32**, corresponding to PDF pages 89–110. The 22-page excerpt contains
8,414 extracted words and covers the planning-process overview, planning
initiation, mission analysis and the transition to course-of-action development.
Its edition and extent are fixed before experiments.

S2 receives the entire excerpt during initial construction. S4 and S6 start
from that S2 skill and can search/read only the same excerpt during optimization.
Consultation is autonomous in S4 and mandatory before each submitted revision in
S6. S5 supplies the complete excerpt directly to every target request. S1/S3 do
not receive this external source, although their models may possess related
pretrained knowledge.

`data/doctrine/pages.json` is the source used at runtime. The complete source PDF
is included for inspection but its other pages are not agent-accessible. The
German Unterrichtsmappe Taktik and C11 are not part of the experiment. S5 tests
direct excerpt access; it is neither retrieval-augmented generation nor direct
access to the full manual.

## Models and optimization

DeepSeek V4 Flash, Qwen 3.5 9B and Gemma 4 31B each generate skills and act as
optimizers in three repetitions. **DeepSeek V4 Flash is the common training and
validation target.** All three models are final-test targets. Exact API IDs,
provider routes, output budgets and dated fallback prices are recorded in
`configs/models.yaml` and copied into every study.

The combined design has 27 optimization sessions: three models × three repetitions
× S3/S4/S6. There are 18 sessions in the S0–S5 study and nine in the S6 study.
Each permits at most ten complete training evaluations, **including the seed**,
and 60 agent turns. Every training evaluation uses all 199 training
questions. The maximum skill length is 1,200 whitespace-separated words. The
initial construction and optimization prompts recommend a length of approximately
two thirds to three quarters of that ceiling (800–900 words under the supplied
configuration) to leave a margin for imperfect adherence to length instructions.
The recommendation is not a minimum or an additional acceptance criterion. The
hard limit is applied to the effective skill used for evaluation. Construction
and correction follow the length-control procedure below. The agent can stop
earlier.

The optimizer chooses JSON tool actions to inspect training material, read its
current skill or feedback, measure a proposed skill, write a revision, evaluate
it, or stop. S4 and S6 can also search and read the allowed doctrine pages.
The coordinator enforces scope and budgets. In S6, every submitted skill
revision, including a length correction, requires a fresh complete-page read
and an explanation of the relationship between the cited passage and the
revision. Reads and rejected submissions consume the same action budget as
other actions. The coordinator checks consultation compliance, not semantic
relevance or doctrinal correctness. See the [S6 protocol](DOCTRINE_FOLLOWUP.md)
for receipt handling and rejection rules. The action envelope may be
surrounded by prose or Markdown fences, but multiple or malformed JSON objects are rejected. Each observation includes
remaining action and evaluation budgets. At agent termination or the action cap,
the coordinator evaluates an outstanding active revision if evaluation capacity
remains; this consumes one of the existing training evaluations, not a new
optimizer action. A seed-only outcome is recorded separately. There is no arbitrary code execution, filesystem access or internet
search in the optimizer's tool interface.

Separate repetition numbers identify separate stochastic executions; they do
not guarantee provider-level deterministic random seeds or synchronized sampling.
Every written revision and completed action is saved, including unevaluated drafts.

## Skill length and bounded correction

New studies use `skill_length_policy: feedback_v1` and
`skill_repair_attempts: 2`. The scientific length constraint is the exact count
of whitespace-separated words in the extracted Markdown skill, including
headings and list markers. The local measurement tool also returns a character
count and `ceil(characters / 4)` as a labelled token estimate. This estimate is
not a model-tokenizer count and does not impose another acceptance limit. Actual
request token usage remains in the API journal and includes the request context
and provider-reported reasoning where applicable.

**Initial construction.** S1/S2 receive the common task description and, for S2,
the fixed doctrine excerpt. The coordinator measures each returned draft. A
nonempty skill within the word limit and with a usable completion state is
accepted immediately. An overlong, empty or token-limited response receives
explicit length/completion feedback and at most two correction calls to the
same model and provider. Correction has no benchmark examples, reference
answers, scores or access to validation/test material. The original request has
a 4,096-token output budget; each correction has a declared 8,192-token budget
so that a reasoning budget exhausted before visible text is not treated as an
ordinary word-count violation. These are completion budgets, separate from the
1,200-word limit on the effective skill.

The first valid correction is accepted. If the allowance is exhausted, the
latest usable nonempty Markdown draft is shortened deterministically when
necessary and retained with its incomplete/truncation state recorded. A usable
provider-truncated draft may be retained even when already within the word cap;
`normalization.provider_truncated` makes that separate limitation explicit. Only
returned skill text is considered; provider reasoning fields are not used as a
replacement skill. An empty or recognised refusal response is not converted into a successful skill. If no
usable draft exists, construction records the failure and pauses after collecting
the planned seed outcomes. Dependent optimization requires an available seed.
The attempt limit survives resumption, and a completed construction is never
resampled. S1/S2 are therefore unoptimized construction conditions with bounded
constraint correction, not strictly one-call conditions. In the pilot this permits
six initial construction calls and at most 12 correction calls; the main study
permits 18 initial calls and at most 36 corrections, excluding HTTP retries.

**Agentic optimization.** `measure_skill` reports the same local measurements
without evaluating a proposed skill. `write_skill` automatically performs that
check. The first two consecutive overlength writes return counts and corrective
feedback while retaining the valid incumbent; a third overlength write is
shortened by the fixed rule. These calls and corrections use the existing agent
action budget. Proposed texts and measurements remain available even when the
proposal is rejected. The accepted effective text is returned to the agent after
shortening. At session termination, a pending overlong proposal can be shortened
and evaluated only if an existing candidate-evaluation slot remains. Otherwise,
the incumbent and previously evaluated candidates remain available. Malformed
JSON actions are not reconstructed from incomplete content. When an optimizer
response hits its output-token limit, the following action uses the fixed
8,192-token recovery budget. It still consumes one of the existing action turns.
Three consecutive invalid actions end the session after at most two corrective
turns, preserving the valid incumbent and eligible evaluated candidates. The
termination/evaluation rules above also apply to this stop. These bounded
methodological safeguards do not change the provider HTTP retry framework.

**Deterministic fallback.** For an overlong skill, retain the latest paragraph or
list-item boundary within the word limit that preserves at least 80% of the
limit. If none exists, use the latest sentence-punctuation boundary in that
window; otherwise cut after exactly the maximum number of words. Preserve the
original prefix and its internal Markdown spacing. The boundary rule is a
heuristic, not evidence of semantic completeness. Preserve the original draft,
effective skill, counts, removed fraction, boundary choice and completion state.
All subsequent evaluation and optimization use the effective skill. Report
correction and truncation frequency by model and condition, including selected
skills, using `reports/skill_checks.csv` and
`reports/skill_recovery_summary.json` for S0–S5 and the saved proposal and
selection records for S6. The S6 fallback can only normalize a proposal that
satisfied the doctrine consultation requirement. Truncation can remove later
instructions and affect verbose outputs differently; this intervention is part
of the declared method.

Successful legacy studies retain their saved method. `recover-pilot` creates a
separate recovery study only from a test-disabled pilot that has not begun
optimization, evaluation or selection. It preserves source inputs and original
construction requests/responses, records the policy change, and reuses successful
skills without another generation. The recovered pilot checks implementation and
is not a main-study repetition.

## Selection objective

Training feedback and later validation selection use an availability-adjusted
criterion utility. For each planned question, take the native positive criterion
score only when generation and judging succeeded and the judgement is fully
scorable; otherwise use zero **for this internal objective only**. Average
questions within each scenario/category, then scenarios within each category,
then the three categories equally:

`U = mean_category(mean_scenario(mean_question(available criterion score, else 0)))`.

This utility rewards positive criterion fulfilment while accounting for missing
evaluations. Negative criteria remain available in feedback and reports but do
not receive a new arbitrary penalty. Scientific results report observed quality
and scoring coverage separately; the utility is not an observed success rate.

After **all** planned sessions within the respective study finish, every
evaluated candidate, including the seed, is evaluated on the 99 validation
questions using the common target.
Select the highest validation utility; break ties by fewer skill words and then
earlier candidate order. Save the selected text before testing. The validation
results never return to the optimizer for further editing.

## Integration pilot

The paid pilot is separate from the main study, with one repetition, all three
model profiles, 12 training and six validation questions, two candidate
evaluations (including the seed) and 32 action turns per optimization session.
After selection, a separate `pilot` phase checks S0 and S5 and each target's
matching S3/S4 artifact on the validation subset. It adds 12 cells / 72 answers
and never opens the held-out test partition. Its scores are not main-study
evidence. A readiness summary requires at least one changed evaluated revision
per optimization session and full pilot/training/validation scoring coverage.
The main study retains the 60-turn and ten-evaluation caps, split and schedule.
The construction summary additionally exposes corrections, incomplete outputs
and deterministic shortening. Review their frequency and retained text before
accepting the pilot; technical completion does not establish that shortening
preserved all intended instructions.

## Final evaluation

Each frozen skill and baseline is evaluated on 190 test questions with each
of the three target models. S0 and S5 each use three repetitions per target.

| Condition | Nominal test cells |
|---|---:|
| S0 | 9 |
| S1, S2, S3, S4 | 27 each |
| S5 | 9 |
| S0–S5 subtotal | 126 |
| S6 | 27 |
| **Total** | **153** |

The S0–S5 study has 23,940 planned test answer records and S6 adds 5,130,
for 29,070 combined. At the full optimization cap, training and validation add
53,730 and 26,730 target answers, respectively. The combined ceiling is 109,530
answer records (77,580 for S0–S5 and 31,950 for S6) before early stopping and
answer reuse. Judge and optimizer calls are additional. These are workload
ceilings, not empirical observations or spending guarantees.

## Judging

**GPT-6 Luna is the only judge.** It uses medium reasoning and a fixed
16,384-token output budget. The publication HEERBench prompt, source assembly,
verdict validation and score calculation are reused directly. The judge receives
the answer, complete scenario information, reference answer, acceptable alternatives,
positive criteria and applicable negative checks. Generator identity, MARTIAL
condition, optimizer, repetition and benchmark scores are omitted.

The attached HEERBench manuscript reports prior comparison with a military expert
on 60 answers from Gemma and Qwen: ten for initial verification and 50 held out.
For Luna it reports 94.8% agreement (κ = 0.88) on positive criteria and 93.4%
(κ = 0.75) on question-specific negative criteria. That evidence motivates reuse
of the judge; it does not validate MARTIAL's new skill-conditioned answers or
establish universal judging accuracy. The manuscript is bundled as a reference,
and the public HEERBench software repository is the benchmark citation.

The judge supplies a verdict for every positive and negative criterion, with
answer-line and source references. The software validates these records before
scoring. New studies allow **up to three recorded judge attempts per answer in
total across resumes**. The first protocol-valid judgement is retained; a valid
`unscorable` verdict is not retried. `--retry-failed` uses only remaining attempts
and never resets an exhausted budget. Provider HTTP retries are separate,
recorded events. Older studies retain their saved retry policy.

An exhausted judgement remains failed and unscored, with missingness reflected
in coverage. It does not block an otherwise valid cell containing scored or
valid unscorable judgements. A fresh provider exception still stops execution,
as does a cell in which every planned answer has failed judging and no valid
judgement exists. Saved answers and failed attempts remain available for inspection.

An unscorable judgement leaves a criterion unresolved because of source or
reference ambiguity. A protocol failure or transport error is a failed judgement.
Neither is a substantive model-answer error. Empty completed answers remain
eligible for judging; their omissions can receive valid zero scores.

## Measures and analysis

The three main measures follow the HEERBench terminology:

- **Criterion fulfilment:** fraction of required positive criteria satisfied.
- **Complete-answer success:** all positive criteria satisfied and every applicable
  negative criterion absent.
- **Source fidelity:** proportion of scorable answers with no material contradiction
  of scenario information or invented scenario fact.

All-error flags remain available for repair/regression and material-error analyses.
A/B/F results are separate. Questions are averaged within scenarios, and scenarios
receive equal weight. Matched condition comparisons use the same question, target
and repetition, with optimizer identity where applicable. Repetitions are averaged
within scenarios before scenario-bootstrap intervals. Report achieved coverage.
There are only four test scenarios; questions and repetitions do not create extra
independent scenarios. See [ANALYSIS.md](ANALYSIS.md) for definitions.

The comparison S2−S1 examines doctrine-informed initial construction, S5−S0
examines direct provision of the excerpt, and S4−S2 and S6−S2 examine refinement
of the corresponding doctrine-informed seed. S6−S4 compares the two consultation
policies with identical initial skills. The interaction `(S4 − S2) − (S3 − S1)`
tests whether the doctrine-informed condition changes the incremental benefit of
the complete optimization procedure.
S4−S3 compares complete conditions, including their different initial skills;
it does not isolate doctrine-tool access during optimization alone. S4−S5 compares
a selected skill with direct source access, with different input lengths and
construction costs. The design does not separately identify the effects of
skill representation, additional compute and autonomous action choice.
S6−S4 changes the consultation requirement and its associated use of the action
budget, not just the amount of doctrine received. Counts of consultations are
process evidence rather than measurements of correct doctrinal integration.

## Inspectability and interpretation

Study directories contain plain copies of inputs, skills, actions, feedback,
answers, judgements, API records and selection decisions. The primary record of
an iteration is its active revision; the reports separately identify available
training candidates, training best so far and eventual validation selection.
Full texts and blank rating forms can be exported for later military-expert
assessment. No human ratings are generated by the software.

These records support construction traceability and analyses of held-out transfer,
error patterns and resource use. They do not establish calibrated uncertainty,
human reliance, explanation faithfulness, operational safety or staff-workflow
deadlines. Differences between three independently optimized skills do not measure
repeatability of one identical frozen skill. Prior exposure to public benchmark
or doctrine content is unknown. State which analyses were planned before inspecting
results. Expert-guided revisions would constitute a separately identified intervention.
