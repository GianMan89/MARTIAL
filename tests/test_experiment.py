"""Offline integration and interruption tests for the scientific workflow.

These tests exercise persisted state across fresh Study instances. The entire
provider entry point is disabled, so an accidental paid call fails the test.
"""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from martial.data import PROJECT_ROOT
from martial.experiment import Study, artifact_id, initialize
from martial.util import json_object, read_json, write_json


OPTIMIZER = "deepseek_v4_flash"


def lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.path = self.root / "study"
        self.overrides = {"mock": True, "test_enabled": True, "targets": [OPTIMIZER],
                          "optimizers": [OPTIMIZER], "repetitions": 1,
                          "max_train_evaluations": 2, "max_questions_per_case_stage": 1}
        network = patch("martial.providers.LLMClient.complete", side_effect=AssertionError("Network calls are forbidden in these tests"))
        network.start()
        self.addCleanup(network.stop)
        quiet = redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        progress = redirect_stderr(io.StringIO())
        progress.__enter__()
        self.addCleanup(progress.__exit__, None, None, None)
        initialize(self.path, PROJECT_ROOT / "configs/pilot.yaml", overrides=self.overrides)
        self.study = self.open_study()

    def open_study(self):
        study = Study(self.path, concurrency=2)
        self.addCleanup(study.close)
        return study

    def state(self, condition="S3"):
        sid = artifact_id(condition, OPTIMIZER, 1)
        return read_json(self.path / "sessions" / sid / "state.json")

    def test_action_parser_accepts_prose_and_fences_but_not_ambiguity(self):
        action = {"action": "write_skill", "args": {"text": 'A {literal} and "quote"'}}
        self.assertEqual(json_object("Explanation first.\n```json\n" + json.dumps(action) + "\n```\nDone."), action)
        for text in (json.dumps(action) + json.dumps(action),
                     '{"action":"finish","action":"evaluate","args":{}}',
                     '{"action":"write_skill","args":{"text":"unterminated',
                     '{"action":"finish","args":[]}',
                     '{"wrapper":{"action":"finish","args":{}}}'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                json_object(text)

    def test_last_turn_revision_is_evaluated_and_survives_resume(self):
        self.study.config["max_optimizer_turns"] = 1
        self.study.seed()
        action = {"action": "write_skill", "args": {"text": "MOCK revised text."}}
        with patch.object(self.study, "_mock_action", return_value=action):
            self.study.optimize(conditions=["S3"])
        state = self.state()
        self.assertEqual(state["status"], "complete")
        self.assertEqual(state["turn"], 1)
        self.assertEqual(state["stop_reason"], "action_budget")
        self.assertEqual(state["distinct_revised_evaluations"], 1)
        self.assertEqual(len(state["candidates"]), 2)
        self.assertEqual(state["candidates"][1]["evaluation_trigger"], "terminal_revision")
        self.assertEqual(state["terminal_evaluation"]["candidate_id"], "c001")
        with patch.object(self.study, "_complete", side_effect=AssertionError("No new calls")):
            self.study.optimize(conditions=["S3"])
        self.assertEqual(state, self.state())

    def test_finish_without_revision_is_not_an_optimization_success(self):
        self.study.seed()
        with patch.object(self.study, "_mock_action", return_value={"action": "finish", "args": {}}):
            self.study.optimize(conditions=["S3"])
        self.assertEqual(self.state()["optimization_outcome"], "seed_only")
        self.assertEqual(len(self.state()["candidates"]), 1)

    def test_init_preserves_inputs_and_refuses_overwrite(self):
        before = (self.path / "config.yaml").read_bytes()
        with self.assertRaisesRegex(ValueError, "already exists"):
            initialize(self.path, PROJECT_ROOT / "configs/pilot.yaml", overrides={"mock": False})
        self.assertEqual((self.path / "config.yaml").read_bytes(), before)
        self.assertEqual((self.path / "inputs/data/model_input/packets/C1.md").read_bytes(),
                         (PROJECT_ROOT / "data/heerbench/model_input/packets/C1.md").read_bytes())
        self.assertFalse((self.path / "secrets").exists())
        self.assertEqual({phase: len(self.study.questions(phase)) for phase in ("train", "validation", "test")},
                         {"train": 12, "validation": 6, "test": 12})

    def test_init_rejects_overlapping_scenarios_before_writing_study(self):
        split = deepcopy(self.study.split)
        split["validation"].append(split["train"][0])
        split_path = self.root / "bad_split.json"
        write_json(split_path, split)
        destination = self.root / "invalid_study"
        with self.assertRaisesRegex(ValueError, "disjoint"):
            initialize(destination, PROJECT_ROOT / "configs/pilot.yaml",
                       overrides={**self.overrides, "split_file": str(split_path)})
        self.assertFalse(destination.exists())

    def test_optimizer_cannot_access_held_out_questions_or_scenarios(self):
        self.study.seed()
        state = self.study._new_session(OPTIMIZER, 1, "S3")
        listed = self.study.act(state, {"action": "list_training", "args": {}})["questions"]
        self.assertEqual({q["question_id"] for q in listed},
                         {q["question_id"] for q in self.study.questions("train")})
        for phase in ("validation", "test"):
            question = self.study.questions(phase)[0]
            for name, args in (
                ("inspect_train", {"question_id": question["question_id"]}),
                ("read_feedback", {"question_id": question["question_id"], "candidate_id": "c000"}),
                ("read_scenario", {"case_id": question["case_id"]}),
            ):
                with self.subTest(phase=phase, action=name), self.assertRaisesRegex(ValueError, "training partition"):
                    self.study.act(state, {"action": name, "args": args})
        with self.assertRaises(ValueError):
            self.study.act(state, {"action": "read_scenario", "args": {"case_id": "../../secrets"}})

    def test_doctrine_tools_enforce_condition_and_exact_excerpt(self):
        self.study.seed()
        s3 = self.study._new_session(OPTIMIZER, 1, "S3")
        s4 = self.study._new_session(OPTIMIZER, 1, "S4")
        first_page = self.study.doctrine["pages"][0]["pdf_page"]
        for action in ({"action": "search_doctrine", "args": {"query": "mission"}},
                       {"action": "read_doctrine", "args": {"pdf_page": first_page}}):
            with self.assertRaisesRegex(ValueError, "disabled"):
                self.study.act(s3, action)
        for page in (1, 88, 111, 358):
            with self.subTest(page=page), self.assertRaisesRegex(ValueError, "outside"):
                self.study.act(s4, {"action": "read_doctrine", "args": {"pdf_page": page}})
        result = self.study.act(s4, {"action": "read_doctrine", "args": {"pdf_page": first_page, "length": 100}})
        self.assertEqual(result["text"], self.study.doctrine["pages"][0]["text"][:100])
        results = self.study.act(s4, {"action": "search_doctrine", "args": {"query": "mission analysis"}})
        allowed = set(self.study.doctrine["source"]["available_pdf_pages"])
        self.assertTrue({page["pdf_page"] for page in results["matches"]} <= allowed)
        self.assertEqual(allowed, set(range(89, 111)))
        self.assertFalse(list((self.path / "inputs").rglob("*.pdf")))

    def test_iterative_conditions_start_from_exact_paired_seed(self):
        self.study.seed()
        for condition, seed in (("S3", "S1"), ("S4", "S2")):
            state = self.study._new_session(OPTIMIZER, 1, condition)
            parent = artifact_id(seed, OPTIMIZER, 1)
            self.assertEqual(state["seed_artifact_id"], parent)
            seed_path = self.path / "artifacts" / parent / "skill.md"
            revision = self.path / "sessions" / state["session_id"] / "revisions/r000.md"
            self.assertEqual(revision.read_bytes(), seed_path.read_bytes())
        s1 = read_json(self.path / "artifacts" / artifact_id("S1", OPTIMIZER, 1) / "construction.json")
        s2 = read_json(self.path / "artifacts" / artifact_id("S2", OPTIMIZER, 1) / "construction.json")
        self.assertNotIn("<doctrine>", s1["messages"][-1]["content"])
        for page in self.study.doctrine["pages"]:
            self.assertIn(page["text"], s2["messages"][-1]["content"])

    def test_direct_doctrine_is_shared_and_uses_the_same_complete_excerpt(self):
        self.study.seed()
        aid = artifact_id("S5", None, 1)
        artifact, skill = self.study.artifact(aid)
        context = (self.path / "artifacts" / aid / "context.md").read_text(encoding="utf-8")
        self.assertEqual(skill, "")
        self.assertIsNone(artifact["optimizer"])
        self.assertGreater(len(context.split()), self.study.config["max_skill_words"])
        self.assertEqual(context, self.study.doctrine_text())
        s2 = read_json(self.path / "artifacts" / artifact_id("S2", OPTIMIZER, 1) / "construction.json")
        self.assertIn("<doctrine>\n" + context + "\n</doctrine>", s2["messages"][-1]["content"])
        with patch("martial.experiment.evaluate_cell", return_value={}) as evaluate:
            self.study._evaluate(artifact, skill, "test", OPTIMIZER)
        self.assertEqual(evaluate.call_args.kwargs["skill_text"], "")
        self.assertEqual(evaluate.call_args.kwargs["doctrine_text"], context)
        self.assertEqual(evaluate.call_args.kwargs["judge_attempt_scope"], "total")
        self.assertEqual([a for a in self.study.final_artifacts() if a.startswith("S5_")], [aid])

    def test_s5_workload_and_legacy_five_condition_plan(self):
        self.study.config.update(optimizers=["deepseek_v4_flash", "qwen35_9b", "gemma4_31b"],
                                 targets=["deepseek_v4_flash", "qwen35_9b", "gemma4_31b"],
                                 repetitions=3, max_train_evaluations=10,
                                 max_questions_per_case_stage=None)
        estimate = self.study.estimate()
        self.assertEqual(estimate["nominal_test_cells"], 126)
        self.assertEqual(estimate["max_test_answers"], 23940)
        self.assertEqual(estimate["max_target_answers"], 77580)
        self.study.config.pop("direct_doctrine_baseline")
        self.assertEqual(self.study.estimate()["nominal_test_cells"], 117)
        self.assertFalse(any(a.startswith("S5_") for a in self.study.final_artifacts()))

    def test_validation_waits_for_every_session_and_test_waits_for_selection(self):
        self.study.seed()
        with self.assertRaisesRegex(ValueError, "select"):
            self.study.evaluate()
        self.study.optimize(conditions=["S3"])
        with self.assertRaisesRegex(ValueError, "every planned"):
            self.study.select()
        self.assertFalse((self.path / "evaluations/validation").exists())
        self.assertFalse((self.path / "evaluations/test").exists())
        self.study.optimize(conditions=["S4"])
        before = {p: p.read_bytes() for p in (self.path / "sessions").glob("*/transcript.jsonl")}
        self.study.select()
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.assertFalse((self.path / "evaluations/test").exists())

    def test_pilot_configuration_blocks_test_even_before_other_prerequisites(self):
        self.study.config["test_enabled"] = False
        with self.assertRaisesRegex(ValueError, "disabled"):
            self.study.evaluate()
        self.assertFalse((self.path / "test_plan.json").exists())

    def test_pipeline_replay_preserves_answers_calls_transcripts_and_seed_reuse(self):
        self.study.seed()
        self.study.optimize()
        self.study.select()
        result = self.study.evaluate()
        self.assertEqual(result["test_cells"], 6)
        self.assertEqual(len(list((self.path / "evaluations/test").glob("*/*/answers/*.json"))), 72)
        self.assertFalse((self.path / "logs/api.jsonl.gz").exists())
        for condition, seed in (("S3", "S1"), ("S4", "S2")):
            aid, seed_id = artifact_id(condition, OPTIMIZER, 1), artifact_id(seed, OPTIMIZER, 1)
            artifact, _ = self.study.artifact(aid)
            # Mock judgements are deliberately unscorable. The predeclared
            # tie-break retains the shorter original seed in this fixture.
            self.assertEqual(artifact["reuse_seed"], seed_id)
            for answer_path in (self.path / "evaluations/test" / aid / OPTIMIZER / "answers").glob("*.json"):
                answer = read_json(answer_path)
                original = read_json(self.path / answer["reused_from"])
                self.assertEqual(answer["answer"], original["answer"])
                self.assertEqual(answer["judgement"], original["judgement"])
                self.assertEqual(answer["score"], original["score"])
                self.assertEqual(answer["condition"], condition)
        paths = list((self.path / "sessions").glob("*/transcript.jsonl"))
        paths += list((self.path / "evaluations").glob("*/*/*/answers/*.json"))
        paths += [self.path / "logs/mock.jsonl"]
        before = {str(p.relative_to(self.path)): p.read_bytes() for p in paths}
        resumed = self.open_study()
        resumed.seed()
        resumed.optimize()
        resumed.select()
        resumed.evaluate()
        after_paths = list((self.path / "sessions").glob("*/transcript.jsonl"))
        after_paths += list((self.path / "evaluations").glob("*/*/*/answers/*.json"))
        after_paths += [self.path / "logs/mock.jsonl"]
        self.assertEqual(before, {str(p.relative_to(self.path)): p.read_bytes() for p in after_paths})

    def test_invalid_one_shot_output_is_preserved_not_regenerated(self):
        # Historical studies retain their strict policy until explicit recovery.
        self.study.config["skill_length_policy"] = "strict"
        for condition in ("S1", "S2"):
            write_json(self.path / "artifacts" / artifact_id(condition, OPTIMIZER, 1) / "construction.json",
                       {"output": "", "completion": {"finish_reason": "stop"}, "messages": []})
        files = list((self.path / "artifacts").glob("*/construction.json"))
        before = {p: p.read_bytes() for p in files}
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError, "Do not silently regenerate"):
                self.study.seed()
        self.assertEqual(before, {p: p.read_bytes() for p in files})
        self.assertFalse((self.path / "logs/mock.jsonl").exists())
        for condition in ("S1", "S2"):
            self.assertFalse((self.path / "artifacts" / artifact_id(condition, OPTIMIZER, 1) / "artifact.json").exists())

    def test_pending_evaluation_resumes_same_candidate_without_new_answers(self):
        self.study.seed()
        original = self.study._evaluate
        def interrupt_after_answers(artifact, skill, phase, target):
            summary = original(artifact, skill, phase, target)
            if phase == "train" and artifact["candidate_id"] == "c001":
                raise RuntimeError("simulated interruption after answers were saved")
            return summary
        with patch.object(self.study, "_evaluate", side_effect=interrupt_after_answers):
            with self.assertRaisesRegex(RuntimeError, "simulated interruption"):
                self.study.optimize(conditions=["S3"])
        state = self.state()
        self.assertEqual([c["candidate_id"] for c in state["candidates"]], ["c000", "c001"])
        self.assertEqual(state["candidates"][1]["status"], "pending")
        self.assertEqual(json.loads(state["pending"]["response"])["action"], "evaluate")
        pending_turn = state["turn"]
        mock_log = (self.path / "logs/mock.jsonl").read_bytes()
        answers = {p: p.read_bytes() for p in (self.path / "evaluations/train").glob("*/*/answers/*.json")}
        self.open_study().optimize(conditions=["S3"])
        resumed = self.state()
        self.assertIsNone(resumed["pending"])
        self.assertEqual([c["candidate_id"] for c in resumed["candidates"]], ["c000", "c001"])
        self.assertEqual(resumed["candidates"][1]["status"], "complete")
        self.assertEqual(mock_log, (self.path / "logs/mock.jsonl").read_bytes())
        self.assertEqual(answers, {p: p.read_bytes() for p in answers})
        transcript = lines(self.path / "sessions" / resumed["session_id"] / "transcript.jsonl")
        self.assertEqual(sum(row["turn"] == pending_turn for row in transcript), 1)

    def test_initial_feedback_is_recovered_after_seed_evaluation_checkpoint(self):
        self.study.seed()
        original = self.study._save_state
        def interrupt_after_seed_checkpoint(state):
            original(state)
            if state["turn"] == 0 and state["candidates"] and state["candidates"][0]["status"] == "complete":
                raise RuntimeError("simulated interruption after seed checkpoint")
        with patch.object(self.study, "_save_state", side_effect=interrupt_after_seed_checkpoint):
            with self.assertRaisesRegex(RuntimeError, "simulated interruption"):
                self.study.optimize(conditions=["S3"])
        resumed = self.open_study()
        first_optimizer_messages = []
        complete = resumed._complete
        def inspect_first_request(model, messages, purpose, metadata, mock_text, **kwargs):
            if purpose == "optimizer" and not first_optimizer_messages:
                first_optimizer_messages.extend(deepcopy(messages))
            return complete(model, messages, purpose, metadata, mock_text, **kwargs)
        with patch.object(resumed, "_complete", side_effect=inspect_first_request):
            resumed.optimize(conditions=["S3"])
        self.assertTrue(any("initial_training_result" in message["content"] for message in first_optimizer_messages))

    def test_transcript_turn_is_not_duplicated_after_append_checkpoint_gap(self):
        self.study.seed()
        original = self.study._save_state
        def interrupt_after_transcript_append(state):
            transcript = self.path / "sessions" / state["session_id"] / "transcript.jsonl"
            if state["turn"] == 1 and state.get("pending") is None and transcript.exists():
                raise RuntimeError("simulated interruption after transcript append")
            original(state)
        with patch.object(self.study, "_save_state", side_effect=interrupt_after_transcript_append):
            with self.assertRaisesRegex(RuntimeError, "simulated interruption"):
                self.study.optimize(conditions=["S3"])
        resumed = self.open_study()
        resumed.optimize(conditions=["S3"])
        state = self.state()
        transcript = lines(self.path / "sessions" / state["session_id"] / "transcript.jsonl")
        turns = [row["turn"] for row in transcript]
        self.assertEqual(len(turns), len(set(turns)))

    def test_each_action_records_the_exact_active_skill_without_changing_agent_input(self):
        self.study.seed()
        self.study.optimize(conditions=["S4"])
        state = self.state("S4")
        directory = self.path / "sessions" / state["session_id"]
        transcript = lines(directory / "transcript.jsonl")
        previous = 0
        for item in transcript:
            self.assertEqual(item["revision_before"], previous)
            skill_path = self.path / item["active_skill_file"]
            self.assertTrue(skill_path.is_file())
            self.assertEqual(skill_path.name, f"r{item['revision_after']:03d}.md")
            if item["action"]["action"] == "write_skill":
                self.assertEqual(skill_path.read_text(encoding="utf-8"),
                                 self.study._skill(item["action"]["args"]["text"]))
            previous = item["revision_after"]
            # These audit pointers are outside the user/tool observations.
            self.assertNotIn("active_skill_file", item["result"])
            self.assertNotIn("revision_before", item["result"])
        self.assertEqual(previous, state["revision"])
        self.assertEqual(transcript[-1]["evaluated_candidate_ids"], ["c000", "c001"])

    def test_credentials_can_be_resolved_after_a_study_is_moved(self):
        credentials = self.root / "new_project"
        (credentials / "secrets").mkdir(parents=True)
        for name in ("openrouter", "openai"):
            (credentials / "secrets" / f"{name}.key").write_text("offline-test-placeholder", encoding="utf-8")
        manifest_before = (self.path / "manifest.json").read_bytes()
        with patch.dict("os.environ", {}, clear=True):
            moved = Study(self.path, key_root=credentials)
            try:
                result = moved.preflight()
            finally:
                moved.close()
        self.assertTrue(all(p["key_available"] for p in result["profiles"]))
        self.assertEqual((self.path / "manifest.json").read_bytes(), manifest_before)


if __name__ == "__main__":
    unittest.main()
