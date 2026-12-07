"""Offline checks for bounded skill repair, normalization and pilot recovery.

No paid API is used: scripted completions exercise the same persisted seed
workflow, and optimizer tests use the existing mock evaluator.
"""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml

from martial import experiment
from martial.data import PROJECT_ROOT
from martial.experiment import Study, artifact_id, initialize
from martial.providers import Completion
from martial.util import completion_metadata, read_json, write_json


OPTIMIZER = "deepseek_v4_flash"
GOOD_SKILL = "# Procedure\n\nRead the question. Check the supplied evidence. State its limitations."


def long_skill(label="draft"):
    return "# Procedure\n\n" + " ".join(f"{label}{i}" for i in range(1230)) + ".\n"


def completion(text, finish="stop", call_id="fixture"):
    return Completion(text=text, usage={"completion_tokens": 4096 if finish == "length" else 100},
                      cost_usd=0.0, response_id=call_id, model="fixture-model",
                      provider="fixture-provider", finish_reason=finish,
                      raw={"fixture": True, "text": text}, cost_source="reported", call_id=call_id)


class SkillRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.path = self.root / "study"
        network = patch("martial.providers.LLMClient.complete",
                        side_effect=AssertionError("A recovery test must not call the network"))
        network.start()
        self.addCleanup(network.stop)
        for redirect in (redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO())):
            redirect.__enter__()
            self.addCleanup(redirect.__exit__, None, None, None)
        initialize(self.path, PROJECT_ROOT / "configs/pilot.yaml", overrides={
            "mock": True, "test_enabled": False, "pilot_check_enabled": True,
            "optimizers": [OPTIMIZER], "targets": [OPTIMIZER], "repetitions": 1,
            "max_train_evaluations": 2, "max_questions_per_case_stage": 1,
            "max_optimizer_turns": 8, "skill_length_policy": "feedback_v1",
            "skill_repair_attempts": 2, "skill_repair_max_output_tokens": 8192,
        })
        self.study = self.open_study()
        self.aid = artifact_id("S2", OPTIMIZER, 1)
        self.directory = self.path / "artifacts" / self.aid

    def open_study(self):
        study = Study(self.path, concurrency=1)
        self.addCleanup(study.close)
        return study

    def scripted_seed(self, outputs):
        """Script the S2 construction; S1 receives an ordinary valid skill."""
        outputs = iter(outputs)
        calls = []

        def respond(model, messages, purpose, metadata, mock_text, **kwargs):
            if metadata.get("artifact_id") != self.aid:
                return completion(GOOD_SKILL, call_id="other-seed")
            calls.append({"messages": deepcopy(messages), "purpose": purpose,
                          "metadata": deepcopy(metadata), **kwargs})
            text, finish = next(outputs)
            return completion(text, finish, f"s2-{len(calls)}")

        with patch.object(self.study, "_complete", side_effect=respond):
            self.study.seed()
        return calls

    def snapshot(self, directory=None):
        directory = directory or self.path
        return {str(p.relative_to(directory)): p.read_bytes()
                for p in directory.rglob("*") if p.is_file()}

    def legacy_configuration(self):
        config_path = self.path / "config.yaml"
        config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        for key in ("skill_length_policy", "skill_repair_attempts", "skill_repair_max_output_tokens"):
            config.pop(key, None)
        config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
        return config

    def test_overlength_receives_count_feedback_and_first_valid_repair_is_retained(self):
        original = long_skill()
        calls = self.scripted_seed([(original, "stop"), (GOOD_SKILL, "stop")])
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.study.artifact(self.aid)[1].strip(), GOOD_SKILL)
        self.assertEqual(read_json(self.directory / "construction.json")["output"], original)
        self.assertTrue((self.directory / "construction_status.json").is_file())
        self.assertEqual(len(list((self.directory / "construction_repairs").glob("*.json"))), 1)
        repair_context = "\n".join(m["content"] for m in calls[1]["messages"])
        self.assertIn(str(len(original.split())), repair_context)
        self.assertIn("1200", repair_context.replace(",", ""))
        self.assertNotIn("initial_training_result", repair_context)
        self.assertFalse((self.path / "evaluations").exists())
        self.assertEqual(calls[1].get("max_tokens"), 8192)

    def test_completed_seed_and_repair_are_never_resampled_on_resume(self):
        self.scripted_seed([(long_skill(), "stop"), (GOOD_SKILL, "stop")])
        before = self.snapshot()
        resumed = self.open_study()
        with patch.object(resumed, "_complete", side_effect=AssertionError("Completed construction must be reused")):
            resumed.seed()
        self.assertEqual(self.snapshot(), before)

    def test_saved_repair_is_reused_after_interruption_before_acceptance(self):
        target_calls = []

        def respond(model, messages, purpose, metadata, mock_text, **kwargs):
            if metadata.get("artifact_id") != self.aid:
                return completion(GOOD_SKILL, call_id="other-seed")
            target_calls.append(purpose)
            return completion(long_skill() if len(target_calls) == 1 else GOOD_SKILL,
                              call_id=f"target-{len(target_calls)}")

        original_write = experiment.write_json

        def interrupt_after_repair_save(path, value):
            original_write(path, value)
            if Path(path).parent.name == "construction_repairs":
                raise RuntimeError("interrupted after persisted correction")

        with patch.object(self.study, "_complete", side_effect=respond), \
                patch("martial.experiment.write_json", side_effect=interrupt_after_repair_save):
            with self.assertRaisesRegex(RuntimeError, "persisted correction"):
                self.study.seed()
        self.assertEqual(len(target_calls), 2)
        repair_files = list((self.directory / "construction_repairs").glob("*.json"))
        self.assertEqual(len(repair_files), 1)
        saved = {p: p.read_bytes() for p in repair_files}

        def no_repeated_target(model, messages, purpose, metadata, mock_text, **kwargs):
            if metadata.get("artifact_id") == self.aid:
                raise AssertionError("Saved correction must not be regenerated")
            return completion(GOOD_SKILL, call_id="other-seed")

        resumed = self.open_study()
        with patch.object(resumed, "_complete", side_effect=no_repeated_target):
            resumed.seed()
        self.assertEqual(self.study.artifact(self.aid)[1].strip(), GOOD_SKILL)
        self.assertEqual({p: p.read_bytes() for p in repair_files}, saved)

    def test_empty_token_exhaustion_uses_bounded_repair_instead_of_length_truncation(self):
        calls = self.scripted_seed([("", "length"), (GOOD_SKILL, "stop")])
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.study.artifact(self.aid)[1].strip(), GOOD_SKILL)
        original = read_json(self.directory / "construction.json")
        self.assertEqual(original["output"], "")
        self.assertEqual(original["completion"]["finish_reason"], "length")
        feedback = "\n".join(m["content"] for m in calls[1]["messages"])
        self.assertTrue("empty" in feedback.lower() or "0 words" in feedback.lower())
        self.assertEqual(calls[1].get("max_tokens"), 8192)

    def test_two_failed_repairs_end_in_logged_cap_of_latest_usable_draft(self):
        originals = [long_skill(f"attempt{n}_") for n in range(3)]
        calls = self.scripted_seed([(text, "stop") for text in originals])
        self.assertEqual(len(calls), 3)
        meta, effective = self.study.artifact(self.aid)
        self.assertGreater(len(effective.split()), 0)
        self.assertLessEqual(len(effective.split()), 1200)
        self.assertEqual(meta["skill_words"], len(effective.split()))
        self.assertTrue(originals[-1].strip().startswith(effective.strip()))
        self.assertIn("\n\n", effective)
        self.assertEqual(read_json(self.directory / "construction.json")["output"], originals[0])
        self.assertEqual(len(list((self.directory / "construction_repairs").glob("*.json"))), 2)
        draft_texts = {p.read_text(encoding="utf-8").strip()
                       for p in (self.directory / "construction_drafts").glob("*.md")}
        self.assertTrue({text.strip() for text in originals} <= draft_texts)
        status = json.dumps(read_json(self.directory / "construction_status.json"))
        self.assertIn("truncat", status.lower())
        before = self.snapshot()
        resumed = self.open_study()
        with patch.object(resumed, "_complete", side_effect=AssertionError("No fourth construction call")) as paid:
            resumed.seed()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(paid.call_count, 0)

    def test_exhausted_empty_construction_cannot_become_an_empty_success_or_gain_retries(self):
        calls = []

        def empty_response(model, messages, purpose, metadata, mock_text, **kwargs):
            if metadata.get("artifact_id") != self.aid:
                return completion(GOOD_SKILL, call_id="other-seed")
            calls.append(purpose)
            return completion("", "length", f"empty-{len(calls)}")

        with patch.object(self.study, "_complete", side_effect=empty_response):
            try:
                self.study.seed()
            except RuntimeError:
                pass  # A terminal failed branch may be returned or raised.
        self.assertEqual(len(calls), 3)
        self.assertFalse((self.directory / "artifact.json").exists())
        self.assertTrue((self.directory / "construction_status.json").exists())
        resumed = self.open_study()
        with patch.object(resumed, "_complete", side_effect=empty_response):
            try:
                resumed.seed()
            except RuntimeError:
                pass
        self.assertEqual(len(calls), 3)
        self.assertFalse((self.directory / "artifact.json").exists())

    def test_preexisting_failed_raw_construction_is_not_overwritten(self):
        original = completion(long_skill(), call_id="historical-call")
        record = {"messages": [{"role": "system", "content": "Original saved request"}],
                  "output": original.text, "completion": completion_metadata(original),
                  "mock": True, "created_utc": "2026-12-07 00:00:00 UTC"}
        write_json(self.directory / "construction.json", record)
        before = (self.directory / "construction.json").read_bytes()
        calls = self.scripted_seed([(GOOD_SKILL, "stop")])
        self.assertEqual(len(calls), 1)
        self.assertEqual((self.directory / "construction.json").read_bytes(), before)
        self.assertEqual(self.study.artifact(self.aid)[1].strip(), GOOD_SKILL)

    def test_measuring_draft_does_not_change_active_skill(self):
        self.study.seed()
        state = self.study._new_session(OPTIMIZER, 1, "S3")
        before = deepcopy(state)
        result = self.study.act(state, {"action": "measure_skill", "args": {"text": long_skill()}})
        self.assertEqual(result["words"], len(long_skill().split()))
        self.assertFalse(result["within_limit"])
        self.assertIn("estimate", result["token_count_method"])
        self.assertEqual(state, before)

    def test_valid_write_clears_older_overlength_proposal(self):
        self.study.seed()
        state = self.study._new_session(OPTIMIZER, 1, "S3")
        directory = self.path / "sessions" / state["session_id"]
        incumbent = (directory / "revisions/r000.md").read_bytes()
        self.study._candidate(state, trigger="seed")
        state["turn"] = 1
        self.study.act(state, {"action": "write_skill", "args": {"text": long_skill()}})
        self.assertEqual(state["revision"], 0)
        self.assertEqual((directory / "revisions/r000.md").read_bytes(), incumbent)
        state["turn"] = 2
        accepted = "# Revised procedure\n\nCheck the requested stage before answering."
        self.study.act(state, {"action": "write_skill", "args": {"text": accepted}})
        state["stop_reason"] = "agent_finish"
        self.study._finish_session(state)
        active = (directory / f"revisions/r{state['revision']:03d}.md").read_text(encoding="utf-8")
        self.assertEqual(active.strip(), accepted)
        self.assertEqual(len(state["candidates"]), 2)
        self.assertEqual(state["status"], "complete")

    def test_last_turn_overlength_draft_is_capped_and_evaluated_within_budget(self):
        self.study.seed()
        self.study.config["max_optimizer_turns"] = 1
        action = {"action": "write_skill", "args": {"text": long_skill()}}
        with patch.object(self.study, "_mock_action", return_value=action):
            self.study.optimize(conditions=["S3"])
        sid = artifact_id("S3", OPTIMIZER, 1)
        directory = self.path / "sessions" / sid
        state = read_json(directory / "state.json")
        self.assertEqual(state["turn"], 1)
        self.assertEqual(state["status"], "complete")
        self.assertEqual(len(state["candidates"]), 2)
        self.assertEqual(state["distinct_revised_evaluations"], 1)
        effective = (directory / f"revisions/r{state['revision']:03d}.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(effective.split()), 1200)
        self.assertTrue(long_skill().strip().startswith(effective.strip()))
        before = self.snapshot()
        resumed = self.open_study()
        with patch.object(resumed, "_complete", side_effect=AssertionError("Finished session cannot resample")):
            resumed.optimize(conditions=["S3"])
        self.assertEqual(self.snapshot(), before)

    def test_pending_overlength_draft_cannot_expand_exhausted_evaluation_budget(self):
        self.study.seed()
        self.study.config["max_train_evaluations"] = 1
        state = self.study._new_session(OPTIMIZER, 1, "S3")
        self.study._candidate(state, trigger="seed")
        state["turn"] = 1
        self.study.act(state, {"action": "write_skill", "args": {"text": long_skill()}})
        state["stop_reason"] = "evaluation_budget"
        with patch.object(self.study, "_evaluate", side_effect=AssertionError("No evaluation slot remains")):
            self.study._finish_session(state)
        self.assertEqual(len(state["candidates"]), 1)
        self.assertEqual(state["candidates"][0]["revision"], 0)
        self.assertEqual(state["distinct_revised_evaluations"], 0)

    def test_three_invalid_action_envelopes_stop_with_the_existing_evaluated_seed(self):
        self.study.seed()
        responses = iter([
            completion("This is not a JSON action.", call_id="bad-1"),
            completion('{"action": "write_skill", "args":', "length", "bad-2"),
            completion('{"action": "write_skill", "args":', "length", "bad-3"),
        ])
        calls = []

        def respond(model, messages, purpose, metadata, mock_text, **kwargs):
            calls.append(kwargs.get("max_tokens"))
            return next(responses)

        with patch.object(self.study, "_complete", side_effect=respond):
            self.study.optimize(conditions=["S3"])
        sid = artifact_id("S3", OPTIMIZER, 1)
        directory = self.path / "sessions" / sid
        state = read_json(directory / "state.json")
        self.assertEqual(state["turn"], 3)
        self.assertEqual(state["stop_reason"], "invalid_action_allowance")
        self.assertEqual(state["status"], "complete")
        self.assertEqual(state["optimization_outcome"], "seed_only")
        self.assertEqual(state["distinct_revised_evaluations"], 0)
        self.assertEqual(len(state["candidates"]), 1)
        self.assertEqual(state["candidates"][0]["revision"], 0)
        self.assertEqual([p.name for p in (directory / "revisions").glob("*.md")], ["r000.md"])
        self.assertEqual(calls, [4096, 4096, 8192])
        self.assertFalse(list((directory / "proposals").glob("*.md")))

    def test_output_token_recovery_is_one_next_turn_within_the_action_budget(self):
        self.study.seed()
        self.study.config["max_optimizer_turns"] = 3
        responses = iter([
            completion('{"action": "read_skill", "args": {}}', "length", "limited"),
            completion('{"action": "read_skill", "args": {}}', call_id="corrected"),
            completion('{"action": "finish", "args": {}}', call_id="finished"),
        ])
        calls = []

        def respond(model, messages, purpose, metadata, mock_text, **kwargs):
            calls.append(kwargs.get("max_tokens"))
            return next(responses)

        with patch.object(self.study, "_complete", side_effect=respond):
            self.study.optimize(conditions=["S3"])
        directory = self.path / "sessions" / artifact_id("S3", OPTIMIZER, 1)
        state = read_json(directory / "state.json")
        self.assertEqual(calls, [4096, 8192, 4096])
        self.assertEqual(state["turn"], 3)
        self.assertEqual(state["stop_reason"], "agent_finish")
        self.assertEqual(len(state["candidates"]), 1)
        self.assertEqual(state["distinct_revised_evaluations"], 0)
        events = [json.loads(line) for line in (directory / "transcript.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(events), 3)
        self.assertTrue(events[0]["result"]["tool_error"])
        self.assertEqual(events[-1]["result"]["budget"]["actions_remaining"], 0)

    def test_overlength_pending_state_survives_interruption_after_transcript_append(self):
        self.study.seed()
        # Persist the one-turn budget because the test resumes a fresh Study.
        self.study.config["max_optimizer_turns"] = 1
        (self.path / "config.yaml").write_text(yaml.safe_dump(self.study.config), encoding="utf-8")
        action = {"action": "write_skill", "args": {"text": long_skill("pending_")}}
        save = self.study._save_state

        def interrupt_after_append(state):
            transcript = self.path / "sessions" / state["session_id"] / "transcript.jsonl"
            if state["turn"] == 1 and state.get("pending") is None and transcript.exists():
                raise RuntimeError("interrupted after overlength transcript append")
            save(state)

        with patch.object(self.study, "_mock_action", return_value=action), \
                patch.object(self.study, "_save_state", side_effect=interrupt_after_append):
            with self.assertRaisesRegex(RuntimeError, "overlength transcript"):
                self.study.optimize(conditions=["S3"])
        directory = self.path / "sessions" / artifact_id("S3", OPTIMIZER, 1)
        before_transcript = (directory / "transcript.jsonl").read_bytes()
        proposal = directory / "proposals/p001.md"
        self.assertEqual(proposal.read_text(encoding="utf-8").strip(), action["args"]["text"].strip())
        resumed = self.open_study()
        with patch.object(resumed, "_complete", side_effect=AssertionError("No additional optimizer turn is permitted")):
            resumed.optimize(conditions=["S3"])
        state = read_json(directory / "state.json")
        self.assertEqual(state["status"], "complete")
        self.assertEqual(state["turn"], 1)
        self.assertEqual(len(state["candidates"]), 2)
        self.assertEqual(state["distinct_revised_evaluations"], 1)
        self.assertEqual((directory / "transcript.jsonl").read_bytes(), before_transcript)
        effective = (directory / f"revisions/r{state['revision']:03d}.md").read_text(encoding="utf-8")
        self.assertTrue(action["args"]["text"].strip().startswith(effective.strip()))
        self.assertLessEqual(len(effective.split()), 1200)
        self.assertEqual(proposal.read_text(encoding="utf-8").strip(), action["args"]["text"].strip())

    def test_recover_pilot_preserves_source_inputs_and_successful_seed_without_calls(self):
        self.study.seed()
        self.legacy_configuration()
        before = self.snapshot()
        destination = self.root / "recovered"
        with patch.object(Study, "_complete", side_effect=AssertionError("Recovery must be offline")):
            result = experiment.recover_pilot(self.path, destination)
        self.assertEqual(Path(result), destination)
        self.assertEqual(self.snapshot(), before)
        for relative in ("split.json", "models.yaml", "inputs/doctrine/pages.json",
                         "inputs/data/model_input/packets/C1.md", "logs/mock.jsonl"):
            self.assertEqual((destination / relative).read_bytes(), (self.path / relative).read_bytes())
        self.assertEqual((destination / "artifacts" / self.aid / "skill.md").read_bytes(),
                         (self.directory / "skill.md").read_bytes())
        new_config = yaml.safe_load((destination / "config.yaml").read_text(encoding="utf-8"))
        self.assertEqual(new_config["skill_length_policy"], "feedback_v1")
        self.assertEqual(new_config["skill_repair_attempts"], 2)
        self.assertFalse(new_config["test_enabled"])
        self.assertFalse((destination / "evaluations").exists())
        with self.assertRaises((ValueError, FileExistsError)):
            experiment.recover_pilot(self.path, destination)

    def test_recover_pilot_refuses_started_optimization_or_evaluation(self):
        self.legacy_configuration()
        for relative in ("sessions/a/state.json", "evaluations/train/a/answers/q.json", "selections/a.json"):
            marker = self.path / relative
            write_json(marker, {"started": True})
            before = self.snapshot()
            with self.subTest(relative=relative), self.assertRaisesRegex(ValueError, "seed-only"):
                experiment.recover_pilot(self.path, self.root / "blocked")
            self.assertEqual(self.snapshot(), before)
            self.assertFalse((self.root / "blocked").exists())
            marker.unlink()
            # Remove empty marker parents so each subcase tests its own guard.
            parent = marker.parent
            while parent != self.path and parent.exists() and not any(parent.iterdir()):
                parent.rmdir()
                parent = parent.parent

    def test_recover_pilot_refuses_a_test_enabled_study(self):
        config_path = self.path / "config.yaml"
        config = self.legacy_configuration()
        config["test_enabled"] = True
        config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "test-disabled"):
            experiment.recover_pilot(self.path, self.root / "not_a_pilot")
        self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.root / "not_a_pilot").exists())


if __name__ == "__main__":
    unittest.main()
