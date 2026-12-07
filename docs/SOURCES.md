# Sources and attribution

The release bundles the inputs needed to run MARTIAL and inspect its source
material. Software, benchmark data, doctrine and the accompanying manuscript
retain separate attribution and distribution terms.

## MARTIAL

Gianluca Manca, **MARTIAL: Military Agent Refinement Through Iterative Assessment
and Learning**, software version 0.3.0, 7 December 2026. Use the root `CITATION.cff`.
New software is MIT licensed. The software release does not assign a manuscript
DOI, publication venue or acceptance status.

## HEERBench publication repository

Gianluca Manca and Marcus Birckholtz, **HEERBench: Harness for Evaluating
Evidence-grounded Reasoning**, software version **1.1.0**, dataset **1.0.0**.

Repository: https://github.com/GianMan89/HEERBench

MARTIAL uses the publication repository as its upstream source and citation.
The development repository `GianMan89/HEERBench_v1` is historical context, not the
primary citation or runtime dependency. The selected source revision and date
are recorded in `data/heerbench/ORIGIN.json` and
`src/martial/_vendor/heerbench/ORIGIN.json`.

### Direct code reuse

`src/martial/_vendor/heerbench/` contains the upstream dataset, prompt, judge and
utility modules. They supply dataset loading and source assembly, E1 generation
prompts, pointwise judge requests, verdict validation and deterministic score
calculation. A small provider request dataclass supports these functions; the
full HEERBench execution/storage system is not required. MARTIAL adds study
orchestration, skill context, optimization, selection and its analyses around
these components.

The original MIT licence is preserved alongside the reused code and in
`data/heerbench/LICENSE_HEERBench.txt`. The generator and judge prompt text is
copied from the same publication release. Bundled records keep the original
question, criterion, error, source and document identifiers.

`configs/heerbench_judge_protocol.yaml` preserves the upstream judging-protocol
reference. MARTIAL executes the settings in its study and model configurations;
the reference file does not enable additional judges or require a new expert panel.

### Benchmark data

`data/heerbench/` contains the complete C1–C10 subset required for this study:
488 questions, 150 analytical chains, 2,242 positive criteria and 1,634 negative
criterion applications. The negative total includes 1,142 local checks and 492
inherited checks; 488 source-fidelity checks are included in the local total.
The chain records document provenance; MARTIAL executes E1 tasks independently.

The source packets and retained JSONL records are copied without rewriting from
the publication repository. The bundle also includes original MA-Bench documents,
rubrics, attribution and the HEERBench item ledger. Selecting C1–C10 is a
packaging operation, not new expert annotation or validation. C11 is excluded.

MA-derived HEERBench annotations are attributed derivative material under
**CC BY 4.0**. The original data notice is retained as
`data/heerbench/LICENSE_DATA.md`; the MA-Bench notice is in
`data/heerbench/provenance/MA_Bench_README.md`. Cite both HEERBench and MA-Bench.
Reuse does not imply endorsement by their authors.

```bibtex
@misc{manca2026heerbench,
  author = {Manca, Gianluca and Birckholtz, Marcus},
  title = {{HEERBench}: Harness for Evaluating Evidence-grounded Reasoning},
  year = {2026},
  version = {1.1.0},
  url = {https://github.com/GianMan89/HEERBench}
}
```

## Original MA-Bench source

Rodney Lafuente-Mercado, Robert Sincero, Phil Sage and Yuan Xue,
**MA-Bench: Measuring Operational Planning in Language Models**, 2026.

- Paper: https://arxiv.org/abs/2610.19138
- DOI: https://doi.org/10.48550/arXiv.2610.19138
- Source data release: v1.0.0, CC BY 4.0.
- Licence: https://creativecommons.org/licenses/by/4.0/legalcode

The ten scenarios comprise 112 source documents and 1,257 original rubric items.
HEERBench adapts them into bounded analytical questions; MARTIAL does not run
MA-Bench's original complete mission-analysis brief protocol.

## Doctrine

Joint Chiefs of Staff, **Joint Publication 5-0: Joint Planning**, 1 December 2020.

- Original publisher URL: https://www.jcs.mil/Portals/36/Documents/Doctrine/pubs/jp5_0.pdf
- Historical copy: https://web.archive.org/web/20220715183645id_/https://www.jcs.mil/Portals/36/Documents/Doctrine/pubs/jp5_0.pdf
- Retrieved: 3 December 2026.
- Original source: `data/doctrine/JP_5-0_2020.pdf`.
- Runtime excerpt: `data/doctrine/pages.json`, printed III-11–III-32 / PDF89–110.
- Extraction: pypdf 6.21.4, 22 pages and 8,414 words.

The edition is fixed rather than described as current doctrine. Text is extracted
without LLM rewriting; the original 358-page PDF preserves figures, layout and
notices. `scripts/prepare_doctrine.py` documents how to reproduce the excerpt.
Only this excerpt is used by S2, S4 and S5. The entire PDF is a reference asset,
not additional model context.

The source is a public US Government publication. Its official insignia and any
separately credited material retain their notices; the publication is not
relicensed under the software MIT or benchmark CC BY licence. No original UMT
or German C11 exercise source is distributed in MARTIAL.

## Accompanying HEERBench manuscript

`docs/references/HEERBench_paper.pdf` is the unchanged author-provided manuscript,
originally supplied as `ICMCIS2027_HEERBench-6.pdf`:

Gianluca Manca, Marcus Birckholtz, Marc-Andre Walther, Alexander Stühmer and
Oliver Rose, **HEERBench: Scenario-Based Benchmarking of Large Language Models
for Military Command and Staff Decision Support**.

It provides the benchmark's methodological terminology and prior judge-evaluation
evidence. It is bundled as a reference at the author's request, retains the
rights of its authors, and is not relicensed as MIT or CC BY. Its inclusion does
not assert acceptance or publication. Cite the public HEERBench software release
for the benchmark used here.

The prior expert comparison supports the choice of GPT-6 Luna. It is not a new
human assessment of MARTIAL responses or learned skills. The reference paper's
additional judges are not enabled in MARTIAL.

## API services and generated outputs

Model profiles and fixed serving routes are in `configs/models.yaml` and saved
study copies. Model weights and hosted services are not redistributed. Their
terms remain those of the respective providers. Dated fallback prices support
cost estimates; recorded provider usage is the evidence for actual expenditure.

Mock fixtures test software operation. They are explicitly labelled and should
not be cited as measured skill efficacy or model capability.
