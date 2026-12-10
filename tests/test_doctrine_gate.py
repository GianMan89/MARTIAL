"""Offline S6 protocol, bounded-correction and interruption checks."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml

from martial.data import PROJECT_ROOT
from martial.doctrine_gate import DoctrineGateError
from martial.experiment import Study, artifact_id, initialize
from martial.util import append_jsonl, read_json, write_json


OPTIMIZER = "deepseek_v4_flash"


class DoctrineGateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "study"
        network = patch("martial.providers.LLMClient.complete", side_effect=AssertionError("No paid calls are permitted"))
        network.start()
        self.addCleanup(network.stop)
        quiet = redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        progress = redirect_stderr(io.StringIO())
        progress.__enter__()
        self.addCleanup(progress.__exit__, None, None, None)
        initialize(self.path, PROJECT_ROOT / "configs/pilot.yaml", overrides={
            "mock": True, "optimizers": [OPTIMIZER], "targets": [OPTIMIZER],
            "repetitions": 1, "max_train_evaluations": 3, "max_optimizer_turns": 60,
            "max_questions_per_case_stage": 1, "test_enabled": True, "pilot_check_enabled": False})
        self.study = self.open_study()
        self.study.seed()
        self.study.config.update(refinement_conditions=["S6"], test_conditions=["S6"])
        self.save_config()
        self.page = self.study.doctrine["pages"][0]
        self.sid = artifact_id("S6", OPTIMIZER, 1)
        self.directory = self.path / "sessions" / self.sid

    def open_study(self):
        study = Study(self.path)
        self.addCleanup(study.close)
        return study

    def save_config(self):
        (self.path / "config.yaml").write_text(yaml.safe_dump(self.study.config), encoding="utf-8")

    def state(self):
        return read_json(self.directory / "state.json")

    def session(self):
        return self.study._new_session(OPTIMIZER, 1, "S6")

    def action(self, state, name, **args):
        state["turn"] += 1
        return self.study.act(state, {"action": name, "args": args})

    def full_read(self, state):
        result = None
        width = self.study.config["max_tool_text_chars"]
        for offset in range(0, len(self.page["text"]), width):
            result = self.action(state, "read_doctrine", pdf_page=self.page["pdf_page"], offset=offset, length=width)
        return result

    def write_args(self, text="# Revised procedure\nCheck the analytical stage before answering."):
        return {"text": text, "cited_doctrine_pages": [self.page["pdf_page"]],
                "doctrine_application": "The cited planning procedure supports an explicit task check; the revision adds that check before answering."}

    def long_text(self):
        return " ".join(f"step_{i}" for i in range(self.study.config["max_skill_words"] + 80))

    def transcript(self):
        return [json.loads(line) for line in (self.directory / "transcript.jsonl").read_text(encoding="utf-8").splitlines()]

    def two_actions(self, write_args=None):
        # The bundled first page is shorter than the configured single-read cap.
        self.assertLessEqual(len(self.page["text"]), self.study.config["max_tool_text_chars"])
        return [
            {"action": "read_doctrine", "args": {"pdf_page": self.page["pdf_page"]}},
            {"action": "write_skill", "args": write_args or self.write_args()},
        ]

    def test_declared_sessions_and_artifacts_control_the_followup(self):
        self.assertEqual(self.study.expected_sessions(), [self.sid])
        self.assertEqual(self.study.expected_artifacts(), [self.sid])
        self.assertEqual(self.study.estimate()["initial_seed_calls"], 0)
        self.assertEqual(self.study.estimate()["sessions"], 1)
        self.assertEqual(self.study.estimate()["nominal_test_cells"], 1)
        with self.assertRaisesRegex(ValueError, "declared refinement"):
            self.study.optimize(conditions=["S4"])
        with self.assertRaisesRegex(ValueError, "every planned"):
            self.study.select()
        with self.assertRaisesRegex(ValueError, "frozen S2"):
            self.study.seed()
        self.study.optimize()
        self.assertEqual(self.state()["condition"], "S6")
        self.assertFalse((self.path / "sessions" / artifact_id("S4", OPTIMIZER, 1)).exists())

    def test_s6_inherits_exact_s2_and_appends_only_the_extra_instruction(self):
        state = self.session()
        seed = self.path / "artifacts" / artifact_id("S2", OPTIMIZER, 1) / "skill.md"
        self.assertEqual((self.directory / "revisions/r000.md").read_bytes(), seed.read_bytes())
        self.assertEqual(state["seed_artifact_id"], artifact_id("S2", OPTIMIZER, 1))
        self.assertEqual(state["messages"][0]["content"], self.study.prompt("optimizer_system.txt") + "\n\n" + self.study.prompt("optimizer_doctrine_required.txt"))
        self.assertIn("Doctrine access: enabled", state["messages"][1]["content"])

    def test_no_read_and_search_only_writes_are_rejected(self):
        state = self.session()
        first = self.action(state, "write_skill", **self.write_args())
        self.assertIn("tool_error", first)
        self.action(state, "search_doctrine", query="mission analysis")
        second = self.action(state, "write_skill", **self.write_args())
        self.assertIn("tool_error", second)
        self.assertEqual(state["revision"], 0)
        self.assertFalse(list((self.directory / "proposals").glob("*.md")))
        self.assertEqual(state["doctrine_gate"]["last_write_turn"], 3)

    def test_successful_full_read_authorizes_one_text_bound_write(self):
        state = self.session()
        read = self.full_read(state)
        self.assertEqual(read["doctrine_gate"]["complete_fresh_pages"], [self.page["pdf_page"]])
        accepted = self.action(state, "write_skill", **self.write_args())
        self.assertTrue(accepted["changed"])
        proposal = read_json(self.directory / "proposals" / f"p{state['turn']:03d}.json")
        receipt = proposal["doctrine_gate"]
        self.assertTrue(receipt["compliant"])
        self.assertEqual(receipt["source_spans"][0]["text"], self.page["text"])
        self.assertEqual(receipt["doctrine_application"], self.write_args()["doctrine_application"])
        self.assertEqual(receipt["proposal_text"], self.write_args()["text"])
        self.assertEqual(state["doctrine_gate"]["complete_fresh_pages"], [])
        with self.assertRaisesRegex(DoctrineGateError, "text differs"):
            self.study._accept_proposal(state, proposal, "Different replacement")

    def test_stale_read_cannot_authorize_a_second_revision(self):
        state = self.session()
        self.full_read(state)
        self.action(state, "write_skill", **self.write_args())
        revision = state["revision"]
        result = self.action(state, "write_skill", **self.write_args("Different procedure"))
        self.assertIn("tool_error", result)
        self.assertEqual(state["revision"], revision)
        self.full_read(state)
        self.assertTrue(self.action(state, "write_skill", **self.write_args("Different procedure"))["changed"])

    def test_partial_empty_missing_and_out_of_range_reads_do_not_qualify(self):
        state = self.session()
        self.action(state, "read_doctrine", pdf_page=self.page["pdf_page"], length=10)
        self.assertIn("tool_error", self.action(state, "write_skill", **self.write_args()))
        empty = self.action(state, "read_doctrine", pdf_page=self.page["pdf_page"], offset=len(self.page["text"]) + 10)
        self.assertFalse(empty["doctrine_gate"]["successful_nonempty_read"])
        self.assertIn("tool_error", self.action(state, "write_skill", **self.write_args()))
        for args in ({}, {"pdf_page": -1}, {"pdf_page": []}, {"pdf_page": self.page["pdf_page"], "offset": -1}):
            with self.subTest(args=args), self.assertRaises((ValueError, KeyError)):
                self.action(state, "read_doctrine", **args)
            self.assertIn("tool_error", self.action(state, "write_skill", **self.write_args()))
        self.assertEqual(state["revision"], 0)

    def test_empty_authorized_page_cannot_supply_a_receipt(self):
        state = self.session()
        self.page["text"] = "   \n"
        result = self.action(state, "read_doctrine", pdf_page=self.page["pdf_page"])
        self.assertFalse(result["doctrine_gate"]["successful_nonempty_read"])
        self.assertIn("tool_error", self.action(state, "write_skill", **self.write_args()))

    def test_multiple_fresh_slices_can_cover_one_page_but_gaps_cannot(self):
        state = self.session()
        split = len(self.page["text"]) // 2
        self.action(state, "read_doctrine", pdf_page=self.page["pdf_page"], length=split)
        partial = self.action(state, "read_doctrine", pdf_page=self.page["pdf_page"], offset=split + 1)
        self.assertEqual(partial["doctrine_gate"]["complete_fresh_pages"], [])
        completed = self.action(state, "read_doctrine", pdf_page=self.page["pdf_page"], offset=max(0, split - 5), length=11)
        self.assertEqual(completed["doctrine_gate"]["complete_fresh_pages"], [self.page["pdf_page"]])
        self.assertTrue(self.action(state, "write_skill", **self.write_args())["changed"])

    def test_missing_citation_or_application_consumes_the_window(self):
        state = self.session()
        for missing in ("cited_doctrine_pages", "doctrine_application", "text"):
            self.full_read(state)
            args = self.write_args()
            del args[missing]
            self.assertIn("tool_error", self.action(state, "write_skill", **args))
            self.assertIn("tool_error", self.action(state, "write_skill", **self.write_args()))
        self.assertEqual(state["revision"], 0)

    def test_all_citations_must_be_authorized_fresh_full_pages(self):
        state = self.session()
        for pages in ([self.page["pdf_page"], -1], [self.page["pdf_page"], self.page["pdf_page"]], [True]):
            self.full_read(state)
            args = {**self.write_args(), "cited_doctrine_pages": pages}
            self.assertIn("tool_error", self.action(state, "write_skill", **args))
        self.full_read(state)
        args = {**self.write_args(), "doctrine_application": "reason " * 121}
        self.assertIn("tool_error", self.action(state, "write_skill", **args))

    def test_noop_and_empty_writes_consume_the_read_window(self):
        state = self.session()
        seed = (self.directory / "revisions/r000.md").read_text(encoding="utf-8")
        self.full_read(state)
        result = self.action(state, "write_skill", **self.write_args(seed))
        self.assertFalse(result["changed"])
        self.assertEqual(state["revision"], 0)
        self.assertIn("tool_error", self.action(state, "write_skill", **self.write_args()))
        self.full_read(state)
        self.assertIn("tool_error", self.action(state, "write_skill", **self.write_args("")))
        self.assertIn("tool_error", self.action(state, "write_skill", **self.write_args()))
        self.assertEqual(state["revision"], 0)

    def test_length_corrections_need_new_reads_and_use_existing_two_attempt_limit(self):
        state = self.session()
        self.full_read(state)
        result = self.action(state, "write_skill", **self.write_args(self.long_text()))
        self.assertEqual(result["length_corrections_remaining"], 2)
        self.assertIn("read a complete authorized doctrine page again", result["instruction"])
        self.assertIn("tool_error", self.action(state, "write_skill", **self.write_args(self.long_text())))
        self.assertEqual(state["length_rejections"], 1)
        self.full_read(state)
        result = self.action(state, "write_skill", **self.write_args(self.long_text()))
        self.assertEqual(result["length_corrections_remaining"], 1)
        self.full_read(state)
        result = self.action(state, "write_skill", **self.write_args(self.long_text()))
        self.assertTrue(result["normalized"])
        self.assertLessEqual(result["skill_words"], self.study.config["max_skill_words"])
        self.assertIsNone(state["pending_skill"])

    def test_terminal_overlength_normalization_uses_its_original_authorized_receipt(self):
        self.study.config["max_optimizer_turns"] = 2
        self.save_config()
        with patch.object(self.study, "_mock_action", side_effect=self.two_actions(self.write_args(self.long_text()))):
            self.study.optimize()
        state = self.state()
        self.assertEqual(state["turn"], 2)
        self.assertEqual(state["status"], "complete")
        self.assertEqual(state["stop_reason"], "action_budget")
        self.assertEqual(len(state["candidates"]), 2)
        self.assertTrue(state["terminal_constraint_correction"]["normalized"])
        proposal = read_json(self.directory / "proposals/p002.json")
        self.assertEqual(proposal["trigger"], "terminal")
        self.assertTrue(proposal["doctrine_gate"]["compliant"])
        resumed = self.open_study()
        with patch.object(resumed, "_complete", side_effect=AssertionError("No calls after completion")) as complete:
            resumed.optimize()
            complete.assert_not_called()

    def test_terminal_draft_without_gate_cannot_be_accepted(self):
        state = self.session()
        self.study._candidate(state, trigger="seed")
        self.full_read(state)
        self.action(state, "write_skill", **self.write_args(self.long_text()))
        proposal_path = self.directory / "proposals" / f"p{state['turn']:03d}.json"
        proposal = read_json(proposal_path)
        proposal.pop("doctrine_gate")
        write_json(proposal_path, proposal)
        state["stop_reason"] = "action_budget"
        self.study._finish_session(state)
        self.assertEqual(state["revision"], 0)
        self.assertEqual(len(state["candidates"]), 1)
        self.assertEqual(read_json(proposal_path)["status"], "not_applied_doctrine_gate")

    def test_changed_pending_text_and_missing_source_receipts_fail_closed(self):
        state = self.session()
        self.full_read(state)
        self.action(state, "write_skill", **self.write_args(self.long_text()))
        proposal = read_json(self.directory / "proposals" / f"p{state['turn']:03d}.json")
        with self.assertRaisesRegex(DoctrineGateError, "text differs"):
            self.study._accept_proposal(state, proposal, "different " * 1500, normalize=True)
        (self.directory / proposal["doctrine_gate"]["read_receipts"][0]).unlink()
        with self.assertRaisesRegex(DoctrineGateError, "evidence"):
            self.study._accept_proposal(state, proposal, self.long_text(), normalize=True)
        self.assertEqual(state["revision"], 0)

    def test_read_and_overlength_gate_state_survive_transcript_checkpoint_gap(self):
        self.study.config["max_optimizer_turns"] = 2
        self.save_config()
        save = self.study._save_state

        def interrupt(state):
            if state["turn"] == 1 and state.get("pending") is None and (self.directory / "transcript.jsonl").exists():
                raise RuntimeError("read append checkpoint gap")
            save(state)

        with patch.object(self.study, "_mock_action", return_value=self.two_actions()[0]), \
                patch.object(self.study, "_save_state", side_effect=interrupt), \
                self.assertRaisesRegex(RuntimeError, "read append"):
            self.study.optimize()
        resumed = self.open_study()
        save = resumed._save_state

        def interrupt_write(state):
            if state["turn"] == 2 and state.get("pending") is None:
                raise RuntimeError("write append checkpoint gap")
            save(state)

        with patch.object(resumed, "_mock_action", return_value=self.two_actions(self.write_args(self.long_text()))[1]), \
                patch.object(resumed, "_save_state", side_effect=interrupt_write), \
                self.assertRaisesRegex(RuntimeError, "write append"):
            resumed.optimize()
        before = (self.directory / "transcript.jsonl").read_bytes()
        final = self.open_study()
        with patch.object(final, "_complete", side_effect=AssertionError("No remaining action turn")):
            final.optimize()
        state = self.state()
        self.assertEqual(state["status"], "complete")
        self.assertEqual(state["doctrine_gate"]["last_write_turn"], 2)
        self.assertEqual(state["doctrine_compliance"]["compliant_submissions"], 1)
        self.assertEqual(len(state["candidates"]), 2)
        self.assertEqual((self.directory / "transcript.jsonl").read_bytes(), before)
        events = self.transcript()
        self.assertEqual(events[0]["constraint_state"]["doctrine_gate"]["complete_fresh_pages"], [self.page["pdf_page"]])
        self.assertEqual(events[1]["constraint_state"]["doctrine_gate"]["last_write_turn"], 2)
        audit = [json.loads(line) for line in (self.directory / "retrieval_audit.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([e["event_id"] for e in audit], ["read:001", "write:002"])

    def test_submission_receipt_is_idempotent_before_transcript_append(self):
        state = self.session()
        self.full_read(state)
        state["turn"] += 1
        before = deepcopy(state)
        action = {"action": "write_skill", "args": self.write_args(self.long_text())}
        first = self.study.act(state, action)
        second = self.study.act(before, action)
        self.assertEqual(first, second)
        self.assertEqual(state["length_rejections"], 1)
        self.assertEqual(before["length_rejections"], 1)
        lines = (self.directory / "retrieval_audit.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)

    def test_resume_reuses_saved_receipt_before_write_transcript_append(self):
        self.study.config["max_optimizer_turns"] = 2
        self.save_config()

        def interrupt(path, event):
            if Path(path).name == "transcript.jsonl" and event["turn"] == 2:
                raise RuntimeError("receipt exists before write event")
            append_jsonl(path, event)

        with patch.object(self.study, "_mock_action", side_effect=self.two_actions(self.write_args(self.long_text()))), \
                patch("martial.experiment.append_jsonl", side_effect=interrupt), \
                self.assertRaisesRegex(RuntimeError, "receipt exists"):
            self.study.optimize()
        state = self.state()
        self.assertEqual(state["turn"], 2)
        self.assertIsNotNone(state["pending"])
        self.assertEqual(state["doctrine_gate"]["last_write_turn"], 0)
        self.assertTrue((self.directory / "doctrine_writes/w002.json").is_file())
        resumed = self.open_study()
        with patch.object(resumed, "_complete", side_effect=AssertionError("Reuse the saved action response")):
            resumed.optimize()
        state = self.state()
        self.assertEqual(state["status"], "complete")
        self.assertEqual(state["turn"], 2)
        self.assertEqual(len(self.transcript()), 2)
        self.assertEqual(state["doctrine_compliance"]["submitted_writes"], 1)
        self.assertEqual(state["doctrine_compliance"]["compliant_submissions"], 1)
        self.assertEqual(len(state["candidates"]), 2)

    def test_s6_only_test_plan_never_silently_evaluates_s2_seed(self):
        with patch.object(self.study, "_mock_action", return_value={"action": "finish", "args": {}}):
            self.study.optimize()
        self.study.select()
        selected, _ = self.study.artifact(self.sid)
        self.assertEqual(selected["reuse_seed"], artifact_id("S2", OPTIMIZER, 1))
        self.assertEqual(self.study.evaluate()["test_cells"], 1)
        self.assertEqual([p.name for p in (self.path / "evaluations/test").iterdir()], [self.sid])
        self.assertEqual(len(read_json(self.path / "test_plan.json")["cells"]), 1)

    def test_s4_keeps_its_prompt_and_optional_retrieval_behavior(self):
        self.study.config["refinement_conditions"] = ["S4", "S6"]
        state = self.study._new_session(OPTIMIZER, 1, "S4")
        self.assertEqual(state["messages"][0]["content"], self.study.prompt("optimizer_system.txt"))
        result = self.action(state, "write_skill", text="S4 can still revise without doctrine retrieval.")
        self.assertTrue(result["changed"])
        self.assertNotIn("doctrine_gate", state)
        self.assertNotIn("doctrine_gate", result)
        directory = self.path / "sessions" / state["session_id"]
        self.assertFalse((directory / "retrieval_audit.jsonl").exists())

    def test_configuration_rejects_invalid_condition_declarations(self):
        for key, values in (("refinement_conditions", []), ("refinement_conditions", ["S2"]),
                            ("refinement_conditions", ["S6", "S6"]), ("test_conditions", ["S7"]),
                            ("test_conditions", "S6")):
            with self.subTest(key=key, values=values):
                original = self.study.config[key]
                self.study.config[key] = values
                with self.assertRaisesRegex(ValueError, key):
                    self.study.preflight()
                self.study.config[key] = original


if __name__ == "__main__":
    unittest.main()
