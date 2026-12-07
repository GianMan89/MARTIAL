"""Scientific reporting regressions: denominators, pairing, and case weighting."""
import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from martial.reporting import report


class ReportingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def cell(self, condition, optimizer, repetition, questions, scores, *, mock=False, fidelity_errors=None):
        artifact = f"{condition}_{optimizer}_{repetition}"
        directory = self.root / "evaluations/test" / artifact / "target"
        (directory / "answers").mkdir(parents=True)
        metadata = {"phase": "test", "artifact_id": artifact, "condition": condition,
                    "optimizer": optimizer, "target": "target", "repetition": repetition,
                    "candidate_id": None, "mock": mock}
        (directory / "cell.json").write_text(json.dumps({**metadata, "questions": questions}))
        for index, (question, score) in enumerate(zip(questions, scores)):
            if score is None:
                continue
            record = {**metadata, **question, "generation_status": "succeeded",
                      "judge_status": "succeeded", "answer": "An answer.",
                      "score": {"criterion_score": score, "fully_correct": score == 1,
                                "has_error": score < .5, "scoreable": True}}
            if fidelity_errors is not None:
                record["score"]["source_fidelity_error"] = fidelity_errors[index]
            (directory / "answers" / f"{question['question_id']}.json").write_text(json.dumps(record))

    def run_report(self):
        with patch("martial.reporting._plots", return_value=[]):
            return report(self.root, bootstrap=100)

    def rows(self, result, name):
        with open(result["paths"][name], encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    def test_missing_answers_preserve_denominator_and_stage(self):
        questions = [{"question_id": "Q1", "case_id": "C1", "stage": "F"},
                     {"question_id": "Q2", "case_id": "C2", "stage": "F"}]
        self.cell("S1", "optimizer", 0, questions, [1, None])
        result = self.run_report()
        stage = self.rows(result, "stage_scores")[0]
        self.assertEqual(stage["n_planned"], "2")
        self.assertEqual(stage["n_scored"], "1")
        self.assertEqual(stage["n_planned_cases"], "2")
        self.assertEqual(stage["n_scored_cases"], "1")
        self.assertEqual(float(stage["criterion_score"]), 1)
        self.assertEqual(float(stage["score_coverage"]), .5)
        missing = next(r for r in self.rows(result, "question_scores") if r["question_id"] == "Q2")
        self.assertEqual(missing["generation_status"], "missing")
        self.assertEqual(missing["has_error"], "")

    def test_pairing_is_scenario_balanced_and_baseline_shared(self):
        questions = [{"question_id": f"Q{i}", "case_id": "C1" if i < 3 else "C2", "stage": "B"}
                     for i in range(4)]
        self.cell("S0", None, 0, questions, [0, 0, 0, 0])
        self.cell("S4", "optimizer", 0, questions, [1, 1, 1, 0])
        result = self.run_report()
        effect = next(r for r in self.rows(result, "paired_effects") if
                      r["contrast"] == "S4-S0" and r["metric"] == "criterion_score" and r["repetition"] == "all")
        self.assertEqual(float(effect["mean_difference"]), .5)
        self.assertEqual(effect["n_pairs"], "4")
        self.assertEqual(effect["n_paired_cases"], "2")
        self.assertEqual(result["counts"]["test_cells"], 2)
        self.assertTrue(all(r["stage"] == "B" for r in self.rows(result, "stage_scores")))

    def test_repetitions_remain_within_scenarios_and_missing_pairs_are_visible(self):
        questions = [{"question_id": "Q1", "case_id": "C1", "stage": "A"},
                     {"question_id": "Q2", "case_id": "C2", "stage": "A"}]
        for repetition in range(3):
            self.cell("S1", "optimizer", repetition, questions, [0, 0])
            self.cell("S3", "optimizer", repetition, questions, [1, None])
        result = self.run_report()
        effect = next(r for r in self.rows(result, "paired_effects") if
                      r["contrast"] == "S3-S1" and r["metric"] == "criterion_score" and r["repetition"] == "all")
        self.assertEqual(effect["n_repetitions"], "3")
        self.assertEqual(effect["n_planned_cases"], "2")
        self.assertEqual(effect["n_paired_cases"], "1")
        self.assertEqual(float(effect["pair_coverage"]), .5)
        self.assertEqual(effect["ci_low"], "")

    def test_mock_status_is_prominent(self):
        question = {"question_id": "Q1", "case_id": "C1", "stage": "F"}
        self.cell("S0", None, 0, [question], [1], mock=True)
        result = self.run_report()
        self.assertTrue(result["mock"])
        self.assertIn("MOCK / NOT EMPIRICAL RESULTS", Path(result["paths"]["report"]).read_text())

    def test_wholly_unstarted_cells_remain_in_planned_denominators(self):
        question = {"question_id": "Q1", "case_id": "C1", "stage": "F"}
        self.cell("S0", None, 0, [question], [1])
        plan = {"questions": [question], "cells": [
            {"artifact_id": "S0_None_0", "target": "target", "condition": "S0", "optimizer": None, "repetition": 0},
            {"artifact_id": "S1_optimizer_0", "target": "target", "condition": "S1", "optimizer": "optimizer", "repetition": 0}]}
        (self.root / "test_plan.json").write_text(json.dumps(plan))
        result = self.run_report()
        self.assertEqual(result["counts"]["test_cells"], 2)
        self.assertEqual(result["counts"]["test_unstarted_cells"], 1)
        self.assertEqual(result["counts"]["test_planned_answers"], 2)
        effect = next(r for r in self.rows(result, "paired_effects") if
                      r["contrast"] == "S1-S0" and r["metric"] == "criterion_score" and r["repetition"] == "all")
        self.assertEqual(effect["n_planned_pairs"], "1")
        self.assertEqual(effect["n_pairs"], "0")
        self.assertEqual(effect["mean_difference"], "")

    def test_nonfinite_scores_cannot_enter_estimates(self):
        question = {"question_id": "Q1", "case_id": "C1", "stage": "F"}
        self.cell("S1", "optimizer", 0, [question], [float("nan")])
        result = self.run_report()
        self.assertEqual(result["counts"]["test_scored_answers"], 0)
        stage = self.rows(result, "stage_scores")[0]
        self.assertEqual(stage["criterion_score"], "")
        self.assertEqual(float(stage["score_coverage"]), 0)

    def test_source_fidelity_has_its_own_denominator_and_is_not_any_error_free_rate(self):
        questions = [{"question_id": f"Q{i}", "case_id": "C1" if i < 2 else "C2", "stage": "F"}
                     for i in range(3)]
        self.cell("S4", "optimizer", 1, questions, [.2, .2, .2], fidelity_errors=[False, True, None])
        result = self.run_report()
        stage = self.rows(result, "stage_scores")[0]
        self.assertEqual(float(stage["error_rate"]), 1)
        self.assertEqual(float(stage["source_fidelity_rate"]), .5)
        self.assertEqual(stage["source_fidelity_rate_n"], "2")
        self.assertEqual(stage["source_fidelity_rate_cases"], "1")
        self.assertEqual(stage["n_scored"], "3")

    def test_direct_doctrine_comparison_is_shared_not_replicated_per_optimizer(self):
        questions = [{"question_id": f"Q{i}", "case_id": f"C{i+1}", "stage": "B"} for i in range(2)]
        self.cell("S0", None, 1, questions, [0, 0])
        self.cell("S5", None, 1, questions, [.5, .5])
        self.cell("S4", "first", 1, questions, [.7, .7])
        self.cell("S4", "second", 1, questions, [.2, .2])
        result = self.run_report()
        effects = [r for r in self.rows(result, "paired_effects") if r["metric"] == "criterion_score"]
        shared = [r for r in effects if r["contrast"] == "S5-S0"]
        self.assertEqual(len(shared), 2)  # One repetition row and one aggregate row.
        self.assertTrue(all(r["optimizer"] == "" and r["n_pairs"] == "2" for r in shared))
        comparisons = {r["optimizer"]: float(r["mean_difference"]) for r in effects
                       if r["contrast"] == "S4-S5" and r["repetition"] == "all"}
        self.assertAlmostEqual(comparisons["first"], .2)
        self.assertAlmostEqual(comparisons["second"], -.3)
        with open(result["analysis"]["paths"]["repair_regression_questions"], encoding="utf-8-sig") as stream:
            repairs = [r for r in csv.DictReader(stream) if r["contrast"] == "S5-S0"]
        self.assertEqual(len(repairs), 2)
        with open(result["analysis"]["paths"]["doctrine_optimization_interaction"], encoding="utf-8-sig") as stream:
            self.assertTrue(all(r["optimizer"] in {"first", "second"} for r in csv.DictReader(stream)))


if __name__ == "__main__":
    unittest.main()
