"""Offline integration tests for exact seeds, isolated runs and workload counts."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml

from martial.data import PROJECT_ROOT
from martial.doctrine_followup import (FOLLOWUP_VERSION, OPTIMIZER, OPTIMIZERS,
    TARGETS, _published_sources, estimate_followup, parser, prepare_followup,
    run_followup, verify_followup)
from martial.experiment import Study, artifact_id, initialize
from martial.util import read_json, write_json, write_text


class FollowupPreparationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        patcher = patch("martial.providers.LLMClient.complete",
                        side_effect=AssertionError("No live inference in offline tests"))
        patcher.start()
        self.addCleanup(patcher.stop)
        for output in (redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO())):
            output.__enter__()
            self.addCleanup(output.__exit__, None, None, None)

    def historical(self):
        path = self.root / "original"
        initialize(path, PROJECT_ROOT / "configs/study.yaml")
        study = Study(path)
        try:
            for record in _published_sources(PROJECT_ROOT, ["S2", "S4"], 3):
                aid = record["artifact_id"]
                optimizer = record["optimizer"]
                selected = "c001" if record["condition"] == "S4" else None
                extra = {}
                if selected:
                    parent = artifact_id("S2", optimizer, record["repetition"])
                    extra = {"parent_artifact_id": parent, "candidate_id": selected}
                    session = path / "sessions" / aid
                    write_json(session / "state.json", {"status": "complete", "seed_artifact_id": parent})
                    write_json(path / "selections" / f"{aid}.json", {"chosen_candidate_id": selected})
                    write_text(session / "revisions/r000.md", (path / "artifacts" / parent / "skill.md").read_text())
                    write_text(session / "candidates" / selected / "skill.md", record["text"])
                study._save_artifact(aid, record["condition"], optimizer,
                    record["repetition"], record["text"], source="test_fixture", **extra)
                for target in TARGETS:
                    cell = path / "evaluations/test" / aid / target
                    write_json(cell / "cell.json", {"phase": "test", "artifact_id": aid,
                        "target": target, "condition": record["condition"], "optimizer": optimizer,
                        "repetition": record["repetition"], "mock": False, "candidate_id": selected})
                    write_json(cell / "answers/example.json", {"fixture": True})
        finally:
            study.close()
        return path

    def test_all_nine_original_seeds_and_scientific_settings_are_preserved(self):
        source = self.historical()
        path = self.root / "followup"
        prepare_followup(path, source_study=source)
        records = _published_sources(PROJECT_ROOT, ["S2"], 3)
        self.assertEqual(len(records), 9)
        for record in records:
            saved = path / "artifacts" / record["artifact_id"] / "skill.md"
            self.assertEqual(saved.read_text(encoding="utf-8"), record["text"])
            self.assertEqual(saved.read_bytes(), (source / "artifacts" / record["artifact_id"] / "skill.md").read_bytes())
            metadata = read_json(saved.parent / "artifact.json")
            self.assertEqual(metadata["optimizer"], record["optimizer"])
            self.assertEqual(metadata["source_sha256"], record["sha256"])
            self.assertTrue(metadata["eligible_for_refinement"])
        self.assertEqual(yaml.safe_load((path / "models.yaml").read_text()),
                         yaml.safe_load((source / "models.yaml").read_text()))
        original = yaml.safe_load((source / "config.yaml").read_text())
        configured = yaml.safe_load((path / "config.yaml").read_text())
        for key, value in original.items():
            if key not in {"name", "data_dir", "split_file", "models_file", "doctrine_file"}:
                self.assertEqual(configured[key], value, key)
        self.assertEqual(configured["training_target"], OPTIMIZER)
        self.assertEqual(configured["optimizers"], list(OPTIMIZERS))
        self.assertEqual(configured["targets"], list(TARGETS))
        info = verify_followup(path)
        self.assertEqual(info["followup_version"], "1.1")
        self.assertEqual(info["optimizers"], list(OPTIMIZERS))
        self.assertNotIn("optimizer", info)
        self.assertEqual(info["refinement_conditions"], ["S6"])
        self.assertEqual(info["test_conditions"], ["S6"])
        self.assertEqual(len(info["sources"]), 18)
        self.assertEqual({p.parent.name for p in (path / "artifacts").glob("*/skill.md")},
                         {record["artifact_id"] for record in records})
        self.assertFalse((path / "logs/api.jsonl.gz").exists())

    def test_s6_only_plan_counts_and_historical_fingerprints_cover_every_optimizer(self):
        source = self.historical()
        before = {str(p.relative_to(source)): p.read_bytes() for p in source.rglob("*") if p.is_file()}
        path = self.root / "followup"
        result = prepare_followup(path, source_study=source)
        estimate = result["estimate"]
        expected = {"refinement_sessions": 9, "max_candidates_including_initial_skills": 90,
                    "new_initial_construction_calls": 0, "max_training_answers": 17910,
                    "max_validation_answers": 8910, "test_configurations": 27,
                    "planned_test_answer_records": 5130, "s6_test_answer_records": 5130,
                    "max_total_answer_records": 31950, "max_optimizer_action_calls": 540,
                    "judge_calls_if_first_attempt_valid": 31950,
                    "max_judge_calls_including_saved_retries": 95850,
                    "questions_per_partition": {"train": 199, "validation": 99, "test": 190}}
        for key, value in expected.items():
            self.assertEqual(estimate[key], value, key)
        plan = read_json(path / "test_plan.json")["cells"]
        self.assertEqual(len(plan), 27)
        self.assertEqual({(cell["condition"], cell["optimizer"], cell["repetition"], cell["target"])
                          for cell in plan},
                         {("S6", optimizer, repetition, target) for optimizer in OPTIMIZERS
                          for repetition in range(1, 4) for target in TARGETS})
        info = read_json(path / "followup.json")
        self.assertEqual(info["comparison_policy"], {"S2": "historical", "S4": "historical"})
        self.assertEqual(len(info["baseline_hashes"]), 108)  # 54 cells and one fixture answer per cell.
        for condition in ("S2", "S4"):
            for optimizer in OPTIMIZERS:
                for repetition in range(1, 4):
                    aid = artifact_id(condition, optimizer, repetition)
                    for target in TARGETS:
                        for filename in ("cell.json", "answers/example.json"):
                            relative = f"evaluations/test/{aid}/{target}/{filename}"
                            self.assertEqual(info["baseline_hashes"][relative],
                                             hashlib.sha256((source / relative).read_bytes()).hexdigest())
        dry_run = run_followup(path, dry_run=True)
        self.assertTrue(dry_run["dry_run"])
        self.assertEqual(dry_run["estimate"], estimate)
        self.assertFalse((path / "evaluations").exists())
        self.assertFalse((path / "logs/api.jsonl.gz").exists())
        self.assertEqual(before, {str(p.relative_to(source)): p.read_bytes()
                                 for p in source.rglob("*") if p.is_file()})

    def test_real_preparation_requires_history_and_rejects_obsolete_baseline_flags(self):
        path = self.root / "no_history"
        with self.assertRaisesRegex(ValueError, "requires --from-study"):
            prepare_followup(path)
        self.assertFalse(path.exists())
        with self.assertRaises(SystemExit) as missing:
            parser().parse_args(["prepare", "--study", str(path)])
        self.assertEqual(missing.exception.code, 2)
        for flag in ("--fresh-control", "--published-reference-retest"):
            with self.subTest(flag=flag):
                with self.assertRaises(SystemExit) as rejected:
                    parser().parse_args(["prepare", "--study", str(path),
                                         "--from-study", str(self.root / "original"), flag])
                self.assertEqual(rejected.exception.code, 2)

    def test_historical_selected_skill_must_have_each_optimizers_matching_initial_seed(self):
        source = self.historical()
        for optimizer in OPTIMIZERS:
            with self.subTest(optimizer=optimizer):
                sid = artifact_id("S4", optimizer, 1)
                seed = source / "sessions" / sid / "revisions/r000.md"
                before = seed.read_bytes()
                write_text(seed, "A different initial skill\n")
                with self.assertRaisesRegex(ValueError, "does not match its original S2 seed"):
                    prepare_followup(self.root / "bad_parent", source_study=source)
                self.assertFalse((self.root / "bad_parent").exists())
                seed.write_bytes(before)

    def test_historical_parent_and_cell_identity_cannot_cross_optimizers(self):
        source = self.historical()
        sid = artifact_id("S4", "qwen35_9b", 2)
        meta_path = source / "artifacts" / sid / "artifact.json"
        meta = read_json(meta_path)
        write_json(meta_path, {**meta, "parent_artifact_id": artifact_id("S2", OPTIMIZER, 2)})
        with self.assertRaisesRegex(ValueError, "inconsistent seed or selection provenance"):
            prepare_followup(self.root / "wrong_parent", source_study=source)
        write_json(meta_path, meta)
        cell_path = source / "evaluations/test" / sid / "gemma4_31b/cell.json"
        cell = read_json(cell_path)
        write_json(cell_path, {**cell, "optimizer": OPTIMIZER})
        with self.assertRaisesRegex(ValueError, "test cell identity mismatch"):
            prepare_followup(self.root / "wrong_cell", source_study=source)

    def test_missing_historical_comparison_fails_without_retest_fallback(self):
        source = self.historical()
        aid = artifact_id("S4", "gemma4_31b", 3)
        (source / "evaluations/test" / aid / "qwen35_9b/cell.json").unlink()
        with self.assertRaisesRegex(ValueError, "never re-tests S2 or S4"):
            prepare_followup(self.root / "missing_history", source_study=source)
        self.assertFalse((self.root / "missing_history").exists())

    def test_changed_frozen_prompt_prevents_paid_run(self):
        path = self.root / "changed"
        prepare_followup(path, source_study=self.historical())
        (path / "inputs/prompts/optimizer_system.txt").write_text("changed", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "frozen follow-up input changed"):
            run_followup(path, dry_run=True)

    def test_different_scenarios_with_identical_question_counts_are_rejected(self):
        source = self.historical()
        split = read_json(source / "split.json")
        split.update(train=["C4", "C8", "C9", "C10"], test=["C1", "C2", "C5", "C7"])
        write_json(source / "split.json", split)
        with self.assertRaisesRegex(ValueError, "scenario assignment differs"):
            prepare_followup(self.root / "wrong_split", source_study=source)

    def test_interrupted_preparation_does_not_leave_a_partial_study(self):
        path = self.root / "interrupted"
        with patch("martial.doctrine_followup.shutil.copyfile", side_effect=OSError("copy interrupted")):
            with self.assertRaisesRegex(OSError, "copy interrupted"):
                prepare_followup(path, mock=True)
        self.assertFalse(path.exists())
        self.assertFalse(list(self.root.glob(".interrupted.prepare-*")))
        prepare_followup(path, mock=True)
        self.assertEqual(verify_followup(path)["condition"], "S6")

    def test_preparation_never_overwrites_or_nests_in_original_study(self):
        path = self.root / "existing"
        prepare_followup(path, mock=True)
        before = (path / "followup.json").read_bytes()
        with self.assertRaisesRegex(ValueError, "already contains"):
            prepare_followup(path, mock=True)
        self.assertEqual(before, (path / "followup.json").read_bytes())
        with self.assertRaisesRegex(ValueError, "outside the original"):
            prepare_followup(path / "nested", source_study=path)

    def test_v10_runs_require_new_preparation_and_remain_unchanged(self):
        path = self.root / "old_followup"
        prepare_followup(path, mock=True)
        info = read_json(path / "followup.json")
        info.update(followup_version="1.0", optimizer=OPTIMIZER)
        info.pop("optimizers")
        write_json(path / "followup.json", info)
        before = {p.relative_to(path): p.read_bytes() for p in path.rglob("*") if p.is_file()}
        for operation in (verify_followup, run_followup,
                          lambda directory: run_followup(directory, dry_run=True)):
            with self.assertRaisesRegex(ValueError, "Prepare a new study with --from-study"):
                operation(path)
        self.assertEqual(before, {p.relative_to(path): p.read_bytes()
                                 for p in path.rglob("*") if p.is_file()})

    def test_mock_full_workflow_is_s6_only_for_all_models_and_resumes(self):
        path = self.root / "mock"
        prepare_followup(path, mock=True)
        info = verify_followup(path)
        self.assertEqual(info["followup_version"], FOLLOWUP_VERSION)
        self.assertEqual(info["comparison_policy"], {"S2": "unavailable", "S4": "unavailable"})
        self.assertIsNone(info["baseline_study"])
        self.assertEqual(info["baseline_hashes"], {})
        self.assertEqual(len(info["sources"]), 3)
        for record in _published_sources(PROJECT_ROOT, ["S2"], 1):
            self.assertEqual((path / "artifacts" / record["artifact_id"] / "skill.md").read_text(),
                             record["text"])
        with patch.object(Study, "seed", side_effect=AssertionError("No new seed construction")):
            run_followup(path)
        states = [path / "sessions" / artifact_id("S6", optimizer, 1) / "state.json"
                  for optimizer in OPTIMIZERS]
        before = {state_path: state_path.read_bytes() for state_path in states}
        for optimizer, state_path in zip(OPTIMIZERS, states):
            state = read_json(state_path)
            self.assertEqual(state["status"], "complete")
            # The 1,200-word Qwen seed can exhaust the mock action budget while
            # correcting an overlength revision; its initial candidate is valid.
            self.assertIn(len(state["candidates"]), (1, 2))
            self.assertEqual(state["seed_artifact_id"], artifact_id("S2", optimizer, 1))
            seed = path / "artifacts" / state["seed_artifact_id"] / "skill.md"
            self.assertEqual((state_path.parent / "revisions/r000.md").read_bytes(), seed.read_bytes())
        self.assertEqual(len(list((path / "selections").glob("*.json"))), 3)
        self.assertEqual(estimate_followup(path)["refinement_sessions"], 3)
        self.assertEqual(estimate_followup(path)["test_configurations"], 9)
        cells = [read_json(p) for p in (path / "evaluations").glob("*/*/*/cell.json")]
        self.assertEqual({cell["condition"] for cell in cells}, {"S6"})
        self.assertEqual({cell["optimizer"] for cell in cells}, set(OPTIMIZERS))
        self.assertEqual({cell["target"] for cell in cells if cell["phase"] != "test"}, {OPTIMIZER})
        self.assertEqual(sum(cell["phase"] == "test" for cell in cells), 9)
        self.assertFalse(list((path / "artifacts").glob("S4*")))
        self.assertFalse(list((path / "sessions").glob("S4*")))
        run_followup(path)
        self.assertEqual(before, {state_path: state_path.read_bytes() for state_path in states})
        self.assertFalse((path / "logs/api.jsonl.gz").exists())


if __name__ == "__main__":
    unittest.main()
