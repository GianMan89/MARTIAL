"""Recreate the fixed JP 5-0 (2020) excerpt used in S2, S4 and S5.

Run from any directory after installing pypdf. The default source PDF is bundled
for provenance; only printed pages III-11 through III-32 are exported to the
agent-facing pages.json. No model or network call is made.
"""
from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import re

import pypdf
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PDF = ROOT / "data/doctrine/JP_5-0_2020.pdf"
DEFAULT_OUTPUT = ROOT / "data/doctrine/pages.json"
ORIGINAL_URL = "https://www.jcs.mil/Portals/36/Documents/Doctrine/pubs/jp5_0.pdf"
DOWNLOAD_URL = ("https://web.archive.org/web/20220715183645id_/"
                "https://www.jcs.mil/Portals/36/Documents/Doctrine/pubs/jp5_0.pdf")
FIRST_PRINTED_PAGE = 11
LAST_PRINTED_PAGE = 32
FIRST_PDF_PAGE = 89
LAST_PDF_PAGE = 110


def printed_label(text: str) -> str | None:
    """Recognize the standalone Chapter III page label, not figure references."""
    for line in text.splitlines():
        match = re.fullmatch(r"III\s*[-–]\s*(\d+)(?:\s+JP\s+5\s*[-–]\s*0)?", line.strip())
        if match:
            return f"III-{int(match.group(1))}"
    return None


def prepare(pdf_path: Path, output_path: Path, retrieved_date: str = "2026-12-03") -> dict:
    """Validate the specified edition and extract the same 22 pages each time."""
    date.fromisoformat(retrieved_date)
    reader = PdfReader(pdf_path)
    cover = " ".join((reader.pages[0].extract_text() or "").split())
    if (len(reader.pages) != 358 or "Joint Publication 5-0" not in cover
            or "Joint Planning" not in cover or "01 December 2020" not in cover):
        raise ValueError("Expected the 358-page JP 5-0 Joint Planning edition of 01 December 2020")
    pages = []
    for pdf_page in range(FIRST_PDF_PAGE, LAST_PDF_PAGE + 1):
        text = reader.pages[pdf_page - 1].extract_text() or ""
        label = printed_label(text)
        expected = f"III-{FIRST_PRINTED_PAGE + pdf_page - FIRST_PDF_PAGE}"
        if label != expected or not text.strip():
            raise ValueError(f"PDF page {pdf_page}: expected printed page {expected}, found {label!r}")
        pages.append({"pdf_page": pdf_page, "printed_page": label,
                      "text": text, "word_count": len(text.split())})
    result = {
        "source": {
            "title": "Joint Publication 5-0: Joint Planning",
            "publisher": "Joint Chiefs of Staff",
            "date": "2020-12-01",
            "original_url": ORIGINAL_URL,
            "download_url": DOWNLOAD_URL,
            "retrieved_date": retrieved_date,
            "extraction": f"pypdf {pypdf.__version__}; PageObject.extract_text()",
            "original_pdf": "JP_5-0_2020.pdf",
            "original_pdf_pages": len(reader.pages),
            "pdf_page_range": [FIRST_PDF_PAGE, LAST_PDF_PAGE],
            "printed_page_range": [f"III-{FIRST_PRINTED_PAGE}", f"III-{LAST_PRINTED_PAGE}"],
            "seed_pdf_pages": list(range(FIRST_PDF_PAGE, LAST_PDF_PAGE + 1)),
            "available_pdf_pages": list(range(FIRST_PDF_PAGE, LAST_PDF_PAGE + 1)),
            "page_count": len(pages),
            "word_count": sum(p["word_count"] for p in pages),
            "notes": [
                "Fixed source excerpt: printed pages III-11 through III-32 inclusive, corresponding to one-based PDF pages 89 through 110.",
                "The excerpt covers the joint planning process overview, planning initiation and mission analysis, and the transition into course-of-action development. It is not solely the mission-analysis subsection.",
                "S2 receives this entire excerpt initially; S4 starts from that skill and may browse only these same 22 pages. S5 receives the entire excerpt directly in the target context. No additional doctrine pages are available to these conditions.",
                "The complete original PDF is included for source audit, not as additional agent-accessible context. Agent tools must read pages.json rather than the full PDF.",
                "The historical 2020 edition is intentionally fixed; no claim is made that it is the latest doctrine edition.",
                "Extracted text is preserved without LLM rewriting. Multi-column figures may have imperfect reading order; consult the original PDF for visual source audit.",
            ],
        },
        "pages": pages,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, default=DEFAULT_PDF)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--retrieved-date", default="2026-12-03",
                        help="ISO date when the source PDF was obtained, not the extraction date")
    args = parser.parse_args()
    result = prepare(args.pdf, args.output, args.retrieved_date)
    source = result["source"]
    print(f"Wrote {source['page_count']} pages ({source['word_count']:,} extracted words) to {args.output}")
    print("Printed III-11–III-32; PDF pages 89–110. Identical source scope for S2, S4 and S5.")


if __name__ == "__main__":
    main()
