"""Offline CLI integration: derived reports preserve the saved experiment."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml

from martial.cli import main
from martial.data import PROJECT_ROOT
from martial.experiment import Study, initialize


class OfflineAnalysisCLITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.root = Path(cls.temporary.name)
        cls.study = cls.root / "study"
        cls.network = patch(
            "martial.providers.LLMClient.complete",
            side_effect=AssertionError("Offline analysis must not call a model"),
        )
        cls.network.start()
        cls.addClassCleanup(cls.network.stop)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            initialize(cls.study, PROJECT_ROOT / "configs/pilot.yaml", overrides={
                "mock": True, "test_enabled": True,
                "optimizers": ["deepseek_v4_flash"], "targets": ["deepseek_v4_flash"],
                "repetitions": 1, "max_train_evaluations": 2,
                "max_questions_per_case_stage": 1,
            })
            experiment = Study(cls.study, concurrency=2)
            try:
                experiment.seed()
                experiment.optimize()
                experiment.select()
                experiment.evaluate()
            finally:
                experiment.close()

    def invoke(self, *arguments):
        output = io.StringIO()
        progress = io.StringIO()
        with redirect_stdout(output), redirect_stderr(progress):
            main(list(arguments))
        self.progress = progress.getvalue()
        return json.loads(output.getvalue())

    def snapshot(self):
        return {str(p.relative_to(self.study)): p.read_bytes()
                for p in self.study.rglob("*") if p.is_file()}

    def test_all_offline_entrypoints_preserve_the_saved_experiment(self):
        before = self.snapshot()
        for command in ("report", "analyze"):
            destination = self.root / command
            with self.subTest(command=command):
                result = self.invoke(command, "--study", str(self.study),
                                     "--out", str(destination), "--bootstrap", "0")
                self.assertTrue(result["analysis"]["mock"])
                self.assertTrue(result["skills"]["mock"])
                self.assertTrue((destination / "analysis.md").is_file())
                self.assertTrue((destination / "skill_iterations.csv").is_file())
        result = self.invoke("expert-review", "--study", str(self.study),
                             "--out", str(self.root / "review"))
        self.assertTrue(result["mock"])
        self.assertGreater(result["counts"]["unique_skill_texts"], 0)
        self.assertTrue(Path(result["paths"]["ratings"]).is_file())
        self.assertEqual(self.snapshot(), before)

    def test_cli_refuses_to_overwrite_completed_expert_ratings(self):
        destination = self.root / "completed_review"
        result = self.invoke("expert-review", "--study", str(self.study),
                             "--out", str(destination), "--scope", "final")
        ratings = Path(result["paths"]["ratings"])
        completed = ratings.read_bytes() + b"\nA human assessment must remain intact.\n"
        ratings.write_bytes(completed)
        error = io.StringIO()
        with redirect_stderr(error), self.assertRaises(SystemExit) as raised:
            main(["expert-review", "--study", str(self.study), "--out", str(destination)])
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("preserve existing ratings", error.getvalue())
        self.assertEqual(ratings.read_bytes(), completed)

    def test_dry_run_initializes_and_checks_without_constructing_or_evaluating(self):
        destination = self.root / "dry_run"
        result = self.invoke("run", "--study", str(destination), "--config",
                             str(PROJECT_ROOT / "configs/pilot.yaml"), "--dry-run")
        self.assertTrue(result["dry_run"])
        self.assertTrue((destination / "config.yaml").is_file())
        self.assertFalse((destination / "artifacts").exists())
        self.assertFalse((destination / "sessions").exists())
        self.assertFalse((destination / "evaluations").exists())
        self.assertEqual(result["estimate"]["max_test_answers"], 0)

    def test_missing_credentials_stop_run_before_any_phase(self):
        destination = self.root / "missing_keys"
        self.invoke("run", "--study", str(destination), "--config",
                    str(PROJECT_ROOT / "configs/pilot.yaml"), "--dry-run")
        preflight = {"profiles": [{"alias": "solver", "key_available": False}]}
        error = io.StringIO()
        with patch.object(Study, "preflight", return_value=preflight), \
                patch.object(Study, "seed", side_effect=AssertionError("Must stop before seed")), \
                redirect_stderr(error), self.assertRaises(SystemExit) as raised:
            main(["run", "--study", str(destination)])
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("Missing API keys", error.getvalue())
        self.assertFalse((destination / "artifacts").exists())

    def test_run_completes_mock_pilot_and_resume_preserves_results_and_ratings(self):
        config = yaml.safe_load((PROJECT_ROOT / "configs/pilot.yaml").read_text(encoding="utf-8"))
        config.update(mock=True, bootstrap=0, concurrency=1)
        configuration = self.root / "mock_pilot.yaml"
        configuration.write_text(yaml.safe_dump(config), encoding="utf-8")
        destination = self.root / "one_command_pilot"
        result = self.invoke("run", "--study", str(destination), "--config", str(configuration))
        self.assertEqual(result["completed_phases"], ["seed", "optimize", "select", "pilot-check"])
        pilot = json.loads((destination / "pilot_summary.json").read_text(encoding="utf-8"))
        self.assertEqual(len(pilot["sessions"]), 6)
        self.assertEqual(len(pilot["cells"]), 12)
        self.assertTrue(pilot["checks"]["all_sessions_evaluated_revision"])
        self.assertTrue(pilot["checks"]["no_test_calls"])
        self.assertFalse(pilot["ready_for_full_study"])
        self.assertFalse(result["test_enabled"])
        self.assertFalse((destination / "evaluations/test").exists())
        self.assertTrue(Path(result["report"]["paths"]["report"]).is_file())
        self.assertEqual(result["expert_review"]["status"], "created")
        self.assertIn("Final test evaluation is disabled", self.progress)
        self.assertIn("completed", self.progress)
        paths = list((destination / "evaluations").glob("*/*/*/answers/*.json"))
        paths += list((destination / "sessions").glob("*/transcript.jsonl"))
        paths += [destination / "logs/mock.jsonl"]
        before = {p: p.read_bytes() for p in paths}
        ratings = Path(result["expert_review"]["paths"]["ratings"])
        assessed = ratings.read_bytes() + b"\nExisting human assessment.\n"
        ratings.write_bytes(assessed)
        resumed = self.invoke("run", "--study", str(destination), "--config", str(configuration))
        self.assertEqual(resumed["expert_review"]["status"], "existing_packet_preserved")
        self.assertEqual({p: p.read_bytes() for p in paths}, before)
        self.assertEqual(ratings.read_bytes(), assessed)

    def test_run_uses_frozen_configuration_and_refuses_changed_settings(self):
        config = yaml.safe_load((self.study / "config.yaml").read_text(encoding="utf-8"))
        config["max_train_evaluations"] += 1
        changed = self.root / "changed.yaml"
        changed.write_text(yaml.safe_dump(config), encoding="utf-8")
        before = self.snapshot()
        error = io.StringIO()
        with redirect_stderr(error), self.assertRaises(SystemExit) as raised:
            main(["run", "--study", str(self.study), "--config", str(changed)])
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("saved configuration", error.getvalue())
        self.assertEqual(self.snapshot(), before)

    def test_run_includes_test_when_enabled(self):
        result = self.invoke("run", "--study", str(self.study))
        self.assertEqual(result["completed_phases"], ["seed", "optimize", "select", "evaluate"])
        self.assertTrue(result["test_enabled"])


if __name__ == "__main__":
    unittest.main()
