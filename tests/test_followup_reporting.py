"""Scientific denominators, baseline provenance, and offline export boundaries."""
import csv
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from martial.followup_reporting import export_followup, generate_followup_report


class FollowupReportingTests(unittest.TestCase):
    optimizers = ("deepseek_v4_flash", "qwen35_9b", "gemma4_31b")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "followup"
        self.root.mkdir()
        self.metadata = {"schema_version": 1, "condition": "S6", "optimizer": "opt", "repetitions": [1, 2, 3],
                         "refinement_conditions": ["S6"], "exploratory": True, "mock": True,
                         "comparison_policy": {"S2": "fixed_reference_retest", "S4": "fixed_reference_retest"}}
        self.write("followup.json", self.metadata)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, name, value, *, root=None):
        path = (root or self.root) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def text(self, name, value, *, root=None):
        path = (root or self.root) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8")
        return path

    def configure(self, **changes):
        self.metadata.update(changes)
        self.write("followup.json", self.metadata)

    @staticmethod
    def questions(cases=("C1", "C2"), stage="F"):
        return [{"question_id": f"Q{i}", "case_id": case, "stage": stage} for i, case in enumerate(cases)]

    def cell(self, condition, repetition, questions, scores, *, root=None, phase="test", artifact=None,
             source=None, fidelity=None, call_ids=None, target="target", optimizer="opt"):
        root = root or self.root
        artifact = artifact or f"{condition}_{optimizer}_r{repetition:02d}"
        meta = {"phase": phase, "artifact_id": artifact, "condition": condition, "optimizer": optimizer,
                "target": target, "repetition": repetition, "candidate_id": None, "mock": True}
        artifact_meta = {**meta, "source": source or ("published_reference" if condition == "S4" else
                                                    "imported_initial" if condition == "S2" else "optimized")}
        self.write(f"artifacts/{artifact}/artifact.json", artifact_meta, root=root)
        self.text(f"artifacts/{artifact}/skill.md", "Initial skill.\n", root=root)
        directory = f"evaluations/{phase}/{artifact}/{target}"
        self.write(f"{directory}/cell.json", {**meta, "questions": questions}, root=root)
        for i, (q, score) in enumerate(zip(questions, scores)):
            if score is None:
                continue
            record = {**meta, **q, "generation_status": "succeeded", "judge_status": "succeeded",
                      "answer": "Saved answer.", "score": {"scoreable": True, "criterion_score": score,
                                                              "fully_correct": score == 1, "has_error": score < .5}}
            if fidelity is not None:
                record["score"]["source_fidelity_error"] = fidelity[i]
            if call_ids is not None:
                record["generation"] = {"call_id": call_ids[i], "cost_usd": None}
            self.write(f"{directory}/answers/{q['question_id']}.json", record, root=root)
        return artifact

    def session(self, repetition=1, *, selected="Initial skill.\n", condition="S6", optimizer="opt"):
        sid = f"{condition}_{optimizer}_r{repetition:02d}"
        self.write(f"sessions/{sid}/state.json", {"session_id": sid, "condition": condition, "optimizer": optimizer,
                   "repetition": repetition, "seed_artifact_id": f"S2_{optimizer}_r{repetition:02d}", "status": "complete",
                   "mock": True, "candidates": [{"candidate_id": "c000", "revision": 0, "status": "complete"},
                                                {"candidate_id": "c001", "revision": 7, "status": "complete"}]})
        self.text(f"sessions/{sid}/revisions/r000.md", "Initial skill.\n")
        self.text(f"sessions/{sid}/revisions/r007.md", selected)
        self.text(f"sessions/{sid}/candidates/c001/skill.md", selected)
        self.write(f"sessions/{sid}/candidates/c001/artifact.json", {"condition": condition, "candidate_id": "c001"})
        self.write(f"selections/{sid}.json", {"session_id": sid, "chosen_candidate_id": "c001"})
        self.write(f"artifacts/{sid}/artifact.json", {"artifact_id": sid, "condition": condition, "optimizer": optimizer,
                   "repetition": repetition, "candidate_id": "c001", "mock": True, "source": "optimized"})
        self.text(f"artifacts/{sid}/skill.md", selected)
        return sid

    def report(self, **kwargs):
        return generate_followup_report(self.root, bootstrap=100, **kwargs)

    @staticmethod
    def rows(result, name):
        with Path(result["paths"][name]).open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    def effect(self, result, **filters):
        filters = {"contrast": "S6-S2", "metric": "criterion_score", "repetition": "all", **filters}
        return next(r for r in self.rows(result, "paired_effects") if all(r[k] == str(v) for k, v in filters.items()))

    def test_absent_baselines_are_unavailable_and_reporting_is_offline(self):
        self.cell("S6", 1, self.questions(), [1, None])
        with patch("martial.providers.LLMClient.__init__", side_effect=AssertionError("No model client is permitted")):
            result = self.report()
        self.assertEqual({c["status"] for c in result["comparisons"]}, {"unavailable"})
        self.assertEqual(result["coverage"]["test_planned_answers"], 2)
        self.assertEqual(result["coverage"]["score_coverage"], .5)
        effect = self.effect(result)
        self.assertEqual(effect["mean_difference"], "")
        self.assertEqual(effect["n_pairs"], "0")
        self.assertEqual(effect["n_planned_pairs"], "2")
        absolute = next(r for r in self.rows(result, "absolute_metrics") if r["condition"] == "S6" and r["repetition"] == "all")
        self.assertEqual(float(absolute["criterion_score"]), 1)
        self.assertFalse(result["accounting"]["accounting_complete_for_logged_attempts"])
        self.assertIn("MOCK / NOT EMPIRICAL RESULTS", Path(result["paths"]["report"]).read_text())

    def test_pairing_uses_jointly_scorable_questions_and_metric_specific_flags(self):
        questions = self.questions(("C1", "C1", "C2"))
        self.cell("S6", 1, questions, [.8, .1, None], fidelity=[False, True, None])
        self.cell("S2", 1, questions, [.2, None, .9], fidelity=[None, None, False])
        result = self.report()
        effect = self.effect(result)
        self.assertAlmostEqual(float(effect["mean_difference"]), .6)
        self.assertEqual(effect["n_pairs"], "1")
        self.assertEqual(effect["n_planned_pairs"], "3")
        self.assertEqual(effect["n_paired_cases"], "1")
        self.assertEqual(effect["ci_low"], "")
        fidelity = self.effect(result, metric="source_fidelity_rate")
        self.assertEqual(fidelity["n_pairs"], "0")
        self.assertEqual(fidelity["mean_difference"], "")
        errors = self.effect(result, metric="error_rate")
        self.assertEqual(float(errors["mean_difference"]), -1)

    def test_repetitions_are_averaged_within_scenarios_before_equal_case_weighting(self):
        questions = self.questions(("C1", "C1", "C1", "C2"), stage="A")
        self.cell("S6", 1, questions, [1, 1, 1, 0])
        self.cell("S6", 2, questions, [.2, .2, .2, None])
        for repetition in (1, 2):
            self.cell("S2", repetition, questions, [0, 0, 0, 0])
        result = self.report()
        effect = self.effect(result)
        # C1 has mean(1, .2)=.6 and C2 has 0; two independent scenarios.
        self.assertAlmostEqual(float(effect["mean_difference"]), .3)
        self.assertEqual(effect["n_pairs"], "7")
        self.assertEqual(effect["n_planned_pairs"], "8")
        self.assertEqual(effect["n_unique_paired_questions"], "4")
        self.assertEqual(effect["n_paired_cases"], "2")
        self.assertEqual(effect["n_repetitions"], "2")
        self.assertEqual(effect["n_complete_repetition_cases"], "1")
        self.assertEqual(effect["resampling_unit"], "test_scenario")
        absolute = next(r for r in self.rows(result, "absolute_metrics") if r["condition"] == "S6" and r["repetition"] == "all")
        self.assertAlmostEqual(float(absolute["criterion_score"]), .3)

    def test_reused_baseline_records_do_not_create_new_scenarios_or_records(self):
        question = self.questions(("C1",))
        for repetition in (1, 2, 3):
            self.cell("S6", repetition, question, [1], call_ids=[f"new-{repetition}"])
            self.cell("S2", repetition, question, [0], call_ids=["one-original-answer"])
        result = self.report()
        effect = self.effect(result)
        self.assertEqual(effect["n_pairs"], "3")
        self.assertEqual(effect["n_unique_baseline_answer_records"], "1")
        self.assertEqual(effect["n_unique_s6_answer_records"], "3")
        self.assertEqual(effect["n_paired_cases"], "1")
        self.assertEqual(effect["ci_high"], "")

    def test_single_historical_repetition_is_never_fanned_out(self):
        question = self.questions(("C1",))
        self.cell("S6", 1, question, [1])
        self.cell("S6", 2, question, [1])
        self.cell("S2", 1, question, [0])
        result = self.report()
        self.assertEqual(self.effect(result, repetition=2)["comparison_status"], "unavailable")
        self.assertEqual(float(self.effect(result)["pair_coverage"]), .5)

    def test_historical_and_fresh_controls_follow_saved_policy_without_mixing(self):
        historical = Path(self.temp.name) / "historical"
        question = self.questions(("C1",))
        self.cell("S6", 1, question, [.8])
        self.cell("S4", 1, question, [.1], source="optimized")
        self.cell("S4", 1, question, [.4], root=historical, source="optimized")
        before = {p.relative_to(historical): p.read_bytes() for p in historical.rglob("*") if p.is_file()}
        self.configure(baseline_study=str(historical), comparison_policy={"S2": "historical", "S4": "historical"})
        historical_result = self.report()
        effect = self.effect(historical_result, contrast="S6-S4")
        self.assertAlmostEqual(float(effect["mean_difference"]), .4)
        self.assertEqual(effect["baseline_source"], "historical")
        self.configure(comparison_policy={"S2": "historical", "S4": "fresh_control"})
        fresh_result = self.report()
        effect = self.effect(fresh_result, contrast="S6-S4")
        self.assertAlmostEqual(float(effect["mean_difference"]), .7)
        self.assertEqual(effect["baseline_source"], "current")
        after = {p.relative_to(historical): p.read_bytes() for p in historical.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_ambiguous_artifacts_are_not_silently_overwritten_or_averaged(self):
        question = self.questions(("C1",))
        self.cell("S6", 1, question, [1])
        self.cell("S2", 1, question, [0], artifact="S2_first")
        self.cell("S2", 1, question, [.5], artifact="S2_second")
        result = self.report()
        effect = self.effect(result)
        self.assertEqual(effect["comparison_status"], "unavailable")
        self.assertIn("Multiple artifacts", effect["unavailable_reason"])
        absolute = next(r for r in self.rows(result, "absolute_metrics") if r["condition"] == "S2" and r["repetition"] == "all")
        self.assertEqual(absolute["ambiguous_artifacts"], "True")
        self.assertEqual(absolute["criterion_score"], "")

    def test_unstarted_test_plan_and_empty_outputs_preserve_denominators(self):
        questions = self.questions()
        self.write("test_plan.json", {"mock": True, "questions": questions, "cells": [
            {"artifact_id": "S6_opt_r01", "condition": "S6", "optimizer": "opt", "target": "target", "repetition": 1}]})
        result = self.report()
        self.assertEqual(result["coverage"]["test_unstarted_cells"], 1)
        self.assertEqual(result["coverage"]["test_planned_answers"], 2)
        self.assertEqual(result["coverage"]["test_scored_answers"], 0)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(self.effect(result)["n_pairs"], "0")
        with Path(result["paths"]["retrieval_audit"]).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            self.assertIn("session_id", reader.fieldnames)
            self.assertEqual(list(reader), [])

    def test_three_optimizer_plan_tracks_all_nine_sessions_and_27_test_cells(self):
        self.metadata.pop("optimizer")
        self.configure(optimizers=list(self.optimizers), test_conditions=["S6"],
                       comparison_policy={"S2": "unavailable", "S4": "unavailable"})
        questions = self.questions()
        cells = [{"artifact_id": f"S6_{optimizer}_r{repetition:02d}", "condition": "S6",
                  "optimizer": optimizer, "target": target, "repetition": repetition}
                 for optimizer in self.optimizers for repetition in (1, 2, 3) for target in self.optimizers]
        self.write("test_plan.json", {"mock": True, "questions": questions, "cells": cells})
        self.session(optimizer=self.optimizers[0])
        result = self.report()
        outcomes = self.rows(result, "selection_outcomes")
        self.assertEqual(len(outcomes), 9)
        self.assertEqual(len({r["session_id"] for r in outcomes}), 9)
        self.assertEqual(sum(r["status"] == "not_started" for r in outcomes), 8)
        self.assertEqual(result["coverage"]["sessions_complete"], 1)
        self.assertEqual(result["coverage"]["test_unstarted_cells"], 27)
        self.assertEqual(result["coverage"]["test_planned_answers"], 54)
        self.assertEqual(result["status"], "partial")
        for cell in cells:
            self.cell("S6", cell["repetition"], questions, [1, 1],
                      optimizer=cell["optimizer"], target=cell["target"])
        for optimizer in self.optimizers:
            for repetition in (1, 2, 3):
                self.session(repetition, optimizer=optimizer)
        complete = self.report()
        self.assertEqual(complete["coverage"]["sessions_complete"], 9)
        self.assertEqual(complete["coverage"]["test_cells"], 27)
        self.assertEqual(complete["coverage"]["test_scored_answers"], 54)
        self.assertEqual(complete["status"], "complete")
        self.assertEqual({c["status"] for c in complete["comparisons"]}, {"unavailable"})
        self.assertIn("| Optimizer | Target |", Path(complete["paths"]["report"]).read_text())

    def test_three_optimizer_export_uses_metadata_before_s6_sessions_start(self):
        self.metadata.pop("optimizer")
        self.configure(optimizers=list(self.optimizers), test_conditions=["S6"],
                       comparison_policy={"S2": "unavailable", "S4": "unavailable"})
        for optimizer in (*self.optimizers, "unrelated_optimizer"):
            for repetition in (1, 2, 3):
                self.cell("S2", repetition, self.questions(("C1",)), [0], optimizer=optimizer)
                self.text(f"sessions/S6_{optimizer}_r{repetition:02d}/revisions/r000.md", "Initial skill.\n")
        output = Path(self.temp.name) / "three_optimizer_unstarted.zip"
        exported = export_followup(self.root, output)
        self.assertEqual(exported["report"]["coverage"]["sessions_planned"], 9)
        self.assertEqual(exported["report"]["coverage"]["sessions_complete"], 0)
        self.assertEqual({c["status"] for c in exported["report"]["comparisons"]}, {"unavailable"})
        self.assertEqual(exported["historical_artifacts_included"], [])
        with ZipFile(output) as archive:
            names = archive.namelist()
            for optimizer in self.optimizers:
                for repetition in (1, 2, 3):
                    self.assertIn(f"study/artifacts/S2_{optimizer}_r{repetition:02d}/skill.md", names)
                    self.assertIn(f"study/sessions/S6_{optimizer}_r{repetition:02d}/revisions/r000.md", names)
            self.assertFalse(any("unrelated_optimizer" in name for name in names))

    def test_three_optimizer_historical_pairs_and_exports_keep_every_arm_separate(self):
        historical = Path(self.temp.name) / "three_optimizer_history"
        questions = self.questions()
        self.metadata.pop("optimizer")
        self.configure(optimizers=list(self.optimizers), test_conditions=["S6"])
        for oi, optimizer in enumerate(self.optimizers):
            for repetition in (1, 2, 3):
                for ti, target in enumerate(self.optimizers):
                    s6 = .5 + .1 * oi + .01 * repetition + .001 * ti
                    baseline = (9 * oi + 3 * (repetition - 1) + ti + 1) / 100
                    self.cell("S6", repetition, questions, [s6, s6 + .01], optimizer=optimizer, target=target)
                    for condition, offset in (("S2", 0), ("S4", .1)):
                        self.cell(condition, repetition, questions, [baseline + offset, baseline + offset + .02],
                                  optimizer=optimizer, target=target, root=historical)
        self.freeze_historical(historical, optimizers=self.optimizers, repetitions=(1, 2, 3))
        before = {p.relative_to(historical): p.read_bytes() for p in historical.rglob("*") if p.is_file()}
        result = self.report()
        self.assertEqual(result["historical_validation"]["verified_skills"], 18)
        for oi, optimizer in enumerate(self.optimizers):
            for ti, target in enumerate(self.optimizers):
                for condition, offset in (("S2", 0), ("S4", .1)):
                    effect = self.effect(result, contrast=f"S6-{condition}", optimizer=optimizer, target=target)
                    self.assertEqual(effect["n_repetitions"], "3")
                    self.assertEqual(effect["n_pairs"], "6")
                    self.assertAlmostEqual(float(effect["mean_difference"]), .475 + .01 * oi - .009 * ti - offset)
        pairs = [r for r in self.rows(result, "paired_questions") if r["metric"] == "criterion_score"]
        self.assertEqual(len(pairs), 108)
        for row in pairs:
            condition = row["contrast"].split("-")[1]
            aid = f"{condition}_{row['optimizer']}_r{int(row['repetition']):02d}"
            self.assertEqual(row["baseline_artifact_id"], aid)
            self.assertEqual(row["baseline_answer_file"], f"evaluations/test/{aid}/{row['target']}/answers/{row['question_id']}.json")
            self.assertEqual(row["jointly_scorable"], "True")
        output = Path(self.temp.name) / "three_optimizer_history.zip"
        exported = export_followup(self.root, output)
        self.assertEqual(len(exported["historical_artifacts_included"]), 18)
        with ZipFile(output) as archive:
            names = set(archive.namelist())
            for pair in pairs:
                self.assertIn(f"historical_baseline/{pair['baseline_answer_file']}", names)
        self.assertEqual(before, {p.relative_to(historical): p.read_bytes() for p in historical.rglob("*") if p.is_file()})
        # A missing answer cannot be replaced by another optimizer, repetition, target, or question.
        missing = "evaluations/test/S2_gemma4_31b_r03/gemma4_31b/answers/Q1.json"
        (historical / missing).unlink()
        partial = self.report()
        effect = self.effect(partial, optimizer="gemma4_31b", target="gemma4_31b", repetition=3)
        self.assertEqual(effect["n_pairs"], "1")
        self.assertEqual(effect["n_planned_pairs"], "2")
        self.assertEqual(effect["comparison_status"], "partial")

    def test_retained_initial_is_based_on_selected_text_not_revision_number(self):
        self.session(1, selected="Initial skill.\n")
        self.session(2, selected="Revised skill.\n")
        result = self.report()
        outcomes = {r["repetition"]: r for r in self.rows(result, "selection_outcomes")}
        self.assertEqual(outcomes["1"]["selection_outcome"], "retained_initial")
        self.assertEqual(outcomes["2"]["selection_outcome"], "revised")
        self.assertEqual(outcomes["3"]["selection_outcome"], "unavailable")

    def test_retrieval_events_are_deduplicated_and_receipts_are_only_protocol_evidence(self):
        sid = self.session()
        read = {"event_id": "read:001", "event": "read_doctrine", "turn": 1, "pdf_page": 7, "successful": True}
        write = {"event_id": "write:002", "event": "write_skill", "turn": 2, "compliant": True,
                 "cited_doctrine_pages": [7], "source_spans": [{"pdf_page": 7}]}
        rejected = {"event_id": "write:003", "event": "write_skill", "turn": 3, "compliant": False,
                    "cited_doctrine_pages": [8], "violations": ["No fresh read"]}
        self.text(f"sessions/{sid}/retrieval_audit.jsonl", "\n".join(map(json.dumps, [read, write, write, rejected])) + "\n")
        self.write(f"sessions/{sid}/proposals/p002.json", {"accepted": True, "doctrine_gate": write})
        result = self.report()
        row = self.rows(result, "retrieval_audit")[0]
        self.assertEqual(row["n_events"], "3")
        self.assertEqual(row["n_duplicate_events"], "1")
        self.assertEqual(row["n_read_events"], "1")
        self.assertEqual(row["n_write_events"], "2")
        self.assertEqual(row["n_rejected_events"], "1")
        self.assertEqual(row["n_compliant_write_events"], "1")
        self.assertEqual(row["n_unique_source_identifiers"], "2")
        self.assertEqual(row["n_unique_successfully_read_pages"], "1")
        self.assertEqual(row["n_unique_cited_pages"], "2")
        self.assertEqual(row["all_accepted_proposals_have_receipt"], "True")
        self.assertIn("not a judgment of doctrinal correctness", row["interpretation"])

    def test_costs_deduplicate_attempts_and_keep_zero_unknown_and_pending_distinct(self):
        sid = self.session()
        def event(call, cost=None, *, attempt=1, kind="response"):
            return {"event": kind, "call_id": call, "attempt": attempt, "purpose": "optimizer",
                    "model_id": "opt", "metadata": {"artifact_id": sid}, "cost_usd": cost,
                    "cost_source": "reported" if cost is not None else "unavailable"}
        records = [event("paid", .4), event("paid", .4), event("paid", .1, attempt=2),
                   event("unknown", kind="error"), event("free", 0), event("pending", kind="request")]
        path = self.root / "logs/api.jsonl.gz"
        path.parent.mkdir(parents=True)
        with gzip.open(path, "wt", encoding="utf-8") as stream:
            stream.write("\n".join(map(json.dumps, records)) + "\n")
        accounting = self.report()["accounting"]
        self.assertEqual(accounting["http_attempts"], 5)
        self.assertEqual(accounting["duplicate_outcomes_deduplicated"], 1)
        self.assertAlmostEqual(accounting["known_cost_usd"], .5)
        self.assertEqual(accounting["unknown_cost_attempts"], 2)
        self.assertEqual(accounting["requests_without_outcome"], 1)
        self.assertFalse(accounting["accounting_complete_for_logged_attempts"])

    def test_export_contains_complete_evidence_and_excludes_secrets_logs_and_unrelated_files(self):
        questions = self.questions(("C1",))
        sid = self.cell("S6", 1, questions, [1])
        self.session()
        self.cell("S6", 1, questions, [1], phase="train", artifact=f"{sid}_c001")
        self.cell("S2", 1, questions, [0])
        self.cell("S0", 1, questions, [0])
        self.text("secrets/openrouter.key", "RAW-CREDENTIAL-UNIQUE")
        self.text(".env", "TOKEN=RAW-CREDENTIAL-UNIQUE")
        self.text("logs/api.jsonl", "RAW-API-JOURNAL-UNIQUE")
        self.text("unrelated_notes.md", "UNRELATED-PRIVATE-DOCUMENT")
        self.text("inputs/prompts/generator_system.txt", "Frozen target prompt.\n")
        self.write("inputs/data/model_input/questions.jsonl", questions[0])
        self.write("inputs/data/reference/criteria.jsonl", {"criterion_id": "C1-criterion"})
        self.write("inputs/doctrine/pages.json", {"pages": [{"pdf_page": 7, "text": "Frozen doctrine."}]})
        self.text("models.yaml", "models:\n  target:\n    model: fixture/model\n    api_key: EMBEDDED-CREDENTIAL-UNIQUE\n    headers:\n      Authorization: EMBEDDED-HEADER-UNIQUE\n")
        self.write("manifest.json", {"version": "fixture", "key_root": "/private/keys", "authorization": "ANOTHER-SECRET"})
        self.write(f"sessions/{sid}/doctrine_reads/r001.json", {"event_id": "read:001", "event": "read_doctrine", "text": "Frozen doctrine."})
        self.write(f"sessions/{sid}/doctrine_writes/w002.json", {"event_id": "write:002", "event": "write_skill", "compliant": True})
        self.text(f"sessions/{sid}/transcript.jsonl", json.dumps({"turn": 1, "completion": {"call_id": "completion", "headers": {"Authorization": "HEADER-SECRET"}}}) + "\n")
        output = Path(self.temp.name) / "results.zip"
        result = export_followup(self.root, output)
        self.assertTrue(result["export_complete"])
        self.assertEqual(result["status"], "partial")
        with ZipFile(output) as archive:
            names = set(archive.namelist())
            self.assertIn(f"study/sessions/{sid}/revisions/r000.md", names)
            self.assertIn(f"study/sessions/{sid}/revisions/r007.md", names)
            self.assertIn(f"study/sessions/{sid}/doctrine_reads/r001.json", names)
            self.assertIn(f"study/evaluations/train/{sid}_c001/target/answers/Q0.json", names)
            self.assertIn("study/inputs/data/reference/criteria.jsonl", names)
            self.assertIn("study/reports/followup/paired_effects.csv", names)
            self.assertFalse(any("/logs/" in name or "secrets" in name or "S0_" in name or name.endswith(".env") for name in names))
            content = "\n".join(archive.read(name).decode("utf-8") for name in names)
            for secret in ("RAW-CREDENTIAL-UNIQUE", "RAW-API-JOURNAL-UNIQUE", "UNRELATED-PRIVATE-DOCUMENT",
                           "EMBEDDED-CREDENTIAL-UNIQUE", "EMBEDDED-HEADER-UNIQUE", "ANOTHER-SECRET", "HEADER-SECRET"):
                self.assertNotIn(secret, content)
            manifest = json.loads(archive.read("export_manifest.json"))
            for entry in manifest["files"]:
                self.assertEqual(hashlib.sha256(archive.read(entry["path"])).hexdigest(), entry["sha256"])
        self.assertIn("EMBEDDED-CREDENTIAL-UNIQUE", (self.root / "models.yaml").read_text())

    def test_export_only_selected_historical_conditions_and_never_modifies_history(self):
        historical = Path(self.temp.name) / "historical"
        questions = self.questions(("C1",))
        self.cell("S6", 1, questions, [1])
        for condition in ("S0", "S2", "S4"):
            self.cell(condition, 1, questions, [0], root=historical)
        self.text("secrets/provider.key", "HISTORICAL-SECRET", root=historical)
        self.configure(baseline_study=str(historical), comparison_policy={"S2": "historical", "S4": "historical"})
        before = {p.relative_to(historical): p.read_bytes() for p in historical.rglob("*") if p.is_file()}
        output = Path(self.temp.name) / "history_export.zip"
        result = export_followup(self.root, output)
        self.assertEqual(result["historical_artifacts_included"], ["S2_opt_r01", "S4_opt_r01"])
        with ZipFile(output) as archive:
            self.assertIn("historical_baseline/evaluations/test/S4_opt_r01/target/answers/Q0.json", archive.namelist())
            self.assertNotIn("historical_baseline/evaluations/test/S0_opt_r01/target/answers/Q0.json", archive.namelist())
            self.assertFalse(any("secrets" in name for name in archive.namelist()))
        self.assertEqual(before, {p.relative_to(historical): p.read_bytes() for p in historical.rglob("*") if p.is_file()})
        with self.assertRaisesRegex(ValueError, "read-only historical"):
            export_followup(self.root, historical / "results.zip")

    def test_export_refuses_overwrite_and_omits_symlinks(self):
        self.cell("S6", 1, self.questions(("C1",)), [1])
        outside = self.text("outside.txt", "OUTSIDE-SECRET", root=Path(self.temp.name))
        (self.root / "artifacts/S6_opt_r01/skill.md").unlink()
        (self.root / "artifacts/S6_opt_r01/skill.md").symlink_to(outside)
        output = Path(self.temp.name) / "results.zip"
        export_followup(self.root, output)
        before = output.read_bytes()
        with ZipFile(output) as archive:
            self.assertNotIn("study/artifacts/S6_opt_r01/skill.md", archive.namelist())
        with self.assertRaisesRegex(ValueError, "overwrite"):
            export_followup(self.root, output)
        self.assertEqual(before, output.read_bytes())

    def test_overall_status_includes_unstarted_current_reference_retests(self):
        self.configure(repetitions=[1], test_conditions=["S2", "S6"])
        questions = self.questions(("C1",))
        self.cell("S6", 1, questions, [1])
        self.session()
        self.write("test_plan.json", {"mock": True, "questions": questions, "cells": [
            {"artifact_id": f"{condition}_opt_r01", "condition": condition, "optimizer": "opt", "target": "target", "repetition": 1}
            for condition in ("S2", "S6")]})
        result = self.report()
        self.assertEqual(result["coverage"]["score_coverage"], 1)
        self.assertEqual(result["current_test_coverage"]["score_coverage"], .5)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(export_followup(self.root, Path(self.temp.name) / "partial.zip")["status"], "partial")

    def test_export_rejects_symlinked_ancestors_even_when_target_is_inside_study(self):
        self.cell("S6", 1, self.questions(("C1",)), [1])
        sid = self.session()
        directory = self.root / "sessions" / sid / "revisions"
        for path in directory.iterdir():
            path.unlink()
        directory.rmdir()
        self.text("secrets/r000.md", "ANCESTOR-SYMLINK-SECRET")
        self.text("secrets/r007.md", "ANCESTOR-SYMLINK-SECRET")
        directory.symlink_to(self.root / "secrets", target_is_directory=True)
        output = Path(self.temp.name) / "symlink.zip"
        export_followup(self.root, output)
        with ZipFile(output) as archive:
            self.assertFalse(any("/revisions/" in name for name in archive.namelist()))
            self.assertNotIn("ANCESTOR-SYMLINK-SECRET", "\n".join(archive.read(name).decode("utf-8") for name in archive.namelist()))

    def freeze_historical(self, historical, conditions=("S2", "S4"), *, optimizers=("opt",), repetitions=(1,)):
        sources = []
        for condition in conditions:
            for optimizer in optimizers:
                for repetition in repetitions:
                    aid = f"{condition}_{optimizer}_r{repetition:02d}"
                    skill = historical / "artifacts" / aid / "skill.md"
                    sources.append({"artifact_id": aid, "condition": condition, "optimizer": optimizer,
                                    "repetition": repetition,
                                    "sha256": hashlib.sha256(skill.read_text(encoding="utf-8").encode("utf-8")).hexdigest(),
                                    "source_kind": "completed_study", "source_file": str(skill)})
        hashes = {p.relative_to(historical).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                  for source in sources for p in (historical / "evaluations/test" / source["artifact_id"]).rglob("*.json")}
        self.configure(baseline_study=str(historical), sources=sources, baseline_hashes=hashes,
                       comparison_policy={"S2": "historical", "S4": "historical"})

    def test_relocated_historical_source_verifies_skills_inputs_and_result_snapshot(self):
        historical = Path(self.temp.name) / "relocated_history"
        questions = self.questions(("C1",))
        self.cell("S6", 1, questions, [1])
        for condition in ("S2", "S4"):
            self.cell(condition, 1, questions, [.25], root=historical)
        self.freeze_historical(historical)
        # Skill verification follows the runner's universal-newline behavior.
        (historical / "artifacts/S2_opt_r01/skill.md").write_bytes(b"Initial skill.\r\n")
        model = self.text("models.yaml", "models:\n  target:\n    model: identical/model\n")
        self.text("models.yaml", model.read_text(), root=historical)
        split = self.write("split.json", {"test": ["C1"]})
        self.text("split.json", '{\n  "test": ["C1"]\n}\n', root=historical)
        self.configure(input_hashes={"models.yaml": hashlib.sha256(model.read_bytes()).hexdigest(),
                                     "split.json": hashlib.sha256(split.read_bytes()).hexdigest()})
        result = self.report(baseline_study=historical)
        validation = result["historical_validation"]
        self.assertEqual(validation["status"], "verified")
        self.assertEqual(validation["verified_skills"], 2)
        self.assertEqual(validation["verified_inputs"], 2)
        self.assertEqual(validation["verified_result_files"], 4)
        self.assertAlmostEqual(float(self.effect(result)["mean_difference"]), .75)
        answer = historical / "evaluations/test/S2_opt_r01/target/answers/Q0.json"
        record = json.loads(answer.read_text())
        record["score"]["criterion_score"] = 1
        answer.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "Historical result differs"):
            self.report(baseline_study=historical)
        with self.assertRaisesRegex(ValueError, "Historical result differs"):
            export_followup(self.root, Path(self.temp.name) / "changed.zip", baseline_study=historical)
        self.assertFalse((Path(self.temp.name) / "changed.zip").exists())

    def test_changed_historical_skill_is_rejected_but_unused_s4_is_not_exported(self):
        historical = Path(self.temp.name) / "historical"
        questions = self.questions(("C1",))
        self.cell("S6", 1, questions, [1])
        self.cell("S4", 1, questions, [.1], source="optimized")
        for condition in ("S2", "S4"):
            self.cell(condition, 1, questions, [.5], root=historical)
        self.freeze_historical(historical)
        self.text("artifacts/S4_opt_r01/skill.md", "Different source skill.", root=historical)
        with self.assertRaisesRegex(ValueError, "Historical skill differs"):
            self.report()
        self.configure(comparison_policy={"S2": "historical", "S4": "fresh_control"})
        result = self.report()
        self.assertAlmostEqual(float(self.effect(result, contrast="S6-S4")["mean_difference"]), .9)
        output = Path(self.temp.name) / "fresh.zip"
        exported = export_followup(self.root, output)
        self.assertEqual(exported["historical_artifacts_included"], ["S2_opt_r01"])
        with ZipFile(output) as archive:
            self.assertFalse(any(name.startswith("historical_baseline/") and "S4_opt_r01" in name for name in archive.namelist()))

    def test_missing_historical_answer_is_partial_and_added_answer_is_detected(self):
        historical = Path(self.temp.name) / "historical"
        questions = self.questions()
        self.cell("S6", 1, questions, [1, 1])
        self.cell("S2", 1, questions, [0, 0], root=historical)
        self.freeze_historical(historical, conditions=("S2",))
        answer = historical / "evaluations/test/S2_opt_r01/target/answers/Q1.json"
        saved = answer.read_bytes()
        answer.unlink()
        result = self.report()
        self.assertEqual(result["historical_validation"]["status"], "partial")
        self.assertEqual(self.effect(result)["n_pairs"], "1")
        self.assertEqual(float(self.effect(result)["pair_coverage"]), .5)
        answer.write_bytes(saved)
        self.write("evaluations/test/S2_opt_r01/target/answers/EXTRA.json", {}, root=historical)
        with self.assertRaisesRegex(ValueError, "added after"):
            self.report()

    def test_wrong_saved_question_identity_is_rejected(self):
        self.cell("S6", 1, self.questions(("C1",)), [1])
        answer = self.root / "evaluations/test/S6_opt_r01/target/answers/Q0.json"
        record = json.loads(answer.read_text())
        record["case_id"] = "OTHER_SCENARIO"
        answer.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "answer identity"):
            self.report()


if __name__ == "__main__":
    unittest.main()
