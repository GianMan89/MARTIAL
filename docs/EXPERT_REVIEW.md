# Skill histories and military-expert review

MARTIAL preserves the full text of every written skill revision and every
evaluated checkpoint. This allows later assessment of information density,
clarity, cognitive burden and military content without changing the optimization
procedure or making further model calls.

## Export a packet

```powershell
.\.venv\Scripts\python.exe -m martial expert-review --study runs/ml4d --out reviews/ml4d
```

The default `--scope all` includes initial skills, evaluated checkpoints, final
artifacts, and intermediate revisions that were never evaluated. Two narrower
views are available:

```powershell
# Include evaluated skill text only.
.\.venv\Scripts\python.exe -m martial expert-review --study runs/ml4d --scope evaluated --out reviews/ml4d_evaluated
# Include the final unoptimized and selected optimized skill artifacts.
.\.venv\Scripts\python.exe -m martial expert-review --study runs/ml4d --scope final --out reviews/ml4d_final
```

S0 and S5 are recorded as baselines, not learned skills. S0 supplies no added
text; S5's exact doctrine is retained in its artifact's `context.md`. Neither
enters learned-skill rating forms. Existing nonempty export folders are refused. Use a new output
path when the study grows or you want a different scope; completed human-rating
forms in previous exports are never overwritten.

The `run` command creates the default packet at `<study>/expert_review` and
preserves it on later runs. Create an updated snapshot with an explicit new
`--out` path when further revisions become available.

## Packet structure

| Path inside an export | Contents and audience |
|---|---|
| `reviewers/README.md` | Proposed procedure, rating anchors, missing-rating instructions and masking limits |
| `reviewers/skills/K0001.md`, etc. | Complete unmodified skill texts with opaque file identifiers |
| `reviewers/review_booklet.md` | A combined reading copy of the unique skill texts |
| `reviewers/ratings.csv` | One blank rating row per unique skill, ready for human assessment |
| `reviewers/task_description.txt` | Common task description, where present in the saved study |
| `reviewers/doctrine_reference.md` | The same saved doctrine excerpt for every reviewer item, where available |
| `analyst/skill_catalog.csv` | Opaque review ID mapped to all source artifacts, sessions and revisions |
| `analyst/skill_iterations.csv` | The iteration-level skill history for reconstruction and comparison |
| `analyst/export_manifest.json` | Export scope, provenance and interpretation metadata |

The root export README explains which folder is intended for reviewers. Common
task and doctrine references are provided equally across skill conditions; their
presence in the review packet does not change what a model saw during the study.

Identical texts are grouped by exact equality. A single
text may be the S1 seed, S3 revision zero, candidate zero and the final selected
skill. It receives one review item with all provenance links. These appearances
are not independent observations of textual quality. Opaque IDs are local to an
export; use its analyst catalogue when merging ratings with study results.

The reviewer order is randomized reproducibly. The reviewer packet omits model,
condition, iteration, benchmark scores and selection outcome. **Masking applies
to metadata, not to all information in the text.** A skill can mention JP 5-0 or
other content that reveals its construction context. Such original text is
retained so the expert reviews the artifact actually used by the target model.
Use only the `reviewers` folder for an initially masked review; keep the analyst
index and performance tables separate until ratings are recorded.

## Which skill existed at each iteration?

An optimizer action is not necessarily a skill change or an evaluation. The
history therefore distinguishes:

1. The **active revision before and after each action**. Read-only and evaluation
   actions can leave the same text active over several turns.
2. The **evaluated candidates available at that time**, with exact links to their
   source revisions. An evaluated candidate remains available even if the agent
   later writes a different, unevaluated revision.
3. The **training best so far**, calculated retrospectively only from completed
   training evaluations available by that turn. This is a diagnostic; it does
   not imply the agent used an accept/reject rule or restored that skill.
4. The **eventual validation-selected artifact**, chosen only after the whole
   session ends. It must not be described as a validation winner at earlier
   iterations.

The original text files remain in `sessions/<session_id>/revisions/` and
`candidates/`, with initial/final artifacts in `artifacts/`. The report adds
`skill_inventory.csv`, `skill_evolution.csv`, `skill_iterations.csv` and unified
text differences under `skill_diffs/`. It does not replace those original files.

Constraint-rejected proposals and pre-normalization construction drafts are kept
separately in the study and linked by `skill_checks.csv`. The ordinary review
packet contains the accepted effective skill revisions, including shortened
texts that were actually used. `skill_recovery_summary.json` records correction
and shortening outcomes for later analysis; these are not automatic judgments
of readability or doctrinal quality.

## Proposed human-rating dimensions

The export contains blank fields, never automatic or prefilled expert scores.
Its anchors are a proposed operational rubric, not an already validated
psychometric instrument. Pilot the instructions with representative experts
before treating the ratings as a formal study measure.

| Field | What the reviewer assesses | Direction |
|---|---|---|
| `readability_1_5` | How clearly the wording and structure convey the procedure | Higher is better |
| `actionability_1_5` | Whether the instructions specify useful actions and when to apply them | Higher is better |
| `useful_density_1_5` | How much relevant, actionable information the text contains relative to repetition, filler and length | Higher is better |
| `cognitive_burden_1_5` | Effort needed to understand and mentally maintain the instructions | Higher is worse |
| `military_plausibility_1_5` | Whether the guidance is plausible and appropriately scoped for the stated military analytical tasks | Higher is better |
| `doctrinal_accuracy_1_5` | Whether relevant statements are supported by the designated doctrine source, when the reviewer checks it | Higher is better |
| `review_time_seconds` | Measured time spent on the item under the declared review procedure | Descriptive |
| `actionable_units` | Optional human count using a consistently declared definition of an actionable unit | Descriptive |
| `notes` | Ambiguities, omissions, contradictions, source concerns, or reasons a dimension cannot be assessed | Free text |

Use the complete anchors in the exported reviewer instructions when collecting
ratings. Leave a field blank when it cannot be
assessed and explain the reason in `notes`; blank is not a neutral score.
Doctrinal accuracy requires source checking. A plausible-sounding text or a
citation alone is insufficient evidence of accuracy.

Mechanical counts do not replace these judgments. More words can add useful
qualifications or redundant content. A shorter text can be easy to read yet
omit necessary steps. Textual similarity to the seed does not establish retention
of the seed's doctrinal knowledge. Do not combine all dimensions into a single
quality score without a justified, declared rule.

## A practical review procedure

Decide the intended reader, time allowance, reference access and rating anchors
before collection. For example, the intended reader can be a staff officer
familiar with the Identify–Assess–Conclude task distinction, while the skill's
primary execution target remains an LLM. This separates human understandability
from target-model performance.

Provide each reviewer with the same permitted task description and source
reference policy. Have reviewers work independently before discussing disputed
items. Save a separate completed CSV for each reviewer or identify them
consistently in `reviewer_id`. Retain the original blank export and document
missing ratings. If an adjudicated set is created, retain the independent
ratings alongside it rather than silently replacing them.

Report expert backgrounds, number of reviewers, scope, available references,
masking, item order, missingness, and agreement when making empirical claims.
The current repository prepares materials; it does not claim that an expert
study or a validated agreement analysis has already taken place. Additional
reviewer recruitment, rating collection and interpretation remain human work.

## Relation to trustworthiness

Complete skill histories support auditability of construction and make later
military review possible. They do not establish explanation faithfulness,
calibrated uncertainty, appropriate human reliance or operational safety. Three
optimizer repetitions produce different learned skills; variation between them
is not a repeated-execution test of one identical frozen skill.

Reviewing frozen study artifacts can be added without changing the experiment.
Using the ratings to revise those artifacts creates a further human-informed
intervention and should be reported separately with new evaluation safeguards.
