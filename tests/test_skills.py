"""Tests for complete skill histories and unbiased, non-destructive review export."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import tempfile
import unittest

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


if __name__ == "__main__":
    unittest.main()
