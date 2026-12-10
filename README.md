# MARTIAL

**Military Agent Refinement Through Iterative Assessment and Learning**

MARTIAL investigates how military doctrine can be incorporated into reusable
procedural skills for large language models (LLMs) supporting military command
and staff decision-making. An optimizer agent constructs skills from a task
description, with or without doctrine, and subsequently revises them using
benchmark feedback. The experimental design distinguishes doctrine-informed skill
construction, direct provision of doctrine, and autonomous or mandatory doctrine
consultation during refinement. Selected skills are evaluated on unseen scenarios
and transferred to other target models.

The study directly reuses the task data, prompt construction and pointwise
judging components of [HEERBench](https://github.com/GianMan89/HEERBench).
It uses **488 Identify–Assess–Conclude questions from C1–C10 under independent
task execution (E1)**. The required data, prompts, model profiles, doctrine and
reference documents are bundled; no separate HEERBench installation is needed.

## Quick start

Python **3.11 or later** is required. In Windows PowerShell, from the extracted
`MARTIAL` directory:

```powershell
# Create an environment; use -3.12 instead if that is your installed version.
py -3.11 -m venv .venv
# Install the runner and optional PNG/PDF plotting support.
.\.venv\Scripts\python.exe -m pip install -e ".[plots]"
# Check the complete workflow with mock responses and no API calls.
.\.venv\Scripts\python.exe -m martial demo --out runs/demo
```

Put your OpenRouter key in `secrets/openrouter.key` and your OpenAI key in
`secrets/openai.key`, each as one line. The [Windows guide](docs/WINDOWS.md)
explains extraction, key setup and the commands below.

```powershell
# Run the small paid pilot, including reports and the skill-review packet.
.\.venv\Scripts\python.exe -m martial run --study runs/pilot_v4 --config configs/pilot.yaml --concurrency 4
# Run conditions S0–S5 after checking the pilot.
.\.venv\Scripts\python.exe -m martial run --study runs/ml4d --config configs/study.yaml --concurrency 4
```

`run` initializes a new study, checks its configuration and credentials, constructs
skills, optimizes them, selects checkpoints and evaluates the test set when enabled.
It then generates the reports and an expert-review packet. The pilot checks all three models in one repetition on a small training/validation
subset; its validation-only integration checks keep the test partition closed.
Read `runs/pilot_v4/pilot_summary.json` before starting the full study. Progress is printed during execution. Repeat `run --study
runs/ml4d` to resume using its saved inputs. Add `--dry-run` to prepare and inspect
a study without model calls. Existing expert-review packets are preserved.

Run S6 using the saved S2 skills and S2/S4 results from `runs/ml4d`.
The S6 runner stores its results in a separate directory without repeating
S2/S4 or modifying `runs/ml4d`.

```powershell
# Prepare S6 using the saved S2 skills and evaluation results.
.\.venv\Scripts\python.exe -m martial.doctrine_followup prepare --study runs/doctrine_required_all --from-study runs/ml4d
# Check the configuration and workload without model calls.
.\.venv\Scripts\python.exe -m martial.doctrine_followup run --study runs/doctrine_required_all --dry-run --key-root .
# Run S6 only, with all three optimizers and three repetitions each.
.\.venv\Scripts\python.exe -m martial.doctrine_followup run --study runs/doctrine_required_all --key-root . --concurrency 5
```

Repeat the S6 `run` command to resume; add `--retry-failed` to retry eligible
failed records without resetting the saved judgement-attempt limit. Keep
`runs/ml4d` available for comparison and export. See the
[S6 run guide](docs/DOCTRINE_FOLLOWUP_RUN.md) for progress inspection, reporting
and the offline export commands.

## Experimental conditions

| Condition | Construction and adaptation | Target-model context |
|---|---|---|
| S0 | No skill | Scenario and current question |
| S1 | Unoptimized skill from the task description | S0 plus the generated skill |
| S2 | Unoptimized skill from the task description and doctrine | S0 plus the generated skill |
| S3 | Starts from the exact S1 skill; agentic optimization using training feedback | S0 plus the selected skill |
| S4 | Starts from the exact S2 skill; agentic optimization using training feedback and optional doctrine consultation | S0 plus the selected skill |
| S5 | Direct doctrine baseline; no generated skill | S0 plus the complete fixed doctrine excerpt |
| S6 | Starts from the exact S2 skill; agentic optimization using training feedback and mandatory doctrine consultation before each submitted revision | S0 plus the selected skill |

S2, S4, S5 and S6 use the same **22-page excerpt of JP 5-0: Joint Planning
(1 December 2020), printed III-11–III-32**. The full source PDF is included for
reference. The experiment supplies only the declared excerpt. S5 tests direct
access to that information at inference time; it is not a retrieval-augmented
system or a full-manual condition.

The doctrine-related comparisons distinguish the contribution of the excerpt
to initial skill construction (S2–S1), feedback-driven refinement of those skills
(S4–S2 and S6–S2), direct excerpt provision (S5–S0), and mandatory versus
autonomous consultation during refinement (S6–S4). S4 and S6 start from the same
S2 skills and use the same scenario split, model configurations and optimization
budgets. Consultation counts do not establish correct doctrinal application or
isolate the effect of information volume. See [Analysis](docs/ANALYSIS.md) for
the interpretation of these comparisons.

Initial construction permits at most two corrections using automatic length and
output-validity feedback. These corrections receive no benchmark examples or
scores. A fixed 1,200-word cap is enforced after the correction allowance;
original responses, effective skills and any shortening remain inspectable.
S1/S2 are therefore unoptimized construction conditions, not strictly single-call
conditions. The [protocol](docs/PROTOCOL.md) defines the bounded recovery policy.

The optimizer chooses actions through an explicit tool interface. It may inspect
training material, review feedback, measure proposed skill length, write revisions,
request evaluation and stop.
The full study permits ten training evaluations per session, including the seed.
At termination, the coordinator evaluates the latest written revision if it has
not yet been evaluated and the existing evaluation budget permits it.
Within each study, validation begins after all its sessions finish. It selects
among evaluated candidates; validation and test feedback do not return to the optimizer. Three consecutive
invalid optimizer actions stop that session with its valid candidate history
preserved. An action following a token-limited response uses a fixed recovery
output budget within the original action allowance.

In S6, the coordinator requires a fresh read of at least one complete doctrine
page before each submitted skill revision, including length corrections. The
optimizer chooses which pages to read and supplies their identifiers and a brief
explanation of their relevance to the revision. Search snippets alone do not
satisfy this requirement. Reads and rejected submissions consume the existing
60-action budget. Compliance is checked programmatically; correct interpretation
and incorporation of the doctrine are not guaranteed. The consultation records
are retained separately from the effective skill and are not supplied to target
models. See the [S6 protocol](docs/DOCTRINE_FOLLOWUP.md).

## Dataset and model roles

| Partition | Scenarios | Questions | A: Identify | B: Assess | F: Conclude |
|---|---|---:|---:|---:|---:|
| Training | C1, C4, C5, C8 | 199 | 71 | 61 | 67 |
| Validation | C3, C6 | 99 | 32 | 30 | 37 |
| Test | C2, C7, C9, C10 | 190 | 72 | 56 | 62 |

Whole scenarios are separated before construction. The letters A, B and F follow
*Ansprechen–Beurteilen–Folgern*. This is the HEERBench adaptation of MA-Bench,
not the original complete mission-analysis brief task. The German C11 scenario
and Unterrichtsmappe Taktik are outside this study.

DeepSeek V4 Flash, Qwen 3.5 9B and Gemma 4 31B are the three skill generators and
optimizers. **DeepSeek V4 Flash is the shared training and validation target**;
all three models are final-test targets. The study uses three repetitions.
Exact profiles, routes and output budgets are in [configs/models.yaml](configs/models.yaml).
The seven conditions produce **27 refinement sessions, 153 nominal final-test
cells and 29,070 planned answer records**, before documented reuse and
incomplete responses.

## Judging and results

**GPT-6 Luna is the sole judge**, using the HEERBench prompt, medium reasoning
and a 16,384-token output budget. Each request includes the candidate answer,
complete scenario information, references and applicable criteria, with model
and condition identities omitted. The bundled HEERBench code validates criterion
coverage and evidence before calculating scores. Prior expert-comparison evidence
is described in the [judging section of the protocol](docs/PROTOCOL.md#judging);
it is not a new validation of MARTIAL outputs.

- **Criterion fulfilment:** proportion of required positive criteria satisfied.
- **Complete-answer success:** all positive criteria satisfied and no applicable error.
- **Source fidelity:** proportion of scorable answers without a source-fidelity error.

Reports keep A, B and F separate, average questions within scenarios and weight
scenarios equally. Scoring coverage and missing observations remain explicit.
Additional analyses cover optimization trajectories and costs, repairs and
regressions, newly introduced errors, negative transfer, the doctrine–optimization
interaction, textual skill evolution, and matched comparisons of autonomous
and mandatory doctrine consultation. Doctrine consultation records are retained
for inspection.

Every saved skill revision is retained, including unevaluated drafts. The
S0–S5 review packet contains complete texts, blank ratings for readability and
military content, and a separate index linking texts to conditions and iterations.
The S6 quantitative export and diagnostic review are separate offline exports,
as described in the [S6 run guide](docs/DOCTRINE_FOLLOWUP_RUN.md). The
[skills directory](skills/README.md) contains the frozen initial and
validation-selected artifacts for S1–S4 and S6.
Automatic text counts do not establish human comprehensibility or useful
information density. For S0–S5, `reports/skill_checks.csv` links proposed and
effective texts; `reports/skill_recovery_summary.json` reports corrections and
shortening by model and condition. For S6, the proposal and selection records
retain the corresponding metadata.

## Documentation

| Guide | Contents |
|---|---|
| [Windows quick start](docs/WINDOWS.md) | Keys, pilot, full study, progress and resumption |
| [Protocol](docs/PROTOCOL.md) | Conditions, split, optimization, selection and judging |
| [S6 protocol](docs/DOCTRINE_FOLLOWUP.md) | Mandatory doctrine consultation, experimental controls and reporting |
| [S6 run guide](docs/DOCTRINE_FOLLOWUP_RUN.md) | Preparation, execution, progress, resumption and export |
| [Outputs](docs/OUTPUTS.md) | Saved inputs, answers, API records and reports |
| [Analysis](docs/ANALYSIS.md) | Paired effects, trajectories, error transitions and uncertainty |
| [Expert review](docs/EXPERT_REVIEW.md) | Complete skill histories and proposed human-rating procedure |
| [Sources](docs/SOURCES.md) | Reused HEERBench components, benchmark, doctrine and reference paper |
| [Verification](docs/VERIFICATION.md) | Offline checks and their scope |
| [Changes](docs/CHANGELOG.md) | Release history and earlier-study compatibility |

## Citation and licences

Cite this software using [CITATION.cff](CITATION.cff), the publication repository
[HEERBench](https://github.com/GianMan89/HEERBench), and the original
[MA-Bench publication](https://arxiv.org/abs/2610.19138). The benchmark software
can be cited independently of its accompanying manuscript.

MARTIAL and the reused HEERBench software are MIT licensed. MA-derived data and
annotations are CC BY 4.0. The public US doctrine and the accompanying author-provided
[HEERBench paper](docs/references/HEERBench_paper.pdf) retain their own attribution
and rights. See [NOTICE](NOTICE) and [sources](docs/SOURCES.md).
