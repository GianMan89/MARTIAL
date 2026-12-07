"""Offline scientific analysis tests: pairing, denominators and resource use."""
from contextlib import ExitStack
import csv
import gzip
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from martial.analysis import analyze


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch("martial.providers.LLMClient.complete", side_effect=AssertionError("Offline analysis must never request inference")))
        stack.enter_context(patch("httpx.Client.post", side_effect=AssertionError("Offline analysis must never submit HTTP")))
        stack.enter_context(patch("martial.analysis._trajectory_plots", return_value=[]))

    def write(self, path, value):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def cell(self, condition, scores, *, optimizer="opt", repetition=1,
             questions=None, phase="test", candidate=None, reused_from=None):
        if questions is None:
            questions = [{"question_id": f"Q{i}", "case_id": "C1", "stage": "F"}
                         for i in range(len(scores))]
        sid = f"{condition}_{optimizer + '_' if optimizer else ''}r{repetition:02d}"
        aid = f"{sid}_{candidate}" if candidate else sid
        directory = Path("evaluations") / phase / aid / "target"
        metadata = {"phase": phase, "artifact_id": aid, "condition": condition,
                    "optimizer": optimizer, "target": "target", "repetition": repetition,
                    "candidate_id": candidate, "mock": True}
        self.write(directory / "cell.json", {**metadata, "questions": questions})
        for question, value in zip(questions, scores):
            if value is None:
                continue
            score = value if isinstance(value, dict) else {
                "criterion_score": value, "fully_correct": value == 1,
                "has_error": value < .5, "scoreable": True}
            record = {**metadata, **question, "generation_status": "succeeded",
                      "judge_status": "succeeded", "score": score,
                      "answer": "MOCK fixture, not a model result."}
            if reused_from:
                record["reused_from"] = f"evaluations/test/{reused_from}/target/answers/{question['question_id']}.json"
            self.write(directory / "answers" / f"{question['question_id']}.json", record)
        return aid

    def result(self):
        return analyze(self.root, bootstrap=100)

    def table(self, result, name):
        with Path(result["paths"][name]).open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    @staticmethod
    def find(rows, **fields):
        return next(row for row in rows if all(row.get(k) == str(v) for k, v in fields.items()))

    def test_repair_and_new_error_denominators_keep_missing_pairs_and_scenario_weighting(self):
        questions = [{"question_id": f"Q{i}", "case_id": "C1" if i < 3 else "C2", "stage": "F"}
                     for i in range(5)]
        self.cell("S1", [1, 0, .7, 1, 1], questions=questions)
        self.cell("S3", [0, 1, .7, 1, None], questions=questions)
        result = self.result()
        row = self.find(self.table(result, "repair_regression_rates"), contrast="S3-S1", repetition="all")
        self.assertEqual(row["n_planned_pairs"], "5")
        self.assertEqual(row["n_pairs"], "4")
        self.assertEqual(row["n_repairs"], "1")
        self.assertEqual(row["n_regressions"], "1")
        self.assertAlmostEqual(float(row["pair_coverage"]), .8)
        self.assertEqual(float(row["conditional_repair_rate_pooled"]), .5)
        self.assertEqual(float(row["conditional_regression_rate_pooled"]), .5)
        self.assertAlmostEqual(float(row["repair_fraction_scenario_balanced"]), 1 / 6)
        self.assertEqual(float(row["repair_fraction_pooled"]), .25)
        self.assertEqual(row["n_new_errors"], "1")
        self.assertEqual(row["n_removed_errors"], "1")
        self.assertAlmostEqual(float(row["conditional_new_error_rate_pooled"]), 1 / 3)
        self.assertEqual(float(row["conditional_new_error_rate_scenario_balanced"]), .25)
        self.assertEqual(row["conditional_error_removal_rate_eligible_cases"], "1")
        missing = self.find(self.table(result, "repair_regression_questions"), contrast="S3-S1", question_id="Q4")
        self.assertEqual(missing["correctness_pair"], "False")
        self.assertEqual(missing["correctness_transition"], "")

    def test_empty_conditional_denominator_is_unavailable_not_zero(self):
        self.cell("S1", [1, 1])
        self.cell("S3", [1, 1])
        row = self.find(self.table(self.result(), "repair_regression_rates"), contrast="S3-S1", repetition="all")
        self.assertEqual(row["n_baseline_incorrect"], "0")
        self.assertEqual(row["conditional_repair_rate_pooled"], "")
        self.assertEqual(row["conditional_repair_rate_scenario_balanced"], "")
        self.assertEqual(row["conditional_repair_rate_eligible_cases"], "0")
        self.assertEqual(float(row["regression_fraction_pooled"]), 0)

    def interaction_cells(self, repetition=1, only_first=False):
        questions = [{"question_id": f"Q{i}", "case_id": "C1" if i < 2 else "C2", "stage": "B"}
                     for i in range(4)]
        values = {"S1": [.2, .2, .5, 0], "S2": [.3, .3, .6, None],
                  "S3": [.4, .4, .8, 1], "S4": [.8, .8, .7, 0]}
        if only_first:
            values = {"S1": [.2, None, None, None], "S2": [.3, None, None, None],
                      "S3": [.4, None, None, None], "S4": [.6, None, None, None]}
        for condition, scores in values.items():
            self.cell(condition, scores, questions=questions, repetition=repetition)

    def test_interaction_uses_complete_quadruplets_before_scenario_aggregation(self):
        self.interaction_cells()
        result = self.result()
        row = self.find(self.table(result, "doctrine_optimization_interaction"), metric="criterion_score", repetition="all")
        self.assertAlmostEqual(float(row["mean_interaction"]), .05)
        self.assertEqual(row["n_planned_quadruplets"], "4")
        self.assertEqual(row["n_quadruplets"], "3")
        self.assertEqual(row["n_paired_cases"], "2")
        self.assertEqual(float(row["quadruplet_coverage"]), .75)
        missing = self.find(self.table(result, "interaction_questions"), question_id="Q3", metric="criterion_score")
        self.assertEqual(missing["complete_quadruplet"], "False")
        self.assertEqual(missing["interaction"], "")
        self.assertEqual(missing["S2"], "")

    def test_interaction_repetitions_are_averaged_within_scenarios(self):
        self.interaction_cells()
        self.interaction_cells(repetition=2, only_first=True)
        row = self.find(self.table(self.result(), "doctrine_optimization_interaction"), metric="criterion_score", repetition="all")
        # C1: mean(.3,.1)=.2; C2: -.2. Questions/repetitions are not new scenarios.
        self.assertAlmostEqual(float(row["mean_interaction"]), 0)
        self.assertEqual(row["n_quadruplets"], "4")
        self.assertEqual(row["n_planned_quadruplets"], "8")
        self.assertEqual(row["n_paired_cases"], "2")
        self.assertEqual(row["n_repetitions"], "2")

    def test_negative_transfer_direction_and_exact_seed_reuse(self):
        self.cell("S0", [1], optimizer=None)
        seed_id = self.cell("S2", [0])
        self.cell("S4", [0], reused_from=seed_id)
        result = self.result()
        rows = self.table(result, "negative_transfer")
        criterion = self.find(rows, contrast="S4-S0", metric="criterion_score", repetition="all")
        errors = self.find(rows, contrast="S4-S0", metric="error_rate", repetition="all")
        same = self.find(rows, contrast="S4-S2", metric="criterion_score", repetition="all")
        self.assertEqual(criterion["negative_transfer"], "True")
        self.assertEqual(errors["negative_transfer"], "True")
        self.assertEqual(float(errors["mean_difference"]), 1)
        self.assertEqual(same["negative_transfer"], "False")
        self.assertEqual(float(same["mean_difference"]), 0)
        self.assertEqual(result["accounting"]["http_attempts"], 0)

    def session(self):
        sid = "S3_opt_r01"
        state = {"session_id": sid, "condition": "S3", "optimizer": "opt", "repetition": 1,
                 "seed_artifact_id": "S1_opt_r01", "status": "complete", "turn": 5, "mock": True,
                 "candidates": [{"candidate_id": "c000", "revision": 0, "status": "complete"},
                                {"candidate_id": "c001", "revision": 2, "status": "complete"}]}
        self.write(f"sessions/{sid}/state.json", state)
        for cid in ("c000", "c001"):
            path = self.root / "sessions" / sid / "candidates" / cid / "skill.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("MOCK skill. Read source evidence carefully.", encoding="utf-8")
        self.write(f"selections/{sid}.json", {"target": "target", "chosen_candidate_id": "c001"})
        transcript = [
            {"turn": 1, "action": None, "result": {"tool_error": "Invalid JSON"}},
            {"turn": 3, "action": {"action": "evaluate"}, "result": {"candidate_id": "c001"}},
            {"turn": 4, "action": {"action": "evaluate"}, "result": {"candidate_id": "c000"}},
            {"turn": 5, "action": {"action": "evaluate"}, "result": {"candidate_id": "c001"}},
        ]
        (self.root / "sessions" / sid / "transcript.jsonl").write_text("\n".join(map(json.dumps, transcript)) + "\n")
        return state

    def logs(self, records):
        path = self.root / "logs/api.jsonl.gz"
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt", encoding="utf-8") as stream:
            for record in records:
                stream.write(json.dumps(record) + "\n")

    @staticmethod
    def event(call_id, artifact, purpose, cost, *, phase=None, turn=None, event="response", attempt=1, source="reported"):
        return {"call_id": call_id, "attempt": attempt, "event": event, "purpose": purpose,
                "model_id": "fixture", "metadata": {"artifact_id": artifact, "phase": phase, "turn": turn},
                "usage": {"input_tokens": 100, "output_tokens": 20}, "cost_usd": cost,
                "cost_source": source, "latency_seconds": .5, "time_utc": "2026-12-04T10:00:00+00:00"}

    def test_api_accounting_deduplicates_attempts_preserves_unknown_and_zero_cost(self):
        self.session()
        a = self.event("a", "S3_opt_r01_c000", "generation", .1, phase="train", event="error", source="estimated")
        b = self.event("a", "S3_opt_r01_c000", "generation", 0, phase="train", attempt=2)
        b["usage"] = {"input_tokens": 200, "output_tokens": 10, "output_tokens_details": {"reasoning_tokens": 6}}
        c = self.event("b", "S3_opt_r01_c001", "generation", None, phase="train", event="request")
        c.pop("usage")
        c.pop("latency_seconds")
        self.logs([a, b, c, b])
        result = self.result()
        self.assertEqual(result["counts"]["unique_http_attempts"], 3)
        self.assertEqual(result["counts"]["duplicate_outcomes"], 1)
        accounting = result["accounting"]
        self.assertEqual(accounting["known_cost_usd"], .1)
        self.assertEqual(accounting["reported_cost_usd"], 0)
        self.assertEqual(accounting["unknown_cost_attempts"], 1)
        self.assertEqual(accounting["requests_without_outcome"], 1)
        self.assertEqual(accounting["output_tokens_including_reasoning_known_sum"], 30)
        self.assertEqual(accounting["output_tokens_including_reasoning_unknown_attempts"], 1)
        row = self.find(self.table(result, "api_usage"), call_id="a", attempt=2)
        self.assertEqual(float(row["cost_usd"]), 0)
        self.assertEqual(float(row["reasoning_tokens_subset"]), 6)

    def test_trajectory_keeps_train_best_and_validation_selection_separate_and_costs_bounded(self):
        state = self.session()
        questions = [{"question_id": stage, "case_id": "C1", "stage": stage} for stage in ("A", "B", "F")]
        for phase, values in (("train", [.8, .7]), ("validation", [.5, .9])):
            for cid, value in zip(("c000", "c001"), values):
                self.cell("S3", [value] * 3, questions=questions, phase=phase, candidate=cid)
        self.logs([
            self.event("seed", "S1_opt_r01", "seed", .1),
            self.event("train0", "S3_opt_r01_c000", "generation", .2, phase="train"),
            self.event("opt1", "S3_opt_r01", "optimizer", .03, turn=1),
            self.event("opt3", "S3_opt_r01", "optimizer", .05, turn=3),
            self.event("train1", "S3_opt_r01_c001", "generation", .4, phase="train"),
            self.event("opt4", "S3_opt_r01", "optimizer", .09, turn=4),
            self.event("opt5", "S3_opt_r01", "optimizer", .09, turn=5),
            self.event("validation0", "S3_opt_r01_c000", "generation", .6, phase="validation"),
            self.event("validation1", "S3_opt_r01_c001", "generation", .7, phase="validation"),
        ])
        result = self.result()
        rows = self.table(result, "optimization_trajectories")
        train0 = self.find(rows, candidate_id="c000", stage="F", phase="train")
        train1 = self.find(rows, candidate_id="c001", stage="F", phase="train")
        validation = self.find(rows, candidate_id="c001", stage="F", phase="validation")
        self.assertEqual(train0["evaluate_turn"], "0")
        self.assertEqual(train1["evaluate_turn"], "3")
        self.assertEqual(train1["training_best_candidate_so_far"], "c000")
        self.assertEqual(train1["final_selected_candidate_id"], "c001")
        self.assertEqual(train1["is_final_selected"], "True")
        self.assertAlmostEqual(float(train0["cumulative_known_cost_usd"]), .3)
        self.assertAlmostEqual(float(train1["cumulative_known_cost_usd"]), .78)
        self.assertAlmostEqual(float(validation["cumulative_known_cost_usd"]), 1.3)
        self.assertEqual(len(rows), 12)
        self.assertTrue((self.root / train1["skill_file"]).is_file())
        # Complete accounting includes later cached-result reads; the original
        # evaluation checkpoints do not move to those later action turns.
        self.assertEqual(result["accounting"]["http_attempts"], 9)

    def test_unknown_optimizer_turn_is_flagged_without_fabricated_attribution(self):
        self.session()
        self.cell("S3", [.8], phase="train", candidate="c000")
        self.cell("S3", [.9], phase="train", candidate="c001")
        self.logs([self.event("unknown_turn", "S3_opt_r01", "optimizer", .5)])
        result = self.result()
        row = self.find(self.table(result, "optimization_trajectories"), candidate_id="c001", stage="F", phase="train")
        self.assertEqual(row["optimizer_cost_attribution_complete"], "False")
        self.assertEqual(float(row["cumulative_known_cost_usd"]), 0)
        self.assertEqual(result["accounting"]["known_cost_usd"], .5)

    def test_missing_intermediate_boundary_does_not_shift_costs_to_next_candidate(self):
        state = self.session()
        state["candidates"].append({"candidate_id": "c002", "revision": 9, "status": "complete"})
        self.write("sessions/S3_opt_r01/state.json", state)
        path = self.root / "sessions/S3_opt_r01/candidates/c002/skill.md"
        path.parent.mkdir(parents=True)
        path.write_text("MOCK third skill.", encoding="utf-8")
        (self.root / "sessions/S3_opt_r01/transcript.jsonl").write_text(json.dumps(
            {"turn": 10, "action": {"action": "evaluate"}, "result": {"candidate_id": "c002"}}) + "\n")
        for cid in ("c000", "c001", "c002"):
            self.cell("S3", [.8], phase="train", candidate=cid)
        self.logs([self.event("early", "S3_opt_r01", "optimizer", .2, turn=2),
                   self.event("later", "S3_opt_r01", "optimizer", .3, turn=8)])
        row = self.find(self.table(self.result(), "optimization_trajectories"), candidate_id="c002", stage="F", phase="train")
        self.assertEqual(row["optimizer_cost_attribution_complete"], "False")
        self.assertEqual(row["cumulative_optimizer_cost_attribution_complete"], "True")
        self.assertEqual(float(row["candidate_known_cost_usd"]), 0)
        self.assertEqual(float(row["cumulative_known_cost_usd"]), .5)

    def test_empty_csvs_have_stable_columns_and_no_journal_means_unknown_accounting(self):
        result = self.result()
        for name, path in result["paths"].items():
            if name == "analysis":
                continue
            with Path(path).open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                self.assertIn("mock", reader.fieldnames)
                self.assertEqual(list(reader), [])
        self.assertFalse(result["accounting"]["api_journal_available"])
        self.assertFalse(result["accounting"]["accounting_complete_for_logged_attempts"])

    def test_mock_and_unstarted_conditions_are_explicit_and_analysis_is_read_only(self):
        question = {"question_id": "Q0", "case_id": "C1", "stage": "A"}
        cells = [{"artifact_id": f"S{i}_opt_r01", "condition": f"S{i}", "optimizer": "opt",
                  "target": "target", "repetition": 1, "phase": "test"} for i in range(1, 5)]
        self.write("test_plan.json", {"cells": cells, "questions": [question], "mock": True})
        before = (self.root / "test_plan.json").read_bytes()
        result = self.result()
        self.assertTrue(result["mock"])
        self.assertIn("MOCK / NOT EMPIRICAL RESULTS", Path(result["paths"]["analysis"]).read_text())
        self.assertEqual((self.root / "test_plan.json").read_bytes(), before)
        row = self.find(self.table(result, "doctrine_optimization_interaction"), metric="criterion_score", repetition="all")
        self.assertEqual(row["n_planned_quadruplets"], "1")
        self.assertEqual(row["n_quadruplets"], "0")
        self.assertEqual(row["mean_interaction"], "")
        self.assertEqual(row["ci_low"], "")
        self.assertFalse((self.root / "logs").exists())
        for name in ("negative_transfer", "doctrine_optimization_interaction"):
            self.assertTrue(all(r["mock"] == "True" for r in self.table(result, name)))


if __name__ == "__main__":
    unittest.main()
