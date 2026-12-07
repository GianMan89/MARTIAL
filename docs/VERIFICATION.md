# Software verification

The release is checked with offline fixtures and mock HTTP transports. The tests
exercise implementation behaviour; they do not establish model performance,
expert agreement or live account access. No paid inference or new human ratings
are required to prepare the release.

For version 0.3.2, **122 offline tests passed** on Python 3.12.16/Linux.
No paid API calls were made. The suite includes the three-model validation-only
mock pilot and resumption, action-envelope parsing, final-revision evaluation,
exact word measurements, bounded construction corrections, deterministic
shortening, incumbent preservation and seed-only pilot recovery. Synthetic
responses cannot establish live route availability, actual model improvement or
semantic completeness of a shortened skill.

An additional end-to-end mock recovery fixture reproduced the old seed-length
failure, reused five accepted constructions, and corrected the sixth saved draft.
It completed 144 training, 72 validation and 72 pilot answer records with zero
test calls. The original source pilot and all original construction responses
remained unchanged; resuming the recovered workflow added no model calls. These
are software checks with synthetic responses, not measured model results.

## Reproduce the checks

From the repository root after installation:

```powershell
# Run the complete offline suite.
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
# Exercise the complete mock workflow, including its reports.
.\.venv\Scripts\python.exe -m martial demo --out runs/verification_demo
# Check automatic resumption, reporting and the expert-review export.
.\.venv\Scripts\python.exe -m martial run --study runs/verification_demo
# Check the additional analysis entry point.
.\.venv\Scripts\python.exe -m martial analyze --study runs/verification_demo
# Check the export in a separate destination.
.\.venv\Scripts\python.exe -m martial expert-review --study runs/verification_demo --out reviews/verification_demo
```

Tests cover dataset/split constraints, direct HEERBench prompt and judge reuse,
source/reference separation, verdict validation, deterministic scores, provider
request bodies, cost accounting, retry boundaries, interrupted-run recovery,
held-out access restrictions, paired seeds, selection prerequisites, shared
baselines, source fidelity, answer reuse and reporting coverage. Analysis tests
check paired denominators, complete interaction quadruplets, scenario weighting,
temporal resource attribution and skill-history exports. Review tests protect
existing ratings and complete text provenance.

The mock workflow uses real bundled question/source records and synthetic model
responses. Every mock judgement is deliberately unscorable. It produces useful
file/skill histories without fabricating empirical performance. Optional plotting
can be checked with explicitly labelled synthetic score fixtures.

## Environment and interfaces

Local verification for this release uses Python 3.12.16/Linux. Direct dependency versions are listed
in `requirements-tested.txt`, and each initialized study records its installed
versions. The provided GitHub Actions matrix covers Windows/Linux and Python
3.11/3.12; native Windows and hosted jobs are not claimed as already executed.
The Windows guide uses the environment interpreter directly without changing
PowerShell's activation policy.

The bundled HEERBench modules and prompt files are compared with the selected
publication-repository revision during release preparation. The task subset
preserves original C1–C10 records. These checks require no additional data-integrity
framework in ordinary experiment execution. Earlier saved studies remain readable
without rewriting their input snapshots or importing new conditions.

## What a paid pilot checks

The default pilot exercises all three configured models and the Luna judge.
It can reveal account, quota, request-format and response-budget problems
that mock tests cannot. The validation-only integration checks cover the S0/S5
and matched-skill contexts. Inspect `pilot_summary.json` before starting the
main experiment. Provider availability and pricing can change after configuration
was recorded.

The saved state supports resumption but cannot ensure exactly-once billing when
interruption occurs between an API response and its answer-file write. Use one
process per study and retain the API journal. An expert-review export is a
snapshot with blank forms; it does not establish that ratings were collected or
that the proposed rubric was independently validated.
