"""Tests for complete skill histories and unbiased, non-destructive review export."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from martial.analysis import _api_usage
from martial.length_control import measure_skill, truncate_skill
from martial.skills import analyze_skills, export_expert_review, text_metrics
from martial.util import write_json, write_text


def read_csv(path: str | Path) -> list[dict]:
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


class SkillHistoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.study = Path(directory.name) / "study"
        self.study.mkdir()
        write_text(self.study / "config.yaml", "mock: false\norder_seed: 7\n")
        self.sid = "S3_private_optimizer_r01"
        self.seed_id = "S1_private_optimizer_r01"
        self.seed = "# Evidence\n\n- Identify the relevant source.\n- State what is uncertain.\n"
        self.revised = "# Evidence\n\n- Identify the relevant source.\n- Explain its significance.\n- State what is uncertain.\n"
        self.unevaluated = "# Brief procedure\n\nRead the source, assess significance, and state a bounded conclusion.\n"
        self._artifact(self.seed_id, "S1", self.seed, "oneshot")
        self._artifact("S0_r01", "S0", "", "baseline")
        directory = self.study / "sessions" / self.sid
        for revision, text in ((0, self.seed), (2, self.revised), (5, self.unevaluated)):
            write_text(directory / f"revisions/r{revision:03d}.md", text)
        candidates = []
        for i, revision, text, utility in ((0, 0, self.seed, .2), (1, 2, self.revised, .8)):
            cid = f"c{i:03d}"
            candidates.append({"candidate_id": cid, "revision": revision, "status": "complete",
                               "summary": {"selection_utility": utility, "n_scored": 6, "coverage": 1.0}})
            write_json(directory / "candidates" / cid / "artifact.json", {
                "artifact_id": f"{self.sid}_{cid}", "candidate_id": cid, "revision": revision,
                "condition": "S3", "optimizer": "private_optimizer", "repetition": 1})
            write_text(directory / "candidates" / cid / "skill.md", text)
        self.state = {"session_id": self.sid, "condition": "S3", "optimizer": "private_optimizer",
                      "repetition": 1, "seed_artifact_id": self.seed_id, "revision": 5,
                      "turn": 5, "status": "complete", "pending": None, "candidates": candidates,
                      "mock": False}
        write_json(directory / "state.json", self.state)
        # c001's higher score must not appear in the best-so-far summary before
        # the evaluate action at turn 4. The final write remains unevaluated.
        events = [
            {"turn": 1, "action": {"action": "read_skill", "args": {}}, "result": {"revision": 0}},
            {"turn": 2, "action": {"action": "write_skill", "args": {}}, "result": {"revision": 2, "changed": True}},
            {"turn": 3, "action": {"action": "inspect_train", "args": {}}, "result": {}},
            {"turn": 4, "action": {"action": "evaluate", "args": {}}, "result": {"candidate_id": "c001", "selection_utility": .8}},
            {"turn": 5, "action": {"action": "write_skill", "args": {}}, "result": {"revision": 5, "changed": True}},
        ]
        self.transcript = directory / "transcript.jsonl"
        write_text(self.transcript, "\n".join(json.dumps(e) for e in events) + "\n")
        write_json(self.study / "selections" / f"{self.sid}.json", {"chosen_candidate_id": "c000"})
        self._artifact(self.sid, "S3", self.seed, "optimized", candidate_id="c000")

    def _artifact(self, aid, condition, text, source, **extra):
        write_json(self.study / "artifacts" / aid / "artifact.json", {
            "artifact_id": aid, "condition": condition,
            "optimizer": None if condition == "S0" else "private_optimizer", "repetition": 1,
            "source": source, "skill_file": "skill.md", **extra})
        write_text(self.study / "artifacts" / aid / "skill.md", text)

    def test_inventory_keeps_unevaluated_revisions_and_native_text_diffs(self):
        result = analyze_skills(self.study)
        inventory = read_csv(result["paths"]["skill_inventory"])
        # 3 artifacts (including S0), 3 revisions, 2 candidates.
        self.assertEqual(len(inventory), 8)
        unevaluated = next(r for r in inventory if r["source_kind"] == "revision" and r["revision"] == "5")
        self.assertEqual(unevaluated["training_status"], "not_evaluated")
        self.assertEqual(unevaluated["evaluated"], "False")
        self.assertEqual(unevaluated["active_at_saved_state"], "True")
        evolution = read_csv(result["paths"]["skill_evolution"])
        self.assertEqual([r["revision"] for r in evolution], ["0", "2", "5"])
        changed = evolution[1]
        self.assertEqual(int(changed["words_added_vs_previous"]), 4)
        self.assertEqual(int(changed["words_deleted_vs_previous"]), 0)
        diff = (self.study / "reports" / changed["diff_vs_previous"]).read_text(encoding="utf-8")
        self.assertIn("+- Explain its significance.", diff)
        self.assertEqual((self.study / unevaluated["skill_file"]).read_text(), self.unevaluated)
        report = Path(result["paths"]["skill_analysis"]).read_text()
        self.assertIn("not validated measures", report)

    def test_iteration_history_distinguishes_active_training_best_and_final_choice(self):
        result = analyze_skills(self.study)
        rows = read_csv(result["paths"]["skill_iterations"])
        self.assertEqual([r["turn"] for r in rows], ["0", "1", "2", "3", "4", "5"])
        self.assertEqual([r["active_revision_after"] for r in rows], ["0", "0", "2", "2", "2", "5"])
        self.assertEqual([r["training_best_so_far_candidate_id"] for r in rows],
                         ["c000", "c000", "c000", "c000", "c001", "c001"])
        self.assertTrue(all(r["eventual_validation_choice"] == "c000" for r in rows))
        self.assertTrue(all(r["active_skill_available"] == "True" for r in rows))

    def test_explicit_snapshot_fields_and_pending_state_are_supported(self):
        events = [json.loads(line) for line in self.transcript.read_text().splitlines()]
        # A failed/malformed action still retains its explicit active revision.
        events.append({"turn": 6, "action": None, "result": {"tool_error": "malformed"},
                       "revision_before": 5, "revision_after": 5,
                       "evaluated_candidate_ids": ["c000", "c001"]})
        write_text(self.transcript, "\n".join(json.dumps(e) for e in events) + "\n")
        self.state.update(turn=7, pending={"response": "pending action"})
        write_json(self.study / "sessions" / self.sid / "state.json", self.state)
        rows = read_csv(analyze_skills(self.study)["paths"]["skill_iterations"])
        self.assertEqual(rows[-2]["action"], "invalid_action")
        self.assertEqual(rows[-2]["active_revision_after"], "5")
        self.assertEqual(rows[-1]["event_kind"], "state_snapshot")
        self.assertEqual(rows[-1]["pending"], "True")

    def test_review_export_preserves_all_unique_texts_and_hides_metadata(self):
        result = export_expert_review(self.study)
        self.assertEqual(result["counts"]["unique_skill_texts"], 3)
        self.assertEqual(result["counts"]["skill_records"], 7)
        reviewers = Path(result["paths"]["reviewers"])
        texts = {p.read_bytes() for p in (reviewers / "skills").glob("*.md")}
        self.assertEqual(texts, {self.seed.encode(), self.revised.encode(), self.unevaluated.encode()})
        for path in reviewers.rglob("*"):
            if path.is_file():
                text = path.read_text(encoding="utf-8-sig")
                self.assertNotIn("private_optimizer", text)
                self.assertNotIn(self.sid, text)
                self.assertNotIn("selection_utility", text)
        ratings = read_csv(result["paths"]["ratings"])
        self.assertEqual(len(ratings), 3)
        for row in ratings:
            self.assertRegex(row["skill_id"], r"^K\d{4}$")
            self.assertTrue(all(row[k] == "" for k in row if k not in {"skill_id", "mock"}))
        catalog = read_csv(result["paths"]["catalog"])
        seed_ids = {r["skill_id"] for r in catalog if (self.study / r["skill_file"]).read_text() == self.seed}
        self.assertEqual(len(seed_ids), 1)
        self.assertGreater(len([r for r in catalog if r["skill_id"] in seed_ids]), 1)
        iteration = read_csv(result["paths"]["iterations"])
        self.assertTrue(all(r["active_review_skill_id"] for r in iteration))

    def test_existing_expert_ratings_are_never_overwritten(self):
        result = export_expert_review(self.study)
        ratings = Path(result["paths"]["ratings"])
        ratings.write_text("Human-entered assessments must survive.\n", encoding="utf-8")
        before = {p: p.read_bytes() for p in Path(result["paths"]["directory"]).rglob("*") if p.is_file()}
        with self.assertRaisesRegex(ValueError, "preserve existing ratings"):
            export_expert_review(self.study)
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_scope_and_mock_labels_do_not_fabricate_scores(self):
        evaluated = export_expert_review(self.study, self.study / "review_evaluated", scope="evaluated")
        self.assertEqual(evaluated["counts"]["unique_skill_texts"], 2)
        final = export_expert_review(self.study, self.study / "review_final", scope="final")
        self.assertEqual(final["counts"]["unique_skill_texts"], 1)
        write_text(self.study / "config.yaml", "mock: true\n")
        mock = export_expert_review(self.study, self.study / "review_mock")
        self.assertTrue(mock["mock"])
        self.assertIn("MOCK / NOT EMPIRICAL RESULTS", Path(mock["paths"]["booklet"]).read_text())
        self.assertTrue(all(row["readability_1_5"] == "" and row["mock"] == "True" for row in read_csv(mock["paths"]["ratings"])))

    def test_counts_are_explicit_textual_properties(self):
        metrics = text_metrics("# Heading\n\n- First step.\n2. Second step.\nParagraph.\n")
        self.assertEqual(metrics["words"], 9)
        self.assertEqual(metrics["headings"], 1)
        self.assertEqual(metrics["list_items"], 2)
        self.assertEqual(metrics["lines"], 5)
        self.assertEqual(metrics["nonempty_lines"], 4)
        self.assertNotIn("readability", metrics)
        self.assertNotIn("density", metrics)

    def test_recovery_report_keeps_rejected_drafts_and_final_normalization(self):
        directory = self.study / "artifacts" / self.seed_id
        first, second = "one two three four five six seven eight", "one two three four five six"
        effective, normalization = truncate_skill(second, 5)
        write_text(directory / "construction_drafts/d000.md", first)
        write_text(directory / "construction_drafts/d001.md", second)
        write_text(directory / "skill.md", effective)
        attempts = [{"attempt": i, "check": measure_skill(text, 5), "finish_reason": "stop",
                     "issue": "overlength", "output_file": f"construction_drafts/d{i:03d}.md",
                     "completion_file": "construction.json" if i == 0 else "construction_repairs/attempt_01.json"}
                    for i, text in enumerate((first, second))]
        write_json(directory / "construction_status.json", {
            "artifact_id": self.seed_id, "condition": "S1", "optimizer": "private_optimizer", "repetition": 1,
            "status": "complete", "attempts": attempts, "repair_calls": 1, "first_pass_valid": False,
            "accepted_attempt": 1, "normalization": normalization,
            "effective_words": len(effective.split()), "effective_skill_file": "skill.md"})
        proposal_dir = self.study / "sessions" / self.sid / "proposals"
        for turn, text, accepted in ((2, self.revised, True), (4, "", False), (5, first, True)):
            _, normalized = truncate_skill(text, 5)
            write_text(proposal_dir / f"p{turn:03d}.md", text)
            write_json(proposal_dir / f"p{turn:03d}.json", {
                "turn": turn, "check": measure_skill(text, 5), "accepted": accepted,
                "effective_revision": turn if accepted else None,
                "normalization": normalized if turn == 5 else None,
                "status": "normalized" if turn == 5 else "accepted" if accepted else "empty",
                "trigger": "terminal" if turn == 5 else None})
        result = analyze_skills(self.study)
        checks = read_csv(result["paths"]["skill_checks"])
        summary = json.loads(Path(result["paths"]["skill_recovery_summary"]).read_text())
        self.assertEqual(len(checks), 5)
        self.assertEqual(summary["counts"]["seed_attempts"], 2)
        self.assertEqual(summary["counts"]["first_pass_failures"], 1)
        self.assertEqual(summary["counts"]["seed_repair_calls"], 1)
        self.assertEqual(summary["counts"]["seed_constructions_truncated"], 1)
        self.assertEqual(summary["counts"]["optimizer_proposals"], 3)
        self.assertEqual(summary["counts"]["optimizer_proposals_truncated"], 1)
        self.assertEqual(summary["selected_truncated_records"], 1)
        rejected = next(r for r in checks if r["source_kind"] == "optimizer_proposal" and r["turn"] == "4")
        self.assertEqual(rejected["accepted"], "False")
        self.assertEqual(rejected["effective_skill_file"], "")
        self.assertEqual(rejected["words"], "0")
        seed_rows = [r for r in checks if r["source_kind"] == "seed_attempt"]
        self.assertEqual(seed_rows[0]["truncated"], "False")
        self.assertEqual(seed_rows[1]["truncated"], "True")
        self.assertEqual(seed_rows[1]["effective_words"], "5")
        self.assertEqual(seed_rows[1]["effective_skill_file"], f"artifacts/{self.seed_id}/skill.md")
        terminal = next(r for r in checks if r["source_kind"] == "optimizer_proposal" and r["turn"] == "5")
        self.assertEqual(terminal["trigger"], "terminal")
        self.assertEqual(terminal["effective_skill_file"], f"sessions/{self.sid}/revisions/r005.md")
        self.assertTrue(all((self.study / r["raw_skill_file"]).is_file() for r in checks))
        rerun = analyze_skills(self.study)
        self.assertEqual(summary, json.loads(Path(rerun["paths"]["skill_recovery_summary"]).read_text()))

    def test_legacy_study_does_not_invent_recovery_outcomes(self):
        result = analyze_skills(self.study)
        checks = read_csv(result["paths"]["skill_checks"])
        summary = json.loads(Path(result["paths"]["skill_recovery_summary"]).read_text())
        self.assertEqual(checks, [])
        self.assertEqual(summary["counts"]["seed_constructions"], 0)
        self.assertEqual(summary["counts"]["first_pass_failures"], 0)
        self.assertIn("legacy studies", " ".join(summary["notes"]))

    def test_construction_repair_usage_is_attributed_to_matching_session(self):
        events = [{"event": "response", "call_id": "repair-1", "attempt": 1,
                   "purpose": "seed_repair", "model_id": "private_optimizer",
                   "metadata": {"artifact_id": self.seed_id},
                   "usage": {"prompt_tokens": 50, "completion_tokens": 10},
                   "cost_usd": 0.01, "cost_source": "reported"}]
        with patch("martial.analysis.read_logs", return_value=iter(events)):
            usage, duplicates = _api_usage(self.study, [self.state])
        self.assertEqual(duplicates, 0)
        self.assertEqual(usage[0]["purpose"], "seed_repair")
        self.assertEqual(usage[0]["phase"], "construction")
        self.assertEqual(usage[0]["session_id"], self.sid)
        self.assertEqual(usage[0]["cost_usd"], 0.01)

    def test_terminal_normalization_history_uses_the_effective_evaluated_revision(self):
        directory = self.study / "sessions" / self.sid
        events = [json.loads(line) for line in self.transcript.read_text().splitlines()]
        events[-1].update(revision_before=2, revision_after=2,
                          result={"tool_error": "Overlong proposal; incumbent preserved", "revision": 2})
        write_text(self.transcript, "\n".join(json.dumps(e) for e in events) + "\n")
        candidate = {"candidate_id": "c002", "revision": 5, "status": "complete",
                     "summary": {"selection_utility": .9, "n_scored": 6, "coverage": 1.0}}
        self.state["candidates"].append(candidate)
        self.state["terminal_evaluation"] = {"candidate_id": "c002", **candidate["summary"]}
        write_json(directory / "candidates/c002/artifact.json", {
            "artifact_id": f"{self.sid}_c002", "candidate_id": "c002", "revision": 5,
            "condition": "S3", "optimizer": "private_optimizer", "repetition": 1})
        write_text(directory / "candidates/c002/skill.md", self.unevaluated)
        for marker_present in (True, False):
            with self.subTest(marker_present=marker_present):
                if marker_present:
                    self.state["terminal_constraint_correction"] = {"revision": 5, "normalized": True}
                else:
                    self.state.pop("terminal_constraint_correction", None)
                write_json(directory / "state.json", self.state)
                rows = read_csv(analyze_skills(self.study)["paths"]["skill_iterations"])
                terminal = rows[-1]
                self.assertEqual(terminal["action"], "terminal_evaluation")
                self.assertEqual(terminal["event_kind"], "coordinator")
                self.assertEqual(terminal["active_revision_after"], "5")
                self.assertEqual(terminal["active_skill_file"], f"sessions/{self.sid}/revisions/r005.md")
                self.assertEqual(terminal["training_best_so_far_candidate_id"], "c002")
                self.assertFalse(any(r["event_kind"] == "state_snapshot" for r in rows))
                if marker_present:
                    normalization = rows[-2]
                    self.assertEqual(normalization["action"], "normalize_skill")
                    self.assertEqual(normalization["revision_before"], "2")
                    self.assertEqual(normalization["active_revision_after"], "5")
                    self.assertEqual(normalization["training_best_so_far_candidate_id"], "c001")
                    self.assertNotIn("c002", normalization["completed_candidates_available"])


if __name__ == "__main__":
    unittest.main()
