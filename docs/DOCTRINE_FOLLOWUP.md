# S6 protocol: mandatory doctrine consultation

## Fixed design

S6 examines whether requiring doctrine consultation before each skill revision
changes performance relative to autonomous consultation in S4. The three
optimizers are DeepSeek V4 Flash, Qwen 3.5 9B and Gemma 4 31B, with three
repetitions each. Every session starts from the exact saved S2 skill for the
same optimizer and repetition.

The S2/S4 results are reused; their original initial skills, refinement sessions
and test conditions are not repeated. Comparisons match optimizer, repetition, target
model and question. The principal contrast is S6 minus S4. S6 minus S2 describes
the change from the initial skill. Results retain all three analytical categories,
all optimizers and all targets.

DeepSeek remains the training and validation target. All three target models
receive the selected skills for final testing without further refinement. The
original judge, model profiles, prompts, utility, selection rule and scenario
split are retained.

| Partition | Scenarios | Tasks |
|---|---|---:|
| Training | C1, C4, C5, C8 | 199 |
| Validation | C3, C6 | 99 |
| Test | C2, C7, C9, C10 | 190 |

## Consultation rule

Before each submitted revision, including a correction after a length rejection,
the optimizer must read at least one complete page of the authorized JP 5-0
excerpt. The source remains printed pages III-11–III-32, PDF pages 89–110.
Search snippets do not count. The optimizer selects the pages. It may consult
the same page again, but each write needs a fresh read after the preceding write.

Each proposal supplies `cited_doctrine_pages` and a brief `doctrine_application`
explanation of 1–120 words. These audit fields remain outside the effective skill
and are not given to the target. The coordinator checks the delivered source,
freshness, page identifiers and explanation length. It does not judge semantic
relevance, comprehension or doctrinal correctness.

Rejected, unchanged and overlong submissions consume their read window. A new
submission needs a new read. Automatic shortening at termination may apply only
to a proposal that already met the consultation rule. Its original receipt is
preserved. Interruption and resumption do not bypass the rule.

## Budgets and selection

The original limits remain 1,200 words, two length-correction allowances,
ten candidate evaluations including the initial skill, and 60 optimizer actions
per session. Reads and rejected submissions use this action budget. There are no
new initial-construction calls and no additional model calls to assess doctrinal
correctness. The initial skill remains eligible for selection.

All nine sessions finish before validation begins. Every training-evaluated
candidate is then evaluated on the validation partition. The original utility
and shorter-skill/earlier-candidate tie-breaks select one skill per session.
Validation and test results do not return to the optimizer. The selected texts
are fixed before final testing. S6 generates fresh test answers even for
selections that retain the initial skill, unlike the original S0–S5 reuse
policy. Interpret comparisons of identical texts in light of generation and
judging variability.

The design has nine sessions, at most 90 evaluated candidates and 27 final-test
configurations. At the candidate ceiling, it creates 17,910 training, 8,910
validation and 5,130 final-test answer records, totalling 31,950. Every answer
also requires judging. There are at most 540 optimizer actions. Realized effort
can be lower because stopping remains autonomous.

## Reporting

Keep criterion fulfilment, complete-answer success, source fidelity and scoring
coverage separate. Paired effects use jointly scorable questions and equal
scenario weights after averaging repetitions. Scenario-bootstrap intervals remain
descriptive, with only four test scenarios. Reusing historical results does not
create additional independent observations.

Report actual candidates, actions, stop reasons, selected revisions, consultation
records and costs. Mandatory consultation uses part of the same action budget,
so equal limits do not imply equal realized search effort or cost. A compliant
read and citation do not by themselves show correct doctrinal application.

S6 was defined after inspection of S0–S5 results and evaluated on the same
fixed split. It is an exploratory comparison of consultation policies, not an
independent confirmatory replication. The original study results are retained.
See [ANALYSIS.md](ANALYSIS.md) for the interpretation of the paired contrasts
and the distinction between process compliance and effective doctrinal use.
