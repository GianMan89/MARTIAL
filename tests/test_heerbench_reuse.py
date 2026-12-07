"""Publication-core integration and compatibility checks; no model calls."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from martial.data import Dataset, PROJECT_ROOT, build_generation_messages
from martial.scoring import build_judge_messages, score
from martial._vendor.heerbench.dataset import Dataset as HEERBenchDataset
from martial._vendor.heerbench.judge import (
    SYSTEM_PROMPT, build_judge_api_request, build_judge_request, score_judgement,
)
from martial._vendor.heerbench.prompts import build_generation_request


class PublicationCoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = Dataset()
        cls.original = HEERBenchDataset(PROJECT_ROOT / "data/heerbench")
        cls.generator_system = (PROJECT_ROOT / "prompts/generator_system.txt").read_text(encoding="utf-8")

    def test_e1_and_judge_messages_match_the_publication_core(self):
        for stage in ("A", "B", "F"):
            question = next(q for q in self.dataset.questions if q["abf_stage"] == stage)
            qid = question["question_id"]
            with self.subTest(stage=stage):
                upstream = build_generation_request(
                    {"model_id": "example", "question_id": qid, "condition": "E1",
                     "parent_question_ids": [], "request_id": qid},
                    {"generator_system": self.generator_system,
                     "models": [{"id": "example", "model": "example", "max_output_tokens": 4096}]},
                    self.original, {},
                )
                self.assertEqual(build_generation_messages(self.dataset, qid), [
                    {"role": "system", "content": upstream.system},
                    {"role": "user", "content": upstream.prefix},
                    {"role": "user", "content": upstream.task},
                ])
                self.assertEqual(self.dataset.judge_sources(qid), self.original.judge_sources(qid))
                # The actual source reference is used as candidate text only to
                # compare request construction, not to claim a judged outcome.
                candidate = question["expected_answer"]
                original_contract = build_judge_request(
                    question, candidate, self.original.judge_sources(qid),
                    self.original.for_question(self.original.errors, qid),
                    self.original.for_question(self.original.local_errors, qid),
                )
                original_wire = build_judge_api_request(original_contract, qid, "judge", 16384)
                messages, contract = build_judge_messages(self.dataset, qid, candidate)
                self.assertEqual(contract.payload, original_contract.payload)
                self.assertEqual(contract.response_schema, original_contract.response_schema)
                self.assertEqual(messages, [
                    {"role": "system", "content": original_wire.system},
                    {"role": "user", "content": original_wire.prefix},
                    {"role": "user", "content": original_wire.task},
                ])
        self.assertEqual((PROJECT_ROOT / "prompts/judge_system.txt").read_text(encoding="utf-8"),
                         SYSTEM_PROMPT)

    def test_direct_doctrine_is_complete_and_keeps_the_e1_question_unchanged(self):
        qid = self.dataset.questions[0]["question_id"]
        pages = json.loads((PROJECT_ROOT / "data/doctrine/pages.json").read_text(encoding="utf-8"))
        doctrine = "\n\n".join(p["text"] for p in pages["pages"])
        baseline = build_generation_messages(self.dataset, qid)
        direct = build_generation_messages(self.dataset, qid, doctrine_text=doctrine)
        self.assertEqual(direct[:2], baseline[:2])
        self.assertEqual(direct[-1], baseline[-1])
        self.assertEqual(len(direct), 4)
        self.assertIn("<doctrine>\n" + doctrine + "\n</doctrine>", direct[2]["content"])
        self.assertNotIn("procedural_skill", direct[2]["content"])
        self.assertEqual(sum(message["content"].count(doctrine) for message in direct), 1)
        with self.assertRaisesRegex(ValueError, "either"):
            build_generation_messages(self.dataset, qid, "A reusable skill.", doctrine_text=doctrine)

    def test_legacy_e1_snapshots_are_read_without_migration(self):
        with tempfile.TemporaryDirectory() as temp:
            legacy = Path(temp) / "legacy_data"
            shutil.copytree(PROJECT_ROOT / "data/heerbench", legacy)
            for name in ("reference/chains.jsonl", "reference/dependencies.jsonl", "acceptance.json"):
                (legacy / name).unlink()
            before = {str(p.relative_to(legacy)): p.read_bytes()
                      for p in legacy.rglob("*") if p.is_file()}
            restored = Dataset(legacy)
            self.assertEqual(restored.questions, self.dataset.questions)
            self.assertEqual(restored.packets, self.dataset.packets)
            for qid in (self.dataset.questions[0]["question_id"], self.dataset.questions[-1]["question_id"]):
                self.assertEqual(build_generation_messages(restored, qid),
                                 build_generation_messages(self.dataset, qid))
                self.assertEqual(build_judge_messages(restored, qid, "Answer.")[0],
                                 build_judge_messages(self.dataset, qid, "Answer.")[0])
            self.assertEqual(before, {str(p.relative_to(legacy)): p.read_bytes()
                                      for p in legacy.rglob("*") if p.is_file()})

    def test_empty_returned_answer_remains_a_scorable_omission(self):
        question = self.dataset.questions[0]
        _, request = build_judge_messages(self.dataset, question["question_id"], "")
        # Explicit protocol fixture: it tests handling, not military correctness.
        def verdict(field, identifier, label):
            return {field: identifier, "verdict": label, "basis": "omission",
                    "answer_evidence_ids": [], "source_link_ids": [],
                    "rationale": "Synthetic fixture for the returned empty-answer case."}
        raw = {"criterion_results": [verdict("criterion_id", i, "not_satisfied")
                                     for i in request.criterion_ids],
               "error_results": [verdict("error_id", i, "error_absent") for i in request.error_ids],
               "review_notes": "No model judgement was performed."}
        result = score(raw, request)
        self.assertEqual(result, score_judgement(raw, request))
        self.assertTrue(result["scoreable"])
        self.assertEqual(result["criterion_score"], 0.0)
        self.assertFalse(result["fully_correct"])
        self.assertFalse(result["source_fidelity_error"])


if __name__ == "__main__":
    unittest.main()
