import json
from contextlib import redirect_stderr
import io
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from martial.data import Dataset
from martial.evaluation import EvaluationError, evaluate_cell, summarize
from martial.providers import Completion, ProviderError
from martial.progress import Progress


def fixture_dataset():
    dataset = Dataset.__new__(Dataset)
    question = {"question_id": "Q1", "case_id": "C1", "abf_stage": "A", "question": "State the fact.",
                "expected_answer": "The test fact.", "criteria": [{"criterion_id": "Q1-C1", "text": "States the fact."}],
                "error_conditions": []}
    dataset.questions, dataset.by_id = [question], {"Q1": question}
    dataset.packets = {"C1": "The test fact."}
    dataset.sources = [{"question_id": "Q1", "source_link_id": "Q1-S1", "doc_id": "C1:D1",
                        "document_title": "Packet", "line_start": 1, "line_end": 1, "source_excerpt": "The test fact."}]
    dataset.errors, dataset.local_errors, dataset.documents = [], [], []
    return dataset


def judgement(unscorable=False):
    return json.dumps({"criterion_results": [{"criterion_id": "Q1-C1",
                       "verdict": "unscorable" if unscorable else "satisfied",
                       "basis": "ambiguity" if unscorable else "answer_text",
                       "answer_evidence_ids": [] if unscorable else ["L1"],
                       "source_link_ids": [], "rationale": "Test judgment."}],
                       "error_results": [], "review_notes": "Test."})


class Client:
    models = {"solver": {"max_output_tokens": 100}, "gpt6_luna_judge": {"max_output_tokens": 16384, "judge_output_tokens": 16384}}

    def __init__(self, outputs=()):
        self.outputs = iter(outputs)
        self.calls = []
        self.requests = []

    def complete(self, model_id, messages, **kwargs):
        self.calls.append((model_id, kwargs))
        self.requests.append(messages)
        output = next(self.outputs)
        if isinstance(output, Exception):
            raise output
        return Completion(output, {}, None, "response", model_id, "test", "stop", {}, call_id="call")


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.dataset = fixture_dataset()
        self.artifact = {"artifact_id": "seed", "condition": "S1", "optimizer": "optimizer", "repetition": 0}

    def tearDown(self):
        self.temp.cleanup()

    def run_cell(self, client, **kwargs):
        return evaluate_cell(self.root, self.dataset, client, artifact=self.artifact,
                             skill_text=kwargs.pop("skill_text", "skill"),
                             target="solver", phase="test", questions=self.dataset.questions,
                             generator_system="generator", judge_system="judge", concurrency=1, **kwargs)

    def record(self):
        return json.loads((self.root / "evaluations/test/seed/solver/answers/Q1.json").read_text())

    def test_judge_provider_failure_preserves_generation_and_retries_only_judge(self):
        first = Client(["The test fact.", ProviderError("quota", kind="quota")])
        with self.assertRaises(EvaluationError) as error:
            self.run_cell(first)
        self.assertEqual(error.exception.summary["n_generated"], 1)
        self.assertEqual(self.record()["generation_status"], "succeeded")
        second = Client([judgement()])
        result = self.run_cell(second, retry_failed=True)
        self.assertEqual([x[1]["purpose"] for x in second.calls], ["judge"])
        self.assertEqual(second.calls[0][1]["max_tokens"], 16384)
        self.assertEqual(result["n_scored"], 1)
        third = Client()
        self.run_cell(third)
        self.assertEqual(third.calls, [])
        self.assertEqual(len(self.record()["judge_attempts"]), 2)

    def test_structural_judge_failures_are_bounded_and_not_silently_retried(self):
        client = Client(["The test fact.", "bad", "bad", "bad"])
        with self.assertRaises(EvaluationError):
            self.run_cell(client)
        self.assertEqual(len(client.calls), 4)
        self.assertEqual(len(self.record()["judge_attempts"]), 3)
        resumed = Client()
        with self.assertRaises(EvaluationError):
            self.run_cell(resumed)
        self.assertEqual(resumed.calls, [])

    def test_valid_unscorable_is_terminal_even_with_retry_failed(self):
        client = Client(["The test fact.", judgement(unscorable=True)])
        result = self.run_cell(client)
        self.assertEqual(result["n_unscorable"], 1)
        self.assertEqual(result["n_scored"], 0)
        self.assertEqual(result["selection_utility"], 0)
        resumed = Client()
        self.run_cell(resumed, retry_failed=True)
        self.assertEqual(resumed.calls, [])

    def test_total_judge_attempt_limit_survives_explicit_retry(self):
        client = Client(["The test fact.", "bad", "bad", "bad"])
        with self.assertRaisesRegex(EvaluationError, "No valid judgement") as failed:
            self.run_cell(client, judge_attempt_scope="total")
        self.assertEqual(failed.exception.summary["n_judge_exhausted"], 1)
        self.assertEqual(failed.exception.summary["n_scored"], 0)
        resumed = Client()
        with self.assertRaisesRegex(EvaluationError, "No valid judgement"):
            self.run_cell(resumed, judge_attempt_scope="total", retry_failed=True)
        self.assertEqual(resumed.calls, [])
        self.assertEqual(len(self.record()["judge_attempts"]), 3)

    def test_exhausted_judge_failure_is_missing_and_does_not_block_a_mixed_cell(self):
        question = {**self.dataset.questions[0], "question_id": "Q2",
                    "criteria": [{"criterion_id": "Q2-C1", "text": "States the fact."}]}
        self.dataset.questions.append(question)
        self.dataset.by_id["Q2"] = question
        self.dataset.sources.append({**self.dataset.sources[0], "question_id": "Q2",
                                     "source_link_id": "Q2-S1"})
        client = Client(["The test fact.", judgement(), "The test fact.", "bad", "bad", "bad"])
        result = self.run_cell(client, judge_attempt_scope="total")
        self.assertEqual(result["n_planned"], 2)
        self.assertEqual(result["n_scored"], 1)
        self.assertEqual(result["n_judge_failed"], 1)
        self.assertEqual(result["n_judge_exhausted"], 1)
        self.assertEqual(result["coverage"], .5)
        self.assertEqual(result["stage_scores"]["A"]["criterion_score"], 1)
        directory = self.root / "evaluations/test/seed/solver/answers"
        failed = json.loads((directory / "Q2.json").read_text())
        self.assertEqual(failed["judge_status"], "failed")
        self.assertIsNone(failed["score"])
        before = {p: p.read_bytes() for p in directory.glob("*.json")}
        resumed = Client()
        again = self.run_cell(resumed, judge_attempt_scope="total", retry_failed=True)
        self.assertEqual(resumed.calls, [])
        self.assertEqual(again["n_judge_exhausted"], 1)
        self.assertEqual(before, {p: p.read_bytes() for p in directory.glob("*.json")})

    def test_total_attempt_limit_keeps_failed_provider_dispatches_in_history(self):
        first = Client(["The test fact.", "bad", ProviderError("quota", kind="quota")])
        with self.assertRaises(EvaluationError):
            self.run_cell(first, judge_attempt_scope="total")
        self.assertEqual(len(self.record()["judge_attempts"]), 2)
        retry = Client(["bad"])
        with self.assertRaises(EvaluationError):
            self.run_cell(retry, judge_attempt_scope="total", retry_failed=True)
        self.assertEqual([call[1]["purpose"] for call in retry.calls], ["judge"])
        self.assertEqual(len(self.record()["judge_attempts"]), 3)

    def test_fresh_provider_failure_stops_even_when_other_answers_have_valid_judgements(self):
        question = {**self.dataset.questions[0], "question_id": "Q2",
                    "criteria": [{"criterion_id": "Q2-C1", "text": "States the fact."}]}
        self.dataset.questions.append(question)
        self.dataset.by_id["Q2"] = question
        self.dataset.sources.append({**self.dataset.sources[0], "question_id": "Q2",
                                     "source_link_id": "Q2-S1"})
        client = Client(["The test fact.", judgement(), "The test fact.", "bad", "bad",
                         ProviderError("quota", kind="quota")])
        with self.assertRaises(EvaluationError) as stopped:
            self.run_cell(client, judge_attempt_scope="total")
        self.assertEqual(stopped.exception.summary["n_scored"], 1)
        self.assertEqual(stopped.exception.summary["n_judge_exhausted"], 1)
        self.assertTrue(stopped.exception.summary["aborted"])
        resumed = Client()
        result = self.run_cell(resumed, judge_attempt_scope="total", retry_failed=True)
        self.assertEqual(resumed.calls, [])
        self.assertEqual(result["coverage"], .5)
        self.assertFalse(result["aborted"])

    def test_legacy_invocation_scope_retains_explicit_retry_behavior(self):
        first = Client(["The test fact.", "bad", "bad", "bad"])
        with self.assertRaises(EvaluationError):
            self.run_cell(first)
        result = self.run_cell(Client([judgement()]), retry_failed=True)
        self.assertEqual(result["n_scored"], 1)
        self.assertEqual(len(self.record()["judge_attempts"]), 4)

    def test_direct_doctrine_reaches_generation_but_not_the_judge_as_instruction(self):
        doctrine = "JP 5-0 fixed doctrine excerpt for this test."
        self.artifact["condition"] = "S5"
        client = Client(["The test fact.", judgement()])
        result = self.run_cell(client, skill_text="", doctrine_text=doctrine)
        self.assertEqual(result["n_scored"], 1)
        self.assertIn(doctrine, "\n".join(m["content"] for m in client.requests[0]))
        self.assertNotIn(doctrine, "\n".join(m["content"] for m in client.requests[1]))

    def test_progress_heartbeat_is_emitted_while_waiting_for_a_response(self):
        release, heartbeat = Event(), Event()
        client = Client(["The test fact.", judgement()])
        complete = client.complete
        emit = Progress.emit

        def blocked(model_id, messages, **kwargs):
            if kwargs["purpose"] == "generation":
                self.assertTrue(release.wait(5), "Heartbeat did not release the simulated response")
            return complete(model_id, messages, **kwargs)

        def observe(progress, **kwargs):
            if kwargs.get("waiting"):
                heartbeat.set()
                release.set()
            return emit(progress, **kwargs)

        display = io.StringIO()
        with patch.object(client, "complete", side_effect=blocked), \
                patch("martial.progress.INTERVAL_SECONDS", 0.01), \
                patch.object(Progress, "emit", observe), redirect_stderr(display):
            result = self.run_cell(client)
        self.assertTrue(heartbeat.is_set())
        self.assertEqual(result["n_scored"], 1)
        self.assertIn("waiting for responses", display.getvalue())
        self.assertIn("completed 1/1", display.getvalue())
        display = io.StringIO()
        with redirect_stderr(display):
            self.run_cell(Client())
        self.assertIn("resumed 1", display.getvalue())

    def test_mock_never_calls_client_and_never_invents_scores(self):
        client = Client()
        result = self.run_cell(client, mock=True)
        self.assertEqual(client.calls, [])
        self.assertEqual(result["n_scored"], 0)
        self.assertIn("MOCK", self.record()["answer"])
        self.assertIsNone(self.record()["score"]["criterion_score"])

    def test_provider_failure_stops_dispatch_with_planned_coverage_preserved(self):
        extra = [{**self.dataset.questions[0], "question_id": f"Q{i}"} for i in range(2, 20)]
        self.dataset.questions.extend(extra)
        self.dataset.by_id.update({q["question_id"]: q for q in extra})
        client = Client([ProviderError("Authentication rejected", kind="http", status_code=401)])
        with self.assertRaises(EvaluationError) as error:
            self.run_cell(client)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(error.exception.summary["n_planned"], 19)
        self.assertEqual(error.exception.summary["n_generation_failed"], 1)
        self.assertEqual(error.exception.summary["n_generated"], 0)
        self.assertEqual(len(list((self.root / "evaluations/test/seed/solver/answers").glob("*.json"))), 1)

    def test_selection_utility_balances_stages_cases_and_planned_questions(self):
        questions = [{"question_id": f"Q{i}", "case_id": "C1" if i < 3 else "C2", "stage": "A"}
                     for i in range(4)]
        questions += [{"question_id": "QB", "case_id": "C1", "stage": "B"},
                      {"question_id": "QF", "case_id": "C1", "stage": "F"}]
        records = [{**q, "generation_status": "succeeded", "judge_status": "succeeded",
                    "score": {"scoreable": True, "criterion_score": 0 if q["question_id"] == "Q3" else 1}}
                   for q in questions if q["stage"] != "F"]
        result = summarize(records, questions)
        self.assertEqual(result["stage_scores"]["A"]["criterion_score"], .5)
        self.assertIsNone(result["stage_scores"]["F"]["criterion_score"])
        self.assertEqual(result["stage_scores"]["F"]["selection_utility"], 0)
        self.assertEqual(result["selection_utility"], .5)


if __name__ == "__main__":
    unittest.main()
