"""Offline protocol tests: python -m unittest discover -s tests.

Every request uses MockTransport. No real credential or model API is accessed.
"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

from martial.providers import LLMClient, ProviderError, cost_from_usage, read_logs


def profile(kind="openai_compatible"):
    return {"model": "fixture-model", "kind": kind, "base_url": "https://provider.example/v1",
            "api_key_file": "fixture.key", "max_output_tokens": 4096,
            "pricing": {"standard": {"input": "1", "output": "3", "cache_read": "0.1"}}}


def chat_response(content="answer", **overrides):
    raw = {"id": "fixture-call", "model": "fixture-model", "provider": "fixture-provider",
           "choices": [{"message": {"role": "assistant", "content": content, "reasoning": "private trace"}, "finish_reason": "stop"}],
           "usage": {"prompt_tokens": 100, "completion_tokens": 50, "cost": 0.0}}
    raw.update(overrides)
    return raw


class ProviderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name)
        (self.path / "fixture.key").write_text("TEST_SECRET_DO_NOT_LOG", encoding="utf-8")

    def client(self, handler, spec=None, **kwargs):
        c = LLMClient({"fixture": spec or profile()}, self.path / "api.jsonl.gz", self.path,
                      transport=httpx.MockTransport(handler), **kwargs)
        self.addCleanup(c.close)
        return c

    def test_journal_before_request_zero_cost_and_raw_reasoning(self):
        def handle(request):
            records = list(read_logs(self.path / "api.jsonl.gz"))
            self.assertEqual(records[-1]["event"], "request")
            self.assertEqual(records[-1]["request"]["messages"][0]["content"], "hello")
            self.assertEqual(request.headers["Authorization"], "Bearer TEST_SECRET_DO_NOT_LOG")
            return httpx.Response(200, json=chat_response("TEST_SECRET_DO_NOT_LOG"))
        c = self.client(handle)
        result = c.complete("fixture", [{"role": "user", "content": "hello"}], purpose="optimizer", metadata={"repetition": 2})
        self.assertEqual((result.cost_usd, result.cost_source), (0.0, "reported"))
        self.assertEqual(result.text, "[REDACTED]")
        self.assertEqual(c.unknown_cost_calls, 0)
        records = list(read_logs(c.log_path))
        self.assertEqual(records[1]["response"]["choices"][0]["message"]["reasoning"], "private trace")
        self.assertNotIn("TEST_SECRET_DO_NOT_LOG", json.dumps(records))
        self.assertEqual(records[0]["call_id"], records[1]["call_id"])
        self.assertEqual(records[1]["metadata"], {"repetition": 2})

    def test_responses_budget_reasoning_cache_and_truncation(self):
        spec = profile("openai_responses")
        spec.update(parameters={"reasoning": {"effort": "medium"}}, cache={"mode": "explicit", "ttl": "30m"})
        def handle(request):
            body = json.loads(request.content)
            self.assertEqual(request.url.path, "/v1/responses")
            self.assertEqual(body["max_output_tokens"], 16384)
            self.assertNotIn("max_tokens", body)
            self.assertEqual(body["reasoning"], {"effort": "medium"})
            self.assertEqual(body["input"][0]["role"], "developer")
            self.assertEqual(body["input"][0]["content"][0]["prompt_cache_breakpoint"], {"mode": "explicit"})
            self.assertIs(body["store"], False)
            return httpx.Response(200, json={"id": "r1", "model": "fixture-model", "status": "incomplete",
                "incomplete_details": {"reason": "max_output_tokens"},
                "output": [{"type": "reasoning", "summary": []}, {"type": "message", "content": [{"type": "output_text", "text": "partial"}]}],
                "usage": {"input_tokens": 100, "output_tokens": 1000, "output_tokens_details": {"reasoning_tokens": 900}}})
        c = self.client(handle, spec)
        r = c.complete("fixture", [{"role": "system", "content": "judge"}, {"role": "user", "content": "case"}], purpose="judge", max_tokens=16384)
        self.assertEqual((r.text, r.finish_reason), ("partial", "max_output_tokens"))
        self.assertAlmostEqual(r.cost_usd, 0.0031)

    def test_cost_separates_reads_writes_and_reasoning(self):
        spec = {"cache": {"ttl": "30m"}, "pricing": {"standard": {"input": "1", "output": "2", "cache_read": "0.1", "cache_write_short": "1.25", "cache_write_long": "2.5"}}}
        usage = {"input_tokens": 12000, "output_tokens": 1000,
                 "input_tokens_details": {"cached_tokens": 4000, "cache_write_tokens": 7000,
                  "cache_write_tokens_details": {"ttl_30m_tokens": 3000, "ttl_12h_tokens": 4000}},
                 "output_tokens_details": {"reasoning_tokens": 900}}
        cost, source = cost_from_usage(usage, spec)
        self.assertAlmostEqual(cost, 0.01715)
        self.assertEqual(source, "estimated")
        self.assertEqual(cost_from_usage(usage, {}), (None, "unavailable"))
        self.assertEqual(cost_from_usage({"cost": 0}, {}), (0.0, "reported"))
        self.assertEqual(cost_from_usage({}, spec), (None, "unavailable"))

    def test_judge_stable_source_prefix_is_cached_and_budget_preserved(self):
        spec = profile("openai_responses")
        spec.update(max_output_tokens=128000, judge_output_tokens=16384,
                    cache={"mode": "explicit", "ttl": "30m"})
        _, body = LLMClient._request(spec, [
            {"role": "system", "content": "judge instructions"},
            {"role": "user", "content": "complete scenario documents"},
            {"role": "user", "content": "question, answer and rubric"}], None)
        self.assertEqual(body["max_output_tokens"], 16384)
        self.assertEqual(body["input"][1]["content"][0]["prompt_cache_breakpoint"], {"mode": "explicit"})
        self.assertNotIn("prompt_cache_breakpoint", body["input"][2]["content"][0])
        self.assertNotIn("prompt_cache_breakpoint", body["input"][0]["content"][0])

    def test_cost_selects_whole_request_price_tier(self):
        spec = {"pricing": {"standard": {"tiers": [
            {"max_input_tokens": 272000, "input": "0.1", "output": "0.5"},
            {"max_input_tokens": None, "input": "0.2", "output": "0.75"}]}}}
        cost, _ = cost_from_usage({"input_tokens": 300000, "output_tokens": 1000}, spec)
        self.assertAlmostEqual(cost, 0.06075)

    def test_retry_logs_all_attempts_including_billed_failure(self):
        calls = []
        def handle(request):
            calls.append(request)
            if len(calls) == 1:
                return httpx.Response(503, json={"error": {"message": "temporary"}, "usage": {"cost": 0.01}})
            return httpx.Response(200, json=chat_response())
        c = self.client(handle)
        with patch("martial.providers.time.sleep"):
            c.complete("fixture", [{"role": "user", "content": "x"}], purpose="target")
        self.assertEqual(len(calls), 2)
        self.assertAlmostEqual(c.total_reported_cost_usd, 0.01)
        self.assertEqual([r["event"] for r in read_logs(c.log_path)], ["request", "error", "request", "response"])

    def test_default_retries_stop_after_three_total_attempts(self):
        c = self.client(lambda request: httpx.Response(429, json={"error": {"code": "rate_limit_exceeded"}}))
        with patch("martial.providers.time.sleep"), self.assertRaises(ProviderError):
            c.complete("fixture", [{"role": "user", "content": "x"}], purpose="target")
        self.assertEqual(c.api_attempts, 3)
        self.assertEqual(len(list(read_logs(c.log_path))), 6)

    def test_fatal_errors_not_retried_or_credentials_echoed(self):
        for status, code in [(400, "bad_request"), (401, "unauthorized"), (403, "forbidden"), (429, "insufficient_quota")]:
            with self.subTest(status=status):
                calls = []
                def handle(request):
                    calls.append(request)
                    return httpx.Response(status, json={"error": {"code": code, "message": "TEST_SECRET_DO_NOT_LOG"}})
                c = self.client(handle)
                with self.assertRaises(ProviderError) as error:
                    c.complete("fixture", [{"role": "user", "content": "x"}], purpose="target")
                self.assertFalse(error.exception.retryable)
                self.assertEqual(len(calls), 1)
                self.assertNotIn("TEST_SECRET_DO_NOT_LOG", str(error.exception))
                self.assertEqual(error.exception.call_id, list(read_logs(c.log_path))[-1]["call_id"])

    def test_ambiguous_read_timeout_not_retried(self):
        def handle(request):
            raise httpx.ReadTimeout("timeout", request=request)
        c = self.client(handle)
        with self.assertRaises(ProviderError) as error:
            c.complete("fixture", [{"role": "user", "content": "x"}], purpose="target")
        self.assertFalse(error.exception.retryable)
        self.assertEqual((c.api_attempts, c.unknown_cost_calls), (1, 1))
        self.assertIs(list(read_logs(c.log_path))[1]["response"]["submission_uncertain"], True)

    def test_concurrent_compressed_journal_preserves_calls(self):
        c = self.client(lambda request: httpx.Response(200, json=chat_response()))
        def run(i):
            return c.complete("fixture", [{"role": "user", "content": str(i)}], purpose="target", metadata={"qid": i})
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(run, range(20)))
        records = list(read_logs(c.log_path))
        self.assertEqual(len(records), 40)
        self.assertEqual(len({r["call_id"] for r in records}), 20)
        self.assertEqual(c.api_attempts, 20)

    def test_openrouter_route_is_pinned(self):
        spec = profile()
        spec["base_url"] = "https://openrouter.ai/api/v1"
        with self.assertRaises(ProviderError):
            LLMClient._request(spec, [], 10)
        spec["parameters"] = {"provider": {"only": ["fixture/fp8"], "allow_fallbacks": False, "require_parameters": True}}
        _, body = LLMClient._request(spec, [], 10)
        self.assertNotIn("tools", body)
        self.assertNotIn("tool_choice", body)
        self.assertEqual(body["max_tokens"], 10)


if __name__ == "__main__":
    unittest.main()
