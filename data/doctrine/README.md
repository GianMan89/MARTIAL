# Fixed public doctrine excerpt

Source: **Joint Chiefs of Staff, Joint Publication 5-0: Joint Planning,
01 December 2020**. The bundled original PDF has 358 pages. The cover and printed
page III-11 were rendered and visually inspected when the excerpt was prepared.

- Original publisher URL: https://www.jcs.mil/Portals/36/Documents/Doctrine/pubs/jp5_0.pdf
- Downloaded historical copy: https://web.archive.org/web/20220715183645id_/https://www.jcs.mil/Portals/36/Documents/Doctrine/pubs/jp5_0.pdf
- Retrieved: 2026-12-03.
- Extraction: pypdf 6.21.4, `PageObject.extract_text()`.

`pages.json` contains **only printed pages III-11 through III-32**, corresponding
to **one-based PDF pages 89 through 110**: 22 pages and 8,414 extracted words.
This fixed excerpt includes the planning-process overview, planning initiation,
mission analysis, and the transition into course-of-action development. It is
not described as the isolated mission-analysis subsection.

All three doctrine conditions use exactly this source scope. S2 receives the
entire excerpt for initial skill generation; S4 starts from that S2 skill and
can consult only these same pages during optimization. S5 receives the entire
excerpt directly in the target context, without a generated skill. The complete
PDF is preserved for source audit and must not be mounted as additional
agent-accessible material. The doctrine tools should read `pages.json` only.

The 2020 edition is deliberately fixed for reproducibility. It is not represented
as the latest edition. Text is extracted without LLM rewriting; some figure text
may have imperfect reading order. The unchanged PDF remains the visual reference.

To recreate the excerpt from the bundled PDF:

```bash
python scripts/prepare_doctrine.py
```

The script checks the cover title/date, total page count, and all 22 printed page
labels. It preserves each page's extracted text and records the extraction
library version. No API call, download, benchmark result, or hash validation is
needed.
