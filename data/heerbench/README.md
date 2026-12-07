# HEERBench C1–C10

This directory contains the **488 questions from the ten MA-Bench-derived
scenarios** in the [HEERBench publication repository](https://github.com/GianMan89/HEERBench).
MARTIAL uses independent task execution (E1): each target request contains the
complete scenario and current question. It does not supply preceding analytical
answers. The A/B/F categories are **Identify, Assess and Conclude**.

| Category | Questions |
| --- | ---: |
| Identify (A) | 175 |
| Assess (B) | 147 |
| Conclude (F) | 166 |
| **Total** | **488** |

The subset includes 112 source documents, 2,242 positive criteria and 1,634
applications of negative criteria, including one source-fidelity check per
question. Its 150 analytical chains and dependencies are retained as benchmark
metadata; MARTIAL does not execute the E2 or E3 conditions.

## Files

| Path | Contents |
| --- | --- |
| `model_input/packets/` | Complete original C1–C10 scenario packets |
| `model_input/questions.jsonl` | Questions without reference answers or criteria |
| `reference/questions.jsonl` | Questions, reference answers, positive criteria and provenance |
| `reference/sources.jsonl` | Source excerpts and source identifiers |
| `reference/error_checks.jsonl` | Inherited MA-Bench negative criteria |
| `reference/local_error_conditions.jsonl` | Question-specific negative criteria and source-fidelity checks |
| Other files in `reference/` | Criterion, alternative, chain, dependency and original-item records |
| `provenance/` | Scenario metadata, original documents and MA-Bench attribution |
| `acceptance.json` | The upstream acceptance information relevant to this subset |
| `ORIGIN.json` | Publication repository, software/dataset versions, selected scenarios and record counts |

The JSONL records and scenario packets are copied unchanged from HEERBench.
Only whole C1–C10 records are retained, in their original order. The source
revision is recorded for attribution; ordinary use requires no network access
or separate HEERBench installation. Reference material is available to the
evaluator, while the generating model receives only model-visible inputs and
the experimental skill or doctrine context.

## Source and evaluation scope

HEERBench adapts mission-analysis material from **MA-Bench: Measuring Operational
Planning in Language Models**, by Rodney Lafuente-Mercado, Robert Sincero,
Phil Sage and Yuan Xue (2026), [doi:10.48550/arXiv.2610.19138](https://doi.org/10.48550/arXiv.2610.19138).
The original MA-Bench notice is retained in `provenance/MA_Bench_README.md`.
This subset uses HEERBench's task decomposition and evaluation criteria; it is
not the original MA-Bench complete-brief evaluation.

C11, its German Army source documents, and the Unterrichtsmappe Taktik are not
part of this subset. The separately bundled US doctrine in `../doctrine/` is
MARTIAL's experimental knowledge source, not an additional answer key.

## Citation and licences

Cite the [HEERBench publication repository](https://github.com/GianMan89/HEERBench)
and MA-Bench. `HEERBench_CITATION.cff` preserves the upstream software citation.
No unpublished manuscript citation is required to identify these inputs.

HEERBench software is **MIT** licensed; see `LICENSE_HEERBench.txt`. MA-derived
data and HEERBench annotations are **CC BY 4.0**, with attribution retained in
`LICENSE_DATA.md` and the MA-Bench notice. The full upstream licence notice also
describes C11, which is excluded here. Reuse does not imply endorsement by the
source authors. The historical upstream manifest describes the MA-Bench release,
not a runtime requirement or a MARTIAL output.
