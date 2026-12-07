"""Protocol checks for leakage, scoring semantics and malformed judge output."""
from copy import deepcopy
import json
import unittest
import yaml

from martial.data import Dataset, PROJECT_ROOT, build_generation_messages
from martial.scoring import (
    JudgeValidationError, build_judge_messages, judge_output_cap, mock_judgement, score,
    validate_judgement,
)


class DataProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = Dataset()

    def test_complete_ma_subset_and_scenario_split(self):
        ds = self.dataset
        self.assertEqual(len(ds.questions), 488)
        self.assertEqual(len(ds.documents), 112)
        self.assertEqual(ds.summary()["stages"], {"A": 175, "B": 147, "F": 166})
        self.assertEqual(set(ds.packets), {f"C{i}" for i in range(1, 11)})
        split = json.loads((PROJECT_ROOT / "data/split.json").read_text(encoding="utf-8"))
        groups = [split[k] for k in ("train", "validation", "test")]
        self.assertEqual([len(g) for g in groups], [4, 2, 4])
        self.assertEqual(len(set(sum(groups, []))), 10)
        self.assertEqual([len(ds.select(g)) for g in groups], [199, 99, 190])

    def test_e1_solver_never_receives_reference_or_parent_answers(self):
        ds = self.dataset
        q = ds.questions[0]
        original = q["expected_answer"]
        q["expected_answer"] = "PRIVATE_REFERENCE_MUST_NOT_REACH_SOLVER"
        try:
            messages = build_generation_messages(ds, q["question_id"])
        finally:
            q["expected_answer"] = original
        self.assertNotIn("PRIVATE_REFERENCE_MUST_NOT_REACH_SOLVER", json.dumps(messages))
        task = json.loads(messages[-1]["content"])
        self.assertEqual(set(task), {"current_question", "question_id", "preceding_analytical_outputs"})
        self.assertEqual(task["preceding_analytical_outputs"], [])
        self.assertEqual(task["current_question"], q["question"])
        self.assertIn(ds.packets[q["case_id"]], messages[1]["content"])
        skilled = build_generation_messages(ds, q["question_id"], "Verify factual qualifications.")
        self.assertEqual(messages[:2], skilled[:2])
        self.assertTrue(skilled[-1]["content"].endswith(messages[-1]["content"]))

    def test_judge_gets_every_check_and_source_but_no_condition_metadata(self):
        ds = self.dataset
        q = next(q for q in ds.questions if ds.for_question(ds.errors, q["question_id"]))
        messages, request = build_judge_messages(ds, q["question_id"], "Candidate answer.\n")
        self.assertEqual(request.criterion_ids, tuple(c["criterion_id"] for c in q["criteria"]))
        expected_errors = {e["error_link_id"] for e in ds.for_question(ds.errors, q["question_id"])}
        expected_errors |= {e["local_error_id"] for e in ds.for_question(ds.local_errors, q["question_id"])}
        self.assertEqual(set(request.error_ids), expected_errors)
        self.assertNotIn("condition", request.payload)
        self.assertNotIn("model_id", request.payload)
        self.assertNotIn("split", request.payload)
        documents = json.loads(messages[1]["content"])["complete_scenario_documents"]
        originals = [d for d in ds.documents if d["case_id"] == q["case_id"]]
        self.assertEqual(len(documents), len(originals))
        self.assertEqual(set(documents.values()), {d["text"] for d in originals})
        final = json.loads(messages[-1]["content"])
        self.assertEqual(final["required_response_schema"], request.response_schema)

    def test_message_helpers_use_explicit_run_snapshot_prompts(self):
        qid = self.dataset.questions[0]["question_id"]
        generator = build_generation_messages(self.dataset, qid, system_prompt="Frozen generator prompt.")
        judge, request = build_judge_messages(self.dataset, qid, "Answer.",
                                               system_prompt="Frozen judge prompt.")
        self.assertEqual(generator[0]["content"], "Frozen generator prompt.")
        self.assertEqual(judge[0]["content"], "Frozen judge prompt.")
        self.assertEqual(request.system, "Frozen judge prompt.")


class ScoringSemanticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = Dataset()
        q = next(q for q in cls.dataset.questions
                 if cls.dataset.for_question(cls.dataset.errors, q["question_id"]))
        _, cls.request = build_judge_messages(cls.dataset, q["question_id"],
                                              "First assertion.\n\nFinal assertion.")

    def good_response(self):
        def positive(cid):
            return {"criterion_id": cid, "verdict": "satisfied", "basis": "answer_text",
                    "answer_evidence_ids": ["L1"], "source_link_ids": [],
                    "rationale": "Fixture: expressed requirement."}

        def negative(eid):
            return {"error_id": eid, "verdict": "error_absent", "basis": "omission",
                    "answer_evidence_ids": [], "source_link_ids": [],
                    "rationale": "Fixture: no relevant error assertion."}

        return {"criterion_results": [positive(i) for i in self.request.criterion_ids],
                "error_results": [negative(i) for i in self.request.error_ids],
                "review_notes": "Synthetic test verdicts, not a model evaluation."}

    def test_fixed_judge_budget_does_not_fall_back_to_adaptive_small_rubric_cap(self):
        profiles = yaml.safe_load((PROJECT_ROOT / "configs/models.yaml").read_text(encoding="utf-8"))
        judge = profiles["models"]["gpt6_luna_judge"]
        self.assertEqual(judge.get("judge_output_tokens"), 16384)
        self.assertEqual(judge_output_cap(self.request, judge), 16384)

    def test_positive_coverage_and_negative_errors_are_distinct(self):
        raw = self.good_response()
        self.assertTrue(score(raw, self.request)["fully_correct"])
        inherited = next(e["error_id"] for e in self.request.payload["error_checks"]
                         if e["origin"] == "inherited")
        error = next(e for e in raw["error_results"] if e["error_id"] == inherited)
        error.update(verdict="error_present", basis="answer_text", answer_evidence_ids=["L3"])
        result = score(raw, self.request)
        self.assertEqual(result["criterion_score"], 1.0)
        self.assertTrue(result["has_error"])
        self.assertFalse(result["fully_correct"])
        self.assertAlmostEqual(result["negative_error_rate"], 1 / result["n_inherited_error_checks"])

    def test_omitted_requirement_fails_without_inventing_an_error(self):
        raw = self.good_response()
        raw["criterion_results"][0].update(verdict="not_satisfied", basis="omission",
                                            answer_evidence_ids=[])
        result = score(raw, self.request)
        self.assertFalse(result["fully_correct"])
        self.assertFalse(result["has_error"])
        self.assertAlmostEqual(result["criterion_score"],
                               (result["n_required"] - 1) / result["n_required"])

    def test_unscorable_remains_missing_and_mock_is_not_measured_performance(self):
        raw = self.good_response()
        raw["criterion_results"][0].update(verdict="unscorable", basis="ambiguity",
                                            answer_evidence_ids=[])
        result = score(raw, self.request)
        self.assertIsNone(result["criterion_score"])
        self.assertIsNone(result["fully_correct"])
        self.assertFalse(result["scoreable"])
        self.assertLess(result["criterion_score_lower_bound"], result["criterion_score_upper_bound"])
        mock = score(mock_judgement(self.request), self.request)
        self.assertFalse(mock["scoreable"])
        self.assertIsNone(mock["criterion_score"])
        self.assertIsNone(mock["has_error"])

    def test_missing_verdict_is_invalid_instead_of_implicitly_passing(self):
        raw = self.good_response()
        raw["error_results"].pop()
        with self.assertRaises(JudgeValidationError):
            score(raw, self.request)

    def test_evidence_is_reconstructed_and_blank_lines_cannot_be_cited(self):
        raw = self.good_response()
        normalized = validate_judgement(json.dumps(raw), self.request)
        self.assertEqual(normalized["criterion_results"][0]["answer_quotes"], ["First assertion.\n"])
        altered = deepcopy(normalized)
        altered["criterion_results"][0]["answer_quotes"] = ["A fabricated quotation."]
        with self.assertRaises(JudgeValidationError):
            validate_judgement(altered, self.request)
        raw["criterion_results"][0]["answer_evidence_ids"] = ["L2"]
        with self.assertRaises(JudgeValidationError):
            validate_judgement(raw, self.request)

    def test_source_fidelity_error_requires_model_visible_evidence(self):
        raw = self.good_response()
        fid = next(e["error_id"] for e in self.request.payload["error_checks"]
                   if e.get("category") == "source_fidelity")
        error = next(e for e in raw["error_results"] if e["error_id"] == fid)
        error.update(verdict="error_present", basis="answer_text", answer_evidence_ids=["L3"])
        with self.assertRaises(JudgeValidationError):
            validate_judgement(raw, self.request)
        visible = next(s["source_link_id"] for s in self.request.payload["sources"]
                       if s["scope"] == "complete_scenario_document")
        error["source_link_ids"] = [visible]
        self.assertTrue(score(raw, self.request)["source_fidelity_error"])


if __name__ == "__main__":
    unittest.main()
