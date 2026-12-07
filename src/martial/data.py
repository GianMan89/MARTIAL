"""The HEERBench C1–C10 corpus and E1 prompts used by MARTIAL.

The publication's dataset, source assembly and prompt builder are reused from
``martial._vendor.heerbench``. Only the experimental context (skill or doctrine)
is added here. See data/heerbench/ORIGIN.json and the vendored MIT notice.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

from ._vendor.heerbench.dataset import Dataset as HEERBenchDataset
from ._vendor.heerbench.prompts import build_generation_request
from ._vendor.heerbench.util import canonical, read_jsonl as _read_jsonl


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_ROOT = PROJECT_ROOT / "data" / "heerbench"
CASES = tuple(f"C{i}" for i in range(1, 11))
STAGES = ("A", "B", "F")


def read_jsonl(path: str | Path) -> list[dict]:
    """Read original JSONL records using HEERBench's reader."""
    return _read_jsonl(Path(path))


class Dataset(HEERBenchDataset):
    """Use HEERBench's loader and complete-scenario source assembly.

    Older MARTIAL/HEERSkills snapshots omitted chain and acceptance metadata.
    Those snapshots remain readable for E1 evaluation; no migration is written.
    """

    def __init__(self, root: str | Path | None = None):
        root = Path(root or DEFAULT_DATA_ROOT).resolve()
        if all((root / name).is_file() for name in
               ("reference/chains.jsonl", "reference/dependencies.jsonl", "acceptance.json")):
            super().__init__(root)
        else:
            self._load_legacy(root)
        if len(self.by_id) != len(self.questions):
            raise ValueError("Duplicate question identifiers")
        if not self.questions:
            raise ValueError("The dataset contains no questions")
        if any(q["case_id"] not in CASES or q["abf_stage"] not in STAGES
               for q in self.questions):
            raise ValueError("MARTIAL accepts only C1–C10 and A/B/F tasks")
        self.case_ids = tuple(c for c in CASES if c in self.packets)
        for records in (self.sources, self.errors, self.local_errors):
            if any(r["question_id"] not in self.by_id for r in records):
                raise ValueError("A reference record belongs to an unknown question")
        if any(d["case_id"] not in self.case_ids for d in self.documents):
            raise ValueError("A source document belongs to an unknown scenario")

    def _load_legacy(self, root: Path) -> None:
        self.root = root
        self.questions = read_jsonl(root / "reference/questions.jsonl")
        self.by_id = {q["question_id"]: q for q in self.questions}
        self.sources = read_jsonl(root / "reference/sources.jsonl")
        self.errors = read_jsonl(root / "reference/error_checks.jsonl")
        self.local_errors = read_jsonl(root / "reference/local_error_conditions.jsonl")
        self.documents = read_jsonl(root / "provenance/documents.jsonl")
        self.packet_paths = {c: root / "model_input/packets" / f"{c}.md"
                             for c in {q["case_id"] for q in self.questions}}
        self.packets = {c: p.read_text(encoding="utf-8") for c, p in self.packet_paths.items()}
        self.chains, self.dependencies = [], []
        self.by_chain, self.parents = {}, {}
        self.acceptance = {"scope": "Legacy E1 snapshot; chain metadata was not bundled."}

    def select(self, cases: Iterable[str] | None = None,
               stages: Iterable[str] | None = None) -> list[dict]:
        """Select whole scenarios and/or stages in their original record order."""
        selected_cases = set(self.case_ids if cases is None else cases)
        selected_stages = set(STAGES if stages is None else stages)
        if not selected_cases <= set(self.case_ids):
            raise ValueError(f"Unknown scenarios: {sorted(selected_cases - set(self.case_ids))}")
        if not selected_stages <= set(STAGES):
            raise ValueError(f"Unknown stages: {sorted(selected_stages - set(STAGES))}")
        return [q for q in self.questions
                if q["case_id"] in selected_cases and q["abf_stage"] in selected_stages]

    def summary(self) -> dict:
        """Return only corpus metadata, suitable for checking a scenario split."""
        return {
            "questions": len(self.questions),
            "stages": {s: sum(q["abf_stage"] == s for q in self.questions) for s in STAGES},
            "scenarios": [{
                "case_id": c,
                "questions": sum(q["case_id"] == c for q in self.questions),
                "stages": {s: sum(q["case_id"] == c and q["abf_stage"] == s
                                  for q in self.questions) for s in STAGES},
                "packet_characters": len(self.packets[c]),
                "packet_words": len(self.packets[c].split()),
            } for c in self.case_ids],
        }


def build_generation_prompt(dataset: Dataset, question_id: str,
                            system_prompt: str | None = None,
                            skill_text: str | None = None, *,
                            doctrine_text: str = "") -> dict[str, str]:
    """Build HEERBench's E1 request with optional procedural context.

    S1–S4 add the saved skill; S5 adds the fixed doctrine excerpt directly.
    These contexts are mutually exclusive. References, criteria and preceding
    answers remain excluded from the generating model's input.
    """
    if skill_text and doctrine_text:
        raise ValueError("Supply either a procedural skill or direct doctrine, not both")
    system = (PROJECT_ROOT / "prompts/generator_system.txt").read_text(encoding="utf-8") \
        if system_prompt is None else system_prompt
    # Model and request identifiers are transport fields, omitted from the
    # returned messages. HEERBench builds the E1 system/scenario/question content.
    request = build_generation_request(
        {"model_id": "target", "question_id": question_id, "condition": "E1",
         "parent_question_ids": [], "request_id": question_id},
        {"generator_system": system,
         "models": [{"id": "target", "model": "target", "max_output_tokens": 4096}]},
        dataset, {},
    )
    task = request.task
    if skill_text:
        task = ("Use the following reusable procedural guidance where relevant. "
                "Preserve the task's scope and supplied scenario facts.\n"
                "<procedural_skill>\n" + skill_text + "\n</procedural_skill>\n\n" + task)
    result = {"system": request.system, "prefix": request.prefix, "task": task}
    if doctrine_text:
        result["doctrine"] = (
            "Use the following doctrine as general procedural guidance where relevant. "
            "Preserve the task's scope and supplied scenario facts.\n"
            "<doctrine>\n" + doctrine_text + "\n</doctrine>"
        )
    return result


def build_generation_messages(dataset: Dataset, question_id: str,
                              skill_text: str = "",
                              system_prompt: str | None = None, *,
                              doctrine_text: str = "") -> list[dict[str, str]]:
    """Keep the original system, scenario and E1 task intact across conditions."""
    prompt = build_generation_prompt(dataset, question_id, system_prompt=system_prompt,
                                     skill_text=skill_text, doctrine_text=doctrine_text)
    messages = [{"role": "system", "content": prompt["system"]},
                {"role": "user", "content": prompt["prefix"]}]
    if prompt.get("doctrine"):
        messages.append({"role": "user", "content": prompt["doctrine"]})
    messages.append({"role": "user", "content": prompt["task"]})
    return messages
