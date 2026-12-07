"""Small HTTP client for OpenRouter Chat Completions and OpenAI Responses.

Each HTTP attempt is journalled before submission and after its outcome. A .gz
log path stores concatenated gzip members, so every appended record is flushed.
Costs are provider-reported where available; configured rates are only estimates.
Retries can incur charges after an ambiguous server failure: every attempt stays
in the log, and an absent usage/cost record is never converted into a zero cost.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import gzip
import json
import os
from pathlib import Path
import random
from threading import Lock
import time
from typing import Any, Iterator
from urllib.parse import urlsplit
from uuid import uuid4

import httpx


_LOG_LOCK = Lock()


class ProviderError(RuntimeError):
    def __init__(self, message: str, *, kind: str = "provider", retryable: bool = False,
                 status_code: int | None = None, raw: Any = None):
        super().__init__(message)
        self.kind = kind
        self.retryable = retryable
        self.status_code = status_code
        self.raw = raw
        self.call_id: str | None = None


@dataclass
class Completion:
    text: str
    usage: dict
    cost_usd: float | None
    response_id: str | None
    model: str | None
    provider: str | None
    finish_reason: str | None
    raw: dict
    cost_source: str = "unavailable"
    call_id: str = ""
    latency_seconds: float = 0.0


def read_logs(path: str | Path) -> Iterator[dict]:
    """Read either ordinary or gzip JSONL logs, including appended gzip members."""
    path = Path(path)
    if not path.exists():
        return
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def _redact(value: Any, secret: str) -> Any:
    if isinstance(value, dict):
        return {k: ("[REDACTED]" if k.lower() in {"authorization", "api_key", "api-key"}
                    else _redact(v, secret)) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(v, secret) for v in value]
    if isinstance(value, str) and secret:
        return value.replace(secret, "[REDACTED]")
    return value


def _number(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        value = Decimal(str(value))
        return value if value.is_finite() and value >= 0 else None
    except (InvalidOperation, ValueError):
        return None


def cost_from_usage(usage: dict, spec: dict) -> tuple[float | None, str]:
    """Completion/output tokens already include reasoning; never add it again."""
    reported = _number(usage.get("cost"))
    if reported is not None:
        return float(reported), "reported"
    rates = deepcopy(spec.get("pricing", {}).get("standard", {}))
    incoming = _number(usage.get("input_tokens", usage.get("prompt_tokens")))
    outgoing = _number(usage.get("output_tokens", usage.get("completion_tokens")))
    if incoming is None or outgoing is None or not rates:
        return None, "unavailable"
    if "tiers" in rates:
        rates = next((r for r in rates["tiers"] if r.get("max_input_tokens") is None
                      or incoming <= Decimal(str(r["max_input_tokens"]))), {})
    details = usage.get("input_tokens_details", usage.get("prompt_tokens_details", {})) or {}
    cached = _number(details.get("cached_tokens", 0))
    writes = details.get("cache_write_tokens_details", {}) or {}
    short = _number(writes.get("ttl_30m_tokens", 0))
    long = _number(writes.get("ttl_12h_tokens", 0))
    if cached is None or short is None or long is None:
        return None, "unavailable"
    total_write = _number(details.get("cache_write_tokens", short + long))
    if total_write is None or total_write < short + long:
        return None, "unavailable"
    unspecified = total_write - short - long
    if unspecified:
        ttl = spec.get("cache", {}).get("ttl")
        if ttl == "30m":
            short += unspecified
        elif ttl == "12h":
            long += unspecified
        else:
            return None, "unavailable"
    ordinary = incoming - cached - total_write
    if ordinary < 0:
        return None, "unavailable"
    total = Decimal(0)
    for tokens, key in ((ordinary, "input"), (cached, "cache_read"),
                        (short, "cache_write_short"), (long, "cache_write_long"),
                        (outgoing, "output")):
        if tokens:
            price = _number(rates.get(key))
            if price is None:
                return None, "unavailable"
            total += tokens * price / Decimal(1_000_000)
    return float(total), "estimated"


class LLMClient:
    """Thread-safe synchronous client. max_retries=2 means at most three attempts.

    Model profiles use HEERBench's existing fields: kind, model, base_url,
    api_key_file, optional api_key_env, parameters, cache and pricing.standard.
    `transport` accepts an httpx.MockTransport for offline tests. No connection is
    made, and no credential is read, until complete() is called.
    Cost totals cover this client instance; read_logs() also exposes earlier runs.
    """
    def __init__(self, models: dict, log_path: str | Path, key_root: str | Path | None = None,
                 *, max_retries: int = 2, timeout: float = 180, transport=None):
        if max_retries < 0 or timeout <= 0:
            raise ValueError("max_retries must be nonnegative and timeout must be positive")
        self.models = deepcopy(models)
        self.log_path = Path(log_path)
        self.key_root = Path(key_root or Path.cwd())
        self.max_retries = max_retries
        self.timeout = timeout
        self._transport = transport
        self._client: httpx.Client | None = None
        self._client_lock = Lock()
        self.total_reported_cost_usd = 0.0
        self.total_estimated_cost_usd = 0.0
        self.unknown_cost_calls = 0
        self.api_attempts = 0

    @property
    def total_cost_usd(self) -> float:
        return self.total_reported_cost_usd + self.total_estimated_cost_usd

    def close(self) -> None:
        if self._client is not None:
            self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def _log(self, record: dict, secret: str) -> None:
        record = _redact(record, secret)
        record["time_utc"] = datetime.now(timezone.utc).isoformat()
        line = json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n"
        with _LOG_LOCK:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            opener = gzip.open if self.log_path.suffix == ".gz" else open
            with opener(self.log_path, "at", encoding="utf-8") as stream:
                stream.write(line)

    def _key(self, spec: dict) -> str:
        if spec.get("api_key"):
            raise ProviderError("Put API keys in a key file or environment variable", kind="configuration")
        if spec.get("api_key_file"):
            path = Path(spec["api_key_file"])
            if not path.is_absolute():
                path = self.key_root / path
            if path.is_file():
                value = path.read_text(encoding="utf-8-sig").strip()
                if value:
                    return value
        host = urlsplit(spec["base_url"]).hostname
        defaults = {"openrouter.ai": "OPENROUTER_API_KEY", "api.openai.com": "OPENAI_API_KEY"}
        env = spec.get("api_key_env", defaults.get(host))
        if env and os.environ.get(env, "").strip():
            return os.environ[env].strip()
        required = host in defaults or bool(spec.get("api_key_file") or spec.get("api_key_env"))
        if spec.get("api_key_required", required) is False:
            return ""
        raise ProviderError(f"Missing API key for {spec.get('model')}; supply its key file or {env or 'configured environment variable'}", kind="credentials")

    @staticmethod
    def _request(spec: dict, messages: list[dict], max_tokens: int | None) -> tuple[str, dict]:
        kind = spec.get("kind", "openai_compatible")
        base = spec["base_url"].rstrip("/")
        parsed = urlsplit(base)
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ProviderError("base_url must not contain credentials, query or fragment", kind="configuration")
        if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}):
            raise ProviderError("Use HTTPS, or an explicit HTTP localhost endpoint", kind="configuration")
        limit = max_tokens if max_tokens is not None else spec.get("judge_output_tokens", spec.get("max_output_tokens", 4096))
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise ProviderError("max_tokens must be a positive integer", kind="configuration")
        params = deepcopy(spec.get("parameters", {}))
        reserved = {"model", "models", "messages", "input", "instructions", "tools", "tool_choice",
                    "stream", "store", "n", "max_tokens", "max_output_tokens", "max_completion_tokens"}
        if reserved.intersection(params):
            raise ProviderError("parameters cannot override model, messages, tools or output budget", kind="configuration")
        if kind == "openai_compatible":
            if parsed.hostname == "openrouter.ai":
                routing = params.get("provider", {})
                if len(routing.get("only", [])) != 1 or routing.get("allow_fallbacks") is not False:
                    raise ProviderError("OpenRouter requires one provider.only entry and allow_fallbacks=false", kind="configuration")
            body = {**params, "model": spec["model"], "messages": deepcopy(messages),
                    "max_tokens": limit, "stream": False}
            return base + "/chat/completions", body
        if kind != "openai_responses":
            raise ProviderError(f"Unsupported kind: {kind}", kind="configuration")
        prepared = []
        for message in messages:
            role = "developer" if message["role"] == "system" else message["role"]
            content = deepcopy(message.get("content", ""))
            if isinstance(content, str):
                content = [{"type": "output_text" if role == "assistant" else "input_text", "text": content}]
            prepared.append({"role": role, "content": content})
        cache = spec.get("cache", {})
        if cache.get("mode") == "explicit":
            users = [message for message in prepared if message["role"] == "user"]
            # HEERBench separates its stable scenario/source prefix from the
            # question-specific final user message. Cache through that prefix.
            boundary = users[0] if len(users) >= 2 else next(
                (message for message in reversed(prepared) if message["role"] == "developer"), None)
            if boundary is not None and boundary["content"]:
                boundary["content"][-1]["prompt_cache_breakpoint"] = {"mode": "explicit"}
        body = {**params, "model": spec["model"], "input": prepared,
                "max_output_tokens": limit, "store": False}
        if cache.get("mode") in {"explicit", "implicit"}:
            body["prompt_cache_options"] = {"mode": cache["mode"], "ttl": cache.get("ttl", "30m")}
        return base + "/responses", body

    @staticmethod
    def _parse(raw: dict, spec: dict) -> tuple[str, str | None]:
        if spec.get("kind") == "openai_responses":
            text = []
            refusal = False
            for item in raw.get("output", []):
                if item.get("type") == "message":
                    for block in item.get("content", []):
                        if block.get("type") == "output_text":
                            text.append(block.get("text", ""))
                        elif block.get("type") == "refusal":
                            text.append(block.get("refusal", ""))
                            refusal = True
            finish = (raw.get("incomplete_details") or {}).get("reason") or raw.get("status")
            return "\n".join(text), "refusal" if refusal else finish
        choices = raw.get("choices") or []
        if len(choices) != 1:
            raise ProviderError("Expected exactly one chat choice", kind="invalid_response", raw=raw)
        message = choices[0].get("message") or {}
        content = message.get("content")
        if content is None:
            content = message.get("refusal") or ""
        if not isinstance(content, str):
            raise ProviderError("Expected text content", kind="invalid_response", raw=raw)
        if message.get("tool_calls"):
            raise ProviderError("Unexpected native tool calls; this client uses JSON actions in text", kind="invalid_response", raw=raw)
        return content, choices[0].get("finish_reason")

    def complete(self, model_id: str, messages: list[dict], *, purpose: str,
                 max_tokens: int | None = None, metadata: dict | None = None) -> Completion:
        if model_id not in self.models:
            raise ProviderError(f"Unknown model profile: {model_id}", kind="configuration")
        spec = self.models[model_id]
        url, body = self._request(spec, messages, max_tokens)
        secret = self._key(spec)
        headers = {"Content-Type": "application/json"}
        if secret:
            headers["Authorization"] = "Bearer " + secret
        with self._client_lock:
            if self._client is None:
                self._client = httpx.Client(timeout=self.timeout, transport=self._transport, follow_redirects=False)
        call_id = str(uuid4())
        common = {"call_id": call_id, "model_id": model_id, "purpose": purpose,
                  "metadata": deepcopy(metadata or {})}
        for attempt in range(1, self.max_retries + 2):
            context = {**common, "attempt": attempt}
            self._log({**context, "event": "request", "url": url, "request": body}, secret)
            started = time.monotonic()
            response = None
            raw: Any = None
            usage: dict = {}
            error: ProviderError | None = None
            try:
                response = self._client.post(url, headers=headers, json=body)
                try:
                    raw = response.json()
                except ValueError:
                    raw = {"non_json_body": response.text}
                raw = _redact(raw, secret)
                if isinstance(raw, dict):
                    usage = raw.get("usage") or {}
                    if not isinstance(usage, dict):
                        usage = {}
                provider_error = raw.get("error") if isinstance(raw, dict) else None
                if not response.is_success or provider_error or (isinstance(raw, dict) and raw.get("status") in {"failed", "cancelled"}):
                    detail = json.dumps(provider_error or raw, ensure_ascii=False).lower()
                    quota = any(word in detail for word in ("insufficient_quota", "quota_exceeded", "insufficient credits", "credit balance", "billing_hard_limit", "billing_not_active"))
                    retryable = (response.status_code == 429 or 500 <= response.status_code <= 599) and not quota
                    error = ProviderError(f"Provider HTTP {response.status_code}: {_redact(provider_error or raw, secret)}",
                                          kind="quota" if quota else "http", retryable=retryable,
                                          status_code=response.status_code, raw=_redact(raw, secret))
                elif not isinstance(raw, dict) or "non_json_body" in raw:
                    error = ProviderError("Provider returned a non-JSON response", kind="invalid_response", raw=_redact(raw, secret))
            except httpx.TransportError as exc:
                # Only connection/pool failures are safe to repeat automatically.
                safe = isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout))
                error = ProviderError(type(exc).__name__, kind="transport", retryable=safe)
                raw = {"transport_error": type(exc).__name__, "submission_uncertain": not safe}
            latency = time.monotonic() - started
            cost, cost_source = cost_from_usage(usage, spec)
            with _LOG_LOCK:
                self.api_attempts += 1
                if cost is None:
                    self.unknown_cost_calls += 1
                elif cost_source == "reported":
                    self.total_reported_cost_usd += cost
                else:
                    self.total_estimated_cost_usd += cost
            parsed = None
            if error is None:
                try:
                    parsed = self._parse(raw, spec)
                except ProviderError as exc:
                    error = exc
            self._log({**context, "event": "error" if error else "response",
                       "http_status": response.status_code if response is not None else None,
                       "provider_request_id": response.headers.get("x-request-id") if response is not None else None,
                       "response": raw, "usage": usage, "cost_usd": cost, "cost_source": cost_source,
                       "latency_seconds": latency, "retryable": error.retryable if error else False,
                       "error": {"kind": error.kind, "message": str(error)} if error else None}, secret)
            if error is None:
                text, finish = parsed
                return Completion(text=text, usage=usage, cost_usd=cost,
                                  response_id=raw.get("id"), model=raw.get("model"),
                                  provider=raw.get("provider"), finish_reason=finish, raw=raw,
                                  cost_source=cost_source, call_id=call_id, latency_seconds=latency)
            if not error.retryable or attempt > self.max_retries:
                error.call_id = call_id
                raise error
            try:
                retry_after = float(response.headers.get("retry-after", "0")) if response is not None else 0
            except ValueError:
                retry_after = 0
            time.sleep(min(60.0, max(retry_after, 2 ** (attempt - 1) + random.random())))
        raise AssertionError("unreachable")
